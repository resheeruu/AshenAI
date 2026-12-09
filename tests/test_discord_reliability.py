"""Slash registration, prompt deferral, error replies, shutdown."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord

from bot.commands import AshenCog


class ProviderReliabilityTests(unittest.TestCase):
    def test_provider_defers_before_database_and_oauth_work(self):
        events = []
        send = AsyncMock()

        async def defer(**kwargs):
            events.append(("defer", kwargs))

        async def fetchone(sql, params=None):
            events.append(("db", sql))

        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(defer=defer, send_message=AsyncMock()),
            followup=SimpleNamespace(send=send),
        )
        cog = object.__new__(AshenCog)
        cog.bot = object()
        with (
            patch("bot.commands.db.execute", AsyncMock()) as execute,
            patch("bot.commands.db.fetchone", AsyncMock(side_effect=fetchone)),
        ):
            asyncio.run(
                AshenCog.provider_cmd.callback(
                    cog, interaction, SimpleNamespace(value="openai")
                )
            )

        self.assertEqual(events[0][0], "defer")
        self.assertEqual(events[0][1], {"ephemeral": True})
        self.assertTrue(any(kind == "db" for kind, _ in events))
        self.assertTrue(execute.await_count >= 1)
        send.assert_awaited_once()
        self.assertTrue(send.await_args.kwargs["ephemeral"])


class UsageReliabilityTests(unittest.TestCase):
    def test_usage_defers_before_database_and_uses_followup(self):
        events = []
        send = AsyncMock()

        async def defer(**kwargs):
            events.append(("defer", kwargs))

        async def today(uid):
            events.append(("today", uid))
            return 0, 0

        async def fetchall(sql, params=None):
            events.append(("db", sql))
            return []

        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(defer=defer, send_message=AsyncMock()),
            followup=SimpleNamespace(send=send),
        )
        cog = object.__new__(AshenCog)
        with (
            patch("bot.commands.limits.today", AsyncMock(side_effect=today)),
            patch("bot.commands.db.fetchall", AsyncMock(side_effect=fetchall)),
        ):
            asyncio.run(AshenCog.usage_cmd.callback(cog, interaction))

        self.assertEqual(events[0], ("defer", {"ephemeral": True}))
        self.assertGreaterEqual(len(events), 3)
        send.assert_awaited_once()
        self.assertTrue(send.await_args.kwargs["ephemeral"])
        self.assertTrue(send.await_args.args[0].startswith("**Today:**"))

    def test_usage_shows_starter_line_when_starter_is_on(self):
        send = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            followup=SimpleNamespace(send=send),
        )
        cog = object.__new__(AshenCog)
        st = {
            "user_used": 3,
            "user_limit": 10,
            "user_left": 7,
            "global_used": 40,
            "global_limit": 200,
        }
        with (
            patch("bot.commands.limits.today", AsyncMock(return_value=(0, 0))),
            patch("bot.commands.db.fetchall", AsyncMock(return_value=[])),
            patch("bot.commands.starter.enabled", return_value=True),
            patch("bot.commands.starter.status", AsyncMock(return_value=st)),
        ):
            asyncio.run(AshenCog.usage_cmd.callback(cog, interaction))

        out = send.await_args.args[0]
        self.assertIn("**Starter today:** 3/10 used, 7 left (shared 40/200)", out)


class ProviderLogoRenderingTests(unittest.TestCase):
    def test_provider_output_includes_shared_provider_label(self):
        send = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            followup=SimpleNamespace(send=send),
        )
        cog = object.__new__(AshenCog)
        cog.bot = object()
        with (
            patch("bot.commands.db.fetchone", AsyncMock(return_value={"x": 1})),
            patch("bot.commands.db.execute", AsyncMock()),
            patch(
                "bot.commands.provider_branding.provider_label",
                side_effect=lambda provider: f"LOGO {provider}",
            ),
        ):
            asyncio.run(
                AshenCog.provider_cmd.callback(
                    cog, interaction, SimpleNamespace(value="openai")
                )
            )

        output = send.await_args.args[0]
        self.assertIn("LOGO openai", output)

    def test_usage_models_and_ratings_include_provider_logos(self):
        send = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            followup=SimpleNamespace(send=send),
        )
        cog = object.__new__(AshenCog)

        async def fetchall(sql, params=None):
            if "FROM ratings" in sql:
                return [
                    {
                        "provider": "anthropic",
                        "model": "claude-sonnet-4-5",
                        "avg": 1.0,
                        "n": 1,
                    }
                ]
            return [
                {
                    "provider": "openai",
                    "model": "gpt-4o",
                    "n": 2,
                    "i": 10,
                    "o": 20,
                }
            ]

        with (
            patch("bot.commands.limits.today", AsyncMock(return_value=(0, 0))),
            patch("bot.commands.db.fetchall", AsyncMock(side_effect=fetchall)),
            patch(
                "bot.commands.provider_branding.provider_label",
                side_effect=lambda provider: f"LOGO {provider}",
            ),
        ):
            asyncio.run(AshenCog.usage_cmd.callback(cog, interaction))

        output = send.await_args.args[0]
        self.assertIn("LOGO openai / gpt-4o", output)
        self.assertIn("LOGO anthropic / claude-sonnet-4-5", output)
        self.assertNotIn("`openai/gpt-4o`", output)
        self.assertNotIn("`anthropic/claude-sonnet-4-5`", output)

    def test_insights_includes_provider_logos(self):
        send = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(send_message=send),
        )
        cog = object.__new__(AshenCog)
        summary = {
            "requests": 3,
            "success_rate": 100,
            "top_model": "gpt-4o",
            "busiest_hour": None,
            "tokens": 30,
            "streak": 1,
            "models": [
                {
                    "provider": "openai",
                    "model": "gpt-4o",
                    "n": 3,
                    "failed": 0,
                    "avg_ms": 100,
                }
            ],
        }
        with (
            patch(
                "bot.commands.insights.user_summary", AsyncMock(return_value=summary)
            ),
            patch("bot.commands.insights.daily_counts", AsyncMock(return_value=[])),
            patch("bot.commands.insights.tips", return_value=[]),
            patch(
                "bot.commands.provider_branding.provider_label",
                side_effect=lambda provider: f"LOGO {provider}",
            ),
        ):
            asyncio.run(AshenCog.insights_cmd.callback(cog, interaction))

        output = send.await_args.args[0]
        self.assertIn("LOGO openai / gpt-4o", output)

    def test_topmodels_includes_provider_logos(self):
        send = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(send_message=send),
        )
        cog = object.__new__(AshenCog)
        rows = [
            {
                "provider": "openai",
                "model": "gpt-4o",
                "n": 3,
                "s": 3,
                "t": 100,
            }
        ]
        with (
            patch("bot.commands.db.fetchall", AsyncMock(return_value=rows)),
            patch(
                "bot.commands.provider_branding.provider_label",
                side_effect=lambda provider: f"LOGO {provider}",
            ),
        ):
            asyncio.run(AshenCog.topmodels_cmd.callback(cog, interaction))

        output = send.await_args.args[0]
        self.assertIn("LOGO openai / gpt-4o", output)
        self.assertNotIn("`openai/gpt-4o`", output)


class NamedPrivateCommandTests(unittest.TestCase):
    def test_setup_status_and_help_responses_are_supported(self):
        # These names remain registered; response style is checked in their
        # dedicated tests. This guards accidental command removal.
        for name in ("setup", "status", "help", "usage", "provider"):
            self.assertTrue(hasattr(AshenCog, name + "_cmd"))


class SetupViewErrorTests(unittest.TestCase):
    def test_provider_picker_handles_component_errors_privately(self):
        from bot.commands import ProviderPicker

        send = AsyncMock()
        interaction = SimpleNamespace(
            response=SimpleNamespace(is_done=lambda: False, send_message=send),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        picker = ProviderPicker(None)
        with patch("bot.commands.log.exception"):
            asyncio.run(
                picker.on_error(interaction, RuntimeError("secret"), SimpleNamespace())
            )

        send.assert_awaited_once()
        args, kwargs = send.await_args
        message = args[0] if args else kwargs["content"]
        self.assertTrue(kwargs["ephemeral"])
        self.assertIn("again", message.lower())
        self.assertNotIn("secret", message)


class AppCommandErrorTests(unittest.TestCase):
    def test_unanswered_interaction_gets_private_safe_reply_and_log(self):
        from main import on_app_command_error

        send = AsyncMock()
        interaction = SimpleNamespace(
            command=SimpleNamespace(name="setup"),
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(is_done=lambda: False, send_message=send),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        error = RuntimeError("secret provider body should not leak")
        with patch("main.log.exception") as log_exception:
            asyncio.run(on_app_command_error(interaction, error))

        send.assert_awaited_once()
        args, kwargs = send.await_args
        message = args[0] if args else kwargs["content"]
        self.assertTrue(kwargs["ephemeral"])
        self.assertNotIn("secret provider body", message)
        self.assertIn("try again", message.lower())
        log_exception.assert_called_once()

    def test_already_deferred_interaction_uses_ephemeral_followup(self):
        from main import on_app_command_error

        send = AsyncMock()
        interaction = SimpleNamespace(
            command=SimpleNamespace(name="usage"),
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(is_done=lambda: True, send_message=AsyncMock()),
            followup=SimpleNamespace(send=send),
        )
        with patch("main.log.exception"):
            asyncio.run(on_app_command_error(interaction, RuntimeError("x")))

        send.assert_awaited_once()
        self.assertTrue(send.await_args.kwargs["ephemeral"])


class DiscordStartupTests(unittest.TestCase):
    def test_message_content_enabled_without_extra_privileged_intents(self):
        from main import AshenBot

        bot = AshenBot()
        self.assertTrue(bot.intents.message_content)
        self.assertFalse(bot.intents.members)
        self.assertFalse(bot.intents.presences)
        self.assertIsNotNone(bot.tree.on_error)
        asyncio.run(bot.close())

    def test_on_ready_sets_custom_profile_status(self):
        import main

        bot = object.__new__(main.AshenBot)
        bot._connection = SimpleNamespace(user=None)
        change_presence = AsyncMock()
        with (
            patch.object(
                main.status_extras, "random_status_thought", return_value="I'm tired."
            ),
            patch.object(main, "config", SimpleNamespace(BIFROST_URL="")),
            patch.object(bot, "change_presence", change_presence, create=True),
        ):
            asyncio.run(main.AshenBot.on_ready(bot))

        change_presence.assert_awaited_once()
        kwargs = change_presence.await_args.kwargs
        activity = kwargs["activity"]
        self.assertIsInstance(activity, discord.CustomActivity)
        self.assertEqual(activity.name, "I'm tired.")
        self.assertEqual(activity.to_dict()["state"], "I'm tired.")

    def test_shared_nekos_client_closed_on_shutdown(self):
        import main

        bot = object.__new__(main.AshenBot)
        bot.maint_task = None
        bot.qotd_task = None
        bot.http_session = None
        bot.nekos_client = SimpleNamespace(close=AsyncMock())
        with (
            patch.object(main.db, "close"),
            patch.object(main.webhooks, "clear_webhook_cache"),
            patch("discord.ext.commands.Bot.close", AsyncMock()) as super_close,
        ):
            asyncio.run(main.AshenBot.close(bot))

        bot.nekos_client.close.assert_awaited_once()
        super_close.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
