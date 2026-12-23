import { describe, expect, it } from "vitest";
import { createApiClient, type LoggedSubmission } from "../src/index.js";
import { ACTIVITY_ID, BASE, json, mockFetch } from "./helpers.js";

describe("base URL and paths", () => {
  it("sends spec paths under /v1 on the base URL, with typed query parameters", async () => {
    const mock = mockFetch(json(200, { items: [], total: 0, limit: 5, offset: 10 }));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch });

    const { data, error } = await client.GET("/v1/activities/", { params: { query: { limit: 5, offset: 10 } } });

    expect(error).toBeUndefined();
    expect(data?.items).toEqual([]);
    const request = mock.only();
    expect(request.method).toBe("GET");
    expect(request.url).toBe(`${BASE}/v1/activities/?limit=5&offset=10`);
  });

  it("fills path parameters", async () => {
    const mock = mockFetch(json(200, {}));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch });

    await client.GET("/v1/activities/{activity_id}", { params: { path: { activity_id: ACTIVITY_ID } } });

    expect(mock.only().url).toBe(`${BASE}/v1/activities/${ACTIVITY_ID}`);
  });

  it("keeps a proxy prefix and drops trailing slashes", async () => {
    const mock = mockFetch(json(200, {}));
    const client = createApiClient({ baseUrl: "https://ecorise.example/api//", fetch: mock.fetch });

    await client.GET("/v1/users/me");

    expect(mock.only().url).toBe("https://ecorise.example/api/v1/users/me");
  });

  it("rejects a missing base URL and one that already ends with /v1", () => {
    expect(() => createApiClient({ baseUrl: "  " })).toThrow(/baseUrl is required/);
    expect(() => createApiClient({ baseUrl: `${BASE}/v1/` })).toThrow(/must not end with \/v1/);
  });
});

describe("access token", () => {
  it("adds Authorization: Bearer when the getter returns a token", async () => {
    const mock = mockFetch(json(200, {}));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, getAccessToken: () => "tok-123" });

    await client.GET("/v1/users/me");

    expect(mock.only().headers.get("Authorization")).toBe("Bearer tok-123");
  });

  it("awaits an async getter, on every request", async () => {
    const mock = mockFetch(json(200, {}), json(200, {}));
    let token = "first";
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, getAccessToken: () => Promise.resolve(token) });

    await client.GET("/v1/users/me");
    token = "second";
    await client.GET("/v1/users/me");

    expect(mock.requests.map((r) => r.headers.get("Authorization"))).toEqual(["Bearer first", "Bearer second"]);
  });

  it("sends no Authorization when signed out or without a getter", async () => {
    const signedOut = mockFetch(json(200, {}));
    await createApiClient({ baseUrl: BASE, fetch: signedOut.fetch, getAccessToken: () => null }).GET("/v1/users/me");
    const noGetter = mockFetch(json(200, {}));
    await createApiClient({ baseUrl: BASE, fetch: noGetter.fetch }).GET("/v1/users/me");

    expect(signedOut.only().headers.has("Authorization")).toBe(false);
    expect(noGetter.only().headers.has("Authorization")).toBe(false);
  });

  it("leaves an explicit Authorization header alone", async () => {
    const mock = mockFetch(json(200, {}));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, getAccessToken: () => "from-getter" });

    await client.GET("/v1/users/me", { headers: { Authorization: "Bearer explicit" } });

    expect(mock.only().headers.get("Authorization")).toBe("Bearer explicit");
  });
});

describe("web session cookie (ADR 0008)", () => {
  const tokenBody = { access_token: "a", token_type: "bearer" };

  it("sends X-Session-Mode: cookie with credentials on login, refresh and logout", async () => {
    const mock = mockFetch(json(200, tokenBody), json(200, tokenBody), new Response(null, { status: 204 }));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, sessionMode: "cookie" });

    await client.POST("/v1/auth/login", { body: { email: "sam@example.org", password: "pw" } });
    await client.POST("/v1/auth/refresh");
    await client.POST("/v1/auth/logout");

    expect(mock.requests.map((r) => new URL(r.url).pathname)).toEqual([
      "/v1/auth/login",
      "/v1/auth/refresh",
      "/v1/auth/logout",
    ]);
    for (const request of mock.requests) {
      expect(request.headers.get("X-Session-Mode")).toBe("cookie");
      expect(request.credentials).toBe("include");
    }
  });

  it("keeps the body when it rebuilds the request", async () => {
    const mock = mockFetch(json(200, tokenBody));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, sessionMode: "cookie" });

    await client.POST("/v1/auth/login", { body: { email: "sam@example.org", password: "pw" } });

    expect(await mock.only().json()).toEqual({ email: "sam@example.org", password: "pw" });
  });

  it("sends credentials but no session header on logout-all (it clears the cookie)", async () => {
    const mock = mockFetch(new Response(null, { status: 204 }));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, sessionMode: "cookie", getAccessToken: () => "t" });

    await client.POST("/v1/auth/logout-all");

    const request = mock.only();
    expect(request.credentials).toBe("include");
    expect(request.headers.has("X-Session-Mode")).toBe(false);
    expect(request.headers.get("Authorization")).toBe("Bearer t");
  });

  it("sends neither on other routes", async () => {
    const mock = mockFetch(json(200, {}));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, sessionMode: "cookie" });

    await client.GET("/v1/users/me");

    const request = mock.only();
    expect(request.headers.has("X-Session-Mode")).toBe(false);
    expect(request.credentials).not.toBe("include");
  });

  it("sends neither in token mode (the default), where the refresh token is in the body", async () => {
    const mock = mockFetch(json(200, { ...tokenBody, refresh_token: "r2" }));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch });

    const { data } = await client.POST("/v1/auth/refresh", { body: { refresh_token: "r1" } });

    const request = mock.only();
    expect(request.headers.has("X-Session-Mode")).toBe(false);
    expect(request.credentials).not.toBe("include");
    expect(await request.json()).toEqual({ refresh_token: "r1" });
    expect(data?.refresh_token).toBe("r2");
  });
});

describe("logging an activity", () => {
  const logged: LoggedSubmission = {
    id: "0b6f7d0e-9c1a-4b8e-8f3e-2d4c6a8b0e1f",
    user_id: "5a4b3c2d-1e0f-4a9b-8c7d-6e5f4a3b2c1d",
    activity_id: ACTIVITY_ID,
    earned_points: 10,
    impact: { co2_kg: 2.52 },
    proof_url: null,
    notes: null,
    created_at: "2026-12-22T09:30:00Z",
    attributes: { distance_km: 12 },
    together: {
      activity_id: ACTIVITY_ID,
      period: "today",
      since: "2026-12-22",
      people: 214,
      others: 213,
      logs: 230,
      impact: { co2_kg: 540.2 },
      cheers: 31,
      cheered: false,
    },
  };

  it("posts the typed body with the Idempotency-Key header and returns the typed submission", async () => {
    const mock = mockFetch(json(201, logged, { "Idempotent-Replayed": "true" }));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, getAccessToken: () => "t" });

    const { data, error, response } = await client.POST("/v1/activities/log", {
      params: { header: { "Idempotency-Key": "key-1" } },
      body: { activity_id: ACTIVITY_ID, attributes: { distance_km: 12 } },
    });

    const request = mock.only();
    expect(request.method).toBe("POST");
    expect(request.url).toBe(`${BASE}/v1/activities/log`);
    expect(request.headers.get("Idempotency-Key")).toBe("key-1");
    expect(request.headers.get("Content-Type")).toBe("application/json");
    expect(await request.json()).toEqual({ activity_id: ACTIVITY_ID, attributes: { distance_km: 12 } });
    expect(error).toBeUndefined();
    expect(response.headers.get("Idempotent-Replayed")).toBe("true");
    expect(data?.together?.others).toBe(213);
    expect(data?.impact?.["co2_kg"]).toBe(2.52);
  });
});

describe("204 No Content", () => {
  it("resolves with no data and no error", async () => {
    const mock = mockFetch(new Response(null, { status: 204 }));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, getAccessToken: () => "t" });

    const { data, error, response } = await client.DELETE("/v1/users/me/avatar");

    expect(response.status).toBe(204);
    expect(data).toBeUndefined();
    expect(error).toBeUndefined();
  });
});

describe("network failure", () => {
  it("rejects like fetch does", async () => {
    const client = createApiClient({
      baseUrl: BASE,
      fetch: () => Promise.reject(new TypeError("Failed to fetch")),
    });

    await expect(client.GET("/v1/activities/")).rejects.toThrow("Failed to fetch");
  });
});
