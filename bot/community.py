"""Community and server-owner features (guide Release 0.3):
character sharing (B1), question of the day (B5), server lore (B6),
the fun toolbox (B7), the setup wizard (D1) and channel personas (D3).
"""

import logging
import secrets
import string
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from bot import chat
from bot.webhooks import DEFAULT_AVATAR_URL, send_webhook_or_channel
from core import config, db, gateway, icons, personalities, qotd, toolbox

log = logging.getLogger("ashen.community")

CODE_ALPHABET = string.ascii_lowercase + string.digits
CODE_LEN = 7

TOOLBOX_CHOICES = [
    app_commands.Choice(name="Rewrite: pirate", value="pirate"),
    app_commands.Choice(name="Rewrite: formal", value="formal"),
    app_commands.Choice(name="Rewrite: Shakespeare", value="shakespeare"),
    app_commands.Choice(name="Rewrite: Gen-Z", value="genz"),
    app_commands.Choice(name="Explain like I'm 5", value="eli5"),
    app_commands.Choice(name="Name ideas", value="name_ideas"),
    app_commands.Choice(name="Caption ideas", value="caption_ideas"),
    app_commands.Choice(name="Project ideas", value="project_ideas"),
    app_commands.Choice(name="Roast me (gentle, yourself only)", value="roast_me"),
]
PERSONA_CHOICES = [app_commands.Choice(name=k, value=k) for k in personalities.PRESETS]


async def _admin(interaction: discord.Interaction) -> bool:
    if (
        interaction.guild_id is None
        or not interaction.user.guild_permissions.manage_guild
    ):
        await interaction.response.send_message(
            "You need the Manage Server permission.", ephemeral=True
        )
        return False
    return True


async def allowed_here(interaction: discord.Interaction) -> bool:
    ch = interaction.channel
    cid = ch.parent_id if isinstance(ch, discord.Thread) else interaction.channel_id
    if await chat.channel_allowed(interaction.guild_id, cid):
        return True
    message = "I'm restricted to a different channel on this server."
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)
    return False


def scope_for(interaction: discord.Interaction) -> str:
    """History scope, matching commands.py: each channel/thread has its own memory."""
    return f"ch:{interaction.channel_id}"


# ---------------- B1: character sharing ----------------


def make_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))


class CommunityCog(commands.Cog):
    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    character = app_commands.Group(
        name="character", description="Create characters that speak with their own name"
    )

    @character.command(name="create", description="Create a character")
    @app_commands.describe(
        name="Display name",
        prompt="Who they are and how they talk",
        avatar_url="Optional https:// image link",
    )
    async def character_create(
        self,
        interaction: discord.Interaction,
        name: app_commands.Range[str, 1, 32],
        prompt: app_commands.Range[str, 10, 1500],
        avatar_url: Optional[str] = None,
    ):
        if avatar_url and not avatar_url.startswith("https://"):
            await interaction.response.send_message(
                "Avatar must be an https:// link.", ephemeral=True
            )
            return
        count = await db.fetchone(
            "SELECT COUNT(*) AS n FROM characters WHERE owner_id=?",
            (interaction.user.id,),
        )
        if count["n"] >= 10:
            await interaction.response.send_message(
                "You can have up to 10 characters. Delete one first.", ephemeral=True
            )
            return
        try:
            await db.execute(
                "INSERT INTO characters(owner_id, name, prompt, avatar_url) VALUES(?,?,?,?)",
                (interaction.user.id, name.strip(), prompt.strip(), avatar_url),
            )
        except Exception:
            await interaction.response.send_message(
                "You already have a character with that name.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            icons.custom("check_circle", "✅")
            + f" **{name.strip()}** created. Use `/character say`.",
            ephemeral=True,
        )

    @character.command(name="list", description="List your characters")
    async def character_list(self, interaction: discord.Interaction):
        rows = await db.fetchall(
            "SELECT name FROM characters WHERE owner_id=? ORDER BY name",
            (interaction.user.id,),
        )
        text = (
            ", ".join(f"**{r['name']}**" for r in rows)
            or "None yet. Use `/character create`."
        )
        await interaction.response.send_message(text, ephemeral=True)

    @character.command(name="delete", description="Delete a character")
    async def character_delete(self, interaction: discord.Interaction, name: str):
        n = await db.execute(
            "DELETE FROM characters WHERE owner_id=? AND name=?",
            (interaction.user.id, name.strip()),
        )
        await interaction.response.send_message(
            "Deleted." if n else "No character with that name.", ephemeral=True
        )

    @character.command(
        name="say", description="Talk to a character; they answer in this channel"
    )
    async def character_say(
        self,
        interaction: discord.Interaction,
        name: str,
        message: app_commands.Range[str, 1, 2000],
    ):
        await interaction.response.defer()
        if not await allowed_here(interaction):
            return
        uid = interaction.user.id
        row = await db.fetchone(
            "SELECT id, name, prompt, avatar_url FROM characters WHERE owner_id=? AND name=?",
            (uid, name.strip()),
        )
        if not row:
            await interaction.followup.send(
                "No character with that name. See `/character list`.", ephemeral=True
            )
            return
        await interaction.followup.send(
            icons.custom("chat", "💬")
            + f" **{interaction.user.display_name}:** {message}"
        )
        system = (
            row["prompt"] + "\nStay in character. Keep replies under 1500 characters."
        )
        try:
            text = await chat.simple_reply(
                self.bot,
                uid,
                f"char:{interaction.channel_id}:{row['id']}",
                message,
                system,
            )
            channel = interaction.channel
            for i in range(0, len(text), 1900):
                await send_webhook_or_channel(
                    channel,
                    text[i : i + 1900],
                    username=row["name"],
                    avatar_url=row["avatar_url"] or DEFAULT_AVATAR_URL,
                )
        except chat.UserError as e:
            await interaction.followup.send(
                icons.custom("warn", "⚠️") + f" {e}", ephemeral=True
            )
        except gateway.GatewayError as e:
            await interaction.followup.send(
                icons.custom("x_circle", "❌") + f" {e.user_message}", ephemeral=True
            )
        except discord.HTTPException:
            await interaction.followup.send(
                "I need permission to send in this normal text channel.", ephemeral=True
            )

    @character.command(
        name="publish", description="Turn one of your characters into a share code"
    )
    @app_commands.describe(name="Which of your characters to share")
    async def character_publish(self, interaction: discord.Interaction, name: str):
        uid = interaction.user.id
        row = await db.fetchone(
            "SELECT name, prompt, avatar_url FROM characters WHERE owner_id=? AND name=?",
            (uid, name.strip()),
        )
        if not row:
            await interaction.response.send_message(
                "No character with that name. See `/character list`.", ephemeral=True
            )
            return
        existing = await db.fetchone(
            "SELECT code FROM shared_characters WHERE owner_id=? AND name=?",
            (uid, row["name"]),
        )
        if existing:
            await interaction.response.send_message(
                f"Already shared as `{existing['code']}` (pending review). "
                "Ask the bot owner to approve it with `/charmod`.",
                ephemeral=True,
            )
            return
        code = None
        for _ in range(6):
            candidate = make_code()
            try:
                await db.execute(
                    "INSERT INTO shared_characters(code, owner_id, name, prompt, avatar_url, status, created_at) "
                    "VALUES(?,?,?,?,?,'pending',?)",
                    (
                        candidate,
                        uid,
                        row["name"],
                        row["prompt"],
                        row["avatar_url"],
                        int(time.time()),
                    ),
                )
                code = candidate
                break
            except Exception:
                continue  # extremely rare code collision; try again
        if not code:
            await interaction.response.send_message(
                "Could not make a unique code. Try again.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            icons.custom("copy", "📦")
            + f" Your share code is `{code}`. Friends run `/character install {code}` with it.\n"
            + icons.custom("warn", "⚠️")
            + " **Your prompt text is visible to everyone who installs it** "
            + icons.custom("bullet", "—")
            + " never put private "
            "information in a character prompt. It stays *pending* until the bot owner approves it.",
            ephemeral=True,
        )

    @character.command(
        name="install", description="Install a shared character by its code"
    )
    @app_commands.describe(code="The share code someone gave you")
    async def character_install(self, interaction: discord.Interaction, code: str):
        code = code.strip().lower()
        row = await db.fetchone(
            "SELECT owner_id, name, prompt, avatar_url FROM shared_characters WHERE code=? AND status='public'",
            (code,),
        )
        if not row:
            pending = await db.fetchone(
                "SELECT status FROM shared_characters WHERE code=?", (code,)
            )
            if pending and pending["status"] == "pending":
                await interaction.response.send_message(
                    icons.custom("clock", "⏳")
                    + " That character is still waiting for bot-owner approval. Try again later.",
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message(
                    icons.custom("x_circle", "❌")
                    + " No shared character with that code.",
                    ephemeral=True,
                )
            return
        uid = interaction.user.id
        if row["owner_id"] == uid:
            await interaction.response.send_message(
                "That's your own character "
                + icons.custom("bullet", "—")
                + " just run `/character say`.",
                ephemeral=True,
            )
            return
        # Give it a name that is free in *my* collection; never link back to the author.
        base = row["name"].strip()[:24] or "shared"
        name = base
        n = 1
        while await db.fetchone(
            "SELECT 1 FROM characters WHERE owner_id=? AND name=?", (uid, name)
        ):
            n += 1
            name = f"{base[:20]}-{n}"
            if n > 50:
                await interaction.response.send_message(
                    "You already have 50+ characters named like that. Delete some first.",
                    ephemeral=True,
                )
                return
        await db.execute(
            "INSERT INTO characters(owner_id, name, prompt, avatar_url) VALUES(?,?,?,?)",
            (uid, name, row["prompt"], row["avatar_url"]),
        )
        await interaction.response.send_message(
            icons.custom("check_circle", "✅")
            + f" Installed **{name}**. Talk to them with `/character say {name} ...`.\n"
            "The prompt is a copy "
            + icons.custom("bullet", "—")
            + " edits to the original won't change yours.",
            ephemeral=True,
        )

    @character.command(
        name="report", description="Report a shared character for removal"
    )
    @app_commands.describe(code="The share code", reason="What is wrong with it")
    async def character_report(
        self,
        interaction: discord.Interaction,
        code: str,
        reason: app_commands.Range[str, 3, 300],
    ):
        code = code.strip().lower()
        row = await db.fetchone(
            "SELECT code FROM shared_characters WHERE code=?", (code,)
        )
        if not row:
            await interaction.response.send_message(
                "No shared character with that code.", ephemeral=True
            )
            return
        await db.execute(
            "UPDATE shared_characters SET status='removed' WHERE code=?", (code,)
        )
        await db.execute(
            "INSERT INTO character_reports(code, reporter_id, reason, created_at) VALUES(?,?,?,?)",
            (code, interaction.user.id, reason.strip(), int(time.time())),
        )
        await interaction.response.send_message(
            icons.custom("flag", "🚩")
            + " Reported. I removed it from installs straight away; the owner will review it.",
            ephemeral=True,
        )

    charmod = app_commands.Group(
        name="charmod", description="Owner only: review shared characters"
    )

    async def _owner(self, interaction: discord.Interaction) -> bool:
        if not config.OWNER_ID or interaction.user.id != config.OWNER_ID:
            await interaction.response.send_message(
                "This command is for the bot owner.", ephemeral=True
            )
            return False
        return True

    @charmod.command(
        name="list", description="List pending shared characters and reports"
    )
    async def charmod_list(self, interaction: discord.Interaction):
        if not await self._owner(interaction):
            return
        pending = await db.fetchall(
            "SELECT s.code, s.name, s.owner_id, (SELECT COUNT(*) FROM character_reports r "
            "WHERE r.code=s.code) AS reports FROM shared_characters s WHERE s.status='pending' "
            "ORDER BY s.created_at"
        )
        if not pending:
            await interaction.response.send_message(
                "No characters waiting for review.", ephemeral=True
            )
            return
        lines = ["**Pending review** (`/charmod approve CODE` / `remove CODE`):"]
        for r in pending:
            flag = (
                " "
                + icons.custom("bullet", "—")
                + " "
                + icons.custom("flag", "🚩")
                + f" {r['reports']} report(s)"
                if r["reports"]
                else ""
            )
            lines.append(f"`{r['code']}` **{r['name']}** by `{r['owner_id']}`{flag}")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @charmod.command(name="approve", description="Make a shared character public")
    async def charmod_approve(self, interaction: discord.Interaction, code: str):
        if not await self._owner(interaction):
            return
        n = await db.execute(
            "UPDATE shared_characters SET status='public' WHERE code=? AND status='pending'",
            (code.strip().lower(),),
        )
        await interaction.response.send_message(
            icons.custom("check_circle", "✅") + " Approved; it can be installed now."
            if n
            else "Nothing pending with that code.",
            ephemeral=True,
        )

    @charmod.command(name="remove", description="Remove a shared character")
    async def charmod_remove(self, interaction: discord.Interaction, code: str):
        if not await self._owner(interaction):
            return
        n = await db.execute(
            "UPDATE shared_characters SET status='removed' WHERE code=?",
            (code.strip().lower(),),
        )
        await interaction.response.send_message(
            icons.custom("trash", "🗑️") + " Removed." if n else "No such code.",
            ephemeral=True,
        )

    # ---------------- B6: server lore ----------------

    lore = app_commands.Group(
        name="lore", description="Server context the bot always knows (B6)"
    )

    class LoreModal(discord.ui.Modal):
        def __init__(self, existing: str = ""):
            """__init__ command."""
            super().__init__(title="Server lore (max 1500 chars)")
            self.text = discord.ui.TextInput(
                label="Rules, running jokes, how things work here",
                style=discord.TextStyle.paragraph,
                placeholder="Be kind. We meme about the raid nights. #rules lives in #pinned"
                + icons.custom("dots", "…"),
                min_length=3,
                max_length=1500,
                default=existing[:1500] if existing else None,
            )
            self.add_item(self.text)

        async def on_submit(self, interaction: discord.Interaction):
            await db.execute(
                "INSERT INTO guild_lore(guild_id, text) VALUES(?,?) "
                "ON CONFLICT(guild_id) DO UPDATE SET text=excluded.text",
                (interaction.guild_id, self.text.value.strip()),
            )
            await interaction.response.send_message(
                icons.custom("doc", "📜")
                + f" Saved ({len(self.text.value)} chars). Every reply on this server now includes it "
                + icons.custom("bullet", "—")
                + " watch the footer for 'this server has custom instructions'.",
                ephemeral=True,
            )

    @lore.command(
        name="set",
        description="Save server context (rules, jokes, norms) for every reply",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def lore_set(self, interaction: discord.Interaction):
        if not await _admin(interaction):
            return
        row = await db.fetchone(
            "SELECT text FROM guild_lore WHERE guild_id=?", (interaction.guild_id,)
        )
        await interaction.response.send_modal(
            self.LoreModal(row["text"] if row else "")
        )

    @lore.command(name="clear", description="Stop including server context")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def lore_clear(self, interaction: discord.Interaction):
        if not await _admin(interaction):
            return
        n = await db.execute(
            "DELETE FROM guild_lore WHERE guild_id=?", (interaction.guild_id,)
        )
        await interaction.response.send_message(
            icons.custom("doc", "📜") + " Server context cleared."
            if n
            else "There was none.",
            ephemeral=True,
        )

    # ---------------- D3: channel personas ----------------

    persona = app_commands.Group(
        name="channelpersona", description="Give this channel its own AI style (D3)"
    )

    @persona.command(
        name="set",
        description="Set a style for this channel (wins over user personalities here)",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.describe(
        preset="A preset style",
        custom_text="Only for 'custom': your own text (max 1000)",
    )
    async def persona_set(
        self,
        interaction: discord.Interaction,
        preset: app_commands.Choice[str],
        custom_text: Optional[app_commands.Range[str, 1, 1000]] = None,
    ):
        if not await _admin(interaction):
            return
        if preset.value == "custom":
            if not custom_text:
                await interaction.response.send_message(
                    "For 'custom' also fill in `custom_text`.", ephemeral=True
                )
                return
            stored = custom_text.strip()
        else:
            stored = preset.value
        await db.execute(
            "INSERT INTO channel_personas(channel_id, text) VALUES(?,?) "
            "ON CONFLICT(channel_id) DO UPDATE SET text=excluded.text",
            (interaction.channel_id, stored),
        )
        await interaction.response.send_message(
            icons.custom("users", "🎭")
            + f" This channel now talks like **{stored[:60]}**. It wins over each user's own "
            "personality **in this channel only**.",
            ephemeral=True,
        )

    @persona.command(
        name="clear",
        description="Use each user's own personality again in this channel",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def persona_clear(self, interaction: discord.Interaction):
        if not await _admin(interaction):
            return
        n = await db.execute(
            "DELETE FROM channel_personas WHERE channel_id=?", (interaction.channel_id,)
        )
        await interaction.response.send_message(
            icons.custom("users", "🎭") + " Channel style removed."
            if n
            else "There was none.",
            ephemeral=True,
        )

    # ---------------- B7: toolbox ----------------

    @app_commands.command(
        name="toolbox",
        description="Quick one-shot tricks: rewrite, explain, ideas, roast",
    )
    @app_commands.choices(action=TOOLBOX_CHOICES)
    @app_commands.describe(
        action="What to do", text="The text to work on (not needed for 'roast me')"
    )
    async def toolbox_cmd(
        self,
        interaction: discord.Interaction,
        action: app_commands.Choice[str],
        text: Optional[app_commands.Range[str, 1, 3000]] = None,
    ):
        if not await allowed_here(interaction):
            return
        if action.value in toolbox.NEEDS_TEXT and not (text and text.strip()):
            await interaction.response.send_message(
                "Fill in `text` for that one.", ephemeral=True
            )
            return
        prompt = toolbox.build(action.value, text or "", interaction.user.display_name)
        await interaction.response.defer()
        await chat.answer(
            self.bot,
            interaction.user.id,
            scope_for(interaction),
            chat.followup_sender(interaction),
            user_text=prompt,
            one_shot=True,
        )

    # ---------------- B5: question of the day ----------------

    qotd_group = app_commands.Group(
        name="qotd", description="Post a daily conversation starter (B5)"
    )

    @qotd_group.command(
        name="set", description="Post the question of the day in a channel"
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def qotd_set(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ):
        if not await _admin(interaction):
            return
        row = await db.fetchone(
            "SELECT qotd_index FROM guild_settings WHERE guild_id=?",
            (interaction.guild_id,),
        )
        idx = row["qotd_index"] if row else 0
        await db.execute(
            "INSERT INTO guild_settings(guild_id, qotd_channel_id, qotd_index) VALUES(?,?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET qotd_channel_id=excluded.qotd_channel_id",
            (interaction.guild_id, channel.id, idx or 0),
        )
        preview, _ = qotd.next_question(idx or 0)
        await interaction.response.send_message(
            icons.custom("spark", "☀️")
            + f" Daily questions will post in {channel.mention} at 12:00 UTC.\nToday's would be: {preview}",
            ephemeral=True,
        )

    @qotd_group.command(name="off", description="Stop posting the question of the day")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def qotd_off(self, interaction: discord.Interaction):
        if not await _admin(interaction):
            return
        await db.execute(
            "UPDATE guild_settings SET qotd_channel_id=NULL WHERE guild_id=?",
            (interaction.guild_id,),
        )
        await interaction.response.send_message(
            icons.custom("spark", "☀️") + " Question of the day stopped.", ephemeral=True
        )

    # ---------------- D1: server setup wizard ----------------

    @app_commands.command(
        name="serversetup",
        description="Walk through this server's settings with buttons",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def serversetup_cmd(self, interaction: discord.Interaction):
        if not await _admin(interaction):
            return
        row = await db.fetchone(
            "SELECT allowed_channel_id, keyguard, auto_thread, default_personality "
            "FROM guild_settings WHERE guild_id=?",
            (interaction.guild_id,),
        )
        wizard = SetupWizard(interaction.guild_id, interaction.user.id, row)
        await interaction.response.send_message(
            icons.custom("users", "🧙")
            + " Click through the choices below; nothing is saved until **Save and show summary**.",
            view=wizard,
            ephemeral=True,
        )
        wizard.message = await interaction.original_response()


class SetupWizard(discord.ui.View):
    """D1: click-through server settings that end in a read-back summary."""

    def __init__(self, guild_id: int, owner_id: int, current):
        """__init__ command."""
        super().__init__(timeout=300)
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.channel_mode = "anywhere"
        self.personality = None  # None = keep whatever is stored
        self.auto_thread = bool(current["auto_thread"]) if current else False
        self.lore = None  # None = untouched, "" = cleared

        if current and current["allowed_channel_id"]:
            self.channel_mode = "this"
        self.message = None

        # Where may I answer
        self.where_select = discord.ui.Select(
            placeholder="Where may I answer?",
            options=[
                discord.SelectOption(
                    label="Every channel",
                    value="anywhere",
                    default=self.channel_mode == "anywhere",
                ),
                discord.SelectOption(
                    label="Only the channel you run this in",
                    value="this",
                    default=self.channel_mode == "this",
                ),
            ],
            row=0,
        )
        self.where_select.callback = self._on_where
        self.add_item(self.where_select)

        # Default personality for users who never chose one
        stored = (current["default_personality"] if current else None) or "__keep__"
        self.personality_select = discord.ui.Select(
            placeholder="Default personality for this server",
            options=[
                discord.SelectOption(
                    label="Use each user's own",
                    value="__keep__",
                    default=stored == "__keep__",
                ),
            ]
            + [
                discord.SelectOption(label=k, value=k, default=stored == k)
                for k in personalities.PRESETS
            ],
            row=1,
        )
        self.personality_select.callback = self._on_personality
        self.add_item(self.personality_select)

        # Auto-thread
        self.thread_select = discord.ui.Select(
            placeholder="Open a thread for each /chat?",
            options=[
                discord.SelectOption(
                    label="Off", value="off", default=not self.auto_thread
                ),
                discord.SelectOption(
                    label="On (keeps channels tidy)",
                    value="on",
                    default=self.auto_thread,
                ),
            ],
            row=2,
        )
        self.thread_select.callback = self._on_thread
        self.add_item(self.thread_select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Only the admin who ran /serversetup can use these controls.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass

    async def _on_where(self, interaction: discord.Interaction):
        self.channel_mode = self.where_select.values[0]
        await interaction.response.send_message(
            f"Where: **{self.channel_mode}** {icons.custom('bullet', '—')} staged, not saved yet.",
            ephemeral=True,
        )

    async def _on_personality(self, interaction: discord.Interaction):
        self.personality = self.personality_select.values[0]
        label = (
            "each user's own" if self.personality == "__keep__" else self.personality
        )
        await interaction.response.send_message(
            f"Default personality: **{label}** {icons.custom('bullet', '—')} staged, not saved yet.",
            ephemeral=True,
        )

    async def _on_thread(self, interaction: discord.Interaction):
        self.auto_thread = self.thread_select.values[0] == "on"
        await interaction.response.send_message(
            f"Auto-thread: **{'on' if self.auto_thread else 'off'}** {icons.custom('bullet', '—')} staged, not saved yet.",
            ephemeral=True,
        )

    @discord.ui.button(
        label="Server lore" + icons.custom("dots", "…"),
        emoji=icons.emoji("doc", "📜"),
        row=3,
        style=discord.ButtonStyle.secondary,
    )
    async def lore_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        existing = await db.fetchone(
            "SELECT text FROM guild_lore WHERE guild_id=?", (self.guild_id,)
        )
        await interaction.response.send_modal(
            WizardLoreModal(self, existing["text"] if existing else "")
        )

    @discord.ui.button(
        label="Save and show summary",
        emoji=icons.emoji("download", "💾"),
        row=3,
        style=discord.ButtonStyle.primary,
    )
    async def save_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await interaction.response.defer(ephemeral=True)
        allowed = None if self.channel_mode == "anywhere" else interaction.channel_id
        personality = None if self.personality == "__keep__" else self.personality
        await db.execute(
            "INSERT INTO guild_settings(guild_id, allowed_channel_id, auto_thread, default_personality) "
            "VALUES(?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET "
            "allowed_channel_id=excluded.allowed_channel_id, auto_thread=excluded.auto_thread, "
            "default_personality=excluded.default_personality",
            (self.guild_id, allowed, int(self.auto_thread), personality),
        )
        if self.lore is not None:
            if self.lore.strip():
                await db.execute(
                    "INSERT INTO guild_lore(guild_id, text) VALUES(?,?) "
                    "ON CONFLICT(guild_id) DO UPDATE SET text=excluded.text",
                    (self.guild_id, self.lore.strip()),
                )
            else:
                await db.execute(
                    "DELETE FROM guild_lore WHERE guild_id=?", (self.guild_id,)
                )
        # Read everything back so the summary is proof, not a hope.
        row = await db.fetchone(
            "SELECT allowed_channel_id, auto_thread, default_personality, keyguard "
            "FROM guild_settings WHERE guild_id=?",
            (self.guild_id,),
        )
        lore_row = await db.fetchone(
            "SELECT text FROM guild_lore WHERE guild_id=?", (self.guild_id,)
        )
        chan = (
            "everywhere"
            if not row or not row["allowed_channel_id"]
            else f"<#{row['allowed_channel_id']}>"
        )
        pers = (
            row["default_personality"]
            if row and row["default_personality"]
            else "each user's own"
        )
        thread = "on" if row and row["auto_thread"] else "off"
        guard = "on" if row and row["keyguard"] else "off"
        lore_txt = f"{len(lore_row['text'])} chars" if lore_row else "none"
        e = discord.Embed(
            title=icons.custom("check_circle", "✅")
            + " Everything is saved "
            + icons.custom("bullet", "—")
            + " read back from the database",
            color=0x2F9E44,
            description=(
                f"{icons.custom('bullet', '•')} Allowed channel: **{chan}**\n"
                f"{icons.custom('bullet', '•')} Default personality: **{pers}** (applies to users who never chose one)\n"
                f"{icons.custom('bullet', '•')} Auto-thread for /chat: **{thread}**\n"
                f"{icons.custom('bullet', '•')} Server lore: **{lore_txt}**\n"
                f"{icons.custom('bullet', '•')} Key guard: **{guard}** (change with `/keyguard`)\n\n"
                "Users can always override the personality with `/personality`. "
                "An admin channel restriction can be lifted with `/allowanywhere`."
            ),
        )
        try:
            await interaction.edit_original_response(content=None, embed=e, view=None)
        except discord.HTTPException:
            await interaction.followup.send(embed=e, ephemeral=True)


class WizardLoreModal(discord.ui.Modal):
    """Stages lore text into the wizard; only the Save button writes it."""

    def __init__(self, wizard: SetupWizard, existing: str = ""):
        """__init__ command."""
        super().__init__(title="Server lore (max 1500 chars)")
        self.wizard = wizard
        self.text = discord.ui.TextInput(
            label="Rules, running jokes, how things work here",
            style=discord.TextStyle.paragraph,
            min_length=1,
            max_length=1500,
            default=existing[:1500] if existing else None,
        )
        self.add_item(self.text)

    async def on_submit(self, interaction: discord.Interaction):
        self.wizard.lore = self.text.value
        await interaction.response.send_message(
            icons.custom("doc", "📜")
            + f" Lore staged ({len(self.text.value)} chars) "
            + icons.custom("bullet", "—")
            + " press **Save and show summary** to store it.",
            ephemeral=True,
        )


async def setup(bot):
    await bot.add_cog(CommunityCog(bot))
