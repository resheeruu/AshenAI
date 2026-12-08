"""TDD tests for wiring the (disabled-by-default) starter route into chat."""

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from bot import chat
from core import config, gateway, starter


class StarterWiringTests(unittest.TestCase):
    def test_disabled_starter_is_never_used(self):
        with patch.object(config, "STARTER_ENABLED", False):
            self.assertIsNone(asyncio.run(chat.maybe_starter_setup(42)))

    def test_enabled_starter_uses_operator_key_and_model(self):
        with (
            patch.object(config, "STARTER_ENABLED", True),
            patch.object(config, "STARTER_URL", "https://starter.internal"),
            patch.object(config, "STARTER_KEY", "op-key"),
            patch.object(config, "STARTER_MODEL", "auto"),
            patch.object(starter, "check", AsyncMock(return_value=None)),
        ):
            setup = asyncio.run(chat.maybe_starter_setup(42))
        self.assertEqual(setup["provider"], "starter")
        self.assertEqual(setup["model"], "auto")
        self.assertEqual(setup["key"], "op-key")

    def test_starter_gate_message_blocks_when_over_cap(self):
        with (
            patch.object(config, "STARTER_ENABLED", True),
            patch.object(config, "STARTER_URL", "https://starter.internal"),
            patch.object(config, "STARTER_KEY", "op-key"),
            patch.object(
                starter, "check", AsyncMock(return_value=("user_limit", "cap reached"))
            ),
        ):
            with self.assertRaises(chat.UserError) as ctx:
                asyncio.run(chat.maybe_starter_setup(42))
        self.assertIn("cap reached", str(ctx.exception))

    def test_gateway_targets_operator_backend_for_starter(self):
        with (
            patch.object(gateway.config, "STARTER_URL", "https://starter.internal"),
            patch.object(gateway.config, "STARTER_KEY", "op-key"),
        ):
            url, model, headers = gateway._openai_target(
                "starter", "auto", "user-key-must-not-be-used"
            )
        self.assertEqual(url, "https://starter.internal/v1/chat/completions")
        self.assertEqual(model, "auto")
        self.assertEqual(headers["Authorization"], "Bearer op-key")

    def test_starter_input_cap_and_history_limit(self):
        with self.assertRaises(chat.UserError):
            chat.check_starter_input({"starter": True}, "x" * 1501)
        chat.check_starter_input({"starter": True}, "x" * 100)
        chat.check_starter_input({}, "x" * 5000)  # BYOK unaffected
        self.assertEqual(chat.history_limit({"starter": True}), config.STARTER_HISTORY)
        self.assertEqual(chat.history_limit({}), config.HISTORY_LIMIT)

    def test_usage_records_starter_request_source(self):
        with patch.object(chat.db, "execute", AsyncMock()) as execute:
            asyncio.run(chat.record_usage(42, "starter", "auto", None, "success"))
        params = execute.call_args.args[1]
        self.assertEqual(params[7], "starter")
