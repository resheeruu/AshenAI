"""Help/status formatting and defer-first behavior."""

import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core import config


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
