"""Reusable Discord webhook delivery with clean per-channel caching."""

from __future__ import annotations

import logging
from typing import Any

import discord

log = logging.getLogger("ashen.webhooks")

EMBER = 0xE8590C
WEBHOOK_NAME = "AshenAI"
DEFAULT_AVATAR_URL = (
    "https://raw.githubusercontent.com/resheeruu/AshenAI/main/"
    "website/brand/ashenai-icon-on-dark-512.png"
)
_WEBHOOK_CACHE: dict[int, discord.Webhook] = {}
_KNOWN_WEBHOOK_NAMES = {WEBHOOK_NAME, "AshenAI Characters"}


async def _get_webhook(channel) -> discord.Webhook | None:
    """Return one cached incoming webhook for `channel`, or `None` if impossible."""
    channel_id = getattr(channel, "id", None)
    if not isinstance(channel_id, int):
        return None
    if channel_id in _WEBHOOK_CACHE:
        return _WEBHOOK_CACHE[channel_id]

    try:
        if isinstance(channel, discord.Thread):
            target = channel.parent
        else:
            target = channel
        if (
            target is None
            or not hasattr(target, "webhooks")
            or not hasattr(target, "create_webhook")
        ):
            return None

        existing = await target.webhooks()
        hook = next(
            (
                candidate
                for candidate in existing
                if getattr(candidate, "token", None)
                and getattr(candidate, "name", None) in _KNOWN_WEBHOOK_NAMES
            ),
            None,
        )
        if hook is None:
            hook = await target.create_webhook(name=WEBHOOK_NAME)
        if hook is None or not getattr(hook, "token", None):
            return None
        _WEBHOOK_CACHE[channel_id] = hook
        return hook
    except (
        discord.Forbidden,
        discord.NotFound,
        discord.HTTPException,
        AttributeError,
    ) as exc:
        log.warning(
            "webhook unavailable channel=%s status=%s",
            channel_id,
            getattr(exc, "status", None),
        )
        return None
    except Exception as exc:  # noqa: BLE001 - webhook output has a normal reply fallback
        log.warning(
            "webhook unavailable channel=%s error=%s", channel_id, type(exc).__name__
        )
        return None


async def send_webhook_message(
    channel,
    content: str | None = None,
    *,
    username: str = WEBHOOK_NAME,
    avatar_url: str | None = None,
    embed: discord.Embed | None = None,
    embeds: list[discord.Embed] | None = None,
    allowed_mentions: discord.AllowedMentions | None = None,
) -> Any | None:
    """Send through one reusable webhook; return `None` when fallback is needed."""
    channel_id = getattr(channel, "id", None)
    try:
        hook = await _get_webhook(channel)
        if hook is None:
            return None

        kwargs: dict[str, Any] = {
            "username": username or WEBHOOK_NAME,
            "avatar_url": avatar_url or DEFAULT_AVATAR_URL,
            # discord.py returns None on success unless we ask for confirmation.
            # send_webhook_or_reply relies on a returned message to avoid a
            # duplicate normal-reply fallback after the webhook already sent.
            "wait": True,
        }
        if content is not None:
            kwargs["content"] = content
        if embed is not None:
            kwargs["embed"] = embed
        if embeds is not None:
            kwargs["embeds"] = embeds
        if allowed_mentions is not None:
            kwargs["allowed_mentions"] = allowed_mentions
        if isinstance(channel, discord.Thread):
            kwargs["thread"] = channel
        return await hook.send(**kwargs)
    except (
        discord.Forbidden,
        discord.NotFound,
        discord.HTTPException,
        AttributeError,
        ValueError,
    ) as exc:
        if isinstance(channel_id, int):
            _WEBHOOK_CACHE.pop(channel_id, None)
        log.warning(
            "webhook send failed channel=%s status=%s",
            channel_id,
            getattr(exc, "status", None),
        )
        return None
    except Exception as exc:  # noqa: BLE001 - never lose a message because webhooks failed
        if isinstance(channel_id, int):
            _WEBHOOK_CACHE.pop(channel_id, None)
        log.warning(
            "webhook send failed channel=%s error=%s", channel_id, type(exc).__name__
        )
        return None


async def send_webhook_or_reply(
    message: discord.Message,
    content: str | None = None,
    *,
    username: str = WEBHOOK_NAME,
    avatar_url: str | None = None,
    embed: discord.Embed | None = None,
    embeds: list[discord.Embed] | None = None,
    allowed_mentions: discord.AllowedMentions | None = None,
) -> Any:
    """Prefer webhook delivery; otherwise reply in the same channel."""
    sent = await send_webhook_message(
        message.channel,
        content,
        username=username,
        avatar_url=avatar_url,
        embed=embed,
        embeds=embeds,
        allowed_mentions=allowed_mentions,
    )
    if sent is not None:
        return sent

    kwargs: dict[str, Any] = {"mention_author": False}
    if embed is not None:
        kwargs["embed"] = embed
    if embeds is not None:
        kwargs["embeds"] = embeds
    if allowed_mentions is not None:
        kwargs["allowed_mentions"] = allowed_mentions
    if content is not None:
        return await message.reply(content, **kwargs)
    return await message.reply(**kwargs)


async def send_webhook_or_channel(
    channel,
    content: str | None = None,
    *,
    username: str = WEBHOOK_NAME,
    avatar_url: str | None = None,
    embed: discord.Embed | None = None,
    embeds: list[discord.Embed] | None = None,
) -> Any:
    """Prefer webhook delivery; otherwise send a normal channel message."""
    sent = await send_webhook_message(
        channel,
        content,
        username=username,
        avatar_url=avatar_url,
        embed=embed,
        embeds=embeds,
    )
    if sent is not None:
        return sent
    kwargs: dict[str, Any] = {}
    if embed is not None:
        kwargs["embed"] = embed
    if embeds is not None:
        kwargs["embeds"] = embeds
    if content is not None:
        return await channel.send(content, **kwargs)
    return await channel.send(**kwargs)


def clear_webhook_cache() -> None:
    """Drop in-memory webhook references; Discord webhooks themselves are reused."""
    _WEBHOOK_CACHE.clear()
