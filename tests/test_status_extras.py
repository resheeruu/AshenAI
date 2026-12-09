"""Random, repo-verified status flavor."""

import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core import status_extras


class StatusExtrasTests(unittest.TestCase):
    def test_random_helpers_return_items_without_mutating_lists(self):
        facts = list(status_extras.FAN_FACTS)
        thoughts = list(status_extras.RANDOM_STATUS_THOUGHTS)

        self.assertIn(status_extras.random_fan_fact(), facts)
        self.assertIn(status_extras.random_status_thought(), thoughts)
        self.assertEqual(list(status_extras.FAN_FACTS), facts)
        self.assertEqual(list(status_extras.RANDOM_STATUS_THOUGHTS), thoughts)
        self.assertTrue(facts)
        self.assertTrue(thoughts)

    def test_random_choice_uses_random_choice_and_requires_content(self):
        with patch.object(status_extras.random, "choice", return_value="x") as choose:
            self.assertEqual(status_extras.random_choice(["x"]), "x")
        choose.assert_called_once_with(["x"])
        with self.assertRaises(IndexError):
            status_extras.random_choice([])

    def test_random_expression_only_on_status_not_global_status(self):
        from bot.commands import AshenCog

        for command_name, owner_check in (
            ("status_cmd", False),
            ("global_status_cmd", True),
        ):
            send = AsyncMock()
            interaction = SimpleNamespace(
                user=SimpleNamespace(id=1 if owner_check else 42),
                client=SimpleNamespace(
                    started_at=time.time(), busy=set(), http_session=object()
                ),
                response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
                followup=SimpleNamespace(send=send),
            )
            cog = object.__new__(AshenCog)
            with (
                patch.object(
                    status_extras, "random_status_thought", return_value="I'm tired."
                ),
                patch("bot.commands.config.BIFROST_URL", ""),
                patch("bot.commands.config.OWNER_ID", 1 if owner_check else None),
                patch(
                    "bot.commands.db.fetchone", AsyncMock(return_value={"n": 0, "f": 0})
                ),
                patch("bot.commands.db.fetchall", AsyncMock(return_value=[])),
                patch(
                    "bot.commands.gateway.resolve_provider",
                    AsyncMock(return_value=(None, None)),
                ),
            ):
                if command_name == "status_cmd":
                    asyncio.run(AshenCog.status_cmd.callback(cog, interaction))
                else:
                    asyncio.run(AshenCog.global_status_cmd.callback(cog, interaction))

            output = send.await_args.args[0]
            if command_name == "status_cmd":
                self.assertIn("I'm tired.", output, command_name)
                self.assertNotIn("Fan fact", output, command_name)
                self.assertNotIn("Random thought", output, command_name)
                self.assertNotIn("FACT", output, command_name)
                self.assertNotIn("THOUGHT", output, command_name)
            else:
                self.assertNotIn("I'm tired.", output, command_name)
                self.assertNotIn("Fan fact", output, command_name)
                self.assertNotIn("Random thought", output, command_name)
            self.assertTrue(send.await_args.kwargs["ephemeral"], command_name)

    def test_fan_facts_are_ashenai_specific_not_invented_external_claims(self):
        text = "\n".join(status_extras.FAN_FACTS)
        self.assertIn("AshenAI", text)
        self.assertIn("Gemini", text)  # repo-verified provider name
        self.assertNotIn("Claude", text)
        self.assertNotIn("GPT", text)

    def test_random_expressions_are_short_first_person_thought_only_lines(self):
        for expression in status_extras.RANDOM_STATUS_THOUGHTS:
            self.assertTrue(expression)
            self.assertLessEqual(len(expression), 80)
            self.assertTrue(expression.endswith("."), expression)
        self.assertIn("I'm tired.", status_extras.RANDOM_STATUS_THOUGHTS)
        self.assertNotIn("Fan fact", "\n".join(status_extras.RANDOM_STATUS_THOUGHTS))


if __name__ == "__main__":
    unittest.main()
