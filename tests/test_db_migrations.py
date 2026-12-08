"""Regression: existing SQLite DBs must gain the request_source column on init."""

import asyncio
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from core import db


class UsageMigrationTests(unittest.TestCase):
    def test_init_adds_request_source_to_existing_usage_table(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "old.db")
            conn = sqlite3.connect(path)
            conn.execute(
                "CREATE TABLE usage(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, "
                "provider TEXT, model TEXT, input_tokens INTEGER, output_tokens INTEGER, "
                "status TEXT NOT NULL, latency_ms INTEGER, created_at INTEGER NOT NULL)"
            )
            conn.commit()
            conn.close()

            with patch.object(db.config, "DB_PATH", path):
                asyncio.run(db.init())
                try:
                    cols = [
                        r[1]
                        for r in db._conn.execute("PRAGMA table_info(usage)").fetchall()
                    ]
                    self.assertIn("request_source", cols)
                    self.assertIn("error_status", cols)
                    default = db._conn.execute(
                        "SELECT request_source FROM usage LIMIT 1"
                    ).fetchone()
                    self.assertIsNone(
                        default
                    )  # no rows; default applies to new inserts
                finally:
                    db.close()
