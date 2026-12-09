"""The heart of the bot: limits -> key -> history -> gateway -> streamed Discord reply -> usage."""

import asyncio
import logging
import os
import time

import aiohttp
import discord

from core import (
    config,
    db,
    gateway,
    history,
    icons,
    limits,
    personalities,
    provider_branding,
    splitter,
    vault,
)

log = logging.getLogger("ashen.chat")

LIMIT = 1850  # stay under Discord's 2000-character message cap
EDIT_EVERY = 1.4  # seconds between live edits (Discord rate-limits edits)


class UserError(Exception):
    """A problem the user can fix. The message is safe to show them."""


# ---------- helpers ----------


def followup_sender(interaction: discord.Interaction, ephemeral: bool = False):
    async def send(content: str, ephemeral: bool = ephemeral, **kw):
        return await interaction.followup.send(
            content, ephemeral=ephemeral, wait=True, **kw
        )

    return send


def reply_sender(message: discord.Message):
    async def send(content: str, ephemeral: bool = False, **kw):
        return await message.reply(content, mention_author=False, **kw)

    return send


async def report_gateway_error(send, thinking, message: str) -> None:
    """Show a provider/gateway failure only to the invoking user when possible.

    Slash follow-ups support ephemeral messages; reply contexts (DMs/mentions)
    cannot be made private to one user in a guild channel, so the send
    abstraction decides. The public placeholder is removed on success and
    reused as a fallback if the private send fails.
    """
    content = f"{icons.custom('x_circle', '❌')} {message}"
    try:
        await send(content, ephemeral=True)
    except Exception:  # noqa: BLE001 - fall back to the placeholder message
        if thinking is not None:
            try:
                await thinking.edit(content=content, view=None)
            except discord.HTTPException:
                pass
        return
    if thinking is not None:
        try:
            await thinking.delete()
        except discord.HTTPException:
            pass


async def channel_allowed(guild_id, channel_id) -> bool:
    if guild_id is None:
        return True
    row = await db.fetchone(
        "SELECT allowed_channel_id FROM guild_settings WHERE guild_id=?", (guild_id,)
    )
    return (
        not row
        or row["allowed_channel_id"] is None
        or row["allowed_channel_id"] == channel_id
    )


async def load_key(user_id: int, provider: str) -> str:
    row = await db.fetchone(
        "SELECT ciphertext, nonce FROM user_keys WHERE user_id=? AND provider=?",
        (user_id, provider),
    )
    if not row:
        raise UserError(
            f"No API key saved for **{provider_branding.provider_label(provider)}**. "
            "Run `/setup`."
        )
    try:
        return vault.decrypt(row["ciphertext"], row["nonce"], user_id, provider)
    except Exception:
        raise UserError(
            "Your saved key could not be decrypted. Please run `/setup` again."
        )


def gateway_headers() -> dict[str, str]:
    """Authorization header for bot-to-Worker calls; empty if not configured."""
    secret = config.GATEWAY_AUTH_SECRET
    return {"Authorization": f"Bearer {secret}"} if secret else {}


def oauth_key_error(status: int) -> str | None:
    """Distinct, secret-safe user message for a failed gateway key fetch.

    None means 'no key stored yet' — the caller may fall back to a pasted key.
    """
    if status in (401, 403):
        return (
            "The OAuth gateway rejected the bot's credentials. "
            "Ask the bot owner to check the gateway secret."
        )
    if status >= 500:
        return "The OAuth gateway is unavailable right now. Ask the bot owner if it persists."
    if status == 404:
        return None
    return f"The OAuth gateway returned HTTP {status}. Try again in a moment."


async def load_oauth_key(user_id: int, provider: str = "openrouter") -> str | None:
    """Fetch a decrypted OAuth-held credential from the gateway, if one exists.

    Returns the plaintext key for a personal OpenRouter OAuth connection whose
    credential was stored by the OAuth gateway, or None when unavailable. This is
    the chat-side counterpart of the gateway's encrypted-at-rest storage, and lets
    the personal OpenRouter path be served from the OAuth credential once a user
    has connected via /setup -> OpenRouter -> Connect with OAuth.
    """
    gateway_url = (config.OPENROUTER_OAUTH_GATEWAY_URL or "").rstrip("/")
    if not gateway_url:
        return None
    try:
        async with aiohttp.ClientSession() as http:
            async with http.get(
                f"{gateway_url}/oauth/key",
                params={"userId": str(user_id)},
                headers=gateway_headers(),
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    body = (await resp.text())[:200]
                    log.warning(
                        "oauth key fetch failed for user %s: status=%s body=%s",
                        user_id,
                        resp.status,
                        body,
                    )
                    message = oauth_key_error(resp.status)
                    if message:
                        raise UserError(message)
                    return None
                data = await resp.json(content_type=None)
        key = data.get("accessToken") if isinstance(data, dict) else None
        if isinstance(key, str) and len(key) >= 8:
            return key
    except UserError:
        raise
    except Exception as exc:
        log.warning("oauth key fetch failed for user %s: %s", user_id, exc)
        return None
    return None


async def has_oauth_marker(user_id: int) -> bool:
    row = await db.fetchone(
        "SELECT value FROM meta WHERE key=?",
        (f"openrouter_oauth:{user_id}",),
    )
    return bool(row)


async def mark_oauth_connected(user_id: int) -> None:
    """Record OAuth state and auto-select OpenRouter free mode for this user."""
    now = int(time.time())
    await db.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (f"openrouter_oauth:{user_id}", str(now)),
    )
    await db.execute(
        "INSERT INTO users(user_id, provider, model, created_at) "
        "VALUES(?, 'openrouter', 'openrouter/free', ?) "
        "ON CONFLICT(user_id) DO UPDATE SET provider='openrouter', model='openrouter/free'",
        (user_id, now),
    )


async def maybe_migrate_existing_oauth(user_id: int) -> str | None:
    """Migrate an already-connected OAuth user to OpenRouter free mode once.

    Users who connected before auto-setup existed may still have another
    provider selected. If their gateway credential is now available, switch
    them to ``openrouter/free`` and remember that this one-time migration has
    happened, so a later explicit provider choice is not overridden again.
    """
    auto = await db.fetchone(
        "SELECT value FROM meta WHERE key=?",
        (f"openrouter_oauth_auto:{user_id}",),
    )
    if auto:
        return None

    connected = await db.fetchone(
        "SELECT value FROM meta WHERE key=?",
        (f"openrouter_oauth:{user_id}",),
    )
    if not connected:
        return None

    try:
        oauth_key = await load_oauth_key(user_id)
    except UserError:
        # Do not break an otherwise usable non-OpenRouter setup because the
        # optional one-time migration could not reach the gateway.
        log.warning("oauth migration check failed for user %s", user_id)
        return None
    if not oauth_key:
        return None

    await mark_oauth_connected(user_id)
    await db.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (f"openrouter_oauth_auto:{user_id}", str(int(time.time()))),
    )
    return oauth_key


async def fallback_free_setup(user_id: int, current_provider: str) -> dict | None:
    """OpenRouter free fallback after a whole provider is exhausted.

    Used when the selected provider/model returns 402/429/503 before any
    output. Preference order for the fallback key: the user's connected
    OAuth key, their locally saved OpenRouter key, then the owner's global
    OpenRouter key. Returns None for OpenRouter itself (the gateway already
    tries every free OpenRouter route) or when no fallback key exists.
    """
    if current_provider == "openrouter":
        return None

    key: str | None = None
    if await has_oauth_marker(user_id):
        try:
            key = await load_oauth_key(user_id)
        except UserError:
            log.warning("oauth fallback lookup failed for user %s", user_id)
            key = None
    if not key:
        try:
            key = await load_key(user_id, "openrouter")
        except UserError:
            key = None
    if not key:
        key = os.getenv("OPENROUTER_API_KEY", config.OPENROUTER_API_KEY)
    if not key:
        return None
    return {"provider": "openrouter", "model": "openrouter/free", "key": key}


async def maybe_starter_setup(user_id: int) -> dict | None:
    """Return a starter setup only when enabled, configured and within caps."""
    from core import starter

    if not starter.enabled():
        return None
    blocked = await starter.check(user_id)
    if blocked:
        raise UserError(blocked[1])
    return {
        "provider": starter.PROVIDER,
        "model": config.STARTER_MODEL or "auto",
        "system": "",
        "key": config.STARTER_KEY,
        "starter": True,
    }


def check_starter_input(setup: dict, user_text: str) -> None:
    """Starter messages are capped; personal/BYOK keys keep the normal limit."""
    if setup.get("starter") and user_text and len(user_text) > config.STARTER_MAX_INPUT:
        raise UserError(
            f"Starter messages can be up to {config.STARTER_MAX_INPUT:,} characters. "
            "Use /setup with your own key for longer messages."
        )


def history_limit(setup: dict) -> int:
    """Shorter memory on the shared starter route (Launch Plan C3)."""
    return config.STARTER_HISTORY if setup.get("starter") else config.HISTORY_LIMIT


async def load_setup(user_id: int) -> dict:
    from core.gateway import resolve_provider

    provider, model = await resolve_provider(user_id)

    if not provider:
        starter_setup = await maybe_starter_setup(user_id)
        if starter_setup is not None:
            return starter_setup
        raise UserError(
            "No AI provider configured. Use /setup to configure a personal provider,"
        )

    oauth_key: str | None = None
    if provider != "openrouter":
        oauth_key = await maybe_migrate_existing_oauth(user_id)
        if oauth_key:
            provider, model = "openrouter", "openrouter/free"

    # OpenRouter always prefers the user's own OAuth credential when connected,
    # including in free mode: signing in should actually use that user's key.
    # The owner's global key is only a fallback for users without OAuth.
    if provider == "openrouter":
        if not oauth_key and await has_oauth_marker(user_id):
            oauth_key = await load_oauth_key(user_id)
        if oauth_key:
            key = oauth_key
        elif model == "openrouter/free":
            import os

            key = os.getenv("OPENROUTER_API_KEY", "")
            if not key:
                raise UserError(
                    "Global free mode is configured but OPENROUTER_API_KEY is not set. "
                    "Contact the bot owner to set the global API key."
                )
        else:
            key = await load_key(user_id, provider)
    else:
        key = await load_key(user_id, provider)

    # Get personality from users table (may be None if using global mode)
    row = await db.fetchone(
        "SELECT personality, custom_prompt FROM users WHERE user_id=?", (user_id,)
    )
    personality = row["personality"] if row and row["personality"] else None
    custom_prompt = row["custom_prompt"] if row and row["custom_prompt"] else None

    return {
        "provider": provider,
        "model": model,
        "system": personalities.get(personality, custom_prompt)
        if personality or custom_prompt
        else "",
        "key": key,
    }


async def record_usage(
    user_id,
    provider,
    model,
    usage,
    status: str,
    latency_ms=None,
    error_status: int | None = None,
) -> None:
    # Determine request source based on provider/model for billing isolation
    if provider == "starter":
        request_source = "starter"
    elif provider == "openrouter" and model == "openrouter/free":
        request_source = "global_free"
    elif provider == "openrouter":
        request_source = "personal_openrouter"
    else:
        request_source = "personal_byok"

    inp, out = usage if usage else (None, None)
    await db.execute(
        "INSERT INTO usage(user_id, provider, model, input_tokens, output_tokens, status, latency_ms, request_source, created_at, error_status) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            user_id,
            provider,
            model,
            inp,
            out,
            status,
            latency_ms,
            request_source,
            int(time.time()),
            error_status,
        ),
    )


async def record_answer_meta(
    message_id: int, user_id: int, provider: str, model: str
) -> None:
    """Remember which model wrote a message so the rating buttons know (guide A7)."""
    await db.execute(
        "INSERT INTO answer_meta(message_id, user_id, provider, model, created_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(message_id) DO UPDATE SET provider=excluded.provider, model=excluded.model",
        (message_id, user_id, provider, model, int(time.time())),
    )


async def record_rating(
    user_id: int, message_id: int, rating: int
) -> tuple[str, str] | None:
    """Store the user's latest rating per model. Returns (provider, model) or None."""
    meta = await db.fetchone(
        "SELECT provider, model FROM answer_meta WHERE message_id=?", (message_id,)
    )
    if not meta:
        return None
    provider, model = meta["provider"], meta["model"]
    await db.execute(
        "DELETE FROM ratings WHERE user_id=? AND provider=? AND model=?",
        (user_id, provider, model),
    )
    await db.execute(
        "INSERT INTO ratings(user_id, provider, model, rating, created_at) VALUES(?,?,?,?,?)",
        (user_id, provider, model, rating, int(time.time())),
    )
    return provider, model


async def keyguard_enabled(guild_id: int) -> bool:
    row = await db.fetchone(
        "SELECT keyguard FROM guild_settings WHERE guild_id=?", (guild_id,)
    )
    return bool(row and row["keyguard"])


async def build_system(bot, user_id: int, scope: str, setup: dict) -> tuple[str, bool]:
    """Work out the system prompt for one message. Precedence, documented:

    1. A channel persona set by an admin wins for that channel (D3).
    2. Otherwise the user's own personality, once they have chosen one (D1).
    3. Otherwise this server's default personality, if an admin set one (D1).
    4. Server lore (B6) is always appended when the server has some.

    Returns (system_prompt, has_lore).
    """
    system = setup["system"]
    channel_id = int(scope.split(":", 1)[1]) if scope.startswith("ch:") else None
    guild_id = None
    if channel_id is not None:
        ch = bot.get_channel(channel_id)
        guild_id = getattr(ch, "guild_id", None)

    chosen = False
    if channel_id is not None:
        row = await db.fetchone(
            "SELECT text FROM channel_personas WHERE channel_id=?", (channel_id,)
        )
        if row and row["text"].strip():
            persona = row["text"].strip()
            system = personalities.get(persona, persona)  # preset name or raw text
            chosen = True
    if not chosen:
        urow = await db.fetchone(
            "SELECT personality_custom FROM users WHERE user_id=?", (user_id,)
        )
        if guild_id and not (urow and urow["personality_custom"]):
            grow = await db.fetchone(
                "SELECT default_personality FROM guild_settings WHERE guild_id=?",
                (guild_id,),
            )
            if grow and grow["default_personality"]:
                default = grow["default_personality"].strip()
                system = personalities.get(default, default)

    has_lore = False
    if guild_id:
        lrow = await db.fetchone(
            "SELECT text FROM guild_lore WHERE guild_id=?", (guild_id,)
        )
        if lrow and lrow["text"].strip():
            system = (
                f"{system}\n\nServer context (always apply, the admins asked for this):\n"
                f"{lrow['text'].strip()}"
            )
            has_lore = True
    return system, has_lore


# ---------- streaming to Discord ----------


async def stream_to_discord(
    first, send, agen, footer: str, view, stop: asyncio.Event | None = None
):
    """Edits `first` as text arrives; starts new messages when one fills up.

    When `stop` is set the loop breaks early, the HTTP stream is closed (which
    should make the provider stop generating) and the partial text is kept
    with a short (stopped) note (guide A9).
    """
    cur, buf, full, usage, last, stopped = first, "", [], None, 0.0, False
    try:
        async for kind, val in agen:
            if stop is not None and stop.is_set():
                stopped = True
                break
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
                cur = await send(icons.custom("dots", "…"))
                last = time.monotonic()
            now = time.monotonic()
            if now - last >= EDIT_EVERY and buf.strip():
                await cur.edit(content=buf + " " + icons.custom("cursor", "▌"))
                last = now
    finally:
        await (
            agen.aclose()
        )  # leaving the HTTP request makes the provider stop generating
    if stopped and full:
        final = (buf.strip() or icons.custom("dots", "…")) + " *(stopped)*"
    elif stopped:
        final = icons.custom("stop", "⏹️") + " Stopped before any text arrived."
    else:
        final = buf.strip() or (
            "(The model returned an empty reply.)"
            if not full
            else icons.custom("dots", "…")
        )
    await cur.edit(content=final + footer, view=view)
    return "".join(full), usage, cur


# ---------- the main entry point ----------


async def answer(
    bot,
    user_id,
    scope,
    send,
    *,
    user_text=None,
    regenerate=False,
    one_shot=False,
    thinking=None,
):
    if user_id in bot.busy:
        await send(
            icons.custom("clock", "⏳") + " I'm still answering your previous message.",
            ephemeral=True,
        )
        return
    bot.busy.add(user_id)
    stop = asyncio.Event()
    bot.stops[user_id] = stop
    try:
        await _answer(
            bot, user_id, scope, send, user_text, regenerate, one_shot, thinking, stop
        )
    except discord.HTTPException:
        log.exception(
            "Discord rejected an edit or send (message deleted or permissions missing?)"
        )
    finally:
        bot.busy.discard(user_id)
        bot.stops.pop(user_id, None)


async def _answer(
    bot, user_id, scope, send, user_text, regenerate, one_shot, thinking, stop
):
    try:
        blocked = await limits.check(user_id)
        if blocked:
            raise UserError(blocked)
        setup = await load_setup(user_id)
        check_starter_input(setup, user_text)
    except UserError as e:
        await send(f"{icons.custom('warn', '⚠️')} {e}", ephemeral=True)
        return

    setup["system"], has_lore = await build_system(bot, user_id, scope, setup)
    provider, model, key = setup["provider"], setup["model"], setup["key"]
    added_user = False
    if one_shot:
        msgs = [
            {"role": "system", "content": setup["system"]},
            {"role": "user", "content": user_text},
        ]
    else:
        if regenerate:
            await history.pop_last(user_id, scope, "assistant")
        if user_text:
            await history.add(user_id, scope, "user", user_text)
            added_user = True
        past = await history.recent(user_id, scope, history_limit(setup))
        if not past:
            await send(
                icons.custom("warn", "⚠️")
                + " Nothing to continue yet. Start with `/chat`.",
                ephemeral=True,
            )
            return
        msgs = [{"role": "system", "content": setup["system"]}] + past

    if thinking is None:
        thinking = await send(
            icons.custom("dots", "💭") + " Thinking" + icons.custom("dots", "…")
        )
    footer = f"\n-# {provider_branding.provider_label(provider)} / {model}"
    if has_lore:
        footer += (
            "\n-# " + icons.custom("doc", "📜") + " this server has custom instructions"
        )
    warning = await limits.warning(user_id)
    if warning:
        footer += f"\n-# {warning}"
    try:
        await thinking.edit(view=StopView(user_id))  # live Stop button while typing
    except discord.HTTPException:
        pass
    t0 = time.monotonic()
    try:
        async with bot.sem:
            stream = gateway.stream_chat(bot.http_session, provider, model, key, msgs)
            text, usage, last = await stream_to_discord(
                thinking, send, stream, footer, None, stop
            )
    except gateway.GatewayError as e:
        await record_usage(
            user_id,
            provider,
            model,
            None,
            "failed",
            int((time.monotonic() - t0) * 1000),
            error_status=e.status,
        )
        # Whole provider exhausted (no credit / quota / overloaded): switch
        # to the OpenRouter free route and retry once with the same prompt.
        # GatewayError statuses here are raised before any output streams.
        fallback = None
        if e.status in (402, 429, 503):
            fallback = await fallback_free_setup(user_id, provider)
        if fallback:
            fb_provider = fallback["provider"]
            fb_model = fallback["model"]
            fb_key = fallback["key"]
            fb_footer = f"\n-# {fb_provider}/{fb_model}"
            if has_lore:
                fb_footer += (
                    "\n-# "
                    + icons.custom("doc", "📜")
                    + " this server has custom instructions"
                )
            if warning:
                fb_footer += f"\n-# {warning}"
            try:
                async with bot.sem:
                    fb_stream = gateway.stream_chat(
                        bot.http_session, fb_provider, fb_model, fb_key, msgs
                    )
                    text, usage, last = await stream_to_discord(
                        thinking, send, fb_stream, fb_footer, None, stop
                    )
            except gateway.GatewayError as fb_error:
                if added_user:
                    await history.pop_last(user_id, scope, "user")
                await record_usage(
                    user_id,
                    fb_provider,
                    fb_model,
                    None,
                    "failed",
                    error_status=fb_error.status,
                )
                await report_gateway_error(send, thinking, fb_error.user_message)
                return
            provider, model, key = fb_provider, fb_model, fb_key
            try:
                await db.execute(
                    "INSERT INTO users(user_id, provider, model, created_at) "
                    "VALUES(?,?,?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET "
                    "provider=excluded.provider, model=excluded.model",
                    (user_id, provider, model, int(time.time())),
                )
            except Exception:  # noqa: BLE001 - answer already delivered
                log.warning("failed to persist provider fallback for user %s", user_id)
        else:
            if added_user:
                await history.pop_last(user_id, scope, "user")
            await report_gateway_error(send, thinking, e.user_message)
            return

    if not one_shot:
        await history.add(user_id, scope, "assistant", text or "(empty)")
    await record_usage(
        user_id, provider, model, usage, "success", int((time.monotonic() - t0) * 1000)
    )

    if last is not thinking:
        try:
            await thinking.edit(
                view=None
            )  # multi-part answer: clear the Stop button from the parent
        except discord.HTTPException:
            pass
    if not one_shot:
        await record_answer_meta(last.id, user_id, provider, model)
    view = ReplyView(
        bot, user_id, scope, delete_only=one_shot, msg_id=0 if one_shot else last.id
    )
    try:
        await last.edit(view=view)
    except discord.HTTPException:
        pass


async def simple_reply(bot, user_id, scope, user_text, system) -> str:
    """Non-streaming reply with history. Used by character mode (webhooks cannot stream-edit well)."""
    blocked = await limits.check(user_id)
    if blocked:
        raise UserError(blocked)
    setup = await load_setup(user_id)
    await history.add(user_id, scope, "user", user_text)
    msgs = [{"role": "system", "content": system}] + await history.recent(
        user_id, scope, config.HISTORY_LIMIT
    )
    try:
        async with bot.sem:
            text, usage = await gateway.complete(
                bot.http_session, setup["provider"], setup["model"], setup["key"], msgs
            )
    except gateway.GatewayError as e:
        await history.pop_last(user_id, scope, "user")
        await record_usage(
            user_id,
            setup["provider"],
            setup["model"],
            None,
            "failed",
            error_status=e.status,
        )
        raise
    text = text.strip() or icons.custom("dots", "…")
    await history.add(user_id, scope, "assistant", text)
    await record_usage(user_id, setup["provider"], setup["model"], usage, "success")
    return text


# ---------- buttons under replies ----------
#
# Regenerate / Shorter / Continue / Delete / rating / Stop are DynamicItems:
# the action, owner ID and scope live in the custom_id (for example
# ashen:regen:<owner>:<scope>), so they keep working after a restart and
# outside the 10-minute window (guide A3). They are registered once in
# main.AshenBot.setup_hook. custom_id is limited to 100 characters by Discord.

PREFIX = "ashen"


class _OwnerCheck:
    """Shared owner check: the encoded owner ID must equal the clicker."""

    owner: int

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner:
            await interaction.response.send_message(
                "These buttons belong to the person who asked.", ephemeral=True
            )
            return False
        return True


class RegenBtn(
    _OwnerCheck,
    discord.ui.DynamicItem[discord.ui.Button],
    template=rf"{PREFIX}:regen:(?P<owner>\d+):(?P<scope>.*)",
):
    def __init__(self, owner: int, scope: str):
        """__init__ command."""
        super().__init__(
            discord.ui.Button(
                label="Regenerate",
                emoji=icons.emoji("refresh", "🔄"),
                style=discord.ButtonStyle.secondary,
                custom_id=f"{PREFIX}:regen:{owner}:{scope}",
            )
        )
        self.owner, self.scope = owner, scope

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["scope"])

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        await answer(
            interaction.client,
            self.owner,
            self.scope,
            followup_sender(interaction),
            regenerate=True,
        )


class ShorterBtn(
    _OwnerCheck,
    discord.ui.DynamicItem[discord.ui.Button],
    template=rf"{PREFIX}:shorter:(?P<owner>\d+):(?P<scope>.*)",
):
    def __init__(self, owner: int, scope: str):
        """__init__ command."""
        super().__init__(
            discord.ui.Button(
                label="Shorter",
                emoji=icons.emoji("shorter", "✂️"),
                style=discord.ButtonStyle.secondary,
                custom_id=f"{PREFIX}:shorter:{owner}:{scope}",
            )
        )
        self.owner, self.scope = owner, scope

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["scope"])

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        await answer(
            interaction.client,
            self.owner,
            self.scope,
            followup_sender(interaction),
            user_text="Please rewrite your previous answer more briefly.",
        )


class MoreBtn(
    _OwnerCheck,
    discord.ui.DynamicItem[discord.ui.Button],
    template=rf"{PREFIX}:more:(?P<owner>\d+):(?P<scope>.*)",
):
    def __init__(self, owner: int, scope: str):
        """__init__ command."""
        super().__init__(
            discord.ui.Button(
                label="Continue",
                emoji=icons.emoji("plus", "➕"),
                style=discord.ButtonStyle.secondary,
                custom_id=f"{PREFIX}:more:{owner}:{scope}",
            )
        )
        self.owner, self.scope = owner, scope

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["scope"])

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        await answer(
            interaction.client,
            self.owner,
            self.scope,
            followup_sender(interaction),
            user_text="Please continue from where you stopped.",
        )


class DeleteBtn(
    _OwnerCheck,
    discord.ui.DynamicItem[discord.ui.Button],
    template=rf"{PREFIX}:del:(?P<owner>\d+):(?P<scope>.*)",
):
    def __init__(self, owner: int, scope: str):
        """__init__ command."""
        super().__init__(
            discord.ui.Button(
                label="Delete",
                emoji=icons.emoji("trash", "🗑️"),
                style=discord.ButtonStyle.danger,
                custom_id=f"{PREFIX}:del:{owner}:{scope}",
            )
        )
        self.owner, self.scope = owner, scope

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["scope"])

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            await interaction.message.delete()
        except discord.HTTPException:
            try:
                await interaction.edit_original_response(
                    content=icons.custom("trash", "🗑️") + " Removed.",
                    embed=None,
                    view=None,
                )
            except discord.HTTPException:
                pass


class RateUpBtn(
    _OwnerCheck,
    discord.ui.DynamicItem[discord.ui.Button],
    template=rf"{PREFIX}:up:(?P<owner>\d+):(?P<msg>\d+)",
):
    def __init__(self, owner: int, msg_id: int):
        """__init__ command."""
        super().__init__(
            discord.ui.Button(
                label="Good",
                emoji=icons.emoji("check", "👍"),
                style=discord.ButtonStyle.success,
                custom_id=f"{PREFIX}:up:{owner}:{msg_id}",
            )
        )
        self.owner, self.owner_msg = owner, msg_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), int(match["msg"]))

    async def callback(self, interaction: discord.Interaction):
        got = await record_rating(self.owner, self.owner_msg, 1)
        if not got:
            await interaction.response.send_message(
                "I can't tell which model wrote that message anymore.", ephemeral=True
            )
            return
        provider, model = got
        await interaction.response.send_message(
            icons.custom("check", "👍")
            + f" Rated **{provider_branding.provider_label(provider)} / {model}** "
            + icons.custom("bullet", "—")
            + " see it in `/usage`.",
            ephemeral=True,
        )


class RateDownBtn(
    _OwnerCheck,
    discord.ui.DynamicItem[discord.ui.Button],
    template=rf"{PREFIX}:down:(?P<owner>\d+):(?P<msg>\d+)",
):
    def __init__(self, owner: int, msg_id: int):
        """__init__ command."""
        super().__init__(
            discord.ui.Button(
                label="Bad",
                emoji=icons.emoji("x", "👎"),
                style=discord.ButtonStyle.danger,
                custom_id=f"{PREFIX}:down:{owner}:{msg_id}",
            )
        )
        self.owner, self.owner_msg = owner, msg_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), int(match["msg"]))

    async def callback(self, interaction: discord.Interaction):
        got = await record_rating(self.owner, self.owner_msg, -1)
        if not got:
            await interaction.response.send_message(
                "I can't tell which model wrote that message anymore.", ephemeral=True
            )
            return
        provider, model = got
        await interaction.response.send_message(
            icons.custom("x", "👎")
            + f" Rated **{provider_branding.provider_label(provider)} / {model}** "
            + icons.custom("bullet", "—")
            + " see it in `/usage`.",
            ephemeral=True,
        )


class StopBtn(
    _OwnerCheck,
    discord.ui.DynamicItem[discord.ui.Button],
    template=rf"{PREFIX}:stop:(?P<owner>\d+)",
):
    def __init__(self, owner: int):
        """__init__ command."""
        super().__init__(
            discord.ui.Button(
                label="Stop",
                emoji=icons.emoji("stop", "⏹️"),
                style=discord.ButtonStyle.danger,
                custom_id=f"{PREFIX}:stop:{owner}",
            )
        )
        self.owner = owner

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]))

    async def callback(self, interaction: discord.Interaction):
        ev = interaction.client.stops.get(self.owner)
        if ev is None:
            await interaction.response.send_message(
                icons.custom("stop", "⏹️") + " That answer already finished.",
                ephemeral=True,
            )
            return
        ev.set()
        await interaction.response.send_message(
            icons.custom("stop", "⏹️")
            + " Stopping"
            + icons.custom("dots", "…")
            + " I'll keep what's written so far.",
            ephemeral=True,
        )


class StopView(discord.ui.View):
    """The live Stop button shown under an answer while it is streaming."""

    def __init__(self, owner_id: int):
        """__init__ command."""
        super().__init__(timeout=None)
        self.add_item(StopBtn(owner_id))


class ReplyView(discord.ui.View):
    def __init__(
        self, bot, owner_id: int, scope: str, delete_only: bool = False, msg_id: int = 0
    ):
        """__init__ command."""
        super().__init__(
            timeout=None
        )  # persistent: buttons survive restarts (guide A3)
        self.bot, self.owner_id, self.scope = bot, owner_id, scope
        if not delete_only:
            self.add_item(RegenBtn(owner_id, scope))
            self.add_item(ShorterBtn(owner_id, scope))
            self.add_item(MoreBtn(owner_id, scope))
            if msg_id:
                self.add_item(RateUpBtn(owner_id, msg_id))
                self.add_item(RateDownBtn(owner_id, msg_id))
        self.add_item(DeleteBtn(owner_id, scope))
