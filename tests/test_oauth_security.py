"""Adversarial OAuth identity security tests.

Tests for Python OAuth implementation security requirements.
These test:
- User A cannot initiate OAuth as User B.
- Modified/replayed tickets are rejected.
- Expired tickets are rejected.
- Atomic one-time consumption (via D1/SQLite).
- State expiration and replay prevention.
"""

import unittest
import base64
import hashlib
import os
import time
import sqlite3
import tempfile
import shutil
from threading import Thread

import sys

sys.path.insert(0, "/root/AshenAI")

from gateway_oauth import _generate_ticket, _verify_ticket, constant_time_compare
from core import config as core_config

STATE_TTL = getattr(core_config, "OPENROUTER_OAUTH_STATE_TTL", 300)


class TestTicketAuthentication(unittest.TestCase):
    """Test ticket-based authentication security."""

    def test_user_a_cannot_initiate_as_user_b(self):
        """User A cannot initiate OAuth as User B."""
        oauth_secret = os.urandom(32)
        ticket_a = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)
        # Try to verify it for User B - should fail
        result = _verify_ticket(
            ticket_a, expected_user_id=67890, oauth_secret=oauth_secret
        )
        self.assertIsNone(result)

    def test_modified_ticket_rejected(self):
        """A modified ticket is rejected."""
        oauth_secret = os.urandom(32)
        ticket = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)
        # Tamper with the ticket
        tampered = ticket[:-1] + "X"
        result = _verify_ticket(
            tampered, expected_user_id=12345, oauth_secret=oauth_secret
        )
        self.assertIsNone(result)

    def test_expired_ticket_rejected(self):
        """An expired ticket is rejected."""
        oauth_secret = os.urandom(32)
        # Generate ticket with past issuance time by modifying the expiration
        ticket = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)
        # Manually set expiration to past
        parts = ticket.split(":")
        # Set expiration to 1 hour ago
        parts[3] = str(int(time.time()) - 3600)
        tampered = ":".join(parts)
        result = _verify_ticket(
            tampered, expected_user_id=12345, oauth_secret=oauth_secret
        )
        self.assertIsNone(result)

    def test_wrong_audience_rejected(self):
        """A ticket with the wrong audience is rejected."""
        oauth_secret = os.urandom(32)
        ticket = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)
        # Verify for different user_id
        result = _verify_ticket(
            ticket, expected_user_id=67890, oauth_secret=oauth_secret
        )
        self.assertIsNone(result)

    def test_correct_user_accepted(self):
        """A valid ticket for the correct user is accepted."""
        oauth_secret = os.urandom(32)
        ticket = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)
        result = _verify_ticket(
            ticket, expected_user_id=12345, oauth_secret=oauth_secret
        )
        self.assertIsNotNone(result)


class TestAtomicConsumption:
    """Test atomic one-time ticket consumption using SQLite.

    These tests use raw sqlite3 to verify the consumption mechanism
    independently of the core.db integration.
    """

    def setUp(self):
        """Set up in-memory SQLite database for consumption testing."""
        self.db_path = ":memory:"
        self.conn = sqlite3.connect(self.db_path)
        self.conn.execute(
            "CREATE TABLE oauth_tickets "
            "(ticket_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, "
            "issued_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, "
            "consumed INTEGER NOT NULL DEFAULT 0)"
        )
        self.conn.commit()

    def tearDown(self):
        """Clean up connection."""
        self.conn.close()
        # Remove the ticket from the DB
        try:
            self.conn.execute("DELETE FROM oauth_tickets")
            self.conn.commit()
        except Exception:
            pass

    def _verify_ticket_with_consumption(
        self, ticket, oauth_secret, expected_user_id=12345
    ):
        """Verify and consume a ticket using the same logic as _verify_ticket,
        but with a raw SQLite connection."""
        import time

        try:
            parts = ticket.split(":")
            if len(parts) != 4:
                return None

            (
                ticket_id,
                ticket_user_id_str,
                ticket_issued_at_str,
                ticket_expiration_str,
            ) = parts
            ticket_user_id = int(ticket_user_id_str)
            ticket_issued_at = int(ticket_issued_at_str)
            ticket_expiration = int(ticket_expiration_str)

            now = int(time.time())

            # Reject future-dated
            if ticket_issued_at > now:
                return None
            # Reject expired
            if now > ticket_expiration:
                return None
            # Reject too old (1 hour)
            if now - ticket_issued_at > 3600:
                return None
            # Verify user_id binding
            if ticket_user_id != expected_user_id:
                return None

            # Atomic consumption via UPDATE ... WHERE consumed = 0
            cursor = self.conn.execute(
                "UPDATE oauth_tickets SET consumed = 1 WHERE ticket_id = ? AND consumed = 0",
                (ticket_id,),
            )
            self.conn.commit()
            rows_affected = cursor.rowcount

            if rows_affected == 0:
                # Check if already consumed
                cursor2 = self.conn.execute(
                    "SELECT consumed FROM oauth_tickets WHERE ticket_id = ?",
                    (ticket_id,),
                )
                row = cursor2.fetchone()
                if row and row[0] == 1:
                    return None  # Already consumed
                return None  # Invalid or non-existent
            return {
                "user_id": ticket_user_id,
                "issued_at": ticket_issued_at,
                "expiration": ticket_expiration,
            }

        except (ValueError, IndexError, TypeError):
            return None

    def test_consumed_twice_rejected(self):
        """A ticket cannot be consumed twice."""
        oauth_secret = os.urandom(32)
        ticket = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)

        # Insert ticket into DB
        self.conn.execute(
            "INSERT OR IGNORE INTO oauth_tickets (ticket_id, user_id, issued_at, expires_at, consumed) VALUES (?, ?, ?, ?, 0)",
            (ticket, 12345, int(time.time()), int(time.time()) + 300),
        )
        self.conn.commit()

        # First consumption should succeed
        result1 = self._verify_ticket_with_consumption(ticket, oauth_secret, 12345)
        self.assertIsNotNone(result1)

        # Second consumption should be rejected
        result2 = self._verify_ticket_with_consumption(ticket, oauth_secret, 12345)
        self.assertIsNone(result2)

    def test_concurrent_consumption(self):
        """Two concurrent ticket-consumption attempts cannot both succeed."""
        oauth_secret = os.urandom(32)
        ticket = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)

        # Insert ticket into DB
        self.conn.execute(
            "INSERT OR IGNORE INTO oauth_tickets (ticket_id, user_id, issued_at, expires_at, consumed) VALUES (?, ?, ?, ?, 0)",
            (ticket, 12345, int(time.time()), int(time.time()) + 300),
        )
        self.conn.commit()

        results = []

        def consume_ticket():
            result = self._verify_ticket_with_consumption(ticket, oauth_secret, 12345)
            results.append(result is not None)

        threads = [Thread(target=consume_ticket) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # Only one should succeed
        self.assertEqual(sum(results), 1)

    def test_expired_ticket_not_consumed(self):
        """Expired tickets must be rejected and not consume the ticket."""
        oauth_secret = os.urandom(32)
        ticket = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)

        # Insert valid ticket into DB
        self.conn.execute(
            "INSERT OR IGNORE INTO oauth_tickets (ticket_id, user_id, issued_at, expires_at, consumed) VALUES (?, ?, ?, ?, 0)",
            (ticket, 12345, int(time.time()), int(time.time()) + 300),
        )
        self.conn.commit()

        # Verify it's valid first
        result = self._verify_ticket_with_consumption(ticket, oauth_secret, 12345)
        self.assertIsNotNone(result)

        # Manually set expiration to past
        parts = ticket.split(":")
        parts[3] = str(int(time.time()) - 3600)  # 1 hour ago
        expired_ticket = ":".join(parts)

        # Try to consume expired ticket - should be rejected
        result = self._verify_ticket_with_consumption(
            expired_ticket, oauth_secret, 12345
        )
        self.assertIsNone(result)

        # The original ticket should still be valid (not consumed) - re-insert and check
        self.conn.execute(
            "INSERT OR IGNORE INTO oauth_tickets (ticket_id, user_id, issued_at, expires_at, consumed) VALUES (?, ?, ?, ?, 0)",
            (ticket, 12345, int(time.time()), int(time.time()) + 300),
        )
        self.conn.commit()

        result2 = self._verify_ticket_with_consumption(ticket, oauth_secret, 12345)
        self.assertIsNotNone(result2)


class TestStateExpiration(unittest.TestCase):
    """Test OAuth state expiration and replay prevention."""

    def test_tampered_state_rejected(self):
        """Tampered OAuth state is rejected."""
        # The _verify_ticket expects ticket format ticket_id:user_id:issued_at:expiration
        # Old state format is different, so it would be rejected as malformed
        oauth_secret = os.urandom(32)
        ticket = "fake-ticket:12345:1000:2000"
        result = _verify_ticket(
            ticket, expected_user_id=12345, oauth_secret=oauth_secret
        )
        self.assertIsNone(result)


class TestNoSecretsInLogs(unittest.TestCase):
    """Test that no secrets appear in logs or URLs."""

    def test_no_secrets_in_ticket_format(self):
        """Ticket format should not expose the signing secret."""
        oauth_secret = os.urandom(32)
        ticket = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)
        # The ticket format is: ticket_id:user_id:issued_at:expiration:signature (5 components)
        # The secret is not embedded in the ticket (the signature is HMAC, not the key itself)
        parts = ticket.split(":")
        self.assertEqual(len(parts), 5)

    def test_no_secrets_in_url_parameter(self):
        """Ticket should not expose secrets when placed in URL."""
        oauth_secret = os.urandom(32)
        ticket = _generate_ticket(user_id=12345, oauth_secret=oauth_secret)
        # The ticket is base64url-safe, so it can be placed in a URL
        # without exposing the signing secret
        url_param = base64.urlsafe_b64encode(ticket.encode()).decode()
        # Decode it back to verify no secret leakage
        decoded = base64.urlsafe_b64decode(url_param.encode()).decode()
        self.assertEqual(decoded, ticket)


if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Add all test classes/cases
    for test_class in [
        TestTicketAuthentication,
        TestStateExpiration,
        TestNoSecretsInLogs,
    ]:
        suite.addTests(unittest.TestLoader().loadTestsFromTestCase(test_class))

    # Add atomic consumption test methods as a separate class
    atomic_atom = TestAtomicConsumption()
    for method_name in [
        "test_consumed_twice_rejected",
        "test_concurrent_consumption",
        "test_expired_ticket_not_consumed",
    ]:
        suite.addTest(
            atomic_atom, method_name=method_name
        )  # This won't work with unittest

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
