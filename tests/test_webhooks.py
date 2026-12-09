"""Reusable Discord webhook delivery and clean fallback."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord

from bot import webhooks


class FakeWebhook:
    def __init__(self, name="AshenAI", token="token", hook_id=999):
        self.name = name
        self.token = token
        self.id = hook_id
        self.sent = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))
        return SimpleNamespace(id=1)


class FakeChannel:
    def __init__(self, channel_id=5, existing=None):
        self.id = channel_id
        self.existing = existing or []
        self.webhooks_calls = 0
        self.created = []

    async def webhooks(self):
        self.webhooks_calls += 1
        return list(self.existing)

    async def create_webhook(self, *, name):
        self.created.append(name)
        hook = FakeWebhook(name=name, hook_id=self.id + 1000)
        self.existing.append(hook)
        return hook


class WebhookCacheTests(unittest.TestCase):
    def test_creates_and_reuses_one_webhook_per_channel_id(self):
        webhooks._WEBHOOK_CACHE.clear()
        channel = FakeChannel(channel_id=42)
        first = asyncio.run(webhooks._get_webhook(channel))
        second = asyncio.run(webhooks._get_webhook(channel))

        self.assertIs(first, second)
        self.assertEqual(channel.webhooks_calls, 1)
        self.assertEqual(channel.created, [webhooks.WEBHOOK_NAME])
        self.assertIn(42, webhooks._WEBHOOK_CACHE)

    def test_reuses_existing_ashenai_webhook_without_creating(self):
        webhooks._WEBHOOK_CACHE.clear()
        existing = FakeWebhook(name="AshenAI")
        channel = FakeChannel(existing=[existing])
        got = asyncio.run(webhooks._get_webhook(channel))

        self.assertIs(got, existing)
        self.assertEqual(channel.created, [])

    def test_reuses_existing_character_webhook_without_creating(self):
        webhooks._WEBHOOK_CACHE.clear()
        existing = FakeWebhook(name="AshenAI Characters")
        channel = FakeChannel(existing=[existing])
        got = asyncio.run(webhooks._get_webhook(channel))

        self.assertIs(got, existing)
        self.assertEqual(channel.created, [])

    def test_dm_and_missing_manage_webhooks_return_none(self):
        webhooks._WEBHOOK_CACHE.clear()
        self.assertIsNone(asyncio.run(webhooks._get_webhook(SimpleNamespace(id=1))))

        class ForbiddenChannel(FakeChannel):
            async def webhooks(self):
                raise _forbidden()

        self.assertIsNone(asyncio.run(webhooks._get_webhook(ForbiddenChannel())))


class WebhookSendTests(unittest.TestCase):
    def test_waits_for_discord_confirmation_and_does_not_duplicate_reply(self):
        hook = FakeWebhook()
        message = SimpleNamespace(channel=FakeChannel(), reply=AsyncMock())
        with patch.object(webhooks, "_get_webhook", AsyncMock(return_value=hook)):
            result = asyncio.run(
                webhooks.send_webhook_or_reply(message, "hello", embed=None)
            )

        self.assertIsNotNone(result)
        self.assertIs(hook.sent[0][1]["wait"], True)
        message.reply.assert_not_awaited()

    def test_per_message_username_avatar_content_and_embed(self):
        hook = FakeWebhook()
        embed = discord.Embed(title="GIF", color=0xE8590C)
        with patch.object(webhooks, "_get_webhook", AsyncMock(return_value=hook)):
            result = asyncio.run(
                webhooks.send_webhook_message(
                    FakeChannel(),
                    "hello",
                    username="AshenAI",
                    avatar_url="https://example.com/avatar.png",
                    embed=embed,
                )
            )

        self.assertIsNotNone(result)
        content, kwargs = hook.sent[0]
        self.assertEqual(content, "hello")
        self.assertEqual(kwargs["username"], "AshenAI")
        self.assertEqual(kwargs["avatar_url"], "https://example.com/avatar.png")
        self.assertIs(kwargs["embed"], embed)

    def test_defaults_to_ashenai_ember_hexagon_avatar(self):
        hook = FakeWebhook()
        with patch.object(webhooks, "_get_webhook", AsyncMock(return_value=hook)):
            asyncio.run(webhooks.send_webhook_message(FakeChannel(), "hello"))

        kwargs = hook.sent[0][1]
        self.assertEqual(kwargs["username"], webhooks.WEBHOOK_NAME)
        self.assertEqual(kwargs["avatar_url"], webhooks.DEFAULT_AVATAR_URL)
        self.assertIn("ashenai", webhooks.DEFAULT_AVATAR_URL)
        self.assertIn("512", webhooks.DEFAULT_AVATAR_URL)

    def test_falls_back_to_normal_reply_without_webhooks_or_in_dm(self):
        message = SimpleNamespace(channel=FakeChannel(), reply=AsyncMock())
        embed = discord.Embed(title="GIF")
        with patch.object(webhooks, "_get_webhook", AsyncMock(return_value=None)):
            asyncio.run(
                webhooks.send_webhook_or_reply(
                    message,
                    "hello",
                    username="AshenAI",
                    avatar_url="https://example.com/a.png",
                    embed=embed,
                )
            )

        message.reply.assert_awaited_once()
        args, kwargs = message.reply.await_args
        self.assertEqual(args[0], "hello")
        self.assertIs(kwargs["embed"], embed)
        self.assertFalse(kwargs["mention_author"])
        self.assertNotIn("username", kwargs)
        self.assertNotIn("avatar_url", kwargs)

    def test_send_failure_falls_back_and_drops_cached_webhook(self):
        hook = FakeWebhook()
        hook.send = AsyncMock(side_effect=_forbidden())
        message = SimpleNamespace(channel=FakeChannel(5), reply=AsyncMock())
        webhooks._WEBHOOK_CACHE[5] = hook
        with patch.object(webhooks, "_get_webhook", AsyncMock(return_value=hook)):
            asyncio.run(webhooks.send_webhook_or_reply(message, "hello"))

        message.reply.assert_awaited_once()
        self.assertNotIn(5, webhooks._WEBHOOK_CACHE)


def _forbidden():
    response = SimpleNamespace(status=403, reason="Forbidden", headers={})
    return discord.Forbidden(response, "Missing Permissions")


if __name__ == "__main__":
    unittest.main()
