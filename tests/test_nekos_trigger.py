"""Natural `ash <action>` GIF triggers backed by shared nekosbest.Client."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from nekosbest import APIError, ClientError, NotFound

from bot.nekos import (
    ACTION_ALIASES,
    ACTION_PHRASES,
    ASH_ACTIONS,
    EMBER_COLOR,
    ash_help_text,
    build_gif_embed,
    handle_ash_message,
    parse_ash_trigger,
    resolve_action,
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
            # original set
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
            # requested action list 1
            "cuddle",
            "snuggle",
            "kiss",
            "pats",
            "boop",
            "handholding",
            "hold",
            "tickle",
            "nom",
            "lick",
            "greet",
            "highfive",
            "stare",
            "punch",
            "kill",
            "bully",
            "insult",
            # requested action list 2
            "blush",
            "lewd",
            "pout",
            "shrug",
            "sleepy",
            "smile",
            "thumbsup",
            "wag",
            "thinking",
            "triggered",
            "teehee",
            "deredere",
            "thonking",
            "scoff",
            "thumbs",
            "grin",
            # extras discovered on nekos.best
            "angry",
            "baka",
            "tableflip",
            "yeet",
            "kabedon",
            "lurk",
        }
        self.assertTrue(required.issubset(ASH_ACTIONS))

    def test_every_action_resolves_to_a_nekosbest_gif_category(self):
        from nekosbest.models import CATEGORIES

        png_only = {"neko", "waifu", "husbando", "kitsune"}
        for action in sorted(ASH_ACTIONS):
            category = resolve_action(action)
            self.assertIn(category, CATEGORIES, action)
            self.assertNotIn(category, png_only, action)
        for alias, target in ACTION_ALIASES.items():
            self.assertIn(alias, ASH_ACTIONS, alias)
            self.assertIn(target, ASH_ACTIONS, alias)

    def test_every_action_has_solo_and_target_phrasing(self):
        self.assertEqual(set(ACTION_PHRASES), set(ASH_ACTIONS))

    def test_status_fan_fact_action_count_matches(self):
        from core import status_extras

        fact = next(
            text
            for text in status_extras.FAN_FACTS
            if "`ash` reaction-GIF actions" in text
        )
        self.assertIn(f"{len(ASH_ACTIONS)} shared `ash` reaction-GIF actions", fact)


class GifEmbedTests(unittest.TestCase):
    def _message(self, rest=""):
        return SimpleNamespace(
            author=SimpleNamespace(
                display_name="Ember",
                name="ember",
                display_avatar=SimpleNamespace(
                    url="https://cdn.discordapp.com/avatars/42/a.png"
                ),
                avatar_url="https://cdn.discordapp.com/avatars/42/a.png",
            ),
            mentions=[],
            content="",
        )

    def test_minimal_full_width_gif_card(self):
        result = SimpleNamespace(
            url="https://nekos.best/hug.gif",
            anime_name="Some Anime",
            artist_name="Artist",
            artist_href="https://example.com/artist",
            source_url="https://example.com/source",
            dimensions=SimpleNamespace(width=400, height=300),
        )
        message = self._message()
        embed = build_gif_embed("hug", "@friend", result, message=message)

        self.assertEqual(embed.color.value, 0x6D28D9)
        self.assertEqual(EMBER_COLOR, 0x6D28D9)
        self.assertEqual(embed.author.name, "Ember hugs friend!!")
        self.assertEqual(
            embed.author.icon_url,
            "https://cdn.discordapp.com/avatars/42/a.png",
        )
        self.assertEqual(embed.image.url, result.url)
        self.assertIsNone(embed.title)
        self.assertIsNone(embed.description)
        self.assertEqual(embed.fields, [])
        self.assertIsNone(embed.thumbnail.url)
        self.assertIsNone(embed.footer.text)
        self.assertNotIn("GIF URL", str(embed.to_dict()))
        self.assertNotIn("Anime", str(embed.to_dict()))
        self.assertNotIn("Artist", str(embed.to_dict()))
        self.assertNotIn("Source", str(embed.to_dict()))

    def test_missing_metadata_does_not_add_fields_or_footer(self):
        result = SimpleNamespace(url="https://nekos.best/wave.gif")
        embed = build_gif_embed("wave", "", result, message=self._message())
        self.assertEqual(embed.author.name, "Ember waves!!")
        self.assertEqual(embed.fields, [])
        self.assertIsNone(embed.footer.text)
        self.assertIsNone(embed.thumbnail.url)

    def test_all_actions_have_natural_solo_and_target_phrasing(self):
        result = SimpleNamespace(url="https://nekos.best/action.gif")
        for action in sorted(ASH_ACTIONS):
            solo = build_gif_embed(action, "", result, message=self._message())
            targeted = build_gif_embed(
                action, "@friend / hi", result, message=self._message()
            )
            self.assertTrue(solo.author.name, action)
            self.assertTrue(solo.author.name.startswith("Ember"), action)
            self.assertTrue(solo.author.name.endswith("!!"), action)
            self.assertIn("Ember", targeted.author.name, action)
            self.assertIn("friend", targeted.author.name, action)
            self.assertTrue(targeted.author.name.endswith("!!"), action)
            self.assertIsNone(solo.title, action)
            self.assertIsNone(solo.description, action)
            self.assertEqual(solo.fields, [], action)

    def test_unrelated_mention_is_not_treated_as_target(self):
        message = self._message()
        message.mentions = [SimpleNamespace(id=123, display_name="Friend")]
        embed = build_gif_embed(
            "dance", "hello @Friend", SimpleNamespace(url="x"), message=message
        )
        self.assertEqual(embed.author.name, "Ember is dancing!!")

    def test_actual_discord_mention_uses_target_display_name(self):
        message = self._message()
        message.mentions = [
            SimpleNamespace(id=123, display_name="Friend", name="friend")
        ]
        embed = build_gif_embed(
            "dance",
            "<@123> / let's go",
            SimpleNamespace(url="https://nekos.best/dance.gif"),
            message=message,
        )
        self.assertEqual(embed.author.name, "Ember dances with Friend!!")

    def test_direct_calls_without_message_remain_minimal(self):
        embed = build_gif_embed("dance", "", SimpleNamespace(url="x"))
        self.assertEqual(embed.author.name, "Someone is dancing!!")
        self.assertIsNone(embed.title)
        self.assertIsNone(embed.description)
        self.assertEqual(embed.fields, [])
        self.assertIsNone(embed.footer.text)


class HandleAshMessageTests(unittest.TestCase):
    def _message(self, content="ash hug @friend / hi", *, bot=False, channel_id=5):
        return SimpleNamespace(
            content=content,
            author=SimpleNamespace(
                bot=bot,
                display_name="User",
                mention="<@42>",
                display_avatar=SimpleNamespace(
                    url="https://cdn.discordapp.com/avatars/42/a.png"
                ),
            ),
            mentions=[],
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
        self.assertEqual(embed.author.name, "User hugs friend!!")
        self.assertEqual(
            embed.author.icon_url,
            "https://cdn.discordapp.com/avatars/42/a.png",
        )
        self.assertEqual(kwargs["username"], "AshenAI")
        self.assertIsInstance(kwargs["allowed_mentions"], discord.AllowedMentions)
        self.assertFalse(kwargs["allowed_mentions"].replied_user)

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
            self.assertIn("ash help", output)
            if rejected_action:
                self.assertIn(rejected_action, output)
                self.assertIn("unknown", output.lower())

    def test_ash_help_lists_every_action_without_fetching_a_gif(self):
        for text in ("ash help", "ASH HELP"):
            client = SimpleNamespace(get_image=AsyncMock())
            reply = AsyncMock()
            with patch("bot.nekos.send_webhook_or_reply", reply):
                asyncio.run(handle_ash_message(self._message(text), client))

            client.get_image.assert_not_awaited()
            reply.assert_awaited_once()
            output = reply.await_args.args[1]
            self.assertEqual(output, ash_help_text())
            self.assertIn(str(len(ASH_ACTIONS)), output)
            for name in ("hug", "kill", "grin", "tableflip", "yeet", "snuggle"):
                self.assertIn(f"`{name}`", output)

    def test_alias_action_fetches_the_mapped_category(self):
        result = SimpleNamespace(url="https://nekos.best/cuddle.gif")
        client = SimpleNamespace(get_image=AsyncMock(return_value=result))
        send = AsyncMock()
        with patch("bot.nekos.send_webhook_or_reply", send):
            asyncio.run(
                handle_ash_message(self._message("ash snuggle @friend"), client)
            )

        client.get_image.assert_awaited_once_with("cuddle")
        embed = send.await_args.kwargs["embed"]
        self.assertEqual(embed.author.name, "User snuggles friend!!")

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
        self.assertIsNone(embed.title)
        self.assertIsNone(embed.description)
        self.assertEqual(embed.author.name, "User dances with friend!!")
        self.assertEqual(embed.image.url, result.url)
        self.assertEqual(embed.fields, [])
        self.assertIsNone(embed.thumbnail.url)
        self.assertIsNone(embed.footer.text)
        self.assertEqual(embed.color.value, 0x6D28D9)
        self.assertFalse(send.await_args.kwargs["allowed_mentions"].replied_user)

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
