"""Distinct, secret-safe error messages for gateway and OAuth failures."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bot import chat
from core import gateway


class ProviderErrorMessages(unittest.TestCase):
    def test_503_explains_capacity_and_offers_model_switch(self):
        msg = gateway._explain(503, "gemini")
        self.assertIn("503", msg)
        self.assertIn("overloaded", msg.lower())
        self.assertIn("/model", msg)

    def test_502_and_504_are_gateway_unavailable(self):
        for status in (502, 504):
            msg = gateway._explain(status, "openrouter")
            self.assertIn("gateway", msg.lower())
            self.assertIn(str(status), msg)

    def test_oauth_key_errors_are_distinct_from_missing_key(self):
        self.assertIn("gateway", chat.oauth_key_error(401).lower())
        self.assertIn("owner", chat.oauth_key_error(500).lower())
        self.assertIsNone(chat.oauth_key_error(404))  # no key yet: fall back


class PrivateGatewayErrorTests(unittest.TestCase):
    def test_gateway_error_is_sent_ephemerally_and_placeholder_deleted(self):
        send = AsyncMock()
        thinking = SimpleNamespace(delete=AsyncMock(), edit=AsyncMock())

        asyncio.run(chat.report_gateway_error(send, thinking, "Model not found."))

        send.assert_awaited_once()
        self.assertEqual(send.await_args.args[0], "❌ Model not found.")
        self.assertTrue(send.await_args.kwargs["ephemeral"])
        thinking.delete.assert_awaited_once()
        thinking.edit.assert_not_awaited()

    def test_gateway_error_falls_back_to_editing_placeholder(self):
        send = AsyncMock(side_effect=RuntimeError("followup failed"))
        thinking = SimpleNamespace(delete=AsyncMock(), edit=AsyncMock())

        asyncio.run(chat.report_gateway_error(send, thinking, "Model not found."))

        thinking.edit.assert_awaited_once()
        self.assertIn("Model not found.", thinking.edit.await_args.kwargs["content"])
        thinking.delete.assert_not_awaited()

    def test_record_usage_stores_error_status(self):
        with patch.object(chat.db, "execute", AsyncMock()) as execute:
            asyncio.run(
                chat.record_usage(
                    42,
                    "gemini",
                    "gemini-2.0-flash-lite",
                    None,
                    "failed",
                    error_status=503,
                )
            )
        sql, params = execute.await_args.args
        self.assertIn("error_status", sql)
        self.assertEqual(params[-1], 503)
