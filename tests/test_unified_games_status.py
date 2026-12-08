"""Unified quiz/trivia timing and status output."""

import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core import config


class UnifiedQuizTests(unittest.TestCase):
    def test_quiz_and_trivia_use_the_same_starter(self):
        from bot.quiz_cog import QuizCog

        async def run():
            cog = object.__new__(QuizCog)
            cog.bot = SimpleNamespace()
            start = AsyncMock()
            cog.start_quiz = start
            interaction = SimpleNamespace(user=SimpleNamespace(id=42), guild_id=5)
            await QuizCog.quiz_cmd.callback(cog, interaction, "Space", 3)
            await QuizCog.trivia_cmd.callback(cog, interaction, "Space", 3)
            return start

        start = asyncio.run(run())
        self.assertEqual(start.await_count, 2)
        self.assertEqual(start.await_args_list[0].args[1:], ("Space", 3))
        self.assertEqual(start.await_args_list[1].args[1:], ("Space", 3))

    def test_quiz_view_has_five_minute_timeout(self):
        from bot.quiz_cog import QuizView

        view = QuizView(1)
        self.assertEqual(view.timeout, 300)

    def test_sent_prompt_attaches_returned_message_for_timeout_delete(self):
        from bot.quiz_cog import QuizCog, QuizView

        async def run():
            cog = object.__new__(QuizCog)
            cog.bot = SimpleNamespace(sem=asyncio.Semaphore(1), http_session=object())
            view = QuizView(1)
            message = SimpleNamespace(id=123, content="question", delete=AsyncMock())
            send = AsyncMock(return_value=message)
            interaction = SimpleNamespace(
                user=SimpleNamespace(id=42),
                guild_id=5,
                channel_id=5,
                response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
                followup=SimpleNamespace(send=send),
            )
            question = {
                "question": "What is 2 + 2?",
                "options": ["3", "4", "5", "6"],
                "correct": 1,
            }
            with (
                patch("bot.quiz_cog.limits.check", AsyncMock(return_value=None)),
                patch(
                    "bot.quiz_cog.chat.load_setup",
                    AsyncMock(
                        return_value={
                            "provider": "openrouter",
                            "model": "openrouter/free",
                            "key": "k",
                        }
                    ),
                ),
                patch(
                    "bot.quiz_cog.chat.build_system",
                    AsyncMock(return_value=("system", False)),
                ),
                patch(
                    "bot.quiz_cog._generate_question",
                    AsyncMock(return_value=question),
                ),
                patch("bot.quiz_cog.QuizView", return_value=view),
            ):
                await cog.start_quiz(interaction, "Math", 3)
            return view, send, message

        view, send, message = asyncio.run(run())
        self.assertIs(view.message, message)
        self.assertTrue(send.await_args.kwargs.get("wait"))

    def test_final_answer_auto_deletes_after_five_minutes(self):
        from bot.quiz_cog import QuizView

        view = QuizView(1, index=1, total=1)
        view.answered = False
        message = SimpleNamespace(
            content="question", edit=AsyncMock(), delete=AsyncMock()
        )
        interaction = SimpleNamespace(
            message=message,
            response=SimpleNamespace(send_message=AsyncMock()),
        )
        scheduled = []

        def record_schedule(m, d):
            scheduled.append((m, d))

        view._schedule_delete = record_schedule

        asyncio.run(view._answer(interaction, 1))

        self.assertEqual(scheduled, [(message, 300)])

    def test_schedule_delete_waits_five_minutes_then_deletes(self):
        from bot.quiz_cog import QuizView

        async def run():
            view = QuizView(1)
            message = SimpleNamespace(delete=AsyncMock())
            created = []
            real_create_task = asyncio.create_task
            sleep_delays = []

            def create_task(coro):
                task = real_create_task(coro)
                created.append(task)
                return task

            async def fake_sleep(delay):
                sleep_delays.append(delay)

            with (
                patch("bot.quiz_cog.asyncio.sleep", fake_sleep),
                patch("bot.quiz_cog.asyncio.create_task", create_task),
            ):
                view._schedule_delete(message, 300)
                self.assertEqual(len(created), 1)
                await created[0]
            return sleep_delays, message

        sleep_delays, message = asyncio.run(run())
        self.assertEqual(sleep_delays, [300])
        message.delete.assert_awaited_once()

    def test_timeout_deletes_message_after_five_minute_view_timeout(self):
        from bot.quiz_cog import QuizView

        async def run():
            view = QuizView(1)
            message = SimpleNamespace(delete=AsyncMock())
            view.message = message
            await view.on_timeout()
            return message

        message = asyncio.run(run())
        message.delete.assert_awaited_once()


class UnifiedStatusTests(unittest.TestCase):
    def _interaction(self, send, user_id=42):
        return SimpleNamespace(
            user=SimpleNamespace(id=user_id),
            client=SimpleNamespace(
                started_at=time.time() - 60,
                busy=set(),
                http_session=object(),
            ),
            response=SimpleNamespace(
                defer=AsyncMock(),
                send_message=send,
            ),
            followup=SimpleNamespace(send=send),
        )

    def _patches(self, user_id=42):
        today = {"n": 0, "f": 0}
        mine = {"provider": "openrouter", "model": "openrouter/free"}
        return (
            patch.object(config, "OWNER_ID", user_id),
            patch.object(config, "BIFROST_URL", ""),
            patch.object(config, "OPENROUTER_DEFAULT_PROVIDER", "openrouter"),
            patch.object(config, "OPENROUTER_DEFAULT_MODEL", "openrouter/free"),
            patch.object(config, "OPENROUTER_FREE_ONLY", True),
            patch.object(config, "OPENROUTER_GLOBAL_REQUEST_CAP", 100),
            patch.object(config, "OPENROUTER_GLOBAL_TOKEN_CAP", 1000),
            patch.object(config, "OPENROUTER_GLOBAL_CONCURRENT", 2),
            patch(
                "bot.commands.db.fetchone", AsyncMock(side_effect=[today, None, mine])
            ),
        )

    def test_status_owner_includes_global_openrouter_status(self):
        from bot.commands import AshenCog

        send = AsyncMock()
        interaction = self._interaction(send)
        patches = self._patches()
        with (
            patches[0],
            patches[1],
            patches[2],
            patches[3],
            patches[4],
            patches[5],
            patches[6],
            patches[7],
            patches[8],
        ):
            asyncio.run(
                AshenCog.status_cmd.callback(object.__new__(AshenCog), interaction)
            )

        message = send.await_args.args[0]
        self.assertIn("Uptime:", message)
        self.assertIn("Requests today:", message)
        self.assertIn("Global OpenRouter Configuration", message)
        self.assertIn("Global request cap: 100 per day", message)
        self.assertIn("Global token cap: 1000 per day", message)
        self.assertIn("Global concurrent limit: 2", message)

    def test_global_status_is_alias_for_unified_status(self):
        from bot.commands import AshenCog

        send = AsyncMock()
        interaction = self._interaction(send)
        patches = self._patches()
        with (
            patches[0],
            patches[1],
            patches[2],
            patches[3],
            patches[4],
            patches[5],
            patches[6],
            patches[7],
            patches[8],
        ):
            asyncio.run(
                AshenCog.global_status_cmd.callback(
                    object.__new__(AshenCog), interaction
                )
            )

        message = send.await_args.args[0]
        self.assertIn("Uptime:", message)
        self.assertIn("Requests today:", message)
        self.assertIn("Global OpenRouter Configuration", message)

    def test_global_status_remains_owner_only(self):
        from bot.commands import AshenCog

        send = AsyncMock()
        interaction = self._interaction(send, user_id=42)
        with patch.object(config, "OWNER_ID", 999):
            asyncio.run(
                AshenCog.global_status_cmd.callback(
                    object.__new__(AshenCog), interaction
                )
            )

        message = send.await_args.args[0]
        self.assertIn("bot owner", message)
        self.assertNotIn("Global OpenRouter Configuration", message)


if __name__ == "__main__":
    unittest.main()
