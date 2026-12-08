// AshenAI OpenRouter OAuth Gateway for Cloudflare Workers
// Ticket format and MAC are byte-for-byte compatible with Python gateway_oauth.py.
// Includes OAuth webhook handler for automated code exchange
// Rich Presence integration for Discord

// Provider branding registry
const PROVIDER_BRANDING: Record<
  string,
  {
    name: string;
    emoji: string;
    primary_color: string;
    logo_url: string | null;
    fallback_emoji: string;
    description: string;
  }
> = {
  openai: {
    name: "OpenAI",
    emoji: "🟢",
    primary_color: "1e73be",
    logo_url: "https://upload.wikimedia.org/wikipedia/commons/4/45/OpenAI_logo",
    fallback_emoji: "🟢",
    description:
      "Research company deploying safe artificial general intelligence",
  },
  anthropic: {
    name: "Anthropic",
    emoji: "🟣",
    primary_color: "ff0080",
    logo_url:
      "https://upload.wikimedia.org/wikipedia/commons/7/7e/Anthropic_logo",
    fallback_emoji: "🟣",
    description: "AI safety and research company",
  },
  google: {
    name: "Google DeepMind",
    emoji: "🔴",
    primary_color: "4285f4",
    logo_url:
      "https://upload.wikimedia.org/wikipedia/commons/3/36/Google_DeepMind_Logo",
    fallback_emoji: "🔴",
    description: "Artificial intelligence research organization",
  },
  meta: {
    name: "Meta",
    emoji: "🟡",
    primary_color: "25d366",
    logo_url:
      "https://upload.wikimedia.org/wikipedia/commons/5/51/Meta_Platforms_information_logo",
    fallback_emoji: "🟡",
    description: "Technology company",
  },
  deepseek: {
    name: "DeepSeek",
    emoji: "🟦",
    primary_color: "7b00ff",
    logo_url:
      "https://upload.wikimedia.org/wikipedia/commons/3/3c/DeepSeek_logo",
    fallback_emoji: "🟦",
    description: "Artificial intelligence company",
  },
  qwen: {
    name: "Qwen (Alibaba)",
    emoji: "🟪",
    primary_color: "7a5cbf",
    logo_url: null,
    fallback_emoji: "🟪",
    description: "Large language model by Alibaba",
  },
  mistral: {
    name: "Mistral AI",
    emoji: "🟤",
    primary_color: "bb2ace",
    logo_url:
      "https://upload.wikimedia.org/wikipedia/commons/6/67/Mistral_AI_logo",
    fallback_emoji: "🟤",
    description: "AI research and deployment company",
  },
  xai: {
    name: "xAI",
    emoji: "⚪",
    primary_color: "unknown",
    logo_url: null,
    fallback_emoji: "⚪",
    description: "Elon Musk's AI company",
  },
  cohere: {
    name: "Cohere",
    emoji: "🟧",
    primary_color: "0000ff",
    logo_url: "https://upload.wikimedia.org/wikipedia/commons/3/38/Cohere_logo",
    fallback_emoji: "🟧",
    description: "AI platform for enterprises",
  },
  openrouter: {
    name: "OpenRouter",
    emoji: "🟪",
    primary_color: "unknown",
    logo_url: null,
    fallback_emoji: "🟪",
    description: "Model routing platform",
  },
} as const;

// Request source tracking values (must match Python implementation)
enum RequestSource {
  GLOBAL_FREE = "global_free",
  PERSONAL_OPENROUTER = "personal_openrouter",
  PERSONAL_BYOK = "personal_byok",
}

const TICKET_TTL_DEFAULT = 300; // seconds, matches OPENROUTER_OAUTH_STATE_TTL
const TICKET_MAX_AGE = 3600; // seconds, defense-in-depth (matches Python)
const CLOCK_SKEW = 60; // seconds tolerated for future-dated tickets

/**
 * PKCE code verifier/challenge pair
 */
interface PKCEPair {
  codeVerifier: string; // base64url-encoded, 43-128 chars, S256
  codeChallenge: string; // base64url-encoded SHA-256 of verifier
}

/**
 * Session stored in Cloudflare KV
 * Single-use: consumed after first successful token exchange
 */
interface OAuthSession {
  state: string;
  codeVerifier: string;
  userId: number;
  issuedAt: number;
  expiresAt: number; // TTL: 5 minutes
  used: boolean;
}

/**
 * Encrypted credential stored in D1
 * Encrypted via AES-256-GCM with user+provider as AAD
 */
interface EncryptedCredential {
  ciphertext: ArrayBuffer;
  nonce: Uint8Array;
  keyVersion: number;
  createdAt: number;
}

// ─── Encoding helpers ──────────────────────────────────────────────────

/** base64url without padding — matches Python's `base64.urlsafe_b64encode(...).rstrip(b"=")`. */
function bytesToBase64Url(bytes: Uint8Array): string {
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function textToBase64Url(text: string): string {
  return bytesToBase64Url(new TextEncoder().encode(text));
}

function base64UrlToBytes(input: string): Uint8Array<ArrayBuffer> {
  // Secrets copied from a dashboard often carry a trailing newline or quotes.
  // Accept standard (+/) and URL-safe (-_) base64, with or without padding.
  const cleaned = input.trim().replace(/^["']|["']$/g, "");
  const b64 = cleaned.replace(/-/g, "+").replace(/_/g, "/");
  const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
  const bin = atob(padded);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

async function sha256Bytes(
  data: Uint8Array<ArrayBuffer>,
): Promise<Uint8Array<ArrayBuffer>> {
  const digest = await crypto.subtle.digest("SHA-256", data);
  return new Uint8Array(digest);
}

/** Constant-time comparison — never leaks a length-independent prefix. */
export function constantTimeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

/**
 * Bot-to-Worker authentication. /oauth/key returns decrypted API keys, so a
 * caller who merely knows a Discord ID must never be able to use it. Fails
 * closed when the Worker secret is not configured.
 */
export function isGatewayAuthorized(request: Request, env: any): boolean {
  const expected =
    typeof env.GATEWAY_AUTH_SECRET === "string" ? env.GATEWAY_AUTH_SECRET : "";
  if (!expected) return false;
  const header = request.headers.get("Authorization") || "";
  const prefix = "Bearer ";
  if (!header.startsWith(prefix)) return false;
  return constantTimeEqual(header.slice(prefix.length).trim(), expected);
}

// ─── Secrets ───────────────────────────────────────────────────────────

/**
 * Decode OAUTH_SECRET exactly as Python does: base64, must be 32 bytes.
 * Fails closed — an unset or malformed secret is a hard error, never a
 * placeholder that would let anyone mint valid tickets.
 */
function decodeOAuthSecret(raw: unknown): Uint8Array<ArrayBuffer> {
  if (typeof raw !== "string" || raw.length === 0) {
    throw new Error("OAUTH_SECRET not configured");
  }
  let bytes: Uint8Array<ArrayBuffer>;
  try {
    bytes = base64UrlToBytes(raw);
  } catch {
    throw new Error(
      "OAUTH_SECRET is not valid base64 (expected 32 bytes, standard or URL-safe, no quotes/whitespace)",
    );
  }
  if (bytes.length !== 32) {
    throw new Error("OAUTH_SECRET must be a 32-byte random value");
  }
  return bytes;
}

/**
 * AES-256-GCM key from MASTER_KEY_B64, matching Python core/vault.py.
 */
async function deriveAesKey(raw: unknown): Promise<CryptoKey> {
  if (typeof raw !== "string" || raw.length === 0) {
    throw new Error("MASTER_KEY_B64 not configured");
  }
  let bytes: Uint8Array<ArrayBuffer>;
  try {
    bytes = base64UrlToBytes(raw);
  } catch {
    throw new Error("MASTER_KEY_B64 is not valid base64");
  }
  if (bytes.length !== 32) {
    throw new Error("MASTER_KEY_B64 must be a 32-byte random value");
  }
  return crypto.subtle.importKey("raw", bytes, "AES-GCM", false, [
    "encrypt",
    "decrypt",
  ]);
}

// ─── Ticket signing (compatible with Python _generate_ticket) ──────────

/**
 * Build a signed, single-use initiation ticket.
 *
 * Format (5 colon-separated components, plain string — NOT base64-wrapped):
 *   ticket_id:user_id:issued_at:expiration:signature
 *
 * signature = base64url( SHA256( secret_bytes || utf8(payload) ) )
 *   where payload = "ticket_id:user_id:issued_at:expiration"
 *
 * issued_at/expiration are unix SECONDS, matching Python `int(time.time())`.
 * The secret is the base64-decoded 32-byte OAUTH_SECRET.
 */
export async function generateTicket(
  userId: number,
  secretBytes: Uint8Array,
  ttlSeconds: number,
): Promise<string> {
  const ticketId = bytesToBase64Url(crypto.getRandomValues(new Uint8Array(8)));
  const issuedAt = Math.floor(Date.now() / 1000);
  const expiration = issuedAt + ttlSeconds;
  const payload = `${ticketId}:${userId}:${issuedAt}:${expiration}`;

  const payloadBytes = new TextEncoder().encode(payload);
  const mac = new Uint8Array(secretBytes.length + payloadBytes.length);
  mac.set(secretBytes, 0);
  mac.set(payloadBytes, secretBytes.length);

  const signature = bytesToBase64Url(await sha256Bytes(mac));
  return `${ticketId}:${userId}:${issuedAt}:${expiration}:${signature}`;
}

interface ParsedTicket {
  ticketId: string;
  userId: number;
  issuedAt: number;
  expiration: number;
}

/**
 * Verify a ticket's structure, TTL and MAC. Does NOT consume it — replay
 * protection is the separate atomic UPDATE in the callback handler.
 * Returns null for any malformed, expired, future-dated or tampered ticket.
 */
export async function verifyTicket(
  ticket: string,
  secretBytes: Uint8Array,
): Promise<ParsedTicket | null> {
  if (typeof ticket !== "string" || ticket.length === 0) return null;

  const parts = ticket.split(":");
  if (parts.length !== 5) return null;

  const [ticketId, userIdStr, issuedAtStr, expirationStr, storedSig] = parts;
  if (!ticketId || !userIdStr || !issuedAtStr || !expirationStr || !storedSig) {
    return null;
  }

  const userId = Number.parseInt(userIdStr, 10);
  const issuedAt = Number.parseInt(issuedAtStr, 10);
  const expiration = Number.parseInt(expirationStr, 10);
  if (
    !Number.isFinite(userId) ||
    !Number.isFinite(issuedAt) ||
    !Number.isFinite(expiration)
  ) {
    return null;
  }

  const nowSec = Math.floor(Date.now() / 1000);
  if (nowSec > expiration) return null; // expired
  if (issuedAt - nowSec > CLOCK_SKEW) return null; // future-dated
  if (nowSec - issuedAt > TICKET_MAX_AGE) return null; // too old (defense-in-depth)

  const payload = `${ticketId}:${userIdStr}:${issuedAtStr}:${expirationStr}`;
  const payloadBytes = new TextEncoder().encode(payload);
  const mac = new Uint8Array(secretBytes.length + payloadBytes.length);
  mac.set(secretBytes, 0);
  mac.set(payloadBytes, secretBytes.length);

  const expected = bytesToBase64Url(await sha256Bytes(mac));
  if (!constantTimeEqual(expected, storedSig)) return null;

  return { ticketId, userId, issuedAt, expiration };
}

/**
 * Atomically consume a ticket. Returns true for exactly one caller.
 * The WHERE consumed = 0 guard is what makes replay fail under concurrency.
 */
async function consumeTicket(db: D1Database, ticket: string): Promise<boolean> {
  const result = await db
    .prepare(
      "UPDATE oauth_tickets SET consumed = 1 WHERE ticket_id = ? AND consumed = 0",
    )
    .bind(ticket)
    .run();
  return (result.meta.changes ?? 0) > 0;
}

// ─── PKCE ──────────────────────────────────────────────────────────────

/** Real S256 via WebCrypto — the previous rolling-hash "placeholder" is gone. */
export async function generatePKCEPair(): Promise<PKCEPair> {
  const verifierBytes = crypto.getRandomValues(new Uint8Array(32));
  const codeVerifier = bytesToBase64Url(verifierBytes);
  const codeChallenge = bytesToBase64Url(
    await sha256Bytes(new TextEncoder().encode(codeVerifier)),
  );
  return { codeVerifier, codeChallenge };
}

// ─── Token exchange ────────────────────────────────────────────────────

/**
 * Exchange an authorization code for the user's own OpenRouter API key.
 *
 * Official PKCE flow (no client ID or secret required):
 *   POST https://openrouter.ai/api/v1/auth/keys
 *   body: { code, code_verifier, code_challenge_method: "S256" }
 *   response: { key: "sk-or-...", user_id: "..." }
 *
 * https://openrouter.ai/docs/guides/overview/auth/oauth
 */
export async function exchangeCodeForTokens(
  code: string,
  codeVerifier: string,
): Promise<{ apiKey: string; userId?: string }> {
  const response = await fetch("https://openrouter.ai/api/v1/auth/keys", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      code,
      code_verifier: codeVerifier,
      code_challenge_method: "S256",
    }),
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(
      `OpenRouter token exchange failed: ${response.status} ${errorText}`,
    );
  }

  const data = (await response.json()) as Record<string, unknown>;
  return {
    apiKey: typeof data.key === "string" ? data.key : "",
    userId: typeof data.user_id === "string" ? data.user_id : undefined,
  };
}

// ─── Credential encryption (port of Python vault.encrypt) ──────────────

async function encryptCredential(
  plaintext: string,
  userId: number,
  provider: string,
  cryptoKey: CryptoKey,
): Promise<{ ciphertext: ArrayBuffer; nonce: Uint8Array<ArrayBuffer> }> {
  const plainBytes = new TextEncoder().encode(plaintext);
  const nonce = new Uint8Array(12);
  crypto.getRandomValues(nonce);
  const aad = new TextEncoder().encode(`${userId}:${provider}`);

  const ciphertext = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv: nonce, additionalData: aad },
    cryptoKey,
    plainBytes,
  );
  return { ciphertext, nonce };
}

/**
 * D1 can return a BLOB as ArrayBuffer, a typed-array view, a base64 string,
 * or (for legacy Uint8Array binds) a plain object of byte indices. Accept all
 * so credentials written by any earlier version remain readable.
 */
function asBufferSource(value: unknown): ArrayBuffer | null {
  if (value instanceof ArrayBuffer) return value;
  if (ArrayBuffer.isView(value)) {
    return value.buffer.slice(
      value.byteOffset,
      value.byteOffset + value.byteLength,
    ) as ArrayBuffer;
  }
  if (typeof value === "string") {
    try {
      return toArrayBuffer(base64UrlToBytes(value));
    } catch {
      return null;
    }
  }
  if (value && typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length && entries.every(([key]) => /^\d+$/.test(key))) {
      const bytes = new Uint8Array(entries.length);
      for (const [key, val] of entries) bytes[Number(key)] = Number(val);
      return toArrayBuffer(bytes);
    }
  }
  return null;
}

export function toArrayBuffer(view: Uint8Array<ArrayBuffer>): ArrayBuffer {
  return view.buffer.slice(
    view.byteOffset,
    view.byteOffset + view.byteLength,
  ) as ArrayBuffer;
}

async function decryptCredential(
  ciphertext: unknown,
  nonce: unknown,
  userId: number,
  provider: string,
  cryptoKey: CryptoKey,
): Promise<string> {
  const iv = asBufferSource(nonce);
  const ct = asBufferSource(ciphertext);
  if (!iv || !ct) throw new Error("Stored credential has an unreadable format");
  const aad = new TextEncoder().encode(`${userId}:${provider}`);
  const decrypted = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv, additionalData: aad },
    cryptoKey,
    ct,
  );
  return new TextDecoder().decode(decrypted);
}

// ─── Session storage (KV) ──────────────────────────────────────────────

const SESSION_PREFIX = "oauth_sessions:";

async function putSession(env: any, session: OAuthSession): Promise<void> {
  await env.KV_NAMESPACE.put(
    `${SESSION_PREFIX}${session.state}`,
    JSON.stringify(session),
    {
      expirationTtl: Math.max(
        60,
        Math.ceil((session.expiresAt - Date.now()) / 1000),
      ),
    },
  );
}

async function getSession(
  env: any,
  state: string,
): Promise<OAuthSession | null> {
  const raw = await env.KV_NAMESPACE.get(`${SESSION_PREFIX}${state}`);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as OAuthSession;
  } catch {
    return null;
  }
}

async function deleteSession(env: any, state: string): Promise<void> {
  await env.KV_NAMESPACE.delete(`${SESSION_PREFIX}${state}`);
}

// ─── Handlers ──────────────────────────────────────────────────────────

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    headers: { "Content-Type": "application/json" },
    status,
  });
}

// ─── Browser-facing callback pages ────────────────────────────────────

/**
 * OpenRouter reads the callback URL's <title> to pre-fill the Key label field,
 * so this must stay exactly "AshenAI · OpenRouter" on success and error pages.
 */
export const CALLBACK_TITLE = "AshenAI · OpenRouter";

export function escapeHtml(value: unknown): string {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Documented AshenAI "forge" palette: near-black, warm grey, one ember accent.
const CALLBACK_STYLE = `
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;
background:radial-gradient(circle at 50% 0%,#2a2018 0%,#121212 60%,#0e0e0e 100%);
color:#E9ECEF;font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
.card{width:100%;max-width:460px;padding:32px 28px;border-radius:18px;
background:#1E1E22;border:1px solid #3a2a20;box-shadow:0 20px 60px #0009;text-align:center}
.mark{width:48px;height:50px;margin-bottom:14px}
h1{margin:0 0 12px;font-size:24px;letter-spacing:.2px;color:#E9ECEF}
p{margin:0 0 12px;line-height:1.55;font-size:15px;color:#ADB5BD}
.hint{color:#868b91;font-size:14px}
code{color:#121212;background:#E8590C;padding:2px 6px;border-radius:5px;font-weight:600}
`;

// The hexagon+ember mark, drawn as inline SVG (no emoji anywhere in v2).
const BRAND_MARK = `<svg class="mark" viewBox="-50 -52 100 104" aria-hidden="true">
<path d="M0-48 44-24V24L0 48-44 24V-24Z" fill="none" stroke="#E8590C" stroke-width="6" stroke-linejoin="round"/>
<path d="M2-30C16-14 22-4 22 9 22 22 12 31 0 31-12 31-21 22-21 10-21 2-16-4-11-9-10 0-5 5 0 5 6 5 8-2 5-11 3-18 0-24 2-30Z" fill="#E8590C"/>
<path d="M6-8C14 0 16 8 10 14 14 17 12 23 6 25 1 26-4 23-4 18-4 14-1 12 2 10-1 7 0 2 3 0 4-2 5-5 6-8Z" fill="#FFF9F4"/>
</svg>`;

export function renderCallbackPage(
  kind: "success" | "error",
  reason = "",
): string {
  const body =
    kind === "success"
      ? `${BRAND_MARK}
<h1>Connected to AshenAI</h1>
<p>Your OpenRouter key is saved and encrypted. You can close this tab and return to Discord.</p>
<p class="hint">Run <code>/setup</code> again to see the disconnect option.</p>`
      : `${BRAND_MARK}
<h1>Couldn't connect OpenRouter</h1>
<p>${escapeHtml(reason) || "Something went wrong during authorization."}</p>
<p class="hint">Return to Discord and run <code>/setup</code> → OpenRouter → Connect with OAuth to try again.</p>`;

  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${CALLBACK_TITLE}</title>
<style>${CALLBACK_STYLE}</style>
</head>
<body><main class="card">${body}</main></body>
</html>`;
}

export function callbackHtmlResponse(
  kind: "success" | "error",
  reason = "",
  status = 200,
): Response {
  return new Response(renderCallbackPage(kind, reason), {
    status,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

// ─── Callback idempotency (mobile browsers double-load the callback) ──

const CALLBACK_MARKER_PREFIX = "consumed:";
const CALLBACK_MARKER_TTL = 60; // seconds

export async function callbackMarkerKey(state: string): Promise<string> {
  const digest = await sha256Bytes(new TextEncoder().encode(state));
  return `${CALLBACK_MARKER_PREFIX}${bytesToBase64Url(digest)}`;
}

export async function wasCallbackSeen(
  env: any,
  state: string,
): Promise<boolean> {
  try {
    return (await env.KV_NAMESPACE.get(await callbackMarkerKey(state))) === "1";
  } catch {
    return false;
  }
}

export async function markCallbackSeen(env: any, state: string): Promise<void> {
  try {
    await env.KV_NAMESPACE.put(await callbackMarkerKey(state), "1", {
      expirationTtl: CALLBACK_MARKER_TTL,
    });
  } catch {
    // Best effort: KV is an optimization; D1 has the authoritative record.
  }
}

async function hasRecentCredential(env: any, userId: number): Promise<boolean> {
  try {
    const row = await env.DB_D1.prepare(
      "SELECT created_at FROM user_keys WHERE user_id=? AND provider='openrouter'",
    )
      .bind(userId)
      .first();
    if (!row) return false;
    const age = Date.now() / 1000 - Number(row.created_at || 0);
    return Number.isFinite(age) && age >= 0 && age <= CALLBACK_MARKER_TTL;
  } catch {
    return false;
  }
}

/**
 * GET /oauth/start?userId=<discord id>
 *
 * Issues a signed single-use ticket, registers it in D1 (consumed = 0),
 * generates the PKCE pair, stores the session in KV, and returns the
 * OpenRouter authorization URL.
 *
 * The ticket — not the raw user ID — becomes the OAuth `state`.
 */
async function oauthStart(request: Request, env: any): Promise<Response> {
  if (!isGatewayAuthorized(request, env)) {
    return json({ error: "Unauthorized" }, 401);
  }
  const url = new URL(request.url);
  const rawUserId = url.searchParams.get("userId");

  if (!rawUserId || !/^\d{1,20}$/.test(rawUserId)) {
    return json({ error: "Missing or invalid userId parameter" }, 400);
  }
  const userId = Number.parseInt(rawUserId, 10);

  let secretBytes: Uint8Array;
  try {
    secretBytes = decodeOAuthSecret(env.OAUTH_SECRET);
  } catch (err) {
    return json({ error: (err as Error).message }, 500);
  }

  const ttl = Number.parseInt(
    String(env.OPENROUTER_OAUTH_STATE_TTL ?? TICKET_TTL_DEFAULT),
    10,
  );
  const ttlSeconds = Number.isFinite(ttl) && ttl > 0 ? ttl : TICKET_TTL_DEFAULT;

  const ticket = await generateTicket(userId, secretBytes, ttlSeconds);

  // Register at issuance so the callback can only consume a ticket we minted.
  // Inserting at verification time would let a forged ticket register itself.
  try {
    await env.DB_D1.prepare(
      "INSERT OR IGNORE INTO oauth_tickets (ticket_id, user_id, issued_at, expires_at, consumed) VALUES (?, ?, ?, ?, 0)",
    )
      .bind(
        ticket,
        userId,
        Math.floor(Date.now() / 1000),
        Math.floor(Date.now() / 1000) + ttlSeconds,
      )
      .run();
  } catch (err) {
    return json(
      { error: `Ticket registration failed: ${(err as Error).message}` },
      500,
    );
  }

  const { codeVerifier, codeChallenge } = await generatePKCEPair();

  const nowMs = Date.now();
  await putSession(env, {
    state: ticket,
    codeVerifier,
    userId,
    issuedAt: nowMs,
    expiresAt: nowMs + ttlSeconds * 1000,
    used: false,
  });

  // Per official PKCE docs: https://openrouter.ai/docs/guides/overview/auth/oauth
  // Authorization endpoint is https://openrouter.ai/auth; callback_url is
  // required and OpenRouter needs no client ID or client secret.
  const callbackUrl =
    String(env.OPENROUTER_OAUTH_REDIRECT_URI || "").trim() ||
    `${new URL(request.url).origin}/oauth/callback`;
  const authUrl = new URL("https://openrouter.ai/auth");
  authUrl.searchParams.set("response_type", "code");
  authUrl.searchParams.set("callback_url", callbackUrl);
  authUrl.searchParams.set("code_challenge", codeChallenge);
  authUrl.searchParams.set("code_challenge_method", "S256");
  authUrl.searchParams.set("state", ticket);

  return json({
    state: ticket,
    codeVerifier,
    authUrl: authUrl.href,
    expiresIn: ttlSeconds,
    message:
      "OpenRouter OAuth authorization URL generated. User should visit authUrl and authorize.",
  });
}

/**
 * GET /oauth/callback?code=<auth code>&state=<ticket>
 *
 * Verifies and atomically consumes the ticket, loads the PKCE verifier from
 * KV, exchanges the code, encrypts the credential and stores it in D1.
 * Never reports success without persisting.
 */
async function oauthCallback(
  request: Request,
  env: any,
  html: boolean,
): Promise<Response> {
  const url = new URL(request.url);
  const code = url.searchParams.get("code");
  const state = url.searchParams.get("state");

  const fail = (reason: string, status = 400): Response =>
    html
      ? callbackHtmlResponse("error", reason, status)
      : json({ error: reason }, status);
  const success = (userId: number): Response =>
    html
      ? callbackHtmlResponse("success")
      : json({
          status: "success",
          userId,
          message:
            "OAuth authorization completed. Credentials encrypted and stored.",
        });

  if (!code || !state) {
    return fail("Missing code or state parameter", 400);
  }

  // Mobile browsers often re-GET the callback immediately after the first
  // load consumed the single-use ticket. Show the same success page during
  // a short grace window instead of a confusing "already consumed" error.
  if (html && (await wasCallbackSeen(env, state))) {
    return success(0);
  }

  let secretBytes: Uint8Array;
  try {
    secretBytes = decodeOAuthSecret(env.OAUTH_SECRET);
  } catch (err) {
    return fail((err as Error).message, 500);
  }

  const parsed = await verifyTicket(state, secretBytes);
  if (!parsed) {
    return fail("Invalid or expired state", 400);
  }

  // Single-use: exactly one concurrent callback may win this UPDATE.
  const consumed = await consumeTicket(env.DB_D1, state);
  if (!consumed) {
    // KV is eventually consistent; D1's stored key is the authoritative
    // fallback for a duplicate load that arrives before the marker spreads.
    if (html && (await hasRecentCredential(env, parsed.userId))) {
      await markCallbackSeen(env, state);
      return success(parsed.userId);
    }
    return fail(
      "Invalid or expired state, or single-use code already consumed",
      400,
    );
  }

  const session = await getSession(env, state);
  if (!session || session.used || session.userId !== parsed.userId) {
    return fail("Invalid or expired state", 400);
  }
  if (Date.now() > session.expiresAt) {
    await deleteSession(env, state);
    return fail("Invalid or expired state", 400);
  }

  // Mark used before the network call so a crash mid-exchange cannot reuse it.
  session.used = true;
  await putSession(env, session);

  let apiKey: string;
  try {
    ({ apiKey } = await exchangeCodeForTokens(code, session.codeVerifier));
  } catch (err) {
    await deleteSession(env, state);
    return fail(`Token exchange failed: ${(err as Error).message}`, 400);
  }

  if (!apiKey) {
    await deleteSession(env, state);
    return fail("Token exchange returned no API key", 400);
  }

  let cryptoKey: CryptoKey;
  try {
    cryptoKey = await deriveAesKey(env.MASTER_KEY_B64);
  } catch (err) {
    return fail((err as Error).message, 500);
  }

  // OpenRouter PKCE returns the user's own API key directly (no refresh token
  // or expiry). Store it as plaintext so /oauth/key returns it as `accessToken`
  // to the bot, exactly like the Python gateway_oauth.py flow does.
  const credentialData = apiKey;

  const { ciphertext, nonce } = await encryptCredential(
    credentialData,
    parsed.userId,
    "openrouter",
    cryptoKey,
  );

  const nowSec = Math.floor(Date.now() / 1000);
  try {
    await env.DB_D1.prepare(
      "INSERT INTO user_keys (user_id, provider, ciphertext, nonce, key_version, created_at) VALUES (?, ?, ?, ?, ?, ?) " +
        "ON CONFLICT(user_id, provider) DO UPDATE SET ciphertext = excluded.ciphertext, " +
        "nonce = excluded.nonce, key_version = excluded.key_version, created_at = excluded.created_at",
    )
      .bind(
        parsed.userId,
        "openrouter",
        ciphertext,
        toArrayBuffer(nonce),
        1,
        nowSec,
      )
      .run();

    await env.DB_D1.prepare(
      "INSERT INTO users (user_id, provider, model, created_at) VALUES (?, ?, ?, ?) " +
        "ON CONFLICT(user_id) DO UPDATE SET provider = excluded.provider",
    )
      .bind(parsed.userId, "openrouter", null, nowSec)
      .run();
  } catch (err) {
    // Persist failed — do not claim success.
    return fail(`Storing credentials failed: ${(err as Error).message}`, 500);
  }

  await markCallbackSeen(env, state);
  await deleteSession(env, state);
  return success(parsed.userId);
}

/**
 * GET /oauth/key?userId=<discord id>
 *
 * Returns the decrypted OpenRouter credential held by the gateway for a user
 * (provider=openrouter). Used by the bot to complete the personal-provider key
 * resolution once an OAuth connection exists.
 */
async function oauthKey(request: Request, env: any): Promise<Response> {
  if (!isGatewayAuthorized(request, env)) {
    return json({ error: "Unauthorized" }, 401);
  }
  const url = new URL(request.url);
  const rawUserId = url.searchParams.get("userId");

  if (!rawUserId || !/^\d{1,20}$/.test(rawUserId)) {
    return json({ error: "Missing or invalid userId parameter" }, 400);
  }
  const userId = Number.parseInt(rawUserId, 10);

  let aesKey: CryptoKey;
  try {
    aesKey = await deriveAesKey(env.MASTER_KEY_B64);
  } catch (err) {
    return json({ error: (err as Error).message }, 500);
  }

  let row: any;
  try {
    row = await env.DB_D1.prepare(
      "SELECT ciphertext, nonce FROM user_keys WHERE user_id=? AND provider='openrouter'",
    )
      .bind(userId)
      .first();
  } catch (err) {
    return json({ error: (err as Error).message }, 500);
  }

  if (!row) {
    return json({ error: "No OAuth credential found" }, 404);
  }

  let key: string;
  try {
    key = await decryptCredential(
      row.ciphertext,
      row.nonce,
      userId,
      "openrouter",
      aesKey,
    );
  } catch (err) {
    return json({ error: (err as Error).message }, 500);
  }

  return json({ accessToken: key, provider: "openrouter", userId });
}

/**
 * Health check endpoint
 */
async function healthCheck(): Promise<Response> {
  return json({ status: "ok", service: "ashenai-oauth-gateway" });
}

/**
 * Main gateway fetch handler
 */
export default {
  async fetch(request: Request, env: any, ctx: any): Promise<Response> {
    const url = new URL(request.url);

    if (url.pathname.startsWith("/oauth/")) {
      const path = url.pathname;

      if (path === "/oauth/start") {
        return oauthStart(request, env);
      }

      // The browser-facing callback gets a branded HTML page; the legacy
      // webhook alias keeps the JSON API contract for programmatic callers.
      if (path === "/oauth/callback") {
        return oauthCallback(request, env, true);
      }

      if (path === "/oauth/webhook") {
        return oauthCallback(request, env, false);
      }

      if (path === "/oauth/key") {
        return oauthKey(request, env);
      }
    }

    // Authenticated diagnostic: confirms the D1 migration was applied.
    if (url.pathname === "/admin/d1-check") {
      if (!isGatewayAuthorized(request, env)) {
        return json({ error: "Unauthorized" }, 401);
      }
      try {
        const rows = await env.DB_D1.prepare(
          "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('users','user_keys','oauth_tickets')",
        ).all();
        const tables = (rows.results ?? []).map((row: any) => row.name);
        const ok = tables.length === 3;
        return json({ ok, tables }, ok ? 200 : 500);
      } catch (err) {
        return json({ error: (err as Error).message }, 500);
      }
    }

    if (url.pathname === "/health") {
      return healthCheck();
    }

    return new Response("Not Found", { status: 404 });
  },
};
