"""Help/status formatting and defer-first behavior."""

import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core import config


class CompareProviderLabelTests(unittest.TestCase):
    def test_compare_titles_use_provider_labels(self):
        from bot.commands import AshenCog

        async def fake_complete(session, provider, model, key, messages):
            return f"answer from {provider}", None

        send = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            channel_id=5,
            response=SimpleNamespace(defer=AsyncMock(), send_message=send),
            followup=SimpleNamespace(send=send),
        )
        cog = object.__new__(AshenCog)
        cog.bot = SimpleNamespace(sem=asyncio.Semaphore(1), http_session=object())
        cog.allowed_here = AsyncMock(return_value=True)
        setup = {"provider": "openai", "model": "gpt-4o", "key": "k", "system": ""}
        with (
            patch("bot.commands.chat.load_setup", AsyncMock(return_value=setup)),
            patch("bot.commands.chat.load_key", AsyncMock(return_value="k")),
            patch("bot.commands.limits.check", AsyncMock(return_value=None)),
            patch("bot.commands.limits.today", AsyncMock(return_value=(0, 0))),
            patch(
                "bot.commands.gateway.complete", AsyncMock(side_effect=fake_complete)
            ),
            patch("bot.commands.chat.record_usage", AsyncMock()),
            patch(
                "bot.commands.provider_branding.provider_label",
                side_effect=lambda p: f"LOGO {p}",
            ),
        ):
            asyncio.run(
                AshenCog.compare_cmd.callback(
                    cog,
                    interaction,
                    "question",
                    other_model="claude-sonnet-4-5",
                    other_provider=SimpleNamespace(value="anthropic"),
                )
            )

        kw = send.await_args.kwargs
        titles = [e.title for e in kw["embeds"]]
        self.assertIn("LOGO openai", titles[0])
        self.assertIn("LOGO anthropic", titles[1])

    def test_compare_cmd_exists(self):
        from bot.commands import AshenCog

        self.assertTrue(hasattr(AshenCog, "compare_cmd"))


class HelpStatusTests(unittest.TestCase):
    def test_help_uses_clean_embed_fields(self):
        from bot.commands import AshenCog

        send = AsyncMock()
        interaction = SimpleNamespace(response=SimpleNamespace(send_message=send))
        cog = object.__new__(AshenCog)
        cog.bot = object()

        asyncio.run(AshenCog.help_cmd.callback(cog, interaction))

        embed = send.await_args.kwargs["embed"]
        self.assertEqual(
            [field.name for field in embed.fields],
            ["Start", "Talk", "Fun", "Tune", "Account", "Apps", "Privacy"],
        )
        tune = next(f for f in embed.fields if f.name == "Tune")
        self.assertTrue(
            all(line.startswith("`") for line in tune.value.splitlines()),
            tune.value,
        )
        self.assertIn("/model", tune.value)

    def test_help_mentions_starter_and_mode(self):
        from bot.commands import AshenCog

        send = AsyncMock()
        interaction = SimpleNamespace(response=SimpleNamespace(send_message=send))
        cog = object.__new__(AshenCog)
        cog.bot = object()

        asyncio.run(AshenCog.help_cmd.callback(cog, interaction))

        embed = send.await_args.kwargs["embed"]
        start = next(f for f in embed.fields if f.name == "Start")
        self.assertIn("/starter", start.value)
        self.assertIn("/mode", start.value)

    def test_status_defers_and_shows_failure_hint(self):
        from bot.commands import AshenCog

        defer = AsyncMock()
        send = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            client=SimpleNamespace(
                started_at=time.time() - 3661,
                busy=set(),
                http_session=object(),
            ),
            response=SimpleNamespace(defer=defer, send_message=AsyncMock()),
            followup=SimpleNamespace(send=send),
        )
        cog = object.__new__(AshenCog)
        today = {"n": 15, "f": 12}
        top = {"error_status": 503, "provider": "gemini", "n": 8}
        mine = {"provider": "openrouter", "model": "openai/gpt-4o"}
        with (
            patch.object(config, "BIFROST_URL", ""),
            patch(
                "bot.commands.db.fetchone",
                AsyncMock(side_effect=[today, top, mine]),
            ),
        ):
            asyncio.run(AshenCog.status_cmd.callback(cog, interaction))

        defer.assert_awaited_once()
        message = send.await_args.args[0]
        self.assertIn("Uptime:", message)
        self.assertIn("Requests today:** 15 (12 failed)", message)
        self.assertIn("503", message)
        self.assertIn("openrouter/free", message)
        self.assertIn("Hint:", message)
