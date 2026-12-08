"""Discord application-emoji sync uses documented API semantics."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bot.commands import _EMOJI_ASSET_VERSION, AshenCog


class FakeResponse:
    def __init__(self, status, payload=None):
        self.status = status
        self.payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def json(self):
        return self.payload


class FakeSession:
    def __init__(self, existing_items):
        self.existing_items = existing_items
        self.calls = []

    def get(self, url, headers=None):
        self.calls.append(("get", url, None))
        return FakeResponse(200, {"items": self.existing_items})

    def delete(self, url, headers=None):
        self.calls.append(("delete", url, None))
        return FakeResponse(204)

    def post(self, url, json=None, headers=None):
        self.calls.append(("post", url, json))
        return FakeResponse(201, {"id": "new-id"})

    def patch(self, url, json=None, headers=None):
        self.calls.append(("patch", url, json))
        return FakeResponse(200, {"id": "old-id"})


class ProviderEmojiSyncTests(unittest.TestCase):
    def _cog(self, session):
        cog = object.__new__(AshenCog)
        cog.bot = SimpleNamespace(
            wait_until_ready=AsyncMock(),
            application_id=123,
            http_session=session,
        )
        return cog

    def test_version_change_recreates_application_emoji_with_new_image(self):
        session = FakeSession([{"name": "openai", "id": "old-id"}])
        cog = self._cog(session)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "provider_emojis.json"
            with (
                patch("bot.commands.gateway.PROVIDERS", ["openai"]),
                patch("bot.commands.config.DISCORD_TOKEN", "test-token"),
                patch("bot.commands._RUNTIME_EMOJI_FILE", output),
                patch(
                    "bot.commands._load_runtime_provider_emojis",
                    return_value={
                        "_version": "v3-lobehub",
                        "openai": "old-id",
                    },
                ),
            ):
                asyncio.run(cog._sync_provider_emojis())

            saved = json.loads(output.read_text())

        methods = [call[0] for call in session.calls]
        self.assertNotIn("patch", methods)
        self.assertIn(
            (
                "delete",
                "https://discord.com/api/v10/applications/123/emojis/old-id",
                None,
            ),
            session.calls,
        )
        posts = [call for call in session.calls if call[0] == "post"]
        self.assertEqual(len(posts), 1)
        payload = posts[0][2]
        self.assertEqual(payload["name"], "openai")
        self.assertTrue(payload["image"].startswith("data:image/png;base64,"))
        self.assertGreater(len(payload["image"].split(",", 1)[1]), 100)
        self.assertEqual(saved["openai"], "new-id")
        self.assertEqual(saved["_version"], _EMOJI_ASSET_VERSION)
        self.assertNotEqual(saved["_version"], "v3-lobehub")

    def test_cache_current_does_not_call_discord(self):
        session = FakeSession([{"name": "openai", "id": "old-id"}])
        cog = self._cog(session)
        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch("bot.commands.gateway.PROVIDERS", ["openai"]),
                patch("bot.commands.config.DISCORD_TOKEN", "test-token"),
                patch(
                    "bot.commands._RUNTIME_EMOJI_FILE",
                    Path(tmp) / "provider_emojis.json",
                ),
                patch(
                    "bot.commands._load_runtime_provider_emojis",
                    return_value={
                        "_version": _EMOJI_ASSET_VERSION,
                        "openai": "old-id",
                    },
                ),
            ):
                asyncio.run(cog._sync_provider_emojis())

        self.assertEqual(session.calls, [])

    def test_existing_application_emoji_list_shape_is_supported(self):
        session = FakeSession([])
        output_obj = session

        def get_bare_list(url, headers=None):
            output_obj.calls.append(("get", url, None))
            return FakeResponse(200, [{"name": "openai", "id": "old-id"}])

        session.get = get_bare_list
        cog = self._cog(session)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "provider_emojis.json"
            with (
                patch("bot.commands.gateway.PROVIDERS", ["openai"]),
                patch("bot.commands.config.DISCORD_TOKEN", "test-token"),
                patch("bot.commands._RUNTIME_EMOJI_FILE", output),
                patch("bot.commands._load_runtime_provider_emojis", return_value={}),
            ):
                asyncio.run(cog._sync_provider_emojis())
            saved = json.loads(output.read_text()) if output.exists() else {}

        self.assertIn("openai", saved)


if __name__ == "__main__":
    unittest.main()
