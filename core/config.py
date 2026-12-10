"""All settings come from environment variables (.env). Nothing secret is hardcoded."""

import base64
import os

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")
MASTER_KEY_B64 = os.getenv("MASTER_KEY", "")
BIFROST_URL = os.getenv("BIFROST_URL", "").strip().rstrip("/")
DB_PATH = os.getenv("DB_PATH", "data/ashen.db")

DAILY_REQUEST_CAP = _int("DAILY_REQUEST_CAP", 50)
DAILY_TOKEN_CAP = _int("DAILY_TOKEN_CAP", 100000)
HISTORY_LIMIT = _int("HISTORY_LIMIT", 10)
REQUEST_TIMEOUT = _int("REQUEST_TIMEOUT", 60)
MAX_INPUT_CHARS = min(_int("MAX_INPUT_CHARS", 4000), 4000)
MAX_PARALLEL = max(1, _int("MAX_PARALLEL", 3))

# --- Starter allowance (DISABLED by default) ---
# Owner decision required before enabling: never pool free-tier provider keys for
# the public (see Public Launch Plan, Part A/B and tasks/plan.md).
STARTER_ENABLED = os.getenv("STARTER_ENABLED", "0") == "1"
STARTER_URL = os.getenv("STARTER_URL", "").strip().rstrip("/")
STARTER_KEY = os.getenv("STARTER_KEY", "")
STARTER_PER_USER_DAILY = _int("STARTER_PER_USER_DAILY", 10)
STARTER_GLOBAL_DAILY = _int("STARTER_GLOBAL_DAILY", 200)
STARTER_MODEL = os.getenv("STARTER_MODEL", "auto")
STARTER_HISTORY = _int("STARTER_HISTORY", 6)
STARTER_MAX_INPUT = _int("STARTER_MAX_INPUT", 1500)

# --- Local SmolLM2 (optional, lazy-loaded, see docs/localai.md) ---
# Runtime/model are provisioned outside requirements.txt (portable wheel +
# GGUF on the server); bot startup never imports llama_cpp.
LOCALAI_MODEL_PATH = os.getenv("LOCALAI_MODEL_PATH", "").strip()
LOCALAI_DISABLED = os.getenv("LOCALAI_DISABLED", "0") == "1"

DEV_GUILD_ID = _int("DEV_GUILD_ID", 0)
OWNER_ID = _int("OWNER_ID", 0)

# Global OpenRouter free provider configuration
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_DEFAULT_PROVIDER = "openrouter"
OPENROUTER_DEFAULT_MODEL = "openrouter/free"
OPENROUTER_FREE_ONLY = True

# --- OpenRouter OAuth PKCE Configuration ---
# For personal OpenRouter OAuth authentication (the /setup -> OpenRouter -> Connect with OAuth path)
# These are derived from environment, never hardcoded
# Optional/unused: OpenRouter PKCE needs no client ID or secret. Kept for compatibility.
OPENROUTER_OAUTH_CLIENT_ID = os.getenv("OPENROUTER_OAUTH_CLIENT_ID", "")
OPENROUTER_OAUTH_CLIENT_SECRET = os.getenv("OPENROUTER_OAUTH_CLIENT_SECRET", "")
OPENROUTER_OAUTH_REDIRECT_URI = os.getenv(
    "OPENROUTER_OAUTH_REDIRECT_URI", "http://localhost:8080/callback"
)
OPENROUTER_OAUTH_SCOPE = os.getenv("OPENROUTER_OAUTH_SCOPE", "read write")
OPENROUTER_OAUTH_STATE_TTL = _int("OPENROUTER_OAUTH_STATE_TTL", 300)  # seconds
OPENROUTER_OAUTH_VERIFIER_TTL = _int("OPENROUTER_OAUTH_VERIFIER_TTL", 600)

# OAuth Gateway configuration
OPENROUTER_OAUTH_GATEWAY_URL = os.getenv(
    "OPENROUTER_OAUTH_GATEWAY_URL", ""
)  # Public HTTPS URL for the OAuth callback gateway
# Separate secret for bot-to-Worker calls; must match the Worker's
# GATEWAY_AUTH_SECRET. Never exposed to Discord users.
GATEWAY_AUTH_SECRET = os.getenv("GATEWAY_AUTH_SECRET", "")

# OAuth storage in DB
OPENROUTER_OAUTH_USERS = "__openrouter_oauth_users__"  # internal reference

# Global free AI defaults (already above)

OPENROUTER_GLOBAL_REQUEST_CAP = _int("OPENROUTER_GLOBAL_REQUEST_CAP", 100)
OPENROUTER_GLOBAL_TOKEN_CAP = _int("OPENROUTER_GLOBAL_TOKEN_CAP", 50000)
OPENROUTER_GLOBAL_CONCURRENT = _int("OPENROUTER_GLOBAL_CONCURRENT", 10)


def master_key() -> bytes:
    try:
        raw = base64.b64decode(MASTER_KEY_B64) if MASTER_KEY_B64 else b""
    except Exception:
        raw = b""
    if len(raw) != 32:
        raise RuntimeError(
            "MASTER_KEY must be 32 random bytes, base64-encoded. "
            "Run: python scripts/gen_master_key.py and paste the result into .env"
        )
    return raw
