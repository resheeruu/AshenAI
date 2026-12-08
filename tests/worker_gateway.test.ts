import { describe, it, expect, vi } from "vitest";
import worker, {
  generateTicket,
  verifyTicket,
  generatePKCEPair,
  exchangeCodeForTokens,
  renderCallbackPage,
  callbackHtmlResponse,
  CALLBACK_TITLE,
  callbackMarkerKey,
  wasCallbackSeen,
  markCallbackSeen,
  isGatewayAuthorized,
  constantTimeEqual,
} from "../worker_gateway";

function b64url(bytes: Uint8Array): string {
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function secret(): Uint8Array {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return bytes;
}

function ticketParts(ticket: string): string[] {
  return ticket.split(":");
}

describe("OAuth ticket", () => {
  it("generates a ticket with the documented 5-component format", async () => {
    const s = secret();
    const ticket = await generateTicket(12345, s, 300);
    const parts = ticketParts(ticket);
    expect(parts).toHaveLength(5);
    expect(parts[0]).toBeTruthy();
    expect(parts[1]).toBe("12345");
    expect(parts[2]).toBeTruthy();
    expect(parts[3]).toBeTruthy();
    expect(parts[4]).toBeTruthy();
  });

  it("verifies a freshly issued ticket and returns the userId", async () => {
    const s = secret();
    const ticket = await generateTicket(12345, s, 300);
    const parsed = await verifyTicket(ticket, s);
    expect(parsed).not.toBeNull();
    expect(parsed!.userId).toBe(12345);
  });

  it("rejects a ticket signed with a different secret", async () => {
    const a = secret();
    const b = secret();
    const ticket = await generateTicket(12345, a, 300);
    expect(await verifyTicket(ticket, b)).toBeNull();
  });

  it("rejects a tampered ticket (signature covers all fields)", async () => {
    const s = secret();
    const ticket = await generateTicket(12345, s, 300);
    const parts = ticketParts(ticket);
    parts[1] = "99999";
    const tampered = parts.join(":");
    expect(await verifyTicket(tampered, s)).toBeNull();
  });

  it("rejects an expired ticket", async () => {
    const s = secret();
    const nowSpy = vi.spyOn(Date, "now");
    nowSpy.mockReturnValue(Date.UTC(2026, 0, 1, 0, 0, 0));
    const ticket = await generateTicket(12345, s, 300);
    nowSpy.mockReturnValue(Date.UTC(2026, 0, 1, 0, 30, 0));
    const parsed = await verifyTicket(ticket, s);
    nowSpy.mockRestore();
    expect(parsed).toBeNull();
  });

  it("rejects a future-dated ticket", async () => {
    const s = secret();
    const issuedAt = 4102444800; // far future
    const expiration = issuedAt + 300;
    const payload = `ticketid:1:${issuedAt}:${expiration}`;
    const mac = new Uint8Array(s.length + payload.length);
    mac.set(s, 0);
    mac.set(new TextEncoder().encode(payload), s.length);
    const signature = b64url(
      new Uint8Array(await crypto.subtle.digest("SHA-256", mac)),
    );
    const futureTicket = `ticketid:1:${issuedAt}:${expiration}:${signature}`;
    expect(await verifyTicket(futureTicket, s)).toBeNull();
  });
});

describe("PKCE (S256)", () => {
  it("produces a verifier/challenge pair where challenge = SHA256(verifier)", async () => {
    const { codeVerifier, codeChallenge } = await generatePKCEPair();
    expect(codeVerifier.length).toBeGreaterThanOrEqual(43);
    expect(codeVerifier.length).toBeLessThanOrEqual(128);
    const expected = b64url(
      new Uint8Array(
        await crypto.subtle.digest(
          "SHA-256",
          new TextEncoder().encode(codeVerifier),
        ),
      ),
    );
    expect(codeChallenge).toBe(expected);
  });
});

describe("OpenRouter PKCE token exchange", () => {
  it("reads the user API key from the documented { key } response", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        new Response(
          JSON.stringify({ key: "sk-or-test-key", user_id: "user_123" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    try {
      const result = await exchangeCodeForTokens("auth-code", "verifier");
      expect(result.apiKey).toBe("sk-or-test-key");
      expect(result.userId).toBe("user_123");

      const [endpoint, init] = fetchSpy.mock.calls[0];
      expect(String(endpoint)).toBe("https://openrouter.ai/api/v1/auth/keys");
      expect(JSON.parse(String(init?.body))).toEqual({
        code: "auth-code",
        code_verifier: "verifier",
        code_challenge_method: "S256",
      });
    } finally {
      fetchSpy.mockRestore();
    }
  });

  it("rejects a failed exchange instead of returning an empty key", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response("bad request", { status: 400 }));
    try {
      await expect(
        exchangeCodeForTokens("bad-code", "verifier"),
      ).rejects.toThrow("OpenRouter token exchange failed: 400");
    } finally {
      fetchSpy.mockRestore();
    }
  });
});

describe("gateway authentication (bot-to-Worker only)", () => {
  const authorized = { GATEWAY_AUTH_SECRET: "gateway-secret" };

  it("accepts the exact bearer secret", () => {
    const req = new Request("https://gw/oauth/key?userId=1", {
      headers: { Authorization: "Bearer gateway-secret" },
    });
    expect(isGatewayAuthorized(req, authorized)).toBe(true);
  });

  it("rejects missing, wrong, and unconfigured secrets", () => {
    expect(
      isGatewayAuthorized(
        new Request("https://gw/oauth/key?userId=1"),
        authorized,
      ),
    ).toBe(false);
    expect(
      isGatewayAuthorized(
        new Request("https://gw/oauth/key?userId=1", {
          headers: { Authorization: "Bearer wrong" },
        }),
        authorized,
      ),
    ).toBe(false);
    expect(
      isGatewayAuthorized(
        new Request("https://gw/oauth/key?userId=1", {
          headers: { Authorization: "Bearer gateway-secret" },
        }),
        {},
      ),
    ).toBe(false); // fail closed when the Worker secret is missing
  });

  it("denies /oauth/key without auth before any storage access", async () => {
    const res = await worker.fetch(
      new Request("https://gw/oauth/key?userId=1"),
      authorized,
      {} as any,
    );
    expect(res.status).toBe(401);
    expect(await res.json()).toEqual({ error: "Unauthorized" });
  });

  it("denies /oauth/start without auth", async () => {
    const res = await worker.fetch(
      new Request("https://gw/oauth/start?userId=1"),
      authorized,
      {} as any,
    );
    expect(res.status).toBe(401);
  });

  it("reads a credential whose D1 BLOBs came back as index objects", async () => {
    const raw = "29sLvtRi/wAH/BOTt8hOrymj/3maOMnMMUPtwR0bvag=";
    const bin = atob(raw);
    const keyBytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) keyBytes[i] = bin.charCodeAt(i);
    const key = await crypto.subtle.importKey(
      "raw",
      keyBytes,
      "AES-GCM",
      false,
      ["encrypt", "decrypt"],
    );
    const nonce = crypto.getRandomValues(new Uint8Array(12));
    const aad = new TextEncoder().encode("1:openrouter");
    const ciphertext = await crypto.subtle.encrypt(
      { name: "AES-GCM", iv: nonce, additionalData: aad },
      key,
      new TextEncoder().encode("sk-or-test"),
    );
    const asIndexObject = (value: Uint8Array | ArrayBuffer) => {
      const bytes = value instanceof Uint8Array ? value : new Uint8Array(value);
      return Object.fromEntries([...bytes].map((b, i) => [String(i), b]));
    };
    const fakeD1 = {
      prepare: () => ({
        bind: () => ({
          first: async () => ({
            ciphertext: asIndexObject(ciphertext),
            nonce: asIndexObject(nonce),
          }),
        }),
      }),
    };
    const res = await worker.fetch(
      new Request("https://gw/oauth/key?userId=1", {
        headers: { Authorization: "Bearer gateway-secret" },
      }),
      {
        GATEWAY_AUTH_SECRET: "gateway-secret",
        MASTER_KEY_B64: raw,
        DB_D1: fakeD1,
      },
      {} as any,
    );
    expect(res.status).toBe(200);
    expect(((await res.json()) as { accessToken: string }).accessToken).toBe(
      "sk-or-test",
    );
  });

  it("surfaces D1/decrypt failures as JSON instead of an uncaught 1101", async () => {
    const failingD1 = {
      prepare: () => ({
        bind: () => ({
          first: async () => {
            throw new Error("D1 read failed");
          },
        }),
      }),
    };
    const res = await worker.fetch(
      new Request("https://gw/oauth/key?userId=1", {
        headers: { Authorization: "Bearer gateway-secret" },
      }),
      {
        GATEWAY_AUTH_SECRET: "gateway-secret",
        MASTER_KEY_B64: "29sLvtRi/wAH/BOTt8hOrymj/3maOMnMMUPtwR0bvag=",
        DB_D1: failingD1,
      },
      {} as any,
    );
    expect(res.status).toBe(500);
    expect(await res.json()).toEqual({ error: "D1 read failed" });
  });

  it("authenticates the D1 diagnostic and reports applied tables", async () => {
    const unauth = await worker.fetch(
      new Request("https://gw/admin/d1-check"),
      authorized,
      {} as any,
    );
    expect(unauth.status).toBe(401);

    const fakeD1 = {
      prepare: () => ({
        all: async () => ({
          results: [
            { name: "users" },
            { name: "user_keys" },
            { name: "oauth_tickets" },
          ],
        }),
      }),
    };
    const res = await worker.fetch(
      new Request("https://gw/admin/d1-check", {
        headers: { Authorization: "Bearer gateway-secret" },
      }),
      { ...authorized, DB_D1: fakeD1 },
      {} as any,
    );
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({
      ok: true,
      tables: ["users", "user_keys", "oauth_tickets"],
    });
  });
});

describe("OAuth callback HTML page", () => {
  it("uses the title OpenRouter reads for the Key label and success copy", () => {
    const html = renderCallbackPage("success");
    expect(html).toContain(`<title>${CALLBACK_TITLE}</title>`);
    expect(html).toContain("<title>AshenAI · OpenRouter</title>");
    expect(html).toContain("Connected to AshenAI");
    expect(html).toContain("close this tab");
    expect(html).toContain("Discord");
    // Documented forge palette and inline hexagon/flame mark, no emoji.
    expect(html).toContain("#E8590C");
    expect(html).toContain("#121212");
    expect(html).toContain("<svg");
    expect(html).not.toMatch(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}]/u);
  });

  it("serves the page as UTF-8 HTML with caching disabled", () => {
    const res = callbackHtmlResponse("success");
    expect(res.headers.get("Content-Type")).toBe("text/html; charset=utf-8");
    expect(res.headers.get("Cache-Control")).toBe("no-store");
    expect(res.status).toBe(200);
  });

  it("renders a specific escaped reason and a re-run /setup prompt", () => {
    const reason = '<script>alert("x")</script> bad state';
    const html = renderCallbackPage("error", reason);
    expect(html).toContain("<title>AshenAI · OpenRouter</title>");
    expect(html).toContain("&lt;script&gt;");
    expect(html).not.toContain("<script>alert");
    expect(html).toContain("bad state");
    expect(html).toContain("/setup");
  });
});

describe("callback duplicate-load idempotency", () => {
  it("derives a stable hashed KV key that hides the raw state", async () => {
    const a = await callbackMarkerKey("ticket-state");
    expect(a).toBe(await callbackMarkerKey("ticket-state"));
    expect(a).not.toBe(await callbackMarkerKey("other-state"));
    expect(a.startsWith("consumed:")).toBe(true);
    expect(a).not.toContain("ticket-state");
    expect(a.length).toBeGreaterThan(20);
  });

  it("remembers a consumed callback for a 60-second window", async () => {
    const store = new Map<string, { value: string; ttl: number }>();
    const env = {
      KV_NAMESPACE: {
        get: async (key: string) => store.get(key)?.value ?? null,
        put: async (
          key: string,
          value: string,
          opts: { expirationTtl: number },
        ) => {
          store.set(key, { value, ttl: opts.expirationTtl });
        },
      },
    };
    expect(await wasCallbackSeen(env, "state-1")).toBe(false);
    await markCallbackSeen(env, "state-1");
    expect(await wasCallbackSeen(env, "state-1")).toBe(true);
    expect(store.get(await callbackMarkerKey("state-1"))?.ttl).toBe(60);
    expect(await wasCallbackSeen(env, "state-2")).toBe(false);
  });
});

describe("constantTimeEqual", () => {
  it("returns true for equal strings and false for different ones", () => {
    expect(constantTimeEqual("abc", "abc")).toBe(true);
    expect(constantTimeEqual("abc", "abd")).toBe(false);
    expect(constantTimeEqual("abc", "abcd")).toBe(false);
  });
});
