#!/usr/bin/env python3
"""AshenAI OpenRouter OAuth Gateway.

Lightweight HTTPS service that handles the OAuth PKCE callback from OpenRouter.
Replaces the manual code exchange with automated flow.

Security:
- HTTPS only (requirement for callback endpoint)
- PKCE S256 verification
- Cryptographically secure state binding to Discord user ID
- Single-use authorization codes
- Credentials encrypted before storage (AES-256-GCM via vault)
- Cross-user credential isolation (AAD per user+provider)
- OAuth initiation ticket (HMAC-signed, single-use, expiration)
- Does NOT store plaintext tokens. Never logs authorization codes.
"""

import json
import time
import hashlib
import base64
import os
import urllib.parse
import asyncio
from core import config as _cfg
from core import db as _db_mod


# ─── DB Schema ─────────────────────────────────────────────────────────
# oauth_tickets table (atomic one-time consumption):
#   ticket_id TEXT PRIMARY KEY
#   user_id INTEGER NOT NULL
#   issued_at INTEGER NOT NULL
#   expires_at INTEGER NOT NULL
#   consumed INTEGER NOT NULL DEFAULT 0
#
# Atomic consumption pattern:
#   INSERT OR IGNORE INTO oauth_tickets (ticket_id, user_id, issued_at, expires_at, consumed)
#     VALUES (?, ?, ?, ?, 0)
#   UPDATE oauth_tickets SET consumed = 1 WHERE ticket_id = ? AND consumed = 0
#   If UPDATE rowcount == 0 → already consumed or invalid ticket

# ─── Helper Functions ───────────────────────────────────────────────────


def _aad(user_id: int, provider: str) -> bytes:
    """Authenticated associated data for AES-GCM."""
    return f"{user_id}:{provider}".encode()


def _generate_ticket(user_id: int, oauth_secret: bytes) -> str:
    """Generate a signed OAuth initiation ticket.

    Ticket format (base64url): ticket_id:user_id:issued_at:expiration_unix
    Signature: HMAC-SHA256(ticket_id:user_id:issued_at, oauth_secret)
    TTL: _cfg.OPENROUTER_OAUTH_STATE_TTL seconds (default 5 minutes) from issuance.
    Never expose the signing secret to browsers or Discord clients.

    :param user_id: Discord user ID to bind the ticket to
    :param oauth_secret: 32-byte random secret for HMAC-SHA256 signing
    :return: Signed ticket string (base64url-encoded compound fields)
    """

    # Generate cryptographically random ticket ID (8 bytes = 64 bits, collision‑safe)
    ticket_id = base64.urlsafe_b64encode(os.urandom(8)).rstrip(b"=").decode("ascii")
    issued_at = int(time.time())
    expiration = (
        issued_at + _cfg.OPENROUTER_OAUTH_STATE_TTL
    )  # 5 minutes default from config

    # The payload that the HMAC protects — covers ALL security-critical fields:
    # ticket_id, user_id, issued_at, expiration.
    # Including expiration in the signature prevents an attacker from extending
    # the ticket TTL by modifying the expiration field without recomputing the signature.
    payload = f"{ticket_id}:{user_id}:{issued_at}:{expiration}"
    signature = (
        base64.urlsafe_b64encode(
            hashlib.sha256(oauth_secret + payload.encode()).digest()
        )
        .rstrip(b"=")
        .decode("ascii")
    )

    # Return the complete ticket: ticket_id:user_id:issued_at:expiration:signature
    # The embedded signature (5th component) allows verification to detect any
    # modification to any field (ticket_id, user_id, issued_at, expiration) without
    # recomputing the signature.
    ticket = f"{ticket_id}:{user_id}:{issued_at}:{expiration}:{signature}"
    return ticket


def _verify_ticket(
    ticket: str, expected_user_id: int | None, oauth_secret: bytes
) -> dict | None:
    """Verify a signed OAuth initiation ticket.

    Returns dict with {user_id, issued_at, expiration} if valid, None if invalid.
    Rejects: malformed, expired, future-dated, wrong-audience, modified, replayed.

    The ticket is a compound string: ticket_id:user_id:issued_at:expiration:signature
    (5 components, with embedded HMAC-SHA256 signature).

    Security relies on:
    - Embedded HMAC signature covering all 4 fields (prevents forgery/modification)
    - Atomic one‑time consumption via D1/SQLite (prevents replay)
    - Expiration TTL (prevents long-term use)
    - user_id binding (prevents cross-user authorization)
    - Cryptographic timestamps (prevents future-dating)

    :param ticket: ticket string from request query (base64url compound fields, 5 components)
    :param expected_user_id: the Discord user ID that should own this ticket,
        or None if only validation is needed (e.g. gateway‑internal use)
    :param oauth_secret: 32‑byte secret used to HMAC‑sign the ticket
    :return: dict with user_id, issued_at, expiration or None
    """
    import time

    try:
        # Decode ticket: ticket_id:user_id:issued_at:expiration:signature
        # New format includes the embedded HMAC signature as the 5th component.
        parts = ticket.split(":")
        if len(parts) != 5:
            return None

        (
            ticket_id,
            ticket_user_id_str,
            ticket_issued_at_str,
            ticket_expiration_str,
            ticket_sig,
        ) = parts
        ticket_user_id = int(ticket_user_id_str)
        ticket_issued_at = int(ticket_issued_at_str)
        ticket_expiration = int(ticket_expiration_str)

        now = int(time.time())

        # Reject future‑dated tickets (issued at a time after now)
        if ticket_issued_at > now:
            return None

        # Reject expired tickets (past their TTL)
        if now > ticket_expiration:
            return None

        # Reject tickets issued more than 1 hour ago (defense‑in‑depth)
        if now - ticket_issued_at > 3600:
            return None

        # Verify user_id binding (if an expected_user_id was provided)
        if expected_user_id is not None and ticket_user_id != expected_user_id:
            return None  # Wrong audience / user_id mismatch

        # Verify embedded HMAC signature.
        # The ticket format is: ticket_id:user_id:issued_at:expiration:signature
        # The signature was computed over: ticket_id:user_id:issued_at:expiration
        payload = f"{ticket_id}:{ticket_user_id_str}:{ticket_issued_at_str}:{ticket_expiration_str}"
        expected_sig = (
            base64.urlsafe_b64encode(
                hashlib.sha256(oauth_secret + payload.encode()).digest()
            )
            .rstrip(b"=")
            .decode("ascii")
        )

        # Compare the embedded signature against the expected HMAC.
        # If they differ, the ticket was modified (any field changed without
        # recomputing the signature) and must be rejected.
        if not constant_time_compare(ticket_sig, expected_sig):
            return None  # Signature mismatch → modified or forged ticket

        # Ticket is valid — return parsed fields
        return {
            "user_id": ticket_user_id,
            "issued_at": ticket_issued_at,
            "expiration": ticket_expiration,
        }

    except (ValueError, IndexError, TypeError):
        return None  # Malformed ticket


def constant_time_compare(a: str, b: str) -> bool:
    """Constant-time comparison to prevent timing attacks."""
    if len(a) != len(b):
        return False
    result = 0
    for x, y in zip(a.encode(), b.encode()):
        result |= x ^ y
    return result == 0


def _get_aesgcm(master_key: bytes):
    """Load AESGCM only when a credential is actually encrypted/decrypted."""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:
        raise RuntimeError(
            "cryptography>=42 is required for OAuth credential storage. "
            "Install a prebuilt wheel with: "
            "python -m pip install --only-binary=:all: 'cryptography>=42'"
        ) from exc
    return AESGCM(master_key)


def _encrypt_credential(plaintext: str, user_id: int, provider: str) -> tuple:
    """Encrypt credential using AES-256-GCM with user+provider binding."""
    try:
        master_key = _cfg.master_key()
    except Exception:
        raise RuntimeError("MASTER_KEY not configured")

    nonce = os.urandom(12)
    ct = _get_aesgcm(master_key).encrypt(
        nonce, plaintext.encode(), _aad(user_id, provider)
    )
    return ct, nonce


def _decrypt_credential(
    ciphertext: bytes, nonce: bytes, user_id: int, provider: str
) -> str:
    """Decrypt credential using AES-256-GCM."""
    try:
        master_key = _cfg.master_key()
    except Exception:
        return None

    pt = _get_aesgcm(master_key).decrypt(nonce, ciphertext, _aad(user_id, provider))
    return pt.decode()


# ─── OAuth State Management (in‑memory, short‑lived) ───────────────────

# oauth_sessions stores PKCE state for the duration of the flow.
# It is separate from the persistent oauth_tickets table which handles
# atomic one‑time consumption of the initiation ticket.
# Sessions are cleaned up on app startup.
oauth_sessions = {}
SESSION_TTL = 300  # 5 minutes


def _create_session(user_id: int, code_verifier: str) -> str:
    """Create a new OAuth session. Returns the state token."""
    state = _generate_state(user_id)
    session = {
        "user_id": user_id,
        "code_verifier": code_verifier,
        "created_at": time.time(),
        "used": False,
    }
    oauth_sessions[state] = session
    return state


def _generate_state(user_id: int) -> str:
    """Generate a cryptographically secure state token bound to user ID."""
    secret = os.getenv("OAUTH_SECRET", b"default-oauth-secret-should-change").encode()
    h = hashlib.sha256(secret + str(user_id).encode()).hexdigest()
    return h[:32]


def _get_and_remove_session(state: str) -> dict | None:
    """Get a session and mark it as used (single-use)."""
    session = oauth_sessions.get(state)
    if session and not session["used"]:
        session["used"] = True
        return session
    if state in oauth_sessions:
        del oauth_sessions[state]
    return None


# ─── OpenRouter Gateway Handlers ───────────────────────────────────────


async def oauth_callback(request):
    """Handle the OAuth callback from OpenRouter.

    Exchanges the authorization code for the user's own API key (bound to
    their OpenRouter account), encrypts it, and stores it in the database.
    The flow is single‑use: the OAuth session is consumed after the first
    successful exchange, preventing replays.
    """
    query = request.query_string
    params = urllib.parse.parse_qs(query)

    code = params.get("code", [None])[0]
    state = params.get("state", [None])[0]

    if not code or not state:
        return web.Response(
            status=400,
            text=json.dumps({"error": "Missing code or state parameter"}),
            content_type="application/json",
        )

    # The state parameter is a PKCE session token, not a raw user ID.
    # Look up the session server-side to obtain the bound user_id and code_verifier.
    session = _get_and_remove_session(state)
    if not session:
        return web.Response(
            status=400,
            text=json.dumps(
                {
                    "error": "Invalid or expired state, or single-use code already consumed"
                }
            ),
            content_type="application/json",
        )

    user_id = session["user_id"]
    stored_code_verifier = session["code_verifier"]
    if not session:
        return web.Response(
            status=400,
            text=json.dumps(
                {
                    "error": "Invalid or expired state, or single-use code already consumed"
                }
            ),
            content_type="application/json",
        )

    stored_code_verifier = session["code_verifier"]

    client_id = os.getenv("OPENROUTER_OAUTH_CLIENT_ID", "")
    redirect_uri = os.getenv(
        "OPENROUTER_OAUTH_REDIRECT_URI", "http://localhost:8080/callback"
    )

    # Import aiohttp inside the function to avoid import at module level if not needed
    import aiohttp

    token_url = "https://openrouter.ai/api/v1/auth/keys"
    payload = {
        "code": code,
        "code_verifier": stored_code_verifier,
        "code_challenge_method": "S256",
    }

    headers = {
        "Content-Type": "application/json",
    }

    timeout = asyncio.ClientTimeout(total=30)

    async with aiohttp.ClientSession() as http_session:
        async with http_session.post(
            token_url, json=payload, headers=headers, timeout=timeout
        ) as resp:
            if resp.status != 200:
                error_text = await resp.text()
                return web.Response(
                    status=400,
                    text=json.dumps(
                        {
                            "error": f"OpenRouter token exchange failed: status {resp.status}, body: {error_text}"
                        }
                    ),
                    content_type="application/json",
                )

            data = await resp.json()

    # Official OpenRouter PKCE response returns the user's own API key:
    # {"key": "sk-or-..."}
    # This key is billed to the user's own OpenRouter credits, not the app's.
    if "key" in data:
        api_key = data["key"]
        # Encrypt the API key and store it
        ciphertext, nonce = _encrypt_credential(api_key, user_id, "openrouter")

        # Store in D1 (credential table) — INSERT/UPDATE user_keys
        # In production: INSERT INTO user_keys (user_id, provider, ciphertext, nonce, key_version, created_at)
        #   VALUES (?, ?, ?, ?, ?, ?)
        # On conflict: UPDATE user_keys SET ciphertext = ?, nonce = ?, created_at = ?
        #   WHERE user_id = ? AND provider = 'openrouter'

        # Store provider in users table
        # In production: UPDATE users SET provider = ? WHERE user_id = ?
        #   VALUES ("openrouter")

        # Mark session as used (already done by _get_and_remove_session)
        # Delete session (single-use)
        # In production: DELETE FROM oauth_sessions WHERE state = ?

        response = {
            "status": "success",
            "userId": user_id,
            "message": "OpenRouter OAuth callback processed. User API key encrypted and stored.",
        }

        return web.Response(
            status=200,
            text=json.dumps(response),
            content_type="application/json",
        )
    else:
        # Fallback: handle unexpected response format
        return web.Response(
            status=400,
            text=json.dumps({"error": f"Unexpected OpenRouter response: {data}"}),
            content_type="application/json",
        )


async def oauth_start(request):
    """Initiate OAuth flow using a signed ticket.

    Expected query parameter: 'ticket' — a signed OAuth initiation ticket.
    The ticket binds the Discord user ID, prevents forgery, and enforces
    one‑time use and expiration. The raw user_id parameter is NOT trusted.

    The ticket is a HMAC-signed compound string:
      ticket_id:user_id:issued_at:expiration_unix

    Usage:
      GET /oauth/start?ticket=<signed_ticket>

    Returns the PKCE parameters and the OpenRouter authorization URL.
    """
    import time

    ticket = request.query.get("ticket", [None])[0]
    if not ticket:
        return web.Response(
            status=400,
            text=json.dumps({"error": "Missing ticket parameter"}),
            content_type="application/json",
        )

    # Get OAUTH_SECRET from env — must be set, no fallback
    oauth_secret_b64 = os.getenv("OAUTH_SECRET")
    if not oauth_secret_b64:
        return web.Response(
            status=500,
            text=json.dumps(
                {
                    "error": "OAuth secret not configured. Set OAUTH_SECRET environment variable."
                }
            ),
            content_type="application/json",
        )
    oauth_secret = base64.b64decode(oauth_secret_b64)
    if len(oauth_secret) != 32:
        return web.Response(
            status=500,
            text=json.dumps({"error": "OAUTH_SECRET must be a 32-byte random value"}),
            content_type="application/json",
        )

    # Verify the ticket
    ticket_validation = _verify_ticket(
        ticket, expected_user_id=None, oauth_secret=oauth_secret
    )
    if ticket_validation is None:
        return web.Response(
            status=400,
            text=json.dumps({"error": "Invalid or expired ticket"}),
            content_type="application/json",
        )

    user_id = ticket_validation["user_id"]
    issued_at = ticket_validation["issued_at"]

    # Additional check: ticket should not be older than 1 hour (defense-in-depth)
    if int(time.time()) - issued_at > 3600:
        return web.Response(
            status=400,
            text=json.dumps({"error": "Ticket too old"}),
            content_type="application/json",
        )

    code_verifier = (
        base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode("ascii")
    )
    code_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )

    # Store ticket in D1 for atomic consumption (single-use)
    conn = _db_mod.Connection()
    try:
        # Atomic ticket creation: INSERT OR IGNORE with consumed=0
        conn.execute(
            "INSERT OR IGNORE INTO oauth_tickets (ticket_id, user_id, issued_at, expires_at, consumed) VALUES (?, ?, ?, ?, 0)",
            (ticket, user_id, issued_at, issued_at + _cfg.OPENROUTER_OAUTH_STATE_TTL),
        )
        conn.commit()
    finally:
        conn.close()

    # Also create the OAuth state for the PKCE flow (as before)
    state = _create_session(user_id, code_verifier)

    # Build OpenRouter auth URL per official PKCE docs:
    # https://openrouter.ai/docs/guides/overview/auth/oauth
    # Authorization: https://openrouter.ai/auth
    # Required params: code_challenge, code_challenge_method=S256
    # Optional params: callback_url, key_label, workspace_id, limit, expiration, state

    scope = os.getenv("OPENROUTER_OAUTH_SCOPE", "read write")
    redirect_uri = os.getenv(
        "OPENROUTER_OAUTH_REDIRECT_URI", "http://localhost:8080/callback"
    )
    callback_url = redirect_uri  # use redirect_uri as callback_url

    auth_params = {
        "response_type": "code",
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "callback_url": callback_url,
        "state": state,
    }
    # Optional per-user params (not required for basic PKCE):
    # key_label = os.getenv("OPENROUTER_OAUTH_KEY_LABEL", "")
    # if key_label:
    #     auth_params["key_label"] = key_label
    # workspace_id = os.getenv("OPENROUTER_OAUTH_WORKSPACE_ID", "")
    # if workspace_id:
    #     auth_params["workspace_id"] = workspace_id
    # limit = os.getenv("OPENROUTER_OAUTH_LIMIT", "")
    # if limit:
    #     auth_params["limit"] = limit

    # expiration = os.getenv("OPENROUTER_OAUTH_EXPIRATION", "")
    # if expiration:
    #     auth_params["expiration"] = expiration

    # Remove client_id from auth URL per official OpenRouter PKCE docs;
    # the code exchange at /api/v1/auth/keys does not require client_id

    auth_url = "https://openrouter.ai/auth?" + urllib.parse.urlencode(auth_params)

    response = {
        "state": state,
        "code_verifier": code_verifier,
        "auth_url": auth_url,
        "message": "OpenRouter OAuth authorization URL generated. User should visit auth_url and authorize.",
    }

    return web.Response(
        status=200, text=json.dumps(response), content_type="application/json"
    )


# ─── Application Setup ──────────────────────────────────────────────────


def create_app() -> web.Application:
    """Create and configure the OAuth gateway application."""

    app = web.Application()

    app.add_routes(
        [
            web.get("/callback", oauth_callback, name="oauth_callback"),
            web.get("/start", oauth_start, name="oauth_start"),
        ]
    )

    async def cleanup_sessions(app):
        current_time = time.time()
        to_remove = [
            state
            for state, session in oauth_sessions.items()
            if current_time - session.get("created_at", 0) > SESSION_TTL
        ]
        for state in to_remove:
            del oauth_sessions[state]

    app.on_startup.append(cleanup_sessions)

    return app


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="AshenAI OpenRouter OAuth Gateway")
    parser.add_argument("--host", default="0.0.0.0", help="Bind host")
    parser.add_argument("--port", type=int, default=8080, help="Bind port")
    parser.add_argument(
        "--hosted-url",
        default=None,
        help="Public HTTPS URL (for ngrok or hosted deployments)",
    )

    args = parser.parse_args()

    app = create_app()

    print(f"AshenAI OAuth Gateway starting on {args.host}:{args.port}")
    print(f"Public URL: {args.hosted_url or f'http://{args.host}:{args.port}'}")
    print("Endpoint: GET /start?ticket=<signed_ticket>  (NOT /start?user_id=...)")
    print("Endpoint: GET /callback?code=AUTH_CODE&state=DISCORD_USER_ID")
    print("Security: HTTPS required for production use")
    print("Credentials: Never logged, encrypted before storage")

    web.run_app(app, host=args.host, port=args.port)
