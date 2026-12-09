"""Natural-language `ash <action>` reaction-GIF triggers."""

from __future__ import annotations

import logging
import re
from typing import Any, ClassVar

import discord
from discord.ext import commands
from nekosbest import APIError, Client, ClientError, NotFound

from bot.webhooks import DEFAULT_AVATAR_URL, send_webhook_or_reply

log = logging.getLogger("ashen.nekos")

EMBER_COLOR = 0x6D28D9
ASH_ACTIONS = frozenset(
    {
        "hug",
        "pat",
        "wave",
        "wink",
        "dance",
        "smug",
        "cry",
        "slap",
        "bite",
        "bonk",
        "poke",
        "happy",
        "laugh",
    }
)
ASH_TRIGGER_RE = re.compile(
    r"^ash\s+(?P<action>[a-zA-Z]+)(?:\s+(?P<rest>.*))?$",
    re.IGNORECASE | re.DOTALL,
)


def parse_ash_trigger(content: str | None) -> tuple[str, str] | None:
    """Return `(action, target_or_text)` for `ash <action> [@target / text]`."""
    if not content:
        return None
    match = ASH_TRIGGER_RE.match(content.strip())
    if not match:
        return None
    action = match.group("action").lower()
    if action not in ASH_ACTIONS:
        return None
    rest = (match.group("rest") or "").strip()
    return action, rest


def _truncate(value: Any, limit: int) -> str:
    return str(value).strip()[:limit]


def _author_name(message: discord.Message) -> str:
    author = getattr(message, "author", None)
    name = (
        getattr(author, "display_name", None)
        or getattr(author, "name", None)
        or "Someone"
    )
    return _truncate(name, 200)


def _author_icon_url(message: discord.Message) -> str | None:
    author = getattr(message, "author", None)
    display_avatar = getattr(author, "display_avatar", None)
    avatar_url = getattr(display_avatar, "url", None)
    if avatar_url:
        return str(avatar_url)
    avatar_url = getattr(author, "avatar_url", None)
    return str(avatar_url) if avatar_url else None


def _target_from_rest(rest: str, message: discord.Message) -> str | None:
    """Find a leading user target in `@target`, `<@id>`, or `@target / text`."""
    rest = rest.strip()
    if not rest:
        return None

    mentions = list(getattr(message, "mentions", None) or [])
    match = re.match(
        r"^(?:(?P<mention><@!?(?P<id>\d+)>)|(?P<handle>@[\w.\-]+))"
        r"(?:\s+/\s*.*|\s+.*)?$",
        rest,
        re.DOTALL,
    )
    if not match:
        return None

    handle = match.group("handle")
    if handle:
        return _truncate(handle.lstrip("@"), 200)

    mention_id = match.group("id")
    for user in mentions:
        if str(getattr(user, "id", "")) == mention_id:
            name = getattr(user, "display_name", None) or getattr(user, "name", None)
            if name:
                return _truncate(name, 200)
    return None


ACTION_PHRASES: dict[str, tuple[str, str]] = {
    "hug": ("{author} shares a hug!!", "{author} hugs {target}!!"),
    "pat": ("{author} is patting!!", "{author} pats {target}!!"),
    "wave": ("{author} waves!!", "{author} waves at {target}!!"),
    "wink": ("{author} winks!!", "{author} winks at {target}!!"),
    "dance": ("{author} is dancing!!", "{author} dances with {target}!!"),
    "smug": ("{author} is smug!!", "{author} is smug at {target}!!"),
    "cry": ("{author} is crying!!", "{author} cries on {target}!!"),
    "slap": ("{author} slaps!!", "{author} slaps {target}!!"),
    "bite": ("{author} is biting!!", "{author} bites {target}!!"),
    "bonk": ("{author} is bonking!!", "{author} bonks {target}!!"),
    "poke": ("{author} pokes!!", "{author} pokes {target}!!"),
    "happy": ("{author} is happy!!", "{author} is happy with {target}!!"),
    "laugh": ("{author} is laughing!!", "{author} laughs with {target}!!"),
}


def build_gif_embed(
    action: str,
    rest: str,
    result: Any,
    *,
    message: discord.Message | None = None,
) -> discord.Embed:
    """Build an ultra-minimal full-width reaction-GIF card."""
    message = message or SimpleMessage()
    author = _author_name(message)
    target = _target_from_rest(rest, message)
    solo, with_target = ACTION_PHRASES.get(
        action,
        ("{author} reacts!!", "{author} reacts with {target}!!"),
    )
    template = with_target if target else solo
    action_line = template.format(author=author, target=target or "")

    embed = discord.Embed(color=EMBER_COLOR)
    embed.set_author(
        name=_truncate(action_line, 256), icon_url=_author_icon_url(message)
    )
    url = getattr(result, "url", None)
    if url:
        embed.set_image(url=url)
    return embed


class SimpleMessage:
    """Minimal message shape for direct `build_gif_embed` callers."""

    author = None
    mentions: ClassVar[list[Any]] = []


async def _reply(message: discord.Message, text: str) -> None:
    try:
        await send_webhook_or_reply(
            message,
            text,
            username="AshenAI",
            avatar_url=DEFAULT_AVATAR_URL,
            allowed_mentions=discord.AllowedMentions(replied_user=False),
        )
    except Exception as exc:  # noqa: BLE001 - optional error reply must not crash on_message
        log.warning(
            "ash GIF error reply failed error=%s status=%s",
            type(exc).__name__,
            getattr(exc, "status", None),
        )


async def handle_ash_message(message: discord.Message, client: Client) -> None:
    """Handle one `ash <action>` message using the shared `nekosbest` client."""
    if getattr(getattr(message, "author", None), "bot", False):
        return
    content = (getattr(message, "content", None) or "").strip()
    match = ASH_TRIGGER_RE.match(content)
    if match is None:
        if content.lower() == "ash":
            await _reply(
                message,
                "Try `ash dance`, `ash hug`, `ash pat`, `ash wave`, or `ash wink`.",
            )
        return

    action = match.group("action").lower()
    rest = (match.group("rest") or "").strip()
    if action not in ASH_ACTIONS:
        log.info("ash GIF unknown action action=%s", action)
        await _reply(
            message,
            f"Unknown `ash` action `{action}`. "
            "Try `ash dance`, `ash hug`, `ash pat`, `ash wave`, or `ash wink`.",
        )
        return

    log.info("ash GIF trigger accepted action=%s", action)
    try:
        result = await client.get_image(action)
        if isinstance(result, list):
            if not result:
                raise NotFound()
            result = result[0]
        if not getattr(result, "url", None):
            await _reply(message, "The GIF service returned no GIF. Try again.")
            return
        log.info("ash GIF retrieved action=%s", action)
        embed = build_gif_embed(action, rest, result, message=message)
    except NotFound:
        await _reply(message, "I couldn't find a GIF for that action. Try again.")
        return
    except APIError:
        await _reply(message, "The GIF service returned an API error. Try again.")
        return
    except ClientError:
        await _reply(message, "The GIF service connection failed. Try again.")
        return
    except Exception as exc:  # noqa: BLE001 - a GIF trigger must never crash on_message
        log.warning("ash GIF failed action=%s error=%s", action, type(exc).__name__)
        await _reply(message, "The GIF service had a problem. Try again.")
        return

    try:
        await send_webhook_or_reply(
            message,
            username="AshenAI",
            avatar_url=DEFAULT_AVATAR_URL,
            embed=embed,
            allowed_mentions=discord.AllowedMentions(replied_user=False),
        )
        log.info("ash GIF delivered action=%s", action)
    except Exception as exc:  # noqa: BLE001 - GIF output must not crash on_message
        log.warning(
            "ash GIF delivery failed action=%s error=%s status=%s",
            action,
            type(exc).__name__,
            getattr(exc, "status", None),
        )


class NekosCog(commands.Cog):
    """Reaction-GIF trigger cog."""

    def __init__(self, bot, client: Client):
        self.bot = bot
        self.client = client

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if getattr(getattr(message, "author", None), "bot", False):
            return
        try:
            await handle_ash_message(message, self.client)
        except Exception as exc:  # noqa: BLE001 - a GIF trigger must never break other listeners
            log.warning("ash GIF handler failed error=%s", type(exc).__name__)


async def setup(bot):
    client = getattr(bot, "nekos_client", None) or Client()
    await bot.add_cog(NekosCog(bot, client))
