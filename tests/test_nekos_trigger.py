"""Natural `ash <action>` GIF triggers backed by shared nekosbest.Client."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from nekosbest import APIError, ClientError, NotFound

from bot.nekos import (
    ASH_ACTIONS,
    EMBER_COLOR,
    build_gif_embed,
    handle_ash_message,
    parse_ash_trigger,
)


class ParseAshTriggerTests(unittest.TestCase):
    def test_case_insensitive_action_and_optional_target_or_text(self):
        self.assertEqual(parse_ash_trigger("ASH HUG"), ("hug", ""))
        self.assertEqual(parse_ash_trigger("ash pat @friend"), ("pat", "@friend"))
        self.assertEqual(
            parse_ash_trigger("AsH wave @friend / hello there"),
            ("wave", "@friend / hello there"),
        )
        self.assertEqual(parse_ash_trigger("ash dance hello"), ("dance", "hello"))

    def test_unsupported_or_non_trigger_messages_do_not_match(self):
        for text in ("ash", "ash danceoff", "please ash hug", "ash hugx", "", None):
            self.assertIsNone(parse_ash_trigger(text))

    def test_required_reaction_categories(self):
        required = {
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
        self.assertTrue(required.issubset(ASH_ACTIONS))


class GifEmbedTests(unittest.TestCase):
    def test_ember_embed_shows_gif_url_and_available_anime_metadata(self):
        result = SimpleNamespace(
            url="https://nekos.best/hug.gif",
            anime_name="Some Anime",
            artist_name="Artist",
            artist_href="https://example.com/artist",
            source_url="https://example.com/source",
            dimensions=SimpleNamespace(width=400, height=300),
        )
        embed = build_gif_embed("hug", "@friend", result)

        self.assertEqual(embed.color.value, EMBER_COLOR)
        self.assertEqual(EMBER_COLOR, 0xE8590C)
        self.assertEqual(embed.title, "AshenAI · hug")
        self.assertEqual(embed.description, "@friend")
        fields = {field.name: field.value for field in embed.fields}
        self.assertEqual(fields["GIF URL"], result.url)
        self.assertEqual(fields["Anime"], "Some Anime")
        self.assertEqual(fields["Artist"], "Artist")
        self.assertEqual(fields["Source"], result.source_url)
        self.assertEqual(embed.image.url, result.url)

    def test_missing_optional_metadata_is_omitted(self):
        result = SimpleNamespace(
            url="https://nekos.best/wave.gif",
            anime_name=None,
            artist_name="",
            artist_href=None,
            source_url=None,
        )
        embed = build_gif_embed("wave", "", result)
        names = {field.name for field in embed.fields}
        self.assertIn("GIF URL", names)
        self.assertNotIn("Anime", names)
        self.assertNotIn("Artist", names)
        self.assertNotIn("Source", names)


class HandleAshMessageTests(unittest.TestCase):
    def _message(self, content="ash hug @friend / hi", *, bot=False, channel_id=5):
        return SimpleNamespace(
            content=content,
            author=SimpleNamespace(bot=bot, display_name="User", mention="<@42>"),
            channel=SimpleNamespace(id=channel_id),
        )

    def test_bot_messages_and_non_triggers_do_nothing(self):
        client = SimpleNamespace(get_image=AsyncMock())
        asyncio.run(handle_ash_message(self._message(bot=True), client))
        asyncio.run(handle_ash_message(self._message("hello"), client))
        client.get_image.assert_not_awaited()

    def test_matching_message_uses_shared_client_and_webhook_delivery(self):
        result = SimpleNamespace(url="https://nekos.best/hug.gif")
        client = SimpleNamespace(get_image=AsyncMock(return_value=result))
        message = self._message("ASH HUG @friend / hi")
        send = AsyncMock()
        with patch("bot.nekos.send_webhook_or_reply", send):
            asyncio.run(handle_ash_message(message, client))

        client.get_image.assert_awaited_once_with("hug")
        kwargs = send.await_args.kwargs
        embed = kwargs["embed"]
        self.assertIsInstance(embed, discord.Embed)
        self.assertEqual(embed.image.url, result.url)
        self.assertEqual(embed.description, "@friend / hi")
        self.assertEqual(kwargs["username"], "AshenAI")

    def test_result_list_is_accepted(self):
        result = SimpleNamespace(url="https://nekos.best/pat.gif")
        client = SimpleNamespace(get_image=AsyncMock(return_value=[result]))
        with patch("bot.nekos.send_webhook_or_reply", AsyncMock()) as send:
            asyncio.run(handle_ash_message(self._message("ash pat"), client))
        self.assertEqual(send.await_args.kwargs["embed"].image.url, result.url)

    def test_bare_ash_and_unknown_ash_action_get_help_instead_of_silence(self):
        for text, rejected_action in (
            ("ash", None),
            ("ash gif", "gif"),
            ("ASH GIF", "gif"),
        ):
            client = SimpleNamespace(get_image=AsyncMock())
            reply = AsyncMock()
            with patch("bot.nekos.send_webhook_or_reply", reply):
                asyncio.run(handle_ash_message(self._message(text), client))

            client.get_image.assert_not_awaited()
            reply.assert_awaited_once()
            output = reply.await_args.args[1]
            self.assertIn("ash dance", output)
            if rejected_action:
                self.assertIn(rejected_action, output)
                self.assertIn("unknown", output.lower())

    def test_valid_ash_dance_logs_safe_progress_without_content_or_gif_url(self):
        result = SimpleNamespace(url="https://nekos.best/private-name.gif")
        client = SimpleNamespace(get_image=AsyncMock(return_value=result))
        message = self._message("ASH DANCE secret phrase not for logs")
        with (
            patch("bot.nekos.send_webhook_or_reply", AsyncMock()),
            self.assertLogs("ashen.nekos", level="INFO") as logs,
        ):
            asyncio.run(handle_ash_message(message, client))

        output = "\n".join(logs.output)
        self.assertIn("ash GIF trigger accepted action=dance", output)
        self.assertIn("ash GIF retrieved action=dance", output)
        self.assertIn("ash GIF delivered action=dance", output)
        self.assertNotIn("secret phrase", output)
        self.assertNotIn("private-name", output)
        self.assertNotIn("https://", output)

    def test_ash_dance_uses_dance_gif_and_shared_delivery(self):
        result = SimpleNamespace(
            url="https://nekos.best/dance.gif",
            anime_name="Some Anime",
            artist_name="Artist",
            source_url="https://example.com/source",
        )
        client = SimpleNamespace(get_image=AsyncMock(return_value=[result]))
        message = self._message("ASH DANCE @friend / let's go")
        send = AsyncMock()
        with patch("bot.nekos.send_webhook_or_reply", send):
            asyncio.run(handle_ash_message(message, client))

        client.get_image.assert_awaited_once_with("dance")
        embed = send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "AshenAI · dance")
        self.assertEqual(embed.description, "@friend / let's go")
        self.assertEqual(embed.image.url, result.url)
        fields = {field.name: field.value for field in embed.fields}
        self.assertEqual(fields["Anime"], "Some Anime")
        self.assertEqual(fields["Artist"], "Artist")
        self.assertEqual(fields["Source"], result.source_url)
        self.assertEqual(embed.color.value, EMBER_COLOR)

    def test_gif_retrieval_and_delivery_errors_are_gracefully_contained(self):
        client = SimpleNamespace(get_image=AsyncMock(side_effect=RuntimeError("x")))
        with patch("bot.nekos.send_webhook_or_reply", AsyncMock()) as reply:
            asyncio.run(handle_ash_message(self._message("ash dance"), client))
        reply.assert_awaited_once()  # safe error reply attempt

        client = SimpleNamespace(
            get_image=AsyncMock(return_value=SimpleNamespace(url="https://x/dance.gif"))
        )
        with patch(
            "bot.nekos.send_webhook_or_reply",
            AsyncMock(side_effect=RuntimeError("x")),
        ):
            asyncio.run(handle_ash_message(self._message("ash dance"), client))

    def test_not_found_api_and_client_errors_are_graceful(self):
        for error in (NotFound(), APIError(503), ClientError("offline")):
            client = SimpleNamespace(get_image=AsyncMock(side_effect=error))
            reply = AsyncMock()
            message = self._message("ash cry")
            with patch("bot.nekos.send_webhook_or_reply", reply):
                asyncio.run(handle_ash_message(message, client))
            reply.assert_awaited_once()
            content = reply.await_args.args[1]
            self.assertNotIn("offline", content)
            if isinstance(error, NotFound):
                self.assertIn("couldn't find", content.lower())
            elif isinstance(error, APIError):
                self.assertIn("api error", content.lower())
            else:
                self.assertIn("connection", content.lower())

    def test_missing_url_is_graceful(self):
        client = SimpleNamespace(
            get_image=AsyncMock(return_value=SimpleNamespace(url=None))
        )
        reply = AsyncMock()
        with patch("bot.nekos.send_webhook_or_reply", reply):
            asyncio.run(handle_ash_message(self._message("ash happy"), client))
        self.assertIn("no gif", reply.await_args.args[1].lower())


if __name__ == "__main__":
    unittest.main()
