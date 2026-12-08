"""OAuth connection should auto-select OpenRouter free mode with the user's key."""

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from bot import chat


class OAuthAutoSetupTests(unittest.TestCase):
    def test_free_model_prefers_the_oauth_key_over_the_global_key(self):
        async def fake_fetchone(sql, params=()):
            return None  # no personality row

        with (
            patch(
                "core.gateway.resolve_provider",
                AsyncMock(return_value=("openrouter", "openrouter/free")),
            ),
            patch.object(
                chat, "load_oauth_key", AsyncMock(return_value="sk-or-oauth-key")
            ),
            patch.object(chat.db, "fetchone", fake_fetchone),
            patch.dict("os.environ", {"OPENROUTER_API_KEY": "sk-or-global-key"}),
        ):
            setup = asyncio.run(chat.load_setup(42))
        self.assertEqual(setup["provider"], "openrouter")
        self.assertEqual(setup["model"], "openrouter/free")
        self.assertEqual(setup["key"], "sk-or-oauth-key")

    def test_oauth_connection_selects_openrouter_free_mode(self):
        with patch.object(chat.db, "execute", AsyncMock()) as execute:
            asyncio.run(chat.mark_oauth_connected(42))
        calls = [c.args for c in execute.await_args_list]
        self.assertTrue(
            any("openrouter_oauth:42" in str(params) for _, params in calls)
        )
        self.assertTrue(
            any(
                "DO UPDATE SET" in str(sql)
                and "'openrouter'" in str(sql)
                and "'openrouter/free'" in str(sql)
                for sql, _ in calls
            )
        )

    def test_existing_oauth_connection_migrates_to_free_mode_once(self):
        async def fake_fetchone(sql, params=()):
            if "openrouter_oauth_auto:" in str(params):
                return None
            if "openrouter_oauth:" in str(params):
                return {"value": "123"}
            return None

        with (
            patch(
                "core.gateway.resolve_provider",
                AsyncMock(return_value=("gemini", "gemini-2.0-flash")),
            ),
            patch.object(
                chat, "load_oauth_key", AsyncMock(return_value="sk-or-existing")
            ) as load_key,
            patch.object(chat.db, "fetchone", fake_fetchone),
            patch.object(chat.db, "execute", AsyncMock()) as execute,
        ):
            setup = asyncio.run(chat.load_setup(42))

        self.assertEqual(setup["provider"], "openrouter")
        self.assertEqual(setup["model"], "openrouter/free")
        self.assertEqual(setup["key"], "sk-or-existing")
        load_key.assert_awaited_once()
        self.assertTrue(
            any(
                "openrouter_oauth_auto:42" in str(params)
                for _, params in (c.args for c in execute.await_args_list)
            )
        )
