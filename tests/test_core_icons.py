"""AshenAI revision emoji pack, ASCII fallbacks, upload payloads, BYOK website."""

from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path

import discord

from core import icons, insights
from scripts.upload_emojis import key_for_filename, markup, payload_for_file, wanted

ROOT = Path(__file__).resolve().parent.parent
EMOJI_ASSETS = ROOT / "bot" / "assets" / "discord-emoji"


class IconRenderingTests(unittest.TestCase):
    def setUp(self):
        icons._map = {}
        icons.load(Path(tempfile.gettempdir()) / "definitely-missing-ashen-emoji-map")

    def tearDown(self):
        icons._map = {}

    def test_missing_or_damaged_map_uses_ascii_fallbacks(self):
        self.assertEqual(icons.load(ROOT / "no-such-emoji-map.json"), 0)
        self.assertEqual(icons.md("arrow_right"), "->")
        self.assertEqual(icons.md("bullet"), "-")
        self.assertEqual(icons.md("cursor"), "|")
        self.assertEqual(icons.md("check"), "")
        self.assertEqual(icons.prefix("check"), "")
        self.assertIsNone(icons.partial("check"))
        self.assertTrue(set(icons.spark([1, 2, 3])).issubset(set(icons.SPARK_ASCII)))

        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "emoji_map.json"
            broken.write_text("{not json", encoding="utf8")
            self.assertEqual(icons.load(broken), 0)
        self.assertEqual(icons.md("arrow_right"), "->")

    def test_custom_emoji_prefers_uploaded_assets_and_preserves_fallbacks(self):
        icons._map = {"check": "<:ai_check:1234567890123>"}

        self.assertEqual(icons.custom("check", "✓"), "<:ai_check:1234567890123>")
        self.assertEqual(icons.custom("x", "✕"), "✕")
        self.assertEqual(
            icons.custom_prefix("check", "✓"),
            "<:ai_check:1234567890123> ",
        )
        self.assertEqual(icons.custom_prefix("x", "✕"), "✕ ")
        uploaded = icons.emoji("check", "✓")
        self.assertIsInstance(uploaded, discord.PartialEmoji)
        self.assertEqual(uploaded.name, "ai_check")
        self.assertEqual(uploaded.id, 1234567890123)
        self.assertEqual(icons.emoji("x", "✕"), "✕")

    def test_animated_custom_emoji_markup_and_partial(self):
        icons._map = {"check": "<a:ai_check:1234567890123>"}

        markup = icons.custom("check", "✓")
        uploaded = icons.emoji("check", "✓")

        self.assertEqual(markup, "<a:ai_check:1234567890123>")
        self.assertIsInstance(uploaded, discord.PartialEmoji)
        self.assertTrue(uploaded.animated)
        self.assertEqual(uploaded.name, "ai_check")
        self.assertEqual(uploaded.id, 1234567890123)

    def test_empty_map_preserves_original_unicode_fallbacks(self):
        icons._map = {}

        self.assertEqual(icons.custom("check", "✓"), "✓")
        self.assertEqual(icons.custom_prefix("check_circle", "✅"), "✅ ")
        self.assertEqual(icons.emoji("x", "✕"), "✕")
        self.assertEqual(
            insights.sparkline([0, 4, 8]),
            insights.BARS[0] + insights.BARS[4] + insights.BARS[7],
        )
        with tempfile.TemporaryDirectory() as tmp:
            map_path = Path(tmp) / "emoji_map.json"
            mapping = {
                "check": "<:ai_check:1234567890123>",
                "check_circle": "<:ai_check_circle:1234567890124>",
            }
            mapping.update(
                {f"bar_{i}": f"<:ai_bar_{i}:{1234567890000 + i}>" for i in range(1, 9)}
            )
            map_path.write_text(json.dumps(mapping), encoding="utf8")
            self.assertEqual(icons.load(map_path), 10)

        self.assertEqual(icons.md("check"), "<:ai_check:1234567890123>")
        self.assertEqual(icons.prefix("check"), "<:ai_check:1234567890123> ")
        self.assertEqual(
            icons.prefix("check_circle"), "<:ai_check_circle:1234567890124> "
        )
        partial = icons.partial("check")
        self.assertIsInstance(partial, discord.PartialEmoji)
        self.assertEqual(partial.name, "ai_check")
        self.assertEqual(partial.id, 1234567890123)
        spark = icons.spark([0, 1, 50, 100])
        self.assertEqual(spark.count("<:"), 4)
        self.assertIn("<:ai_bar_1:1234567890001>", spark)
        self.assertIn("<:ai_bar_8:1234567890008>", spark)

    def test_insights_sparkline_uses_custom_bars_when_all_are_available(self):
        values = [0, 4, 8]
        icons._map = {
            f"bar_{i}": f"<a:ai_bar_{i}:{1234567890000 + i}>" for i in range(1, 9)
        }

        output = insights.sparkline(values)

        self.assertIn("<a:ai_bar_1:1234567890001>", output)
        self.assertIn("<a:ai_bar_5:1234567890005>", output)
        self.assertIn("<a:ai_bar_8:1234567890008>", output)
        self.assertNotIn(insights.BARS[0], output)
        self.assertNotIn(insights.BARS[4], output)
        self.assertNotIn(insights.BARS[7], output)
        self.assertEqual(output.count("<a:"), len(values))

    def test_spark_ascii_fallback_and_empty_inputs(self):
        self.assertEqual(icons.spark([]), "")
        self.assertEqual(icons.spark([0, 0, 0]), "___")
        self.assertEqual(len(icons.spark([1, 2, 4])), 3)
        self.assertTrue(set(icons.spark([1, 2, 4])).issubset(set(icons.SPARK_ASCII)))


class DiscordEmojiAssetTests(unittest.TestCase):
    def test_complete_83_emoji_pack_is_128px_png_under_8_kib(self):
        files = sorted(EMOJI_ASSETS.glob("ai_*.png"))
        self.assertEqual(len(files), 83)
        for path in files:
            data = path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", path.name)
            width, height = struct.unpack(">II", data[16:24])
            self.assertEqual((width, height), (128, 128), path.name)
            self.assertLess(len(data), 8 * 1024, path.name)
            self.assertRegex(path.stem, r"^ai_[a-z0-9_]+$", path.name)

    def test_required_revision_emoji_names_are_present(self):
        names = {p.stem[3:] for p in EMOJI_ASSETS.glob("ai_*.png")}
        required = {
            "check",
            "x",
            "warn",
            "info",
            "key",
            "lock",
            "shield",
            "refresh",
            "shorter",
            "plus",
            "trash",
            "chat",
            "chart",
            "compare",
            "users",
            "model",
            "sliders",
            "bolt",
            "eye",
            "eyeoff",
            "arrow_right",
            "arrow_left",
            "bullet",
            "cursor",
            "dots",
            "check_circle",
            "x_circle",
            "logo_flame",
            *[f"bar_{i}" for i in range(1, 9)],
        }
        self.assertTrue(required.issubset(names), required - names)

    def test_upload_payload_and_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ai_check_circle.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\nfake-png-for-payload-test")
            payload = payload_for_file(path)

        self.assertEqual(payload["name"], "ai_check_circle")
        self.assertTrue(payload["image"].startswith("data:image/png;base64,"))
        self.assertNotIn("fake-png-for-payload-test", payload["image"])
        self.assertEqual(key_for_filename("ai_check_circle.png"), "check_circle")
        self.assertEqual(key_for_filename("check_circle.png"), "check_circle")
        self.assertTrue(wanted("ai_check.png", False, set()))
        self.assertTrue(wanted("ai_check.png", True, set()))
        self.assertFalse(wanted("ai_check.png", True, {"check"}))
        self.assertFalse(wanted("ai_check.png", False, {"check"}))
        self.assertFalse(wanted("ai_nope.png", True, set()))
        self.assertFalse(wanted("ai_check.txt", False, set()))

    def test_upload_supports_animated_discord_emoji(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ai_emoji_dance.gif"
            path.write_bytes(b"GIF89a" + b"frame-data")
            payload = payload_for_file(path)

        self.assertEqual(payload["name"], "ai_emoji_dance")
        self.assertTrue(payload["image"].startswith("data:image/gif;base64,"))
        self.assertEqual(key_for_filename("ai_emoji_dance.gif"), "emoji_dance")
        self.assertTrue(wanted("ai_emoji_dance.gif", False, set()))
        self.assertFalse(wanted("ai_emoji_dance.svg", False, set()))
        self.assertEqual(
            markup({"name": "ai_emoji_dance", "id": "123", "animated": True}),
            "<a:ai_emoji_dance:123>",
        )

    def test_discord_emoji_markup(self):
        self.assertEqual(markup({"name": "ai_check", "id": "123"}), "<:ai_check:123>")
        self.assertEqual(
            markup({"name": "ai_check", "id": "123", "animated": True}),
            "<a:ai_check:123>",
        )


class RevisionWebsiteTests(unittest.TestCase):
    def test_adds_byok_only_variant_without_replacing_or_rewriting_index(self):
        revision = ROOT / "website" / "revision" / "index-byok-only.html"
        self.assertTrue(revision.exists())
        source = revision.read_text(encoding="utf8")
        self.assertIn("<title>AshenAI: your AI, your key, any model</title>", source)
        self.assertIn("#E8590C", source)
        self.assertIn("#121212", source)
        self.assertNotIn("Starter allowance", source)
        self.assertNotIn("/starter", source)
        self.assertNotIn("Free to try, yours to keep", source)
        self.assertNotIn('href="#invite"', source)
        self.assertNotIn('href="#"', source)
        self.assertIn("https://discord.com/oauth2/authorize?", source)
        self.assertIn("applications.commands", source)
        self.assertIn("https://discord.gg/q98Cx96pA", source)
        self.assertIn('href="../privacy.html"', source)
        self.assertIn('href="../terms.html"', source)
        self.assertIn('href="../status.html"', source)
        self.assertTrue((ROOT / "website" / "index.html").exists())

    def test_reusable_css_and_sprite_are_available_and_referenced_icons_exist(self):
        css = (ROOT / "website" / "ashen-icons.css").read_text(encoding="utf8")
        sprite = (ROOT / "website" / "ashen-sprite.svg").read_text(encoding="utf8")
        self.assertIn(".ai-check-circle", css)
        self.assertIn('id="ai-check_circle"', sprite)


class StarterWebsiteTests(unittest.TestCase):
    def test_legal_pages_carry_the_starter_paragraphs(self):
        privacy = (ROOT / "website" / "privacy.html").read_text(encoding="utf8")
        terms = (ROOT / "website" / "terms.html").read_text(encoding="utf8")
        self.assertIn("<h2>Starter allowance</h2>", privacy)
        for phrase in ("Starter limits", "What we store for the starter", "Fair use"):
            self.assertIn(phrase, privacy)
        self.assertIn("<h2>Starter</h2>", terms)
        self.assertIn("limited per person and in total each day", terms)

    def test_pages_set_the_share_image_meta(self):
        for name in (
            "index.html",
            "privacy.html",
            "terms.html",
            "status.html",
            "commands.html",
        ):
            src = (ROOT / "website" / name).read_text(encoding="utf8")
            self.assertIn("ashenai-social-preview-1200x630.png", src, name)
            self.assertIn("twitter:card", src, name)

    def test_commands_page_lists_starter_mode_and_ash(self):
        src = (ROOT / "website" / "commands.html").read_text(encoding="utf8")
        self.assertIn('command-name">/starter<', src)
        self.assertIn('command-name">/mode<', src)
        self.assertIn("ash &lt;action&gt;", src)
        self.assertIn("ash help", src)


if __name__ == "__main__":
    unittest.main()
