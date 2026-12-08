"""Games (guide Release 0.3): trivia (B3), arena model battles (B4), leaderboard.

Who pays: the person who starts the game -- their key and their daily cap.
Every game ends on a timer so abandoned rounds clean themselves up.
"""

import asyncio
import json
import logging
import random
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from bot import chat
from core import db, gateway, limits, trivia

log = logging.getLogger("ashen.games")

PROVIDER_CHOICES = [app_commands.Choice(name=p, value=p) for p in gateway.PROVIDERS]
GAME_TTL = 300  # a trivia round stays open for 5 minutes
ARENA_TTL = 600  # voting window for an arena round
VOTES_TO_REVEAL = 3  # reveal early once this many votes are in
MAX_CALLS = 15  # hard cap of AI calls per game (guide B3)
LETTERS = "ABCD"


def scope_for(channel_id: int) -> str:
    return f"ch:{channel_id}"


async def allowed_here(interaction: discord.Interaction) -> bool:
    ch = interaction.channel
    cid = ch.parent_id if isinstance(ch, discord.Thread) else interaction.channel_id
    if await chat.channel_allowed(interaction.guild_id, cid):
        return True
    await interaction.response.send_message(
        "I'm restricted to a different channel on this server.", ephemeral=True
    )
    return False


async def add_points(guild_id: int, user_id: int, game: str, points: int = 1) -> None:
    await db.execute(
        "INSERT INTO scores(guild_id, user_id, game, points) VALUES(?,?,?,?) "
        "ON CONFLICT(guild_id, user_id, game) DO UPDATE SET points=points+excluded.points",
        (guild_id, user_id, game, points),
    )


class GamesCog(commands.Cog):
    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    async def _sweep_expired_trivia(
        self, channel_id: int, now: int | None = None
    ) -> None:
        """Delete expired unanswered trivia prompts in a channel, then their rows."""
        now = int(time.time()) if now is None else now
        rows = await db.fetchall(
            "SELECT id, state_json FROM games "
            "WHERE channel_id=? AND type='trivia' AND expires_at<?",
            (channel_id, now),
        )
        for row in rows:
            try:
                state = json.loads(row["state_json"])
            except (TypeError, ValueError):
                state = {}
            if not state.get("answered_by") and state.get("message_id"):
                try:
                    channel = self.bot.get_channel(channel_id)
                    if channel is None:
                        channel = await self.bot.fetch_channel(channel_id)
                    message = await channel.fetch_message(state["message_id"])
                    await message.delete()
                except Exception:  # noqa: BLE001 - cleanup is best-effort
                    pass
            await db.execute("DELETE FROM games WHERE id=?", (row["id"],))

    async def _expire_trivia_message(
        self, game_id: int, message, expires_at: int
    ) -> None:
        """Wait until expiry, then delete an unanswered trivia prompt + row."""
        try:
            await asyncio.sleep(max(0, expires_at - int(time.time())))
            row = await db.fetchone(
                "SELECT state_json FROM games WHERE id=? AND type='trivia'",
                (game_id,),
            )
            if not row:
                return
            try:
                state = json.loads(row["state_json"])
            except (TypeError, ValueError):
                state = {}
            if state.get("answered_by"):
                return
            await db.execute("DELETE FROM games WHERE id=?", (game_id,))
            try:
                await message.delete()
            except discord.HTTPException:
                pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - cleanup must never crash the bot
            log.warning("trivia expiry cleanup failed: %s", type(exc).__name__)

    # ---------------- B3: trivia ----------------

    @app_commands.command(
        name="trivia", description="Answer a trivia question and score for this server"
    )
    async def trivia_cmd(self, interaction: discord.Interaction):
        if not await allowed_here(interaction):
            return
        await interaction.response.defer()
        uid = interaction.user.id
        now = int(time.time())
        # one open round per channel; sweep expired ones (and their prompts)
        await self._sweep_expired_trivia(interaction.channel_id, now)
        open_row = await db.fetchone(
            "SELECT id FROM games WHERE channel_id=? AND type='trivia'",
            (interaction.channel_id,),
        )
        if open_row:
            await interaction.followup.send(
                "❓ There is already an open trivia round here — answer it first!",
                ephemeral=True,
            )
            return
        try:
            blocked = await limits.check(uid)
            if blocked:
                raise chat.UserError(blocked)
            setup = await chat.load_setup(uid)
        except chat.UserError as e:
            await interaction.followup.send(f"⚠️ {e}", ephemeral=True)
            return
        system, _ = await chat.build_system(
            self.bot, uid, scope_for(interaction.channel_id), setup
        )

        question = None
        calls = 0
        for attempt in range(2):  # retry once on bad JSON (guide B3)
            if calls >= MAX_CALLS:
                break
            try:
                async with self.bot.sem:
                    raw, usage = await gateway.complete(
                        self.bot.http_session,
                        setup["provider"],
                        setup["model"],
                        setup["key"],
                        [
                            {"role": "system", "content": system},
                            {"role": "user", "content": trivia.PROMPT},
                        ],
                    )
                calls += 1
                await chat.record_usage(
                    uid, setup["provider"], setup["model"], usage, "success"
                )
                question = trivia.parse_question(raw)
            except gateway.GatewayError as e:
                calls += 1
                await chat.record_usage(
                    uid, setup["provider"], setup["model"], None, "failed"
                )
                await interaction.followup.send(f"❌ {e.user_message}", ephemeral=True)
                return
            if question:
                break
        if not question:
            await interaction.followup.send(
                "❌ The model did not return a usable question. Try again.",
                ephemeral=True,
            )
            return

        state = {
            "question": question["question"],
            "options": question["options"],
            "correct": question["correct"],
            "answered_by": None,
            "calls": calls,
        }
        game_id = await db.insert_id(
            "INSERT INTO games(channel_id, type, state_json, started_by, expires_at, created_at) "
            "VALUES(?,?,?,?,?,?)",
            (
                interaction.channel_id,
                "trivia",
                json.dumps(state),
                uid,
                now + GAME_TTL,
                now,
            ),
        )
        lines = [
            f"❓ **Trivia** — first correct answer scores a point for this server.",
            "",
            f"**{question['question']}**",
            "",
        ]
        for i, opt in enumerate(question["options"]):
            lines.append(f"**{LETTERS[i]})** {opt}")
        lines += [
            "",
            f"-# Started by {interaction.user.mention} · their key pays · "
            f"{calls} of {MAX_CALLS} AI requests · closes in 5 minutes",
        ]
        view = TriviaView(game_id)
        message = await interaction.followup.send(
            "\n".join(lines), view=view, wait=True
        )
        if message is not None:
            state["message_id"] = message.id
            state["channel_id"] = interaction.channel_id
            await db.execute(
                "UPDATE games SET state_json=? WHERE id=?",
                (json.dumps(state), game_id),
            )
            asyncio.create_task(
                self._expire_trivia_message(game_id, message, now + GAME_TTL)
            )

    # ---------------- B4: arena ----------------

    @app_commands.command(
        name="arena", description="Two anonymous models answer; the channel votes"
    )
    @app_commands.describe(
        question="What should the models argue about?",
        other_model="The second model to enter the arena",
        other_provider="Provider of the second model (default: your provider)",
    )
    @app_commands.choices(other_provider=PROVIDER_CHOICES)
    async def arena_cmd(
        self,
        interaction: discord.Interaction,
        question: app_commands.Range[str, 1, 500],
        other_model: app_commands.Range[str, 1, 100],
        other_provider: Optional[app_commands.Choice[str]] = None,
    ):
        if not await allowed_here(interaction):
            return
        await interaction.response.defer()
        uid = interaction.user.id
        try:
            blocked = await limits.check(uid)
            if blocked:
                raise chat.UserError(blocked)
            setup = await chat.load_setup(uid)
            prov_b = other_provider.value if other_provider else setup["provider"]
            key_b = (
                setup["key"]
                if prov_b == setup["provider"]
                else await chat.load_key(uid, prov_b)
            )
        except chat.UserError as e:
            await interaction.followup.send(f"⚠️ {e}", ephemeral=True)
            return
        system, _ = await chat.build_system(
            self.bot, uid, scope_for(interaction.channel_id), setup
        )
        msgs = [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ]

        async def run(provider, model, key):
            try:
                async with self.bot.sem:
                    text, usage = await gateway.complete(
                        self.bot.http_session, provider, model, key, msgs
                    )
                await chat.record_usage(uid, provider, model, usage, "success")
                return True, text.strip() or "(empty reply)"
            except gateway.GatewayError as e:
                await chat.record_usage(
                    uid, provider, model, None, "failed", error_status=e.status
                )
                return False, e.user_message

        (ok_a, text_a), (ok_b, text_b) = await asyncio.gather(
            run(setup["provider"], setup["model"], setup["key"]),
            run(prov_b, other_model.strip(), key_b),
        )
        if not ok_a or not ok_b:
            bad = text_a if not ok_a else text_b
            await interaction.followup.send(f"❌ {bad}", ephemeral=True)
            return

        sides = [
            (setup["provider"], setup["model"], text_a),
            (prov_b, other_model.strip(), text_b),
        ]
        random.shuffle(sides)  # which model is A is randomised (guide B4)
        (a_prov, a_model, a_text), (b_prov, b_model, b_text) = sides
        round_id = await db.insert_id(
            "INSERT INTO arena_rounds(guild_id, channel_id, question, "
            "a_provider, a_model, a_text, b_provider, b_model, b_text, started_by, "
            "votes_needed, revealed, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?)",
            (
                interaction.guild_id or 0,
                interaction.channel_id,
                question,
                a_prov,
                a_model,
                a_text,
                b_prov,
                b_model,
                b_text,
                uid,
                VOTES_TO_REVEAL,
                int(time.time()),
            ),
        )
        embeds = [
            discord.Embed(title="Model A", description=a_text[:2800], color=0xE8590C),
            discord.Embed(title="Model B", description=b_text[:2800], color=0x495057),
        ]
        await interaction.followup.send(
            f"⚔️ **Arena** — {question[:300]}\n\nVote with the buttons: "
            f"**{VOTES_TO_REVEAL} votes** (or 10 minutes) reveals the models and updates the "
            f"server leaderboard.\n"
            f"-# Paid by {interaction.user.mention} — 2 requests from their daily cap.",
            embeds=embeds,
            view=ArenaView(round_id),
        )

    # ---------------- leaderboard ----------------

    @app_commands.command(
        name="leaderboard", description="Trivia points and arena wins on this server"
    )
    async def leaderboard_cmd(self, interaction: discord.Interaction):
        gid = interaction.guild_id or 0
        points = await db.fetchall(
            "SELECT user_id, points FROM scores WHERE guild_id=? AND game='trivia' AND points>0 "
            "ORDER BY points DESC, user_id LIMIT 5",
            (gid,),
        )
        wins = await db.fetchall(
            "SELECT provider, model, wins FROM arena_scores WHERE guild_id=? AND wins>0 "
            "ORDER BY wins DESC, provider LIMIT 5",
            (gid,),
        )
        lines = ["**🏆 Trivia points**"]
        if points:
            for i, r in enumerate(points, 1):
                lines.append(f"{i}. <@{r['user_id']}> — {r['points']} point(s)")
        else:
            lines.append("No points yet. Be the first with `/trivia`!")
        lines += ["", "**⚔️ Arena wins (models on this server)**"]
        if wins:
            for i, r in enumerate(wins, 1):
                lines.append(
                    f"{i}. `{r['provider']}/{r['model']}` — {r['wins']} win(s)"
                )
        else:
            lines.append("No arena rounds yet. Start one with `/arena`.")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)


# ---------------- views and dynamic buttons ----------------


class TriviaView(discord.ui.View):
    def __init__(self, game_id: int):
        """__init__ command."""
        super().__init__(timeout=None)
        for i in range(4):
            self.add_item(TriviaBtn(game_id, i))


class TriviaBtn(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"ashen:trivia:(?P<game>\d+):(?P<choice>[0-3])",
):
    """Anyone in the channel may answer; first correct wins the point."""

    def __init__(self, game_id: int, choice: int):
        """__init__ command."""
        super().__init__(
            discord.ui.Button(
                label=LETTERS[choice],
                style=discord.ButtonStyle.secondary,
                custom_id=f"ashen:trivia:{game_id}:{choice}",
            )
        )
        self.game_id, self.choice = game_id, choice

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["game"]), int(match["choice"]))

    async def callback(self, interaction: discord.Interaction):
        row = await db.fetchone(
            "SELECT channel_id, state_json, expires_at FROM games WHERE id=? AND type='trivia'",
            (self.game_id,),
        )
        if not row:
            await interaction.response.send_message(
                "That round is gone.", ephemeral=True
            )
            return
        try:
            state = json.loads(row["state_json"])
        except ValueError:
            state = {}
        if state.get("answered_by"):
            await interaction.response.send_message(
                f"Already answered by <@{state['answered_by']}> — try `/trivia` for another round!",
                ephemeral=True,
            )
            return
        if time.time() > row["expires_at"]:
            await db.execute("DELETE FROM games WHERE id=?", (self.game_id,))
            try:
                await interaction.message.delete()
            except discord.HTTPException:
                pass
            await interaction.response.send_message(
                "⏰ That round expired. Start a new `/trivia`.", ephemeral=True
            )
            return
        if self.choice != state.get("correct"):
            await interaction.response.send_message(
                "❌ Not that one — keep trying!", ephemeral=True
            )
            return
        state["answered_by"] = interaction.user.id
        await db.execute(
            "UPDATE games SET state_json=? WHERE id=?",
            (json.dumps(state), self.game_id),
        )
        ch = interaction.client.get_channel(row["channel_id"])
        guild_id = getattr(ch, "guild_id", 0) or 0
        await add_points(guild_id, interaction.user.id, "trivia", 1)
        correct = state.get("correct", 0)
        try:
            await interaction.message.edit(
                content=(interaction.message.content or "")
                + f"\n\n✅ **{interaction.user.display_name}** was right! "
                f"Answer: **{LETTERS[correct]})** {state['options'][correct]}",
                view=None,
            )
        except discord.HTTPException:
            pass
        await interaction.response.send_message(
            "✅ Correct! +1 point for you.", ephemeral=True
        )


class ArenaView(discord.ui.View):
    def __init__(self, round_id: int):
        """__init__ command."""
        super().__init__(timeout=None)
        self.add_item(ArenaBtn(round_id, "a"))
        self.add_item(ArenaBtn(round_id, "b"))


class ArenaBtn(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"ashen:arena:(?P<round>\d+):(?P<choice>[ab])",
):
    """One vote per user; reveal after VOTES_TO_REVEAL votes or on timeout."""

    def __init__(self, round_id: int, choice: str):
        """__init__ command."""
        super().__init__(
            discord.ui.Button(
                label=f"Vote {choice.upper()}",
                style=discord.ButtonStyle.primary
                if choice == "a"
                else discord.ButtonStyle.secondary,
                custom_id=f"ashen:arena:{round_id}:{choice}",
            )
        )
        self.round_id, self.choice = round_id, choice

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["round"]), match["choice"])

    async def callback(self, interaction: discord.Interaction):
        row = await db.fetchone(
            "SELECT * FROM arena_rounds WHERE id=?", (self.round_id,)
        )
        if not row:
            await interaction.response.send_message(
                "That round is gone.", ephemeral=True
            )
            return
        if row["revealed"]:
            await interaction.response.send_message(
                "Voting already closed.", ephemeral=True
            )
            return
        mine = await db.fetchone(
            "SELECT choice FROM arena_votes WHERE round_id=? AND user_id=?",
            (self.round_id, interaction.user.id),
        )
        if mine:
            await interaction.response.send_message(
                f"You already voted for **{mine['choice'].upper()}**.", ephemeral=True
            )
            return
        await db.execute(
            "INSERT INTO arena_votes(round_id, user_id, choice) VALUES(?,?,?)",
            (self.round_id, interaction.user.id, self.choice),
        )
        counts = {"a": 0, "b": 0}
        for r in await db.fetchall(
            "SELECT choice, COUNT(*) AS n FROM arena_votes WHERE round_id=? GROUP BY choice",
            (self.round_id,),
        ):
            counts[r["choice"]] = int(r["n"])
        total = counts["a"] + counts["b"]
        expired = time.time() > row["created_at"] + ARENA_TTL
        if total >= row["votes_needed"] or expired:
            won = await self._reveal(interaction, row, counts)
            if won == "tie":
                await interaction.response.send_message(
                    f"Vote recorded ({counts['a']}–{counts['b']}) — it's a **tie**, no winner.",
                    ephemeral=True,
                )
            elif won:
                await interaction.response.send_message(
                    f"Vote recorded ({counts['a']}–{counts['b']}) — revealed!",
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message(
                    "Vote recorded — but someone closed it first.", ephemeral=True
                )
            return
        await interaction.response.send_message(
            f"Vote for **{self.choice.upper()}** recorded ({counts['a']}–{counts['b']}) — "
            f"{row['votes_needed'] - total} more to reveal.",
            ephemeral=True,
        )

    async def _reveal(self, interaction, row, counts) -> str | None:
        """Close the round once. Returns 'a'/'b' winner, 'tie', or None if already closed."""
        n = await db.execute(
            "UPDATE arena_rounds SET revealed=1 WHERE id=? AND revealed=0",
            (self.round_id,),
        )
        if not n:
            return None
        winner = None
        if counts["a"] != counts["b"]:
            winner = "a" if counts["a"] > counts["b"] else "b"
            side = (
                (row["a_provider"], row["a_model"])
                if winner == "a"
                else (row["b_provider"], row["b_model"])
            )
            await db.execute(
                "INSERT INTO arena_scores(guild_id, provider, model, wins) VALUES(?,?,?,1) "
                "ON CONFLICT(guild_id, provider, model) DO UPDATE SET wins=wins+1",
                (row["guild_id"], side[0], side[1]),
            )
        else:
            winner = "tie"
        marks = {"a": counts["a"], "b": counts["b"]}
        title_a = (
            f"Model A — {row['a_provider']}/{row['a_model']} ({marks['a']} vote(s))"
        )
        title_b = (
            f"Model B — {row['b_provider']}/{row['b_model']} ({marks['b']} vote(s))"
        )
        embeds = [
            discord.Embed(
                title=title_a, description=row["a_text"][:2800], color=0xE8590C
            ),
            discord.Embed(
                title=title_b, description=row["b_text"][:2800], color=0x495057
            ),
        ]
        head = f"⚔️ **Arena result** — {row['question'][:300]}"
        if winner == "tie":
            head += "\n🤝 Tie — no winner this round."
        else:
            head += f"\n🏆 **{winner.upper()}** wins this round!"
        try:
            await interaction.message.edit(content=head, embeds=embeds, view=None)
        except discord.HTTPException:
            pass
        return winner


async def setup(bot):
    await bot.add_cog(GamesCog(bot))
