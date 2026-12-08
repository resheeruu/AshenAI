"""Release 0.3 tests (community): system-prompt precedence, toolbox, qotd, trivia.

Run: python -m unittest discover -s tests -v
No Discord and no network needed."""

import asyncio
import base64
import calendar
import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(_tmp, "test03.db")
os.environ["MASTER_KEY"] = base64.b64encode(os.urandom(32)).decode()

from core import db, personalities, qotd, toolbox, trivia  # noqa: E402
from bot import chat, games  # noqa: E402


class FakeChannel:
    def __init__(self, channel_id, guild_id):
        self.id = channel_id
        self.guild_id = guild_id


class FakeBot:
    def __init__(self, channels=None):
        self._channels = channels or {}

    def get_channel(self, channel_id):
        return self._channels.get(channel_id)


class BuildSystemTests(unittest.IsolatedAsyncioTestCase):
    """The documented precedence (guide D1/D3/B6) must hold exactly."""

    async def asyncSetUp(self):
        await db.init()

    async def asyncTearDown(self):
        db.close()

    async def _seed_user(self, uid, personality="friendly", custom=0):
        await db.execute(
            "INSERT OR REPLACE INTO users(user_id, provider, model, personality, "
            "personality_custom, created_at) VALUES(?,?,?,?,?,?)",
            (uid, "openai", "gpt-4o-mini", personality, custom, int(time.time())),
        )

    async def test_channel_persona_beats_everything(self):
        uid, ch, gid = 101, 5001, 9001
        await self._seed_user(uid, personality="coder", custom=1)
        await db.execute(
            "INSERT INTO guild_settings(guild_id, default_personality) VALUES(?,?)",
            (gid, "friendly"),
        )
        await db.execute(
            "INSERT INTO channel_personas(channel_id, text) VALUES(?,?)", (ch, "pirate")
        )
        await db.execute(
            "INSERT INTO guild_lore(guild_id, text) VALUES(?,?)",
            (gid, "we love parrots"),
        )
        setup = {"system": personalities.get("coder")}
        bot = FakeBot({ch: FakeChannel(ch, gid)})
        out, has_lore = await chat.build_system(bot, uid, f"ch:{ch}", setup)
        self.assertTrue(has_lore)
        self.assertNotEqual(out, personalities.get("coder"))  # persona replaced it
        self.assertIn("Server context", out)  # lore still appended

    async def test_user_custom_personality_beats_guild_default(self):
        # setup["system"] already holds the user's own choice (load_setup computed
        # it from users.personality); build_system must not let the guild override it.
        uid, ch, gid = 102, 5002, 9002
        await self._seed_user(uid, personality="sarcastic", custom=1)
        await db.execute(
            "INSERT INTO guild_settings(guild_id, default_personality) VALUES(?,?)",
            (gid, "coder"),
        )
        bot = FakeBot({ch: FakeChannel(ch, gid)})
        out, has_lore = await chat.build_system(
            bot, uid, f"ch:{ch}", {"system": "USER'S OWN CHOICE"}
        )
        self.assertFalse(has_lore)
        self.assertEqual(out, "USER'S OWN CHOICE")  # the guild default did not win

    async def test_guild_default_used_when_user_never_chose(self):
        uid, ch, gid = 103, 5003, 9003
        await self._seed_user(uid, personality="friendly", custom=0)
        await db.execute(
            "INSERT INTO guild_settings(guild_id, default_personality) VALUES(?,?)",
            (gid, "coder"),
        )
        bot = FakeBot({ch: FakeChannel(ch, gid)})
        out, _ = await chat.build_system(bot, uid, f"ch:{ch}", {"system": "ORIG"})
        self.assertEqual(out, personalities.get("coder"))

    async def test_no_lore_means_flag_false_and_text_untouched(self):
        uid, ch, gid = 104, 5004, 9004
        await self._seed_user(uid, personality="friendly", custom=1)
        await db.execute("INSERT INTO guild_settings(guild_id) VALUES(?)", (gid,))
        bot = FakeBot({ch: FakeChannel(ch, gid)})
        out, has_lore = await chat.build_system(
            bot, uid, f"ch:{ch}", {"system": "ORIG"}
        )
        self.assertFalse(has_lore)
        self.assertEqual(out, "ORIG")

    async def test_direct_message_scope_skips_guild_rules(self):
        # scope without ch: prefix -> no channel, no guild, no persona lookup
        bot = FakeBot()
        out, has_lore = await chat.build_system(bot, 105, "dm:105", {"system": "ORIG"})
        self.assertEqual(out, "ORIG")
        self.assertFalse(has_lore)


class ToolboxTests(unittest.TestCase):
    def test_build_substitutes_text(self):
        prompt = toolbox.build("pirate", "hello there")
        self.assertIsNotNone(prompt)
        self.assertIn("hello there", prompt)

    def test_unknown_action_returns_none(self):
        self.assertIsNone(toolbox.build("not-a-real-action", "x"))

    def test_empty_text_gets_placeholder_not_crash(self):
        prompt = toolbox.build("eli5", "   ")
        self.assertIsNotNone(prompt)
        self.assertIn("(nothing was provided)", prompt)

    def test_every_action_is_buildable(self):
        for action in toolbox.actions():
            self.assertIsNotNone(toolbox.build(action, "some text"), action)

    def test_needs_text_actions_are_in_templates(self):
        for action in toolbox.NEEDS_TEXT:
            self.assertIn(action, toolbox.TEMPLATES)


class QotdTests(unittest.TestCase):
    def test_returns_question_and_next_index(self):
        q, nxt = qotd.next_question(0)
        self.assertTrue(q)
        self.assertEqual(nxt, 1)

    def test_index_wraps_around(self):
        first, _ = qotd.next_question(0)
        last, nxt = qotd.next_question(len(qotd.QUESTIONS))
        self.assertEqual(first, last)  # full cycle returns to the start
        self.assertEqual(nxt, 1)  # and the stored index wraps with it

    def test_negative_index_is_clamped(self):
        q, nxt = qotd.next_question(-5)
        self.assertEqual(nxt, 1)
        self.assertEqual(q, qotd.QUESTIONS[0])

    def test_questions_are_unique_and_nonempty(self):
        self.assertTrue(all(q.strip() for q in qotd.QUESTIONS))
        self.assertEqual(len(set(qotd.QUESTIONS)), len(qotd.QUESTIONS))


class QotdTimingTests(unittest.TestCase):
    """seconds_until_noon must always land on 12:00 UTC and never return <= 0."""

    def _at(self, hour, minute=0, second=0):
        # 2026-01-05 is a Monday; the date is irrelevant, only the time of day.
        # timegm (not mktime) so the timestamp is UTC, matching gmtime() inside qotd.
        return calendar.timegm((2026, 1, 5, hour, minute, second, 0, 0, 0))

    def test_morning_points_to_today_noon(self):
        # 08:00 local -> 4 hours to noon (mktime is local; compare in local terms)
        secs = qotd.seconds_until_noon(self._at(8))
        self.assertAlmostEqual(secs, 4 * 3600, delta=1)

    def test_after_noon_points_to_tomorrow(self):
        secs = qotd.seconds_until_noon(self._at(13))
        self.assertAlmostEqual(secs, 23 * 3600, delta=1)

    def test_exactly_noon_waits_a_full_day(self):
        # Never 0: a 0 would let the caller fire twice in the same minute.
        self.assertAlmostEqual(
            qotd.seconds_until_noon(self._at(12)), 24 * 3600, delta=1
        )

    def test_never_nonpositive_for_many_hours(self):
        for hour in range(24):
            for minute in (0, 30, 59):
                secs = qotd.seconds_until_noon(self._at(hour, minute))
                self.assertGreater(secs, 0, f"{hour}:{minute}")
                self.assertLessEqual(secs, 24 * 3600, f"{hour}:{minute}")

    def test_target_is_always_noon(self):
        for hour in range(24):
            now = self._at(hour, 15)
            target = now + qotd.seconds_until_noon(now)
            t = time.gmtime(target)
            self.assertEqual(
                (t.tm_hour, t.tm_min, t.tm_sec), (12, 0, 0), f"from {hour}:15"
            )


class TriviaParseTests(unittest.TestCase):
    GOOD = '{"question": "Capital of France?", "options": ["Paris", "Rome", "Madrid", "Berlin"], "correct": 0}'

    def test_valid_question(self):
        got = trivia.parse_question(self.GOOD)
        self.assertEqual(got["question"], "Capital of France?")
        self.assertEqual(got["correct"], 0)
        self.assertEqual(len(got["options"]), 4)

    def test_json_wrapped_in_prose(self):
        raw = "Sure! Here you go:\n" + self.GOOD + "\nHope that helps!"
        got = trivia.parse_question(raw)
        self.assertIsNotNone(got)
        self.assertEqual(got["correct"], 0)

    def test_markdown_fenced_json(self):
        raw = "```json\n" + self.GOOD + "\n```"
        self.assertIsNotNone(trivia.parse_question(raw))

    def test_none_empty_and_no_json(self):
        self.assertIsNone(trivia.parse_question(None))
        self.assertIsNone(trivia.parse_question(""))
        self.assertIsNone(trivia.parse_question("I could not think of a question."))

    def test_broken_json(self):
        self.assertIsNone(trivia.parse_question('{"question": "x", "options": ['))

    def test_wrong_option_count(self):
        bad = '{"question": "x", "options": ["a", "b"], "correct": 0}'
        self.assertIsNone(trivia.parse_question(bad))

    def test_correct_out_of_range_or_wrong_type(self):
        bad = '{"question": "x", "options": ["a","b","c","d"], "correct": 9}'
        self.assertIsNone(trivia.parse_question(bad))
        bad = '{"question": "x", "options": ["a","b","c","d"], "correct": "0"}'
        self.assertIsNone(trivia.parse_question(bad))
        # booleans are ints in Python; they must still be rejected
        bad = '{"question": "x", "options": ["a","b","c","d"], "correct": true}'
        self.assertIsNone(trivia.parse_question(bad))

    def test_empty_or_nonstring_options(self):
        bad = '{"question": "x", "options": ["a","","c","d"], "correct": 0}'
        self.assertIsNone(trivia.parse_question(bad))
        bad = '{"question": "x", "options": [1,2,3,4], "correct": 0}'
        self.assertIsNone(trivia.parse_question(bad))

    def test_empty_question_string(self):
        bad = '{"question": "  ", "options": ["a","b","c","d"], "correct": 0}'
        self.assertIsNone(trivia.parse_question(bad))

    def test_extra_keys_are_tolerated(self):
        raw = '{"question": "q?", "options": ["a","b","c","d"], "correct": 2, "note": "hi"}'
        got = trivia.parse_question(raw)
        self.assertIsNotNone(got)
        self.assertEqual(got["correct"], 2)

    def test_prompt_demands_json_shape(self):
        self.assertIn('"question"', trivia.PROMPT)
        self.assertIn('"options"', trivia.PROMPT)
        self.assertIn('"correct"', trivia.PROMPT)


class TriviaExpiryTests(unittest.TestCase):
    def _cog(self):
        cog = object.__new__(games.GamesCog)
        cog.bot = SimpleNamespace()
        return cog

    def test_sweep_expired_answered_round_deletes_message_and_row(self):
        message = SimpleNamespace(delete=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=message))
        bot = FakeBot({5: channel})
        cog = object.__new__(games.GamesCog)
        cog.bot = bot
        row = {
            "id": 7,
            "state_json": json.dumps(
                {"answered_by": 9, "correct": 0, "message_id": 123}
            ),
        }
        execute = AsyncMock()
        with (
            patch.object(games.db, "fetchall", AsyncMock(return_value=[row])),
            patch.object(games.db, "execute", execute),
        ):
            asyncio.run(cog._sweep_expired_trivia(5, now=1))

        message.delete.assert_awaited_once()
        execute.assert_any_await("DELETE FROM games WHERE id=?", (7,))

    def test_expired_unanswered_round_deletes_message_and_row(self):
        cog = self._cog()
        message = SimpleNamespace(delete=AsyncMock())
        row = {
            "state_json": json.dumps({"answered_by": None, "correct": 0}),
            "expires_at": 1,
        }
        with (
            patch.object(games.db, "fetchone", AsyncMock(return_value=row)),
            patch.object(games.db, "execute", AsyncMock()) as execute,
        ):
            asyncio.run(cog._expire_trivia_message(7, message, expires_at=1))

        message.delete.assert_awaited_once()
        self.assertTrue(
            any("DELETE FROM games" in str(c.args[0]) for c in execute.await_args_list)
        )

    def test_answered_round_is_deleted_at_expiry(self):
        cog = self._cog()
        message = SimpleNamespace(delete=AsyncMock())
        row = {
            "state_json": json.dumps({"answered_by": 9, "correct": 0}),
            "expires_at": 1,
        }
        with (
            patch.object(games.db, "fetchone", AsyncMock(return_value=row)),
            patch.object(games.db, "execute", AsyncMock()) as execute,
        ):
            asyncio.run(cog._expire_trivia_message(7, message, expires_at=1))

        message.delete.assert_awaited_once()
        self.assertTrue(
            any("DELETE FROM games" in str(c.args[0]) for c in execute.await_args_list)
        )

    def test_expired_answered_button_click_deletes_prompt(self):
        btn = games.TriviaBtn(7, 0)
        send_message = AsyncMock()
        message = SimpleNamespace(delete=AsyncMock(), content="question")
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(send_message=send_message),
            message=message,
        )
        row = {
            "channel_id": 5,
            "state_json": json.dumps({"answered_by": 9, "correct": 1}),
            "expires_at": 1,
        }
        with (
            patch.object(games.db, "fetchone", AsyncMock(return_value=row)),
            patch.object(games.db, "execute", AsyncMock()),
        ):
            asyncio.run(btn.callback(interaction))

        message.delete.assert_awaited_once()
        self.assertIn("expired", send_message.await_args.args[0])

    def test_expired_button_click_deletes_prompt(self):
        btn = games.TriviaBtn(7, 0)
        send_message = AsyncMock()
        message = SimpleNamespace(delete=AsyncMock(), content="question")
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(send_message=send_message),
            message=message,
        )
        row = {
            "channel_id": 5,
            "state_json": json.dumps({"answered_by": None, "correct": 1}),
            "expires_at": 1,
        }
        with (
            patch.object(games.db, "fetchone", AsyncMock(return_value=row)),
            patch.object(games.db, "execute", AsyncMock()),
        ):
            asyncio.run(btn.callback(interaction))

        message.delete.assert_awaited_once()
        self.assertIn("expired", send_message.await_args.args[0])


class QuizFlowTests(unittest.TestCase):
    def _view(self, **overrides):
        from bot.quiz_cog import QuizView

        kwargs = dict(
            topic="math",
            system="sys",
            setup={"provider": "groq", "model": "llama-3.1-8b-instant", "key": "k"},
            bot=SimpleNamespace(sem=asyncio.Semaphore(1), http_session=object()),
            user_id=42,
            index=1,
            total=3,
            score=0,
            previous_questions=[],
        )
        kwargs.update(overrides)
        return QuizView(1, "ABCD", **kwargs)

    def _interaction(self, correct_next=None):
        send_message = AsyncMock()
        edit = AsyncMock()
        message = SimpleNamespace(content="question one", edit=edit, delete=AsyncMock())
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(send_message=send_message),
            message=message,
        )
        return interaction, send_message, message

    def test_answer_advances_to_next_question(self):
        view = self._view(question_text="q1")
        interaction, send_message, message = self._interaction()
        raw = '{"question":"q2?","options":["a","b","c","d"],"correct":2}'
        with (
            patch("bot.quiz_cog.gateway.complete", AsyncMock(return_value=(raw, None))),
            patch("bot.quiz_cog.chat.record_usage", AsyncMock()),
        ):
            asyncio.run(view._answer(interaction, 1))

        self.assertIn("Correct", send_message.await_args.args[0])
        edited_content = message.edit.await_args.kwargs["content"]
        self.assertIn("Question 2 of 3", edited_content)
        next_view = message.edit.await_args.kwargs["view"]
        self.assertEqual(next_view.correct_idx, 2)
        self.assertEqual(next_view.score, 1)
        self.assertIs(next_view.message, message)

    def test_final_answer_shows_score_and_schedules_cleanup(self):
        view = self._view(index=3, total=3, score=2, question_text="q3")
        interaction, _, message = self._interaction()
        with patch.object(view, "_schedule_delete") as schedule:
            asyncio.run(view._answer(interaction, 1))

        edited = message.edit.await_args.kwargs["content"]
        self.assertIn("Quiz complete", edited)
        self.assertIn("Score 3/3", edited)
        schedule.assert_called_once()

    def test_timeout_deletes_unanswered_prompt(self):
        view = self._view()
        message = SimpleNamespace(delete=AsyncMock())
        view.message = message
        asyncio.run(view.on_timeout())
        message.delete.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
