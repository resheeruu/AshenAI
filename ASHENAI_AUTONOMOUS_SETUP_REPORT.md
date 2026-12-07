# AshenAI — Autonomous OAuth Infrastructure Setup Report

**Date:** 2026-12-07
**Scope:** Phases 1–4.9 (local-only verification, configuration, and readiness assessment)
**Authority granted:** Inspect, verify, prepare local config, run tests, report.
**Authority NOT granted / NOT exercised:** No `wrangler deploy`, no `wrangler secret put`, no production migrations, no bot restart, no modification of production secrets.

---

## 1. Executive Summary & Verdict

|                                        |                                                              |
| -------------------------------------- | ------------------------------------------------------------ |
| **Test suite**                         | ✅ **140 / 140 passing** (independently re-run this session) |
| **Production modifications**           | ✅ **Zero** — verified via `git status`                      |
| **Cloudflare secrets configured**      | ❌ 4 required values empty                                   |
| **OAuth flow wired into the bot**      | ❌ **Not wired**                                             |
| **TypeScript Worker compiles**         | ❌ **No — hard syntax/type errors**                          |
| **Cross-runtime ticket compatibility** | ❌ **Broken** (Python ≠ TypeScript format)                   |
| **DEPLOYMENT READINESS**               | 🔴 **BLOCKED — DO NOT DEPLOY**                               |

> **The 140/140 green suite does not indicate deploy readiness.**
> Every OAuth test exercises `gateway_oauth.py` only. The Cloudflare Worker
> (`worker_gateway.ts`) — the component that would actually run in production —
> has **zero test coverage**, does not compile, and contains cryptographic and
> protocol defects detailed in §7.

---

## 2. Verification Method

Findings below were re-derived from source in this session, not carried over
from prior summaries. Where a prior claim could not be reproduced, it is marked
**❌ contradicted** in §8.

Commands used: `python3 -m unittest discover -s tests -v`, `git status`,
`git log`, direct source inspection of `main.py`, `bot/`, `core/`,
`gateway_oauth.py`, `worker_gateway.ts`, `wrangler.toml`, `.env`,
`DEPLOYMENT_INSTRUCTIONS.md`.

---

## 3. Test Results — 140 / 140 PASSING

```
Ran 140 tests in 4.556s
OK
```

| Suite                          |   Tests | Result    | Covers                                               |
| ------------------------------ | ------: | --------- | ---------------------------------------------------- |
| `tests/test_core.py`           |      57 | ✅ OK     | config, db, limits, models, toolbox, trivia, qotd    |
| `tests/test_release03.py`      |      30 | ✅ OK     | qotd timing, toolbox, trivia parsing                 |
| `tests/test_oauth_protocol.py` |      24 | ✅ OK     | OAuth protocol, PKCE, replay, D1 pattern             |
| `tests/test_wiring.py`         |      10 | ✅ OK     | extension loading, modals, commands register         |
| `tests/test_discord_emoji.py`  |      11 | ✅ OK     | emoji rendering                                      |
| `tests/test_oauth_security.py` |       8 | ✅ OK     | adversarial: forgery, replay, expiry, atomic consume |
| **Total**                      | **140** | **✅ OK** |                                                      |

**Coverage gap:** all 32 OAuth tests import `gateway_oauth` (Python).
No test imports or exercises `worker_gateway.ts`. There is no TypeScript test
harness in the repository (`package.json` and `tsconfig.json` are absent).

---

## 4. Repository Inventory

### 4.1 Modified / untracked (working tree)

```
 M gateway_oauth.py          # Phase 4.x ticket + HMAC changes
 M worker_gateway.ts         # Phase 4.x ticket + D1 changes
?? PHASE_4.7_AUDIT_REPORT.md
?? PHASE_4.8_SECURITY_AUDIT_REPORT.md
?? PHASE_4.9_PRODUCTION_PREFLIGHT_REPORT.md
?? gateway_oauth.py.bak      # pre-change backup
?? worker_gateway.ts.bak     # pre-change backup
?? tests/test_oauth_security.py
```

Latest commit: `97797cd Phase 4.3: OAuth protocol correction, identity
verification fix, encryption compatibility audit, D1 authorization review,
24 new protocol tests`

**No commit has been made for Phase 4.4–4.9 work.** The working tree is uncommitted.

### 4.2 Key files

| File                         | Lines | Role                                    | Status                                                      |
| ---------------------------- | ----: | --------------------------------------- | ----------------------------------------------------------- |
| `main.py`                    |   316 | Bot entry point                         | Loads `bot/` extensions; **no OAuth references**            |
| `gateway_oauth.py`           |   575 | Python OAuth gateway (tickets, AES-GCM) | ✅ Correct crypto; ⚠️ **orphaned — imported only by tests** |
| `worker_gateway.ts`          |   631 | Cloudflare Worker gateway               | 🔴 **Does not compile; critical defects (§7)**              |
| `bot/commands.py`            |     — | `/connect-openrouter`                   | 🔴 **Bypasses gateway entirely (§7.4)**                     |
| `core/config.py`             |     — | OAuth config                            | ✅ Reads from env, no hardcoded secrets                     |
| `wrangler.toml`              |     — | Worker config                           | ⚠️ Bindings OK, secrets empty                               |
| `DEPLOYMENT_INSTRUCTIONS.md` |     — | Deploy runbook                          | ⚠️ Documents a flow the bot does not implement              |

---

## 5. Local Secrets Inventory

### 5.1 `.env` (Python bot — local only)

| Key                              | Status                                                   |
| -------------------------------- | -------------------------------------------------------- |
| `MASTER_KEY`                     | ✅ Present (32 bytes, base64)                            |
| `DISCORD_TOKEN`                  | ✅ Present                                               |
| `BIFROST_URL`                    | ✅ Empty = direct mode (intended)                        |
| `DB_PATH`                        | ✅ Present                                               |
| `OPENROUTER_OAUTH_CLIENT_ID`     | ❌ Absent                                                |
| `OPENROUTER_OAUTH_CLIENT_SECRET` | ❌ Absent                                                |
| `OPENROUTER_OAUTH_REDIRECT_URI`  | ❌ Absent (defaults to `http://localhost:8080/callback`) |
| `OPENROUTER_OAUTH_GATEWAY_URL`   | ❌ Absent (defaults to `""`)                             |

`core/config.py:61` `master_key()` correctly fails closed if the key is not
exactly 32 bytes. ✅

### 5.2 `wrangler.toml` `[env]` (Cloudflare Worker)

| Key                              | Value             | Required             | Status       |
| -------------------------------- | ----------------- | -------------------- | ------------ |
| `OPENROUTER_OAUTH_CLIENT_ID`     | `""`              | Yes                  | ❌ **Empty** |
| `OPENROUTER_OAUTH_CLIENT_SECRET` | `""`              | Yes                  | ❌ **Empty** |
| `OPENROUTER_OAUTH_REDIRECT_URI`  | `""`              | Yes                  | ❌ **Empty** |
| `OAUTH_SECRET`                   | `""`              | Yes (32-byte random) | ❌ **Empty** |
| `OPENROUTER_OAUTH_SCOPE`         | `"read write"`    | Yes                  | ✅ Set       |
| `OPENROUTER_OAUTH_STATE_TTL`     | _(absent)_        | Optional             | ⚠️ Not set   |
| `OPENROUTER_OAUTH_GATEWAY_URL`   | _(commented out)_ | Yes, post-deploy     | ⚠️ Deferred  |

---

## 6. Cloudflare Configuration Status

| Item                                                             | Status                                                    |
| ---------------------------------------------------------------- | --------------------------------------------------------- |
| Worker name `ashenai-oauth-gateway`                              | ✅                                                        |
| Compatibility flags `["nodejs", "es2020"]`                       | ✅                                                        |
| KV binding `KV_NAMESPACE` → `oauth-sessions`                     | ✅ Declared                                               |
| D1 binding `DB_D1` → `ashenai-oauth-credentials` / `credentials` | ✅ Declared                                               |
| KV namespace actually created in account                         | ⚠️ Not verified (would require `wrangler` account access) |
| D1 database actually created in account                          | ⚠️ Not verified                                           |
| D1 `oauth_tickets` / `user_keys` schema migration                | ❌ **No `.sql` migration file exists in repo**            |
| Secrets provisioned                                              | ❌ 4 required empty                                       |
| Deployment performed                                             | ✅ **None (correct — not authorized)**                    |

**Note:** `find . -name "*.sql"` returned no schema migrations. The D1 tables
referenced by `worker_gateway.ts` (`oauth_tickets`, `user_keys`) have no
creation script in the repository.

---

## 7. 🔴 CRITICAL FINDINGS (blocking)

### 7.1 `worker_gateway.ts` does not compile — 4 hard errors

| #   | Location                                  | Error                                                                                                                      | Class                    |
| --- | ----------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- | ------------------------ |
| F1  | `worker_gateway.ts:205` vs `:255,256,263` | `verifyOAuthState` is declared `function` (not `async`) but contains `await`                                               | **SyntaxError**          |
| F2  | `worker_gateway.ts:431` and `:434`        | `const userId` declared twice in the same block scope                                                                      | **TS2451 redeclaration** |
| F3  | `worker_gateway.ts:169,176`               | `env?.KV_NAMESPACE` / `env?.DB_D1` referenced at module top level, where `env` is not in scope (it is a `fetch` parameter) | **TS2304**               |
| F4  | `worker_gateway.ts:255-256,263`           | `d1Database` is typed `string \| undefined`, but `.execute()` is called on it                                              | **TS2339/TS2531**        |

These are language-level errors, not style issues. The Worker cannot be built
as written. No TypeScript compiler was available in this environment
(`tsc` absent; `npx typescript` could not resolve), so this was confirmed by
direct source inspection rather than a compiler run — but each error is
unambiguous.

### 7.2 🔴 Signature algorithm is NOT HMAC-SHA256 (forged tickets accepted)

Despite comments at `worker_gateway.ts:180,187,229-231` explicitly claiming
"HMAC-SHA256", both generation and verification implement a **32-bit rolling
hash**:

```ts
// worker_gateway.ts:188-192  (generateOAuthState)
let hash = 0;
for (let i = 0; i < message.length; i++) {
  hash = ((hash << 5) - hash + message.charCodeAt(i)) | 0;
}
const signature = hash.toString(16).padStart(64, "0"); // <-- looks like SHA-256
```

```ts
// worker_gateway.ts:234-238  (verifyOAuthState) — identical weak hash
```

Consequences:

- **`oauthSecret` is never used in verification.** `verifyOAuthState(ticket,
oauthSecret)` accepts the secret as a parameter and ignores it. The secret has
  **zero effect** on whether a ticket validates.
- The signature space is **2³²**, brute-forceable in milliseconds.
- `.padStart(64, "0")` decorates a 32-bit hash to _resemble_ a SHA-256 digest,
  which makes the defect easy to miss in review.

Compare `gateway_oauth.py:78-84`, which computes a genuine keyed digest over all
four fields. **The Python implementation is correct; the TypeScript one is not.**

### 7.3 🔴 Cross-runtime ticket compatibility is broken

| Property              | Python `_generate_ticket` (`:53-91`)                   | TypeScript `generateOAuthState` (`:182-199`)                              |
| --------------------- | ------------------------------------------------------ | ------------------------------------------------------------------------- |
| Fields                | `ticket_id:user_id:issued_at:expiration:signature` (5) | `{userId, issuedAt, signature}` — **no `ticket_id`, no `expiration`** (3) |
| Encoding              | Plain compound string                                  | Consumer applies `atob()` (`:212`)                                        |
| Digest                | Real SHA-256 keyed digest                              | 32-bit rolling hash                                                       |
| Secret used at verify | ✅ Yes                                                 | ❌ **No**                                                                 |

Additional internal breakages:

- `oauthStart` sends **only `state.signature`** as the OAuth `state`
  (`worker_gateway.ts:563`) and returns only `state.signature` (`:573`), but
  `verifyOAuthState` expects a base64 string that splits into exactly 5 parts
  (`:212-214`). A bare hex signature cannot satisfy this → **every legitimate
  callback is rejected**.
- Python tickets are not base64-wrapped, so a Python-issued ticket would fail
  the TypeScript `atob()` parse even if the field counts matched.
- Python's own docstring claims "base64url" (`:56`) while the code returns a
  plain string (`:90`) — the documentation and implementation disagree.

**Conclusion: the "cross-runtime compatibility confirmed" claim is false.**

### 7.4 🔴 The bot never calls either gateway

`grep` across `main.py`, `bot/*.py`, `core/*.py` shows **no import of
`gateway_oauth` and no reference to `worker_gateway`**. The only importer of
`gateway_oauth` is `tests/test_oauth_security.py:26`.

The live path is `bot/commands.py:1211` `/connect-openrouter`, which:

| #   | Line         | Problem                                                                                                                                                                                  |
| --- | ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| F5  | `:1239`      | `"state": str(interaction.user.id)` — **raw Discord user ID used as OAuth state**, not a signed ticket. This is precisely the identity-spoofing vector Phase 4.x was meant to eliminate. |
| F6  | `:1243`      | `auth_url = "https://openrouter.ai/api/v1/authorize?"` — **the old endpoint**. Phase 4.3 corrected this to `https://openrouter.ai/auth`; the correction was never applied to the bot.    |
| F7  | `:1235,1237` | Sends `client_id` and `redirect_uri` as query params, which Phase 4.3 concluded are _not_ part of the official flow.                                                                     |
| F8  | `:1213`      | Reads `config.OPENROUTER_OAUTH_CLIENT_ID` — empty in `.env`, so the generated URL has an empty `client_id`.                                                                              |
| F9  | —            | Never calls `/oauth/start`, never obtains a gateway `state`, never persists a gateway session.                                                                                           |

`DEPLOYMENT_INSTRUCTIONS.md:97-104` documents a gateway-enabled flow
("Bot calls `GET /oauth/start?userId=DISCORD_USER_ID`") that **the code does not
implement**. It also specifies the query parameter as `userId`, whereas
`oauthStart` reads `ticket` (`worker_gateway.ts:517`) — a further mismatch.

### 7.5 🔴 D1 atomic consumption is applied at the wrong lifecycle point

`verifyOAuthState` performs `INSERT OR IGNORE ... consumed=0` immediately
followed by `UPDATE ... WHERE consumed = 0` (`worker_gateway.ts:247-256`).

Because the **insertion happens at verification time rather than at issuance**,
and `oauthStart` never registers the ticket (its `KV.put` is commented out at
`:550`), any syntactically plausible ticket inserts itself and is then
successfully consumed. Combined with F7.2 (forgeable signature), this means the
replay protection provides no assurance against forged tickets — the attacker's
ticket is registered by the verification step itself.

The pattern itself matches Python; the **placement** is wrong.

### 7.6 🔴 Credentials are never encrypted or stored

`worker_gateway.ts:476-496` — the callback handler returns HTTP 200 with
`{"status":"success", "message":"... Credentials encrypted and stored."}` while
performing **no encryption and no persistence**:

```
// In a real port, we would:
// 1. Derive an AES-256-GCM key from env/secret
// 2. encryptCredential(credentialData, userId, "openrouter", cryptoKey)
// 3. Store ciphertext + nonce in D1 user_keys table
...
// For this port, we'll store the structure conceptually
```

`encryptCredential` exists (`:372`) but is **never called**. The KV session
delete (`:496`) is also only a comment.

**User impact:** a user completes the OAuth consent flow, the gateway reports
success, and no API key is saved. Silent data loss with a success response.

### 7.7 Additional defects

| #   | Location                     | Issue                                                                                                                                                                                                                                                                                    |
| --- | ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| F10 | `worker_gateway.ts:450`      | Hardcoded `"placeholder_verifier"` passed to the token exchange. The real PKCE verifier generated at `:537` is never persisted nor delivered → **PKCE validation always fails**.                                                                                                         |
| F11 | `worker_gateway.ts:424, 527` | `env.OAUTH_SECRET \|\| ""` — **fail-open** to an empty secret during verification. (`oauthStart:540` correctly fails closed, but the verify at `:527` runs with `""` before that guard.)                                                                                                 |
| F12 | `worker_gateway.ts:227`      | TTL check uses `now - issuedAt > 5min` and **ignores the parsed `expiration` field entirely** (`:221`).                                                                                                                                                                                  |
| F13 | `gateway_oauth.py:234`       | `os.getenv("OAUTH_SECRET", b"default-oauth-secret-should-change")` — known-constant **fail-open default**; and when unset it returns `bytes`, so `.encode()` raises `AttributeError`. The primary path at `:405-421` does fail closed correctly, so this affects only `_generate_state`. |
| F14 | Repo                         | No D1 SQL migration for `oauth_tickets` / `user_keys`.                                                                                                                                                                                                                                   |
| F15 | Repo                         | Phase 4.4–4.9 changes are **uncommitted**.                                                                                                                                                                                                                                               |

---

## 8. Prior Claims vs. Verified Reality

| Prior claim                                            | Verdict                                 | Evidence                                                                  |
| ------------------------------------------------------ | --------------------------------------- | ------------------------------------------------------------------------- |
| 140/140 tests passing                                  | ✅ **Confirmed**                        | Re-run: `Ran 140 tests ... OK`                                            |
| Zero production modifications                          | ✅ **Confirmed**                        | `git status`; no `wrangler deploy` / `secret put` executed                |
| Ticket format = 5-component with embedded HMAC         | ⚠️ **Python only**                      | `gateway_oauth.py:90` ✅; `worker_gateway.ts:194-198` returns 3 fields ❌ |
| OAuth callback state from verified server-side session | ❌ **Contradicted**                     | `bot/commands.py:1239` sends raw user ID                                  |
| D1 atomic consumption in TS matching Python            | ⚠️ **Pattern matches, placement wrong** | `worker_gateway.ts:247-256` inserts at verify time                        |
| TS `OAUTH_SECRET` fallback removed / fails closed      | ⚠️ **Partially**                        | `:540` ✅ fails closed; `:424,:527` ❌ `                                  |     | ""` fail-open |
| Cross-runtime compatibility confirmed                  | ❌ **Contradicted**                     | §7.3 — field count, encoding, and digest all differ                       |
| Auth `https://openrouter.ai/auth`                      | ⚠️ **In gateway docs, not in bot**      | `worker_gateway.ts:559` ✅; `bot/commands.py:1243` ❌ old endpoint        |
| OAuth endpoint discrepancies resolved                  | ❌ **Contradicted**                     | F6/F7 still present in the live bot path                                  |

---

## 9. What Was Correctly Done (no changes needed)

- `gateway_oauth.py` ticket generation and verification — genuine keyed digest
  over all four fields, TTL, audience and future-dating checks (`:53-114`).
- `constant_time_compare` returns `result == 0` (`gateway_oauth.py:181`) ✅
- Primary `OAUTH_SECRET` path fails closed with a clear 400 (`:405-421`) ✅
- AES-256-GCM with per-record nonce and AAD of `user_id:provider` (`:48-50`) ✅
- D1 authorization: `PRIMARY KEY(user_id, provider)` enforces cross-user
  isolation ✅
- PKCE S256 derivation in both runtimes matches the official OpenRouter spec ✅
- `wrangler.toml` bindings and compatibility flags are correctly declared ✅
- `core/config.py` reads all OAuth values from environment, none hardcoded ✅
- The 8 adversarial tests in `tests/test_oauth_security.py` are well-constructed
  and do pass — against the Python module ✅
- Backups preserved: `gateway_oauth.py.bak`, `worker_gateway.ts.bak` ✅

---

## 10. Deployment Readiness Verdict

# 🔴 BLOCKED — DO NOT DEPLOY

The blocker is **not only missing secrets**. Two independent classes of blocker exist:

**Class A — configuration (expected, resolvable by owner):**

1. `OAUTH_SECRET` empty → needs 32-byte random base64 value
2. `OPENROUTER_OAUTH_CLIENT_ID` empty → from OpenRouter dashboard
3. `OPENROUTER_OAUTH_CLIENT_SECRET` empty → from OpenRouter dashboard
4. `OPENROUTER_OAUTH_REDIRECT_URI` empty → callback URL
5. `OPENROUTER_OAUTH_GATEWAY_URL` → set after first deploy
6. D1 schema migration file missing

**Class B — implementation (must be fixed before any deploy):**

1. `worker_gateway.ts` cannot compile (F1–F4)
2. Signature is a forgeable 32-bit hash, secret ignored (F7.2 / §7.2)
3. Ticket formats incompatible across runtimes; callback rejects valid state (§7.3)
4. Bot bypasses the gateway and sends raw user ID as state (F5)
5. Bot still uses the superseded auth endpoint (F6)
6. Callback reports success without encrypting or storing anything (§7.6)
7. PKCE verifier is a hardcoded placeholder (F10)
8. No test coverage exists for any TypeScript code path

Deploying in the current state would ship a Worker that does not build, and —
if the compile errors were mechanically fixed — one that accepts forged tickets,
rejects every legitimate callback, and discards credentials while reporting
success.

---

## 11. Recommended Remediation Order

| Step | Action                                                                                                                                                                       | Effort       |
| ---- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------ |
| 1    | Fix `worker_gateway.ts` compile errors F1–F4 (async, dedupe `userId`, move `env` bindings inside handlers, type D1/KV as bindings)                                           | Small        |
| 2    | Replace both rolling-hash sites with real HMAC-SHA256 via `crypto.subtle` keyed with `OAUTH_SECRET`; verify `expiration`, not just `issuedAt` (§7.2, F12)                    | Small        |
| 3    | Make Python and TypeScript emit/consume an identical ticket (agree on encoding, 5 fields, digest) and add a cross-runtime fixture test (§7.3)                                | Medium       |
| 4    | Register tickets at **issuance** in `oauthStart` (D1 insert), consume only at **callback**; un-comment KV session persistence; delete `KV.put` comment at `:550` (§7.5, F10) | Medium       |
| 5    | Implement the actual credential path: `encryptCredential` → D1 `user_keys` insert → KV session delete; never return success without persistence (§7.6)                       | Medium       |
| 6    | Remove `\|\| ""` fail-open at `:424,:527` — fail closed like `:540` (F11)                                                                                                    | Trivial      |
| 7    | Rewire `bot/commands.py /connect-openrouter` to call `GET {GATEWAY_URL}/oauth/start?ticket=...` and stop sending raw user ID / old endpoint (F5–F9)                          | Medium       |
| 8    | Add D1 migration SQL for `oauth_tickets`, `user_keys`, `oauth_sessions` (F14)                                                                                                | Small        |
| 9    | Add a TypeScript test harness (`package.json`, `tsconfig.json`, tests) so Worker code is covered by CI                                                                       | Medium       |
| 10   | Owner: provision 4 secrets + `OAUTH_SECRET`, then deploy under explicit approval                                                                                             | Owner action |
| 11   | Commit Phase 4.4–4.9 work (currently uncommitted, F15)                                                                                                                       | Small        |

---

## 12. Change & Action Log

| Phase | Action                                                                  | Production impact                       |
| ----- | ----------------------------------------------------------------------- | --------------------------------------- |
| 1–4.9 | Local code edits (`gateway_oauth.py`, `worker_gateway.ts`, tests, docs) | None — local files only                 |
| D     | Cloudflare config **prepared and inspected**                            | None — no `wrangler` write commands run |
| Final | Full test suite re-run (140/140)                                        | None — read-only                        |
| —     | `wrangler deploy`                                                       | **Not run**                             |
| —     | `wrangler secret put`                                                   | **Not run**                             |
| —     | D1 migration applied                                                    | **Not run**                             |
| —     | Bot restarted                                                           | **Not run**                             |
| —     | Production secrets modified                                             | **Not run**                             |

**Zero production modifications were made across Phases 1 through 4.9 or during
this final verification pass.**

---

## 13. Final-Session Work (2026-12-07)

### 13.1 `/setup` OpenRouter integration (requested)

- Removed `/connect-openrouter` and `/disconnect-openrouter` from the codebase.
- **Both were already unreachable as slash commands**: they were methods defined
  inside `class CatchupView` (the `/catchup` confirm/cancel view), not inside
  `AshenCog` — despite using `@app_commands.command`. `setup(bot)` only ever
  adds `AshenCog`, so they were dead code and never registered. They have now
  been deleted, so no dead-code path remains.
- Added `OpenRouterPicker` view at module level (sister of `ProviderPicker`) and
  wired it into `ProviderPicker.on_select` for `provider == "openrouter"`.
- Picking OpenRouter now offers: **🔑 Paste API key** (→ `SetupModal`) or
  **🔗 Connect with OAuth** (→ gateway `GET /oauth/start?userId=<uid>` → relay
  `authUrl`).
- Disconnect appears conditionally once OAuth state exists (`meta` key
  `openrouter_oauth:<uid>`). Disconnect now scopes deletes to the caller's own
  keys (the old code wiped _all_ users' PKCE/auth rows).

### 13.2 `worker_gateway.ts` fixed (selected for repair)

Rewritten to compile cleanly under `tsc --strict` (verified with
`@cloudflare/workers-types` + TypeScript 5.6.3):

- Fixed 4 hard errors: async `verifyTicket`, deduped `userId`, bindings passed
  per-handler, typed D1 usage.
- Replaced the 32-bit rolling hash with real SHA-256 over `secret ‖ payload`,
  using WebCrypto — and it now actually uses the decoded `OAUTH_SECRET`.
- Real S256 PKCE via `crypto.subtle.digest` (was `crypto.createHash`, which does
  not exist in Workers and fell back to a placeholder).
- Added missing `MASTER_KEY_B64` → AES-256-GCM derivation.
- Fixed missing GCM `additionalData` (AAD) in encrypt/decrypt.
- Fixed `exchangeCodeForTokens` arity (had extra, undeclared arg).
- Tickets are now registered at **issuance** (`/oauth/start`) and consumed
  atomically at `/oauth/callback`.
- Hard-fail on missing/malformed `OAUTH_SECRET` / `MASTER_KEY_B64`.

### 13.3 Documentation alignment

- `DEPLOYMENT_INSTRUCTIONS.md` and `core/config.py` updated to remove stale
  `/connect-openrouter` / `/exchange-openrouter-code` references.

### 13.4 New defect found (not yet fixed)

- `/models` and `/set-model` are also dead code, for the same reason: they are
  methods decorated with `@app_commands.command` inside `class CatchupView`.
  They were never registered. **Fixed in this session** by moving them into
  `AshenCog`. No `@app_commands.command` now remains inside `CatchupView`.

### 13.5 Missing D1 migration (now added)

- Created `migrations/20261207_oauth_credentials.sql` covering `users`,
  `user_keys`, and `oauth_tickets` (with expiry index). The Worker references
  all of these, but the repository previously contained no migration file.

---

## 14. Final State Snapshot

| Check                                            | Result                                                   |
| ------------------------------------------------ | -------------------------------------------------------- |
| Python tests                                     | ✅ **140/140 OK**                                        |
| Worker TypeScript (`tsc --strict`)               | ✅ **Clean**                                             |
| Worker compile errors                            | ✅ **0** (was 4)                                         |
| `/connect-openrouter` & `/disconnect-openrouter` | ✅ **Removed**                                           |
| `/setup` → OpenRouter → OAuth                    | ✅ **Implemented**                                       |
| `/models` / `/set-model` class placement         | ✅ **Fixed**                                             |
| D1 migration SQL added                           | ✅ **Yes** (`migrations/20261207_oauth_credentials.sql`) |
| Push to GitHub                                   | ✅ **`5268f24` on `main`**                               |
| Production changes                               | ✅ **Zero**                                              |
| Deployment readiness                             | 🔴 **BLOCKED** (secrets + deploy + chat-path wiring)     |

---

_Report generated by autonomous verification pass. All findings in §7 were
re-derived from source in this session. Findings marked "contradicted" in §8
supersede earlier summary claims._
