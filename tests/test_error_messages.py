"""Distinct, secret-safe error messages for gateway and OAuth failures."""

import unittest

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
