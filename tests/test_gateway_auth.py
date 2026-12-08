"""Bot-side gateway authentication header tests."""

import unittest
from unittest.mock import patch

from bot import chat
from core import config


class GatewayAuthHeaderTests(unittest.TestCase):
    def test_no_header_when_secret_is_unset(self):
        with patch.object(config, "GATEWAY_AUTH_SECRET", ""):
            self.assertEqual(chat.gateway_headers(), {})

    def test_bearer_header_when_secret_is_set(self):
        with patch.object(config, "GATEWAY_AUTH_SECRET", "s3cr3t"):
            self.assertEqual(chat.gateway_headers(), {"Authorization": "Bearer s3cr3t"})
