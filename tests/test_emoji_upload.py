"""Bundled emoji self-upload: helpers, one-shot sync, and fallback safety."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import emoji_upload, icons


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    async def json(self, content_type=None):
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    """Stands in for aiohttp: lists ai_* emoji, records create calls."""

    def __init__(self, items=None, create_status=201):
        self.items = list(items or [])
        self.create_status = create_status
        self.posts = []

    def get(self, url, headers=None):
        if url.endswith("/emojis"):
            return FakeResponse(200, {"items": list(self.items)})
        return FakeResponse(404, {})

    def post(self, url, json=None, headers=None):
        name = json["name"]
        self.posts.append(name)
        if self.create_status != 201:
            return FakeResponse(self.create_status, {})
        emoji_id = f"1000{len(self.posts)}"
        return FakeResponse(201, {"id": emoji_id, "name": name, "animated": False})


class ExplodingSession:
    def __getattr__(self, name):
        raise AssertionError("network must not be touched")


class HelperTests(unittest.TestCase):
    def test_key_for_filename(self):
        self.assertEqual(
            emoji_upload.key_for_filename("ai_check_circle.png"), "check_circle"
        )
        self.assertEqual(emoji_upload.key_for_filename("check.png"), "check")

    def test_markup_static_and_animated(self):
        self.assertEqual(emoji_upload.markup({"name": "ai_x", "id": "1"}), "<:ai_x:1>")
        self.assertEqual(
            emoji_upload.markup({"name": "ai_x", "id": "1", "animated": True}),
            "<a:ai_x:1>",
        )

    def test_payload_for_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "ai_check.png"
            png.write_bytes(b"fake")
            payload = emoji_upload.payload_for_file(png)
            self.assertEqual(payload["name"], "ai_check")
            self.assertTrue(payload["image"].startswith("data:image/png;base64,"))
            bad = Path(tmp) / "ai_check.txt"
            bad.write_text("x", encoding="utf8")
            with self.assertRaises(ValueError):
                emoji_upload.payload_for_file(bad)

    def test_wanted_filter(self):
        self.assertTrue(emoji_upload.wanted("ai_check.png", True, set()))
        self.assertFalse(emoji_upload.wanted("ai_zzz.png", True, set()))
        self.assertFalse(emoji_upload.wanted("ai_check.png", False, {"check"}))
        self.assertFalse(emoji_upload.wanted("readme.txt", False, set()))


class SyncTests(unittest.TestCase):
    def setUp(self):
        icons._map = {}

    def tearDown(self):
        icons._map = {}

    def test_existing_map_short_circuits_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "emoji_map.json"
            out.write_text(json.dumps({"check": "<:ai_check:7>"}), encoding="utf8")
            loaded = asyncio.run(
                emoji_upload.sync(out=out, session=ExplodingSession(), token="t")
            )
        self.assertEqual(loaded, 1)
        self.assertEqual(icons.md("check"), "<:ai_check:7>")

    def test_missing_token_keeps_unicode(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "emoji_map.json"
            session = FakeSession()
            with mock.patch.dict(os.environ, {"DISCORD_TOKEN": ""}):
                loaded = asyncio.run(emoji_upload.sync(out=out, session=session))
            self.assertEqual(loaded, 0)
            self.assertEqual(session.posts, [])
            self.assertFalse(out.exists())

    def test_uploads_missing_files_and_activates_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "assets"
            folder.mkdir()
            (folder / "ai_check.png").write_bytes(b"a")
            (folder / "ai_x.png").write_bytes(b"b")
            out = Path(tmp) / "emoji_map.json"
            session = FakeSession()
            loaded = asyncio.run(
                emoji_upload.sync(
                    session=session, app_id="42", token="t", folder=folder, out=out
                )
            )
            written = json.loads(out.read_text(encoding="utf8"))
        self.assertEqual(loaded, 2)
        self.assertEqual(session.posts, ["ai_check", "ai_x"])
        self.assertEqual(written["check"], "<:ai_check:10001>")
        self.assertEqual(written["x"], "<:ai_x:10002>")
        self.assertEqual(icons.md("check"), "<:ai_check:10001>")

    def test_reuses_existing_application_emoji(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "assets"
            folder.mkdir()
            (folder / "ai_check.png").write_bytes(b"a")
            (folder / "ai_x.png").write_bytes(b"b")
            out = Path(tmp) / "emoji_map.json"
            session = FakeSession(
                items=[{"name": "ai_check", "id": "555", "animated": False}]
            )
            loaded = asyncio.run(
                emoji_upload.sync(
                    session=session, app_id="42", token="t", folder=folder, out=out
                )
            )
            written = json.loads(out.read_text(encoding="utf8"))
        self.assertEqual(loaded, 2)
        self.assertEqual(session.posts, ["ai_x"])
        self.assertEqual(written["check"], "<:ai_check:555>")

    def test_total_failure_writes_no_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "assets"
            folder.mkdir()
            (folder / "ai_check.png").write_bytes(b"a")
            out = Path(tmp) / "emoji_map.json"
            session = FakeSession(create_status=500)
            loaded = asyncio.run(
                emoji_upload.sync(
                    session=session, app_id="42", token="t", folder=folder, out=out
                )
            )
            self.assertEqual(loaded, 0)
            self.assertFalse(out.exists())
        self.assertEqual(icons._map, {})


if __name__ == "__main__":
    unittest.main()
