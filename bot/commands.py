"""All slash commands, context-menu actions and the @mention listener."""
import asyncio
import logging
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from bot import chat
from core import config, db, gateway, history, insights, keyguard, limits, personalities, vault

log = logging.getLogger("ashen.commands")
EMBER = 0xE8590C

PROVIDER_CHOICES = [app_commands.Choice(name=p, value=p) for p in gateway.PROVIDERS]
PERSONA_CHOICES = [app_commands.Choice(name=k, value=k) for k in personalities.PRESETS] + [
    app_commands.Choice(name="custom", value="custom")
]


def scope_for(channel_id: int) -> str:
    return f"ch:{channel_id}"


# ---------------- /setup ----------------

class SetupModal(discord.ui.Modal):
    def __init__(self, bot, provider: str):
        super().__init__(title=f"AshenAI setup: {provider}"[:45])
        self.bot, self.provider = bot, provider
        self.api_key = discord.ui.TextInput(
            label="API key", placeholder="Paste your key (only you can see this window)",
            min_length=8, max_length=300,
        )
        self.model = discord.ui.TextInput(
            label="Model name", placeholder="Exactly as written in your provider's docs",
            min_length=1, max_length=100,
        )
        self.add_item(self.api_key)
        self.add_item(self.model)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        uid, provider = interaction.user.id, self.provider
        key, model = self.api_key.value.strip(), self.model.value.strip()
        test = [{"role": "user", "content": "Reply with the single word OK."}]
        try:
            _, usage = await gateway.complete(self.bot.http_session, provider, model, key, test)
        except gateway.GatewayError as e:
            await interaction.followup.send(f"❌ Test failed, nothing was saved.\n{e.user_message}", ephemeral=True)
            return
        ct, nonce = vault.encrypt(key, uid, provider)
        now = int(time.time())
        await db.execute(
            "INSERT INTO users(user_id, provider, model, created_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET provider=excluded.provider, model=excluded.model",
            (uid, provider, model, now),
        )
        await db.execute(
            "INSERT INTO user_keys(user_id, provider, ciphertext, nonce, key_version, created_at) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(user_id, provider) DO UPDATE SET "
            "ciphertext=excluded.ciphertext, nonce=excluded.nonce, "
            "key_version=excluded.key_version, created_at=excluded.created_at",
            (uid, provider, ct, nonce, vault.KEY_VERSION, now),
        )
        await chat.record_usage(uid, provider, model, usage, "success")
        await insights.record_event(uid, "setup_completed")
        await interaction.followup.send(
            f"✅ Key tested and saved (encrypted). You're set to **{provider}/{model}**.\n"
            "The test used a few tokens on your provider account. Try `/chat` now.",
            ephemeral=True,
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.error("setup modal failed: %s", type(error).__name__)
        msg = "Something went wrong. Nothing was saved."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)


class ProviderPicker(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=180)
        self.bot = bot
        self.select = discord.ui.Select(
            placeholder="Choose your AI provider",
            options=[discord.SelectOption(label=p, value=p) for p in gateway.PROVIDERS],
        )
        self.select.callback = self.on_select
        self.add_item(self.select)

    async def on_select(self, interaction: discord.Interaction):
        await interaction.response.send_modal(SetupModal(self.bot, self.select.values[0]))


# ---------------- the cog ----------------

class AshenCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.ctx_summary = app_commands.ContextMenu(name="Summarize with AshenAI", callback=self.summarize_ctx)
        self.ctx_translate = app_commands.ContextMenu(name="Translate to English", callback=self.translate_ctx)
        self.bot.tree.add_command(self.ctx_summary)
        self.bot.tree.add_command(self.ctx_translate)

    async def cog_unload(self):
        self.bot.tree.remove_command("Summarize with AshenAI", type=discord.AppCommandType.message)
        self.bot.tree.remove_command("Translate to English", type=discord.AppCommandType.message)

    async def allowed_here(self, interaction: discord.Interaction) -> bool:
        ch = interaction.channel
        cid = ch.parent_id if isinstance(ch, discord.Thread) else interaction.channel_id
        if await chat.channel_allowed(interaction.guild_id, cid):
            return True
        await interaction.response.send_message("I'm restricted to a different channel on this server.", ephemeral=True)
        return False

    # ----- setup & account -----

    @app_commands.command(name="setup", description="Choose a provider, add your API key and pick a model")
    async def setup_cmd(self, interaction: discord.Interaction):
        await insights.record_event(interaction.user.id, "setup_started")
        await interaction.response.send_message(
            "Pick your provider. Your key is typed in a private window, tested, then stored encrypted.",
            view=ProviderPicker(self.bot), ephemeral=True,
        )

    @app_commands.command(name="provider", description="Switch to a provider you already added a key for")
    @app_commands.choices(name=PROVIDER_CHOICES)
    async def provider_cmd(self, interaction: discord.Interaction, name: app_commands.Choice[str]):
        uid = interaction.user.id
        await db.execute(
            "INSERT INTO users(user_id, provider, model, created_at) VALUES(?,?,NULL,?) "
            "ON CONFLICT(user_id) DO UPDATE SET provider=excluded.provider, model=NULL",
            (uid, name.value, int(time.time())),
        )
        has_key = await db.fetchone("SELECT 1 FROM user_keys WHERE user_id=? AND provider=?", (uid, name.value))
        extra = "Now set a model with `/model`." if has_key else "You have no key for it yet: run `/setup`."
        await interaction.response.send_message(f"Provider set to **{name.value}**. {extra}", ephemeral=True)

    @app_commands.command(name="model", description="Set the model name to use")
    @app_commands.describe(name="Model name exactly as in your provider's docs")
    async def model_cmd(self, interaction: discord.Interaction, name: app_commands.Range[str, 1, 100]):
        await db.execute(
            "INSERT INTO users(user_id, model, created_at) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET model=excluded.model",
            (interaction.user.id, name.strip(), int(time.time())),
        )
        await interaction.response.send_message(f"Model set to **{name.strip()}**.", ephemeral=True)

    @app_commands.command(name="revoke", description="Delete a saved API key")
    @app_commands.choices(provider=PROVIDER_CHOICES)
    async def revoke_cmd(self, interaction: discord.Interaction, provider: app_commands.Choice[str]):
        n = await db.execute(
            "DELETE FROM user_keys WHERE user_id=? AND provider=?", (interaction.user.id, provider.value)
        )
        msg = f"🗑️ Your **{provider.value}** key was deleted." if n else f"You had no **{provider.value}** key saved."
        await interaction.response.send_message(msg, ephemeral=True)

    @app_commands.command(name="deletedata", description="Delete ALL your keys, history, usage and characters")
    @app_commands.describe(confirm="Type DELETE (capitals) to confirm")
    async def deletedata_cmd(self, interaction: discord.Interaction, confirm: str):
        if confirm.strip() != "DELETE":
            await interaction.response.send_message("Nothing deleted. Type DELETE exactly to confirm.", ephemeral=True)
            return
        uid = interaction.user.id
        for sql in (
            "DELETE FROM user_keys WHERE user_id=?",
            "DELETE FROM messages WHERE user_id=?",
            "DELETE FROM usage WHERE user_id=?",
            "DELETE FROM characters WHERE owner_id=?",
            "DELETE FROM events WHERE user_id=?",
            "DELETE FROM users WHERE user_id=?",
        ):
            await db.execute(sql, (uid,))
        await interaction.response.send_message("✅ Everything about you was deleted.", ephemeral=True)

    @app_commands.command(name="personality", description="Change how the AI talks to you")
    @app_commands.choices(preset=PERSONA_CHOICES)
    @app_commands.describe(preset="A style", custom_text="Only for 'custom': your own instructions (max 1000 chars)")
    async def personality_cmd(
        self, interaction: discord.Interaction, preset: app_commands.Choice[str],
        custom_text: Optional[app_commands.Range[str, 1, 1000]] = None,
    ):
        if preset.value == "custom" and not custom_text:
            await interaction.response.send_message("For 'custom' also fill in `custom_text`.", ephemeral=True)
            return
        await db.execute(
            "INSERT INTO users(user_id, personality, custom_prompt, created_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET personality=excluded.personality, custom_prompt=excluded.custom_prompt",
            (interaction.user.id, preset.value, custom_text, int(time.time())),
        )
        await interaction.response.send_message(f"Personality set to **{preset.value}**.", ephemeral=True)

    # ----- chatting -----

    @app_commands.command(name="ask", description="One-shot question (no memory)")
    async def ask_cmd(self, interaction: discord.Interaction, question: app_commands.Range[str, 1, 4000]):
        if not await self.allowed_here(interaction):
            return
        await interaction.response.defer()
        await chat.answer(self.bot, interaction.user.id, "", chat.followup_sender(interaction),
                          user_text=question, one_shot=True)

    @app_commands.command(name="chat", description="Chat with memory (remembered per channel)")
    async def chat_cmd(self, interaction: discord.Interaction, message: app_commands.Range[str, 1, 4000]):
        if not await self.allowed_here(interaction):
            return
        await interaction.response.defer()
        await chat.answer(self.bot, interaction.user.id, scope_for(interaction.channel_id),
                          chat.followup_sender(interaction), user_text=message)

    @app_commands.command(name="reset", description="Forget the conversation in this channel")
    async def reset_cmd(self, interaction: discord.Interaction):
        await history.clear(interaction.user.id, scope_for(interaction.channel_id))
        await interaction.response.send_message("🧹 Conversation cleared for this channel.", ephemeral=True)

    @app_commands.command(name="compare", description="Ask two models the same question")
    @app_commands.choices(other_provider=PROVIDER_CHOICES)
    @app_commands.describe(other_model="Second model to compare against your current one",
                           other_provider="Provider of the second model (default: your current provider)")
    async def compare_cmd(
        self, interaction: discord.Interaction, question: app_commands.Range[str, 1, 2000],
        other_model: app_commands.Range[str, 1, 100],
        other_provider: Optional[app_commands.Choice[str]] = None,
    ):
        if not await self.allowed_here(interaction):
            return
        await interaction.response.defer()
        uid = interaction.user.id
        try:
            blocked = await limits.check(uid)
            if blocked:
                raise chat.UserError(blocked)
            a = await chat.load_setup(uid)
            prov_b = other_provider.value if other_provider else a["provider"]
            key_b = a["key"] if prov_b == a["provider"] else await chat.load_key(uid, prov_b)
        except chat.UserError as e:
            await interaction.followup.send(f"⚠️ {e}", ephemeral=True)
            return
        msgs = [{"role": "system", "content": a["system"]}, {"role": "user", "content": question}]

        async def run(provider, model, key):
            try:
                async with self.bot.sem:
                    text, usage = await gateway.complete(self.bot.http_session, provider, model, key, msgs)
                await chat.record_usage(uid, provider, model, usage, "success")
                return text.strip() or "(empty reply)"
            except gateway.GatewayError as e:
                await chat.record_usage(uid, provider, model, None, "failed")
                return f"❌ {e.user_message}"

        ta, tb = await asyncio.gather(run(a["provider"], a["model"], a["key"]), run(prov_b, other_model.strip(), key_b))
        embeds = [
            discord.Embed(title=f"{a['provider']}/{a['model']}"[:250], description=ta[:2800], color=EMBER),
            discord.Embed(title=f"{prov_b}/{other_model.strip()}"[:250], description=tb[:2800], color=0x495057),
        ]
        await interaction.followup.send(content=f"**Q:** {question[:300]}", embeds=embeds)

    @app_commands.command(name="usage", description="See your usage and daily limits")
    async def usage_cmd(self, interaction: discord.Interaction):
        uid = interaction.user.id
        n, t = await limits.today(uid)
        week = int(time.time()) - 7 * 86400
        rows = await db.fetchall(
            "SELECT provider, model, COUNT(*) AS n, SUM(input_tokens) AS i, SUM(output_tokens) AS o "
            "FROM usage WHERE user_id=? AND created_at>=? AND status='success' GROUP BY provider, model "
            "ORDER BY n DESC LIMIT 10", (uid, week),
        )
        lines = [f"**Today:** {n}/{config.DAILY_REQUEST_CAP} requests, {t:,}/{config.DAILY_TOKEN_CAP:,} tokens", ""]
        for r in rows:
            tok = "n/a" if r["i"] is None and r["o"] is None else f"{(r['i'] or 0) + (r['o'] or 0):,}"
            lines.append(f"`{r['provider']}/{r['model']}`: {r['n']} requests, {tok} tokens (7 days)")
        if not rows:
            lines.append("No successful requests in the last 7 days.")
        lines += ["", "-# Tokens are shown only when your provider reports them. Your real bill is on your provider's dashboard."]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    # ----- characters -----

    character = app_commands.Group(name="character", description="Create characters that speak with their own name")

    @character.command(name="create", description="Create a character")
    @app_commands.describe(name="Display name", prompt="Who they are and how they talk",
                           avatar_url="Optional https:// image link")
    async def character_create(
        self, interaction: discord.Interaction, name: app_commands.Range[str, 1, 32],
        prompt: app_commands.Range[str, 10, 1500], avatar_url: Optional[str] = None,
    ):
        if avatar_url and not avatar_url.startswith("https://"):
            await interaction.response.send_message("Avatar must be an https:// link.", ephemeral=True)
            return
        count = await db.fetchone("SELECT COUNT(*) AS n FROM characters WHERE owner_id=?", (interaction.user.id,))
        if count["n"] >= 10:
            await interaction.response.send_message("You can have up to 10 characters. Delete one first.", ephemeral=True)
            return
        try:
            await db.execute(
                "INSERT INTO characters(owner_id, name, prompt, avatar_url) VALUES(?,?,?,?)",
                (interaction.user.id, name.strip(), prompt.strip(), avatar_url),
            )
        except Exception:
            await interaction.response.send_message("You already have a character with that name.", ephemeral=True)
            return
        await interaction.response.send_message(f"✅ **{name.strip()}** created. Use `/character say`.", ephemeral=True)

    @character.command(name="list", description="List your characters")
    async def character_list(self, interaction: discord.Interaction):
        rows = await db.fetchall("SELECT name FROM characters WHERE owner_id=? ORDER BY name", (interaction.user.id,))
        text = ", ".join(f"**{r['name']}**" for r in rows) or "None yet. Use `/character create`."
        await interaction.response.send_message(text, ephemeral=True)

    @character.command(name="delete", description="Delete a character")
    async def character_delete(self, interaction: discord.Interaction, name: str):
        n = await db.execute("DELETE FROM characters WHERE owner_id=? AND name=?", (interaction.user.id, name.strip()))
        await interaction.response.send_message("Deleted." if n else "No character with that name.", ephemeral=True)

    @character.command(name="say", description="Talk to a character; they answer in this channel")
    async def character_say(self, interaction: discord.Interaction, name: str, message: app_commands.Range[str, 1, 2000]):
        if not await self.allowed_here(interaction):
            return
        uid = interaction.user.id
        row = await db.fetchone(
            "SELECT id, name, prompt, avatar_url FROM characters WHERE owner_id=? AND name=?", (uid, name.strip())
        )
        if not row:
            await interaction.response.send_message("No character with that name. See `/character list`.", ephemeral=True)
            return
        await interaction.response.defer()
        await interaction.followup.send(f"💬 **{interaction.user.display_name}:** {message}")
        system = row["prompt"] + "\nStay in character. Keep replies under 1500 characters."
        try:
            text = await chat.simple_reply(self.bot, uid, f"char:{interaction.channel_id}:{row['id']}", message, system)
            channel = interaction.channel
            target = channel.parent if isinstance(channel, discord.Thread) else channel
            hook = None
            for h in await target.webhooks():
                if h.token and h.user and h.user.id == self.bot.user.id:
                    hook = h
                    break
            if hook is None:
                hook = await target.create_webhook(name="AshenAI Characters")
            kw = {"thread": channel} if isinstance(channel, discord.Thread) else {}
            for i in range(0, len(text), 1900):
                await hook.send(text[i:i + 1900], username=row["name"], avatar_url=row["avatar_url"] or discord.utils.MISSING, **kw)
        except chat.UserError as e:
            await interaction.followup.send(f"⚠️ {e}", ephemeral=True)
        except gateway.GatewayError as e:
            await interaction.followup.send(f"❌ {e.user_message}", ephemeral=True)
        except (discord.Forbidden, AttributeError):
            await interaction.followup.send("I need the **Manage Webhooks** permission in a normal text channel.", ephemeral=True)

    # ----- server settings -----

    @app_commands.command(name="allowhere", description="Admins: only answer in this channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def allowhere_cmd(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message("You need the Manage Server permission.", ephemeral=True)
            return
        await db.execute(
            "INSERT INTO guild_settings(guild_id, allowed_channel_id) VALUES(?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET allowed_channel_id=excluded.allowed_channel_id",
            (interaction.guild_id, interaction.channel_id),
        )
        await interaction.response.send_message("✅ I will only answer in this channel (and its threads).", ephemeral=True)

    @app_commands.command(name="allowanywhere", description="Admins: answer in every channel again")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def allowanywhere_cmd(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message("You need the Manage Server permission.", ephemeral=True)
            return
        await db.execute("UPDATE guild_settings SET allowed_channel_id=NULL WHERE guild_id=?", (interaction.guild_id,))
        await interaction.response.send_message("✅ Channel restriction removed.", ephemeral=True)

    @app_commands.command(name="keyguard", description="Admins: remove messages that look like secret API keys")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.choices(mode=[app_commands.Choice(name="on", value=1), app_commands.Choice(name="off", value=0)])
    async def keyguard_cmd(self, interaction: discord.Interaction, mode: app_commands.Choice[int]):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message("You need the Manage Server permission.", ephemeral=True)
            return
        await db.execute(
            "INSERT INTO guild_settings(guild_id, keyguard) VALUES(?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET keyguard=excluded.keyguard",
            (interaction.guild_id, mode.value),
        )
        note = ("I will delete messages that look like API keys or bot tokens (needs the Manage Messages "
                "permission) and warn the sender. I only pattern-check; nothing is stored." if mode.value
                else "Key guard is off.")
        await interaction.response.send_message(f"🔒 {note}", ephemeral=True)

    # ----- insights -----

    @app_commands.command(name="insights", description="Your usage insights (counts only, never your messages)")
    async def insights_cmd(self, interaction: discord.Interaction):
        uid = interaction.user.id
        s = await insights.user_summary(uid)
        series = await insights.daily_counts(uid, 14)
        spark = insights.sparkline([n for _, n, _ in series])
        hour = "n/a" if s["busiest_hour"] is None else f"{s['busiest_hour']:02d}:00 UTC"
        rate = "n/a" if s["success_rate"] is None else f"{s['success_rate']}%"
        lines = [
            f"**Last 30 days:** {s['requests']} requests, {rate} succeeded",
            f"**Last 14 days:** `{spark}`",
            f"**Most used:** {s['top_model'] or 'n/a'}",
            f"**Busiest hour:** {hour}",
            f"**Reported tokens:** {s['tokens']:,}",
            f"**Active-day streak:** {s['streak']}",
        ]
        for m in s["models"][:5]:
            ms = "n/a" if m["avg_ms"] is None else f"{m['avg_ms'] / 1000:.1f}s"
            lines.append(f"-# {m['provider']}/{m['model']}: {m['n']} requests, {m['failed']} failed, avg {ms}")
        tip_list = insights.tips(s)
        if tip_list:
            lines += ["", "**Tips**"] + [f"• {t}" for t in tip_list]
        lines += ["", "-# Tokens appear only when your provider reports them. Your real bill is on your provider's dashboard."]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(name="ownerstats", description="Owner only: bot health and growth (counts only)")
    async def ownerstats_cmd(self, interaction: discord.Interaction):
        if not config.OWNER_ID or interaction.user.id != config.OWNER_ID:
            await interaction.response.send_message("This command is for the bot owner.", ephemeral=True)
            return
        s = await insights.owner_summary(7)
        f = s["funnel"]
        p50 = "n/a" if s["p50_ms"] is None else f"{s['p50_ms'] / 1000:.1f}s"
        p95 = "n/a" if s["p95_ms"] is None else f"{s['p95_ms'] / 1000:.1f}s"
        err = "n/a" if s["error_rate"] is None else f"{s['error_rate']}%"
        mem = insights.memory_mb()
        lines = [
            "**Last 7 days**",
            f"Active users: {s['active_users']}  |  Requests: {s['requests']}  |  Error rate: {err}",
            f"Speed (successful replies): median {p50}, slowest 5% {p95}",
            f"Funnel: started setup {f['setup_started']} → finished {f['setup_completed']} → chatted {f['chatted']} → came back on another day {f['returned']}",
            f"Memory in use by the bot: {mem if mem is not None else 'n/a'} MB",
            "",
        ]
        for p in s["by_provider"][:6]:
            lines.append(f"-# {p['provider']}: {p['n']} requests, {p['failed']} failed")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild):
        await db.execute("DELETE FROM guild_settings WHERE guild_id=?", (guild.id,))

    @app_commands.command(name="help", description="What AshenAI can do")
    async def help_cmd(self, interaction: discord.Interaction):
        e = discord.Embed(title="AshenAI", color=EMBER, description=(
            "Free bot. **You bring your own API key** and pay your AI provider directly.\n\n"
            "**Start:** `/setup`\n"
            "**Talk:** `/chat`, `/ask`, or @mention me. In DMs just type.\n"
            "**Fun:** `/compare`, `/character create` then `/character say`\n"
            "**Tune:** `/provider`, `/model`, `/personality`, `/reset`\n"
            "**Account:** `/usage`, `/revoke`, `/deletedata`\n"
            "**Right-click a message:** Apps > Summarize / Translate\n\n"
            "🔒 Your key is typed in a private window, stored encrypted, never shown again, "
            "and server admins cannot see it."))
        await interaction.response.send_message(embed=e, ephemeral=True)

    # ----- context menus -----

    async def _ctx_run(self, interaction: discord.Interaction, message: discord.Message, instruction: str):
        text = (message.content or "").strip()
        if not text:
            await interaction.response.send_message("That message has no text I can read.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        prompt = f"{instruction}\n\n---\n{text[:config.MAX_INPUT_CHARS]}"
        await chat.answer(self.bot, interaction.user.id, "", chat.followup_sender(interaction, ephemeral=True),
                          user_text=prompt, one_shot=True)

    async def summarize_ctx(self, interaction: discord.Interaction, message: discord.Message):
        await self._ctx_run(interaction, message, "Summarize the following message in a few short bullet points.")

    async def translate_ctx(self, interaction: discord.Interaction, message: discord.Message):
        await self._ctx_run(interaction, message, "Translate the following message into English. Reply with only the translation.")

    # ----- @mention / reply / DM chat -----

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not self.bot.user:
            return
        if message.guild and keyguard.looks_like_secret(message.content) and await chat.keyguard_enabled(message.guild.id):
            deleted = False
            try:
                await message.delete()
                deleted = True
            except discord.HTTPException:
                pass
            removed = " and I removed it" if deleted else ""
            try:
                await message.channel.send(
                    f"🔒 {message.author.mention}, that looked like a secret key{removed}. If it was real, "
                    "**delete it at your provider now** and make a new one. Use `/setup` to give me a key privately.",
                    allowed_mentions=discord.AllowedMentions(users=[message.author]),
                )
            except discord.HTTPException:
                pass
            return
        is_dm = isinstance(message.channel, discord.DMChannel)
        mentioned = self.bot.user in message.mentions
        replied = False
        ref = message.reference.resolved if message.reference else None
        if isinstance(ref, discord.Message) and ref.author.id == self.bot.user.id:
            replied = True
        if not (is_dm or mentioned or replied):
            return
        if message.guild:
            ch = message.channel
            cid = ch.parent_id if isinstance(ch, discord.Thread) else ch.id
            if not await chat.channel_allowed(message.guild.id, cid):
                return
        text = message.content
        for tag in (f"<@{self.bot.user.id}>", f"<@!{self.bot.user.id}>"):
            text = text.replace(tag, "")
        text = text.strip()
        if not text:
            return
        if len(text) > config.MAX_INPUT_CHARS:
            await message.reply(f"That's too long (max {config.MAX_INPUT_CHARS} characters).", mention_author=False)
            return
        await chat.answer(self.bot, message.author.id, scope_for(message.channel.id),
                          chat.reply_sender(message), user_text=text)


async def setup(bot):
    await bot.add_cog(AshenCog(bot))
