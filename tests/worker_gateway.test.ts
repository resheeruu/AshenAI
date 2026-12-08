import { describe, it, expect, vi } from "vitest";
import {
  generateTicket,
  verifyTicket,
  generatePKCEPair,
  exchangeCodeForTokens,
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

describe("constantTimeEqual", () => {
  it("returns true for equal strings and false for different ones", () => {
    expect(constantTimeEqual("abc", "abc")).toBe(true);
    expect(constantTimeEqual("abc", "abd")).toBe(false);
    expect(constantTimeEqual("abc", "abcd")).toBe(false);
  });
});
