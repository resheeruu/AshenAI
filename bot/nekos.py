"""Natural-language `ash <action>` reaction-GIF triggers."""

from __future__ import annotations

import logging
import re
from typing import Any

import discord
from discord.ext import commands
from nekosbest import APIError, Client, ClientError, NotFound

from bot.webhooks import DEFAULT_AVATAR_URL, send_webhook_or_reply

log = logging.getLogger("ashen.nekos")

EMBER_COLOR = 0xE8590C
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


def _field_value(value: Any, limit: int = 1024) -> str:
    text = str(value).strip()
    return text[:limit]


def build_gif_embed(action: str, rest: str, result: Any) -> discord.Embed:
    """Build an ember reaction-GIF embed, including metadata when available."""
    embed = discord.Embed(
        title=f"AshenAI · {action}",
        description=rest or None,
        color=EMBER_COLOR,
    )
    url = getattr(result, "url", None)
    if url:
        embed.set_image(url=url)
        embed.add_field(name="GIF URL", value=_field_value(url), inline=False)
    if getattr(result, "anime_name", None):
        embed.add_field(
            name="Anime", value=_field_value(result.anime_name), inline=True
        )
    if getattr(result, "artist_name", None):
        embed.add_field(
            name="Artist", value=_field_value(result.artist_name), inline=True
        )
    source_url = getattr(result, "source_url", None) or getattr(
        result, "artist_href", None
    )
    if source_url:
        embed.add_field(name="Source", value=_field_value(source_url), inline=False)
    embed.set_footer(text="Powered by nekos.best")
    return embed


async def _reply(message: discord.Message, text: str) -> None:
    try:
        await send_webhook_or_reply(
            message,
            text,
            username="AshenAI",
            avatar_url=DEFAULT_AVATAR_URL,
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
        embed = build_gif_embed(action, rest, result)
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
