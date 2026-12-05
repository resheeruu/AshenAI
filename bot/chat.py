"""The heart of the bot: limits -> key -> history -> gateway -> streamed Discord reply -> usage."""
import logging
import time

import discord

from core import config, db, gateway, history, limits, personalities, splitter, vault

log = logging.getLogger("ashen.chat")

LIMIT = 1850       # stay under Discord's 2000-character message cap
EDIT_EVERY = 1.4   # seconds between live edits (Discord rate-limits edits)


class UserError(Exception):
    """A problem the user can fix. The message is safe to show them."""


# ---------- helpers ----------

def followup_sender(interaction: discord.Interaction, ephemeral: bool = False):
    async def send(content: str, ephemeral: bool = ephemeral, **kw):
        return await interaction.followup.send(content, ephemeral=ephemeral, wait=True, **kw)
    return send


def reply_sender(message: discord.Message):
    async def send(content: str, ephemeral: bool = False, **kw):
        return await message.reply(content, mention_author=False, **kw)
    return send


async def channel_allowed(guild_id, channel_id) -> bool:
    if guild_id is None:
        return True
    row = await db.fetchone("SELECT allowed_channel_id FROM guild_settings WHERE guild_id=?", (guild_id,))
    return not row or row["allowed_channel_id"] is None or row["allowed_channel_id"] == channel_id


async def load_key(user_id: int, provider: str) -> str:
    row = await db.fetchone(
        "SELECT ciphertext, nonce FROM user_keys WHERE user_id=? AND provider=?", (user_id, provider)
    )
    if not row:
        raise UserError(f"No API key saved for **{provider}**. Run `/setup`.")
    try:
        return vault.decrypt(row["ciphertext"], row["nonce"], user_id, provider)
    except Exception:
        raise UserError("Your saved key could not be decrypted. Please run `/setup` again.")


async def load_setup(user_id: int) -> dict:
    row = await db.fetchone(
        "SELECT provider, model, personality, custom_prompt FROM users WHERE user_id=?", (user_id,)
    )
    if not row or not row["provider"] or not row["model"]:
        raise UserError("Run `/setup` first to choose a provider, a model and add your API key.")
    key = await load_key(user_id, row["provider"])
    return {
        "provider": row["provider"],
        "model": row["model"],
        "system": personalities.get(row["personality"], row["custom_prompt"]),
        "key": key,
    }


async def record_usage(user_id, provider, model, usage, status: str, latency_ms=None) -> None:
    inp, out = usage if usage else (None, None)
    await db.execute(
        "INSERT INTO usage(user_id, provider, model, input_tokens, output_tokens, status, latency_ms, created_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (user_id, provider, model, inp, out, status, latency_ms, int(time.time())),
    )


async def keyguard_enabled(guild_id: int) -> bool:
    row = await db.fetchone("SELECT keyguard FROM guild_settings WHERE guild_id=?", (guild_id,))
    return bool(row and row["keyguard"])


# ---------- streaming to Discord ----------

async def stream_to_discord(first, send, agen, footer: str, view):
    """Edits `first` as text arrives; starts new messages when one fills up."""
    cur, buf, full, usage, last = first, "", [], None, 0.0
    async for kind, val in agen:
        if kind == "usage":
            usage = val
            continue
        full.append(val)
        buf += val
        while len(buf) > LIMIT:
            parts = splitter.split_message(buf, LIMIT)
            if len(parts) < 2 or any(len(p) > LIMIT for p in parts):
                # Whitespace-heavy edge case the splitter cannot cut safely:
                # fall back to a plain cut so the loop still makes progress.
                head, buf = buf[:LIMIT], buf[LIMIT:]
                await cur.edit(content=head)
            else:
                # Emit every complete piece, keep the last (possibly reopened
                # code fence) as the buffer for the next split.
                await cur.edit(content=parts[0])
                for mid in parts[1:-1]:
                    await send(mid)
                buf = parts[-1]
            cur = await send("…")
            last = time.monotonic()
        now = time.monotonic()
        if now - last >= EDIT_EVERY and buf.strip():
            await cur.edit(content=buf + " ▌")
            last = now
    final = buf.strip() or ("(The model returned an empty reply.)" if not full else "…")
    await cur.edit(content=final + footer, view=view)
    return "".join(full), usage, cur


# ---------- the main entry point ----------

async def answer(bot, user_id, scope, send, *, user_text=None, regenerate=False, one_shot=False):
    if user_id in bot.busy:
        await send("⏳ I'm still answering your previous message.", ephemeral=True)
        return
    bot.busy.add(user_id)
    try:
        await _answer(bot, user_id, scope, send, user_text, regenerate, one_shot)
    except discord.HTTPException:
        log.exception("Discord rejected an edit or send (message deleted or permissions missing?)")
    finally:
        bot.busy.discard(user_id)


async def _answer(bot, user_id, scope, send, user_text, regenerate, one_shot):
    try:
        blocked = await limits.check(user_id)
        if blocked:
            raise UserError(blocked)
        setup = await load_setup(user_id)
    except UserError as e:
        await send(f"⚠️ {e}", ephemeral=True)
        return

    provider, model, key = setup["provider"], setup["model"], setup["key"]
    added_user = False
    if one_shot:
        msgs = [{"role": "system", "content": setup["system"]}, {"role": "user", "content": user_text}]
    else:
        if regenerate:
            await history.pop_last(user_id, scope, "assistant")
        if user_text:
            await history.add(user_id, scope, "user", user_text)
            added_user = True
        past = await history.recent(user_id, scope, config.HISTORY_LIMIT)
        if not past:
            await send("⚠️ Nothing to continue yet. Start with `/chat`.", ephemeral=True)
            return
        msgs = [{"role": "system", "content": setup["system"]}] + past

    thinking = await send("💭 Thinking…")
    view = ReplyView(bot, user_id, scope, delete_only=one_shot)
    footer = f"\n-# {provider}/{model}"
    t0 = time.monotonic()
    try:
        async with bot.sem:
            stream = gateway.stream_chat(bot.http_session, provider, model, key, msgs)
            text, usage, last = await stream_to_discord(thinking, send, stream, footer, view)
    except gateway.GatewayError as e:
        if added_user:
            await history.pop_last(user_id, scope, "user")
        await record_usage(user_id, provider, model, None, "failed", int((time.monotonic() - t0) * 1000))
        await thinking.edit(content=f"❌ {e.user_message}")
        return

    view.message = last
    if not one_shot:
        await history.add(user_id, scope, "assistant", text or "(empty)")
    await record_usage(user_id, provider, model, usage, "success", int((time.monotonic() - t0) * 1000))


async def simple_reply(bot, user_id, scope, user_text, system) -> str:
    """Non-streaming reply with history. Used by character mode (webhooks cannot stream-edit well)."""
    blocked = await limits.check(user_id)
    if blocked:
        raise UserError(blocked)
    setup = await load_setup(user_id)
    await history.add(user_id, scope, "user", user_text)
    msgs = [{"role": "system", "content": system}] + await history.recent(user_id, scope, config.HISTORY_LIMIT)
    try:
        async with bot.sem:
            text, usage = await gateway.complete(
                bot.http_session, setup["provider"], setup["model"], setup["key"], msgs
            )
    except gateway.GatewayError:
        await history.pop_last(user_id, scope, "user")
        await record_usage(user_id, setup["provider"], setup["model"], None, "failed")
        raise
    text = text.strip() or "…"
    await history.add(user_id, scope, "assistant", text)
    await record_usage(user_id, setup["provider"], setup["model"], usage, "success")
    return text


# ---------- buttons under replies ----------

class ReplyView(discord.ui.View):
    def __init__(self, bot, owner_id: int, scope: str, delete_only: bool = False):
        super().__init__(timeout=600)
        self.bot, self.owner_id, self.scope = bot, owner_id, scope
        self.message = None
        if delete_only:
            for item in (self.regen, self.shorter, self.more):
                self.remove_item(item)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("These buttons belong to the person who asked.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass

    async def _again(self, interaction, **kw):
        await interaction.response.defer()
        await answer(self.bot, self.owner_id, self.scope, followup_sender(interaction), **kw)

    @discord.ui.button(label="Regenerate", emoji="🔄", style=discord.ButtonStyle.secondary)
    async def regen(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._again(interaction, regenerate=True)

    @discord.ui.button(label="Shorter", emoji="✂️", style=discord.ButtonStyle.secondary)
    async def shorter(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._again(interaction, user_text="Please rewrite your previous answer more briefly.")

    @discord.ui.button(label="Continue", emoji="➕", style=discord.ButtonStyle.secondary)
    async def more(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._again(interaction, user_text="Please continue from where you stopped.")

    @discord.ui.button(label="Delete", emoji="🗑️", style=discord.ButtonStyle.danger)
    async def delete(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            await interaction.message.delete()
        except discord.HTTPException:
            try:
                await interaction.edit_original_response(content="🗑️ Removed.", embed=None, view=None)
            except discord.HTTPException:
                pass
