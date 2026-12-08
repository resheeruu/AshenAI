"""Tiny async wrapper around one SQLite connection (low RAM, one file, easy backup)."""

import asyncio
import os
import sqlite3

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  user_id INTEGER PRIMARY KEY,
  provider TEXT,
  model TEXT,
  personality TEXT NOT NULL DEFAULT 'friendly',
  custom_prompt TEXT,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS user_keys(
  user_id INTEGER NOT NULL,
  provider TEXT NOT NULL,
  ciphertext BLOB NOT NULL,
  nonce BLOB NOT NULL,
  key_version INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY(user_id, provider)
);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  scope TEXT NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages ON messages(user_id, scope, id);
CREATE TABLE IF NOT EXISTS usage(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  provider TEXT,
  model TEXT,
  input_tokens INTEGER,
  output_tokens INTEGER,
  status TEXT NOT NULL,
  latency_ms INTEGER,
request_source TEXT NOT NULL DEFAULT "personal",
  error_status INTEGER,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage ON usage(user_id, created_at);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events ON events(name, created_at);
CREATE TABLE IF NOT EXISTS characters(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_id INTEGER NOT NULL,
  name TEXT NOT NULL COLLATE NOCASE,
  prompt TEXT NOT NULL,
  avatar_url TEXT,
  UNIQUE(owner_id, name)
);
CREATE TABLE IF NOT EXISTS guild_settings(
  guild_id INTEGER PRIMARY KEY,
  allowed_channel_id INTEGER,
  keyguard INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS favorite_models(
  user_id INTEGER NOT NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  PRIMARY KEY(user_id, provider, model)
);
CREATE TABLE IF NOT EXISTS ratings(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  provider TEXT,
  model TEXT,
  rating INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  text TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS notes( id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, text TEXT NOT NULL, created_at INTEGER NOT NULL );
CREATE TABLE IF NOT EXISTS answer_meta(
  message_id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL,
  provider TEXT,
  model TEXT,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_answer_meta ON answer_meta(user_id, created_at);
CREATE TABLE IF NOT EXISTS shared_characters(
  code TEXT PRIMARY KEY,
  owner_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  prompt TEXT NOT NULL,
  avatar_url TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  installs INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS character_reports(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL,
  reporter_id INTEGER NOT NULL,
  reason TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS guild_lore(
  guild_id INTEGER PRIMARY KEY,
  text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS channel_personas(
  channel_id INTEGER PRIMARY KEY,
  text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS arena_votes(
  round_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  choice TEXT NOT NULL,
  PRIMARY KEY(round_id, user_id)
);
CREATE TABLE IF NOT EXISTS arena_rounds(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  guild_id INTEGER NOT NULL,
  channel_id INTEGER NOT NULL,
  question TEXT NOT NULL,
  a_provider TEXT, a_model TEXT, a_text TEXT,
  b_provider TEXT, b_model TEXT, b_text TEXT,
  started_by INTEGER NOT NULL,
  votes_needed INTEGER NOT NULL DEFAULT 3,
  revealed INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS arena_scores(
  guild_id INTEGER NOT NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  wins INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(guild_id, provider, model)
);
CREATE TABLE IF NOT EXISTS scores(
  guild_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  game TEXT NOT NULL,
  points INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(guild_id, user_id, game)
);
CREATE TABLE IF NOT EXISTS games(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel_id INTEGER NOT NULL,
  type TEXT NOT NULL,
  state_json TEXT NOT NULL,
  started_by INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS user_personalities(
  user_id INTEGER NOT NULL,
  name TEXT NOT NULL COLLATE NOCASE,
  personality TEXT,
  custom_prompt TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY(user_id, name)
);
CREATE TABLE IF NOT EXISTS meta(
  key TEXT PRIMARY KEY,
  value TEXT
);
"""

_conn: sqlite3.Connection | None = None
_lock = asyncio.Lock()


def _add_column(table: str, column: str, ddl: str) -> None:
    """SQLite cannot add a column twice; guard every migration (guide 12.11)."""
    cols = [r["name"] for r in _conn.execute(f"PRAGMA table_info({table})")]
    if column not in cols:
        _conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


async def init() -> None:
    global _conn
    folder = os.path.dirname(config.DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    _conn.row_factory = sqlite3.Row
    _conn.execute("PRAGMA journal_mode=WAL")
    _conn.execute("PRAGMA foreign_keys=ON")
    _conn.executescript(SCHEMA)
    # Release 0.2+ migrations. Each runs only if the column is missing.
    _add_column("guild_settings", "auto_thread", "INTEGER NOT NULL DEFAULT 0")
    _add_column("guild_settings", "qotd_channel_id", "INTEGER")
    _add_column("guild_settings", "qotd_index", "INTEGER NOT NULL DEFAULT 0")
    _add_column("guild_settings", "catchup_enabled", "INTEGER NOT NULL DEFAULT 0")
    _add_column("users", "starter_consent", "INTEGER NOT NULL DEFAULT 0")
    _add_column("users", "retention_days", "INTEGER NOT NULL DEFAULT 30")
    _add_column("users", "monthly_token_budget", "INTEGER")
    _add_column("users", "use_notes", "TEXT")
    _add_column("users", "reply_length", "TEXT")
    _add_column("users", "personality_custom", "INTEGER NOT NULL DEFAULT 0")
    _add_column("users", "reply_language", "TEXT")
    _add_column("guild_settings", "default_personality", "TEXT")
    _add_column("usage", "guild_id", "INTEGER")
    _add_column("usage", "request_source", "TEXT NOT NULL DEFAULT 'personal'")
    _add_column("usage", "error_status", "INTEGER")
    _add_column("user_keys", "last_used", "INTEGER")
    _add_column("user_keys", "last_error", "TEXT")
    _conn.commit()


def close() -> None:
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def _run(sql: str, params: tuple):
    cur = _conn.execute(sql, params)
    _conn.commit()
    return cur.rowcount


def _run_id(sql: str, params: tuple) -> int:
    cur = _conn.execute(sql, params)
    _conn.commit()
    return cur.lastrowid


def _one(sql: str, params: tuple):
    return _conn.execute(sql, params).fetchone()


def _all(sql: str, params: tuple):
    return _conn.execute(sql, params).fetchall()


async def execute(sql: str, params: tuple = ()) -> int:
    async with _lock:
        return await asyncio.to_thread(_run, sql, params)


async def insert_id(sql: str, params: tuple = ()) -> int:
    """Run an INSERT and return the new row's INTEGER PRIMARY KEY."""
    async with _lock:
        return await asyncio.to_thread(_run_id, sql, params)


async def fetchone(sql: str, params: tuple = ()):
    async with _lock:
        return await asyncio.to_thread(_one, sql, params)


async def fetchall(sql: str, params: tuple = ()):
    async with _lock:
        return await asyncio.to_thread(_all, sql, params)
