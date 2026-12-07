-- AshenAI OAuth Gateway — Cloudflare D1 schema migration
--
-- Applied to the `ashenai-oauth-credentials` D1 database (binding: DB_D1,
-- declared in wrangler.toml). This is a LOCAL artifact only; no deployment
-- has been performed and none may be performed without owner approval.

CREATE TABLE IF NOT EXISTS users (
  user_id INTEGER PRIMARY KEY,
  provider TEXT,
  model TEXT,
  personality TEXT NOT NULL DEFAULT 'friendly',
  custom_prompt TEXT,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS user_keys (
  user_id INTEGER NOT NULL,
  provider TEXT NOT NULL,
  ciphertext BLOB NOT NULL,
  nonce BLOB NOT NULL,
  key_version INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY (user_id, provider)
);

CREATE TABLE IF NOT EXISTS oauth_tickets (
  ticket_id TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  issued_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  consumed INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_oauth_tickets_expires ON oauth_tickets (expires_at);
