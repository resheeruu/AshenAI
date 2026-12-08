# AshenAI OAuth Gateway - Cloudflare Workers Deployment

## ⚠️ PRE‑DEPLOYMENT CHECKLIST

⚠️ **DO NOT deploy yet.** This is a preparation task. Wait for explicit approval before running any `wrangler deploy` commands.

⚠️ **DO NOT** modify production Wispbyte environment variables.

⚠️ **DO NOT** restart the live bot.

⚠️ **DO NOT** delete or bypass the OpenRouter OAuth setup flow.

---

## 1. Prerequisites

### Cloudflare Account

- A Cloudflare account with Workers access
- `npx wrangler` installed (`npm i -g wrangler` or `brew install wrangler`)

### Required Secrets (must be set via `wrangler secret put`)

```bash
npx wrangler secret put OAUTH_SECRET       # 32-byte random value
npx wrangler secret put OPENROUTER_OAUTH_REDIRECT_URI  # e.g., https://your-domain.com/callback
# Optional/unused: OpenRouter PKCE needs no client ID or client secret.
# npx wrangler secret put OPENROUTER_OAUTH_CLIENT_ID
# npx wrangler secret put OPENROUTER_OAUTH_CLIENT_SECRET
```

### Optional Secrets

```bash
npx wrangler secret put KV_NAMESPACE   # KV namespace binding
npx wrangler secret put DB_D1          # D1 database binding
```

---

## 2. Worker Deployment

### 2.1 Initialize the Worker

```bash
# From the AshenAI directory
npx wrangler init ashenai-oauth-gateway    # if starting fresh
# Or simply use the existing worker_gateway.ts

# Configure wrangler.toml with your values (see below)
```

### 2.2 Configure wrangler.toml

Edit `wrangler.toml` and fill in:

```toml
[env]
OAUTH_SECRET = "your-32-byte-random-secret"          # via `wrangler secret put`
OPENROUTER_OAUTH_CLIENT_ID = "your-client-id"        # via `wrangler secret put`
OPENROUTER_OAUTH_CLIENT_SECRET = "your-client-secret" # via `wrangler secret put`
OPENROUTER_OAUTH_REDIRECT_URI = "https://your-domain.com/callback"
OPENROUTER_OAUTH_SCOPE = "read write"
```

### 2.3 Apply secrets

```bash
npx wrangler secret put OAUTH_SECRET
npx wrangler secret put OPENROUTER_OAUTH_CLIENT_ID
npx wrangler secret put OPENROUTER_OAUTH_CLIENT_SECRET
npx wrangler secret put OPENROUTER_OAUTH_REDIRECT_URI
```

### 2.4 Deploy

```bash
npx wrangler deploy
```

After deployment, note the Workers URL, e.g.:
`https://ashenai-oauth-gateway.<your-subdomain>.workers.net`

---

## 3. Configuration Updates for AshenAI Bot

After gateway deployment, update your Wispbyte bot environment:

| Variable                       | Value                               | Description                              |
| ------------------------------ | ----------------------------------- | ---------------------------------------- |
| `OPENROUTER_OAUTH_GATEWAY_URL` | `https://<your-worker>.workers.net` | Public HTTPS URL for the gateway         |
| `OAUTH_SECRET`                 | (already set in Workers)            | Must match the secret used in the Worker |

The bot's `commands.py` and `config.py` already reference these variables. No code changes are needed beyond setting the env vars. The OpenRouter connection path now lives inside `/setup` (see section 4).

---

## 4. OAuth Flow (with Gateway)

### Automated Flow (Gateway Enabled)

| Step  | Action                                                                   | Detail                                                                                   |
| ----- | ------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------- |
| **1** | User picks **OpenRouter** in `/setup` and chooses **Connect with OAuth** | Bot calls `GET /oauth/start?userId=DISCORD_USER_ID`                                      |
| **2** | Gateway returns `state`, `codeVerifier`, `authUrl`                       | Bot shows "Sign in with OpenRouter" button linking to `authUrl`                          |
| **3** | User visits `authUrl`, authorizes at OpenRouter                          | OpenRouter redirects to `GET /oauth/callback?code=AUTH_CODE&state=STATE` (signed ticket) |
| **4** | Gateway receives callback, validates PKCE+state, exchanges code          | Credentials encrypted (AES-256-GCM) and stored in D1                                     |
| **5** | Bot's `load_setup()` sees personal OpenRouter provider                   | User can now chat using their personal account                                           |

### Manual Fallback (No Gateway / Gateway Offline)

| Step  | Action                                                              | Detail                                    |
| ----- | ------------------------------------------------------------------- | ----------------------------------------- |
| **1** | User picks **OpenRouter** in `/setup` and chooses **Paste API key** | Opens the private key modal (test → save) |
| **2** | User authorizes / supplies key                                      | Keys stored via the existing vault flow   |
| **3** | User chats via `/chat`                                              | Uses their personal OpenRouter key        |

---

## 4. Security Audit

### Threat Model & Mitigations

| Threat                                | Mitigation                                                                                                                    |
| ------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| **CSRF on OAuth state**               | State token HMAC-signed with `OAUTH_SECRET`, bound to Discord user ID, single-use (consumed after first exchange)             |
| **Replay attacks**                    | One-time consumption of OAuth session in KV; replayed callbacks return `400 "Invalid or expired state"`                       |
| **Token leakage in URLs**             | Authorization code exchanged server-side; only encrypted ciphertext stored in D1; never logged or exposed in Discord messages |
| **Cross-user credential access**      | AES-256-GCM AAD (user ID + provider) ensures each user's ciphertext decrypts only with their own key; KV sessions user-scoped |
| **Long-lived credentials in env**     | `OPENROUTER_OAUTH_CLIENT_ID/SECRET` stored in Cloudflare secrets (not plain-text in code); `OAUTH_SECRET` also in secrets     |
| **OAuth state prediction**            | 256-bit HMAC output; space of 2^256 possibilities; TTL 5 minutes further reduces window                                       |
| **Injection via callback parameters** | Strict parameter validation; unknown parameters cause `400` error; only `code` and `state` processed                          |

### Does NOT satisfy

- ❌ Long-lived OpenRouter credentials in Cloudflare public env vars — `OPENROUTER_OAUTH_CLIENT_SECRET` is used only for token exchange, never stored in Workers KV/D1 as plaintext
- ❌ Direct exposure of authorization codes — codes exchanged server-side, immediately consumed

---

## 5. Rollback Plan

| Step  | Action                                                                                                                                   |
| ----- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| **1** | `npx wrangler publish --compatible` to re-publish previous Worker version (if versioning enabled)                                        |
| **2** | If Worker fails to start: `npx wrangler publish` the prior deployed version                                                              |
| **3** | Re-enable OAuth if the bot ever loses it: users return to `/setup` → OpenRouter → **Connect with OAuth**; no recovery command to restore |
| **4** | Remove `OPENROUTER_OAUTH_GATEWAY_URL` from Wispbyte env if gateway was active                                                            |
| **5** | Verify global free AI still works: `OPENROUTER_API_KEY` + `OPENROUTER_FREE_ONLY = True` unchanged                                        |

---

## 6. Test Checklist (run before approval)

| #     | Test                                                            | Expected                                                                |
| ----- | --------------------------------------------------------------- | ----------------------------------------------------------------------- |
| **1** | `GET /oauth/start?userId=123456`                                | Returns `{state, codeVerifier, authUrl}` with 200                       |
| **2** | `GET /oauth/callback?code=XXXX&state=123456`                    | Successfully exchanges, encrypts, stores; returns `{status: "success"}` |
| **3** | `GET /oauth/callback?state=invalid`                             | Returns `400` with `{error: "Invalid or expired state"}`                |
| **4** | `GET /oauth/callback?code=XXXX&state=expired` (after 5 min TTL) | Returns `400` with `{error: "Invalid or expired state"}`                |
| **5** | Replay same callback twice                                      | Second attempt returns `400` (single-use session consumed)              |
| **6** | `GET /oauth/callback?code=invalid`                              | Returns `400` with token-exchange error                                 |
| **7** | Gateway downtime                                                | Users fall back to `/setup` → OpenRouter → **Paste API key**            |
| **8** | `GET /health`                                                   | Returns `{status: "ok", service: "ashenai-oauth-gateway"}`              |
| **9** | Global free AI (no OAuth)                                       | Unaffected; `OPENROUTER_API_KEY` + `OPENROUTER_FREE_ONLY` unchanged     |

---

## 7. What NOT to Do (Production Restrictions)

- ❌ **Do not** run `npx wrangler deploy` until explicitly approved
- ❌ **Do not** change Wispbyte environment variables (`OPENROUTER_API_KEY`, etc.)
- ❌ **Do not** restart the live bot during gateway setup
- ❌ **Do not** delete or bypass the OpenRouter OAuth setup flow in `/setup`
- ❌ **Do not** commit real secrets to Git; use `wrangler secret put` only
- ❌ **Do not** expose `OAUTH_SECRET` or `OPENROUTER_OAUTH_CLIENT_SECRET` in logs or public URLs

---

## 8. Quick Reference Commands

```bash
# Apply secrets to Cloudflare
npx wrangler secret put OAUTH_SECRET
npx wrangler secret put OPENROUTER_OAUTH_CLIENT_ID
npx wrangler secret put OPENROUTER_OAUTH_CLIENT_SECRET
npx wrangler secret put OPENROUTER_OAUTH_REDIRECT_URI

# Deploy (after approval)
npx wrangler deploy

# Check status
npx wrangler tail          # stream logs
npx wrangler routes      # list routes

# Verify bot integration
# Ensure these env vars are set on Wispbyte:
#   OPENROUTER_OAUTH_GATEWAY_URL=https://<worker-url>
#   OAUTH_SECRET=<same-value-as-above>
```
