import { AppError } from "../src/api/errors";
import { RESTORE_LOCK_WAIT_MS } from "../src/session/session";
import { apiError, fakeCrossTab, json, makeSession, memoryStore, mockGateway, tokens } from "./helpers";

describe("mobile (token mode)", () => {
  it("restores without the network when no refresh token is stored", async () => {
    const gateway = mockGateway({});
    const session = makeSession(gateway, { store: memoryStore(null) });
    await session.restore();
    expect(session.getSnapshot().status).toBe("signed-out");
    expect(gateway.calls).toHaveLength(0);
  });

  it("restores from the stored refresh token and stores the rotated one", async () => {
    const store = memoryStore("refresh-1");
    const gateway = mockGateway({ "POST /v1/auth/refresh": tokens });
    const session = makeSession(gateway, { store });
    await session.restore();
    expect(session.getSnapshot().status).toBe("signed-in");
    expect(await gateway.callsTo("POST /v1/auth/refresh")[0]?.json()).toEqual({ refresh_token: "refresh-1" });
    expect(store.value).toBe("refresh-2");
  });

  it("logs in: refresh token to secure storage, access token only in memory", async () => {
    const store = memoryStore();
    const gateway = mockGateway({ "POST /v1/auth/login": tokens, "GET /v1/users/me": json(200, {}) });
    const session = makeSession(gateway, { store });
    await session.logIn("ada@example.org", "correct horse");
    expect(store.value).toBe("refresh-2");
    expect(JSON.stringify(store.value)).not.toContain("access-1");
    expect(gateway.calls[0]?.headers.get("X-Session-Mode")).toBeNull();
    await session.api.GET("/v1/users/me");
    expect(gateway.callsTo("GET /v1/users/me")[0]?.headers.get("Authorization")).toBe("Bearer access-1");
  });

  it("keeps the refresh token when the server can't be reached on launch", async () => {
    const store = memoryStore("refresh-1");
    const gateway = mockGateway({
      "POST /v1/auth/refresh": () => {
        throw new TypeError("Network request failed");
      },
    });
    const session = makeSession(gateway, { store });
    await session.restore();
    expect(session.getSnapshot().status).toBe("unreachable");
    expect(store.value).toBe("refresh-1");
  });

  it("a refused refresh token on launch signs out quietly and forgets it", async () => {
    const store = memoryStore("refresh-old");
    const gateway = mockGateway({ "POST /v1/auth/refresh": apiError(401, "unauthorized", "Invalid token") });
    const session = makeSession(gateway, { store });
    await session.restore();
    expect(session.getSnapshot()).toEqual({ status: "signed-out", reason: null });
    expect(store.value).toBeNull();
    expect(gateway.callsTo("POST /v1/auth/refresh")).toHaveLength(1);
  });

  it("signs out: revokes this device's token, forgets it, tells other tabs", async () => {
    const store = memoryStore();
    const crossTab = fakeCrossTab();
    const gateway = mockGateway({ "POST /v1/auth/login": tokens, "POST /v1/auth/logout": json(204) });
    const session = makeSession(gateway, { store, crossTab });
    await session.logIn("a@b.co", "pw");
    await session.signOut();
    expect(await gateway.callsTo("POST /v1/auth/logout")[0]?.json()).toEqual({ refresh_token: "refresh-2" });
    expect(store.value).toBeNull();
    expect(session.getSnapshot()).toEqual({ status: "signed-out", reason: "signed-out" });
    expect(crossTab.published).toEqual(["signed-in", "signed-out"]);
  });

  it("signs out locally even when offline", async () => {
    const store = memoryStore();
    const gateway = mockGateway({
      "POST /v1/auth/login": tokens,
      "POST /v1/auth/logout": () => {
        throw new TypeError("offline");
      },
    });
    const session = makeSession(gateway, { store });
    await session.logIn("a@b.co", "pw");
    await session.signOut();
    expect(session.getSnapshot().status).toBe("signed-out");
    expect(store.value).toBeNull();
  });

  it("signs out everywhere with the bearer token; a failure keeps the session", async () => {
    let fail = true;
    const gateway = mockGateway({
      "POST /v1/auth/login": tokens,
      "POST /v1/auth/logout-all": () => (fail ? apiError(503, "service_unavailable", "auth down: Traceback ...") : json(204)),
    });
    const session = makeSession(gateway);
    await session.logIn("a@b.co", "pw");
    await expect(session.signOutEverywhere()).rejects.toBeInstanceOf(AppError);
    expect(session.getSnapshot().status).toBe("signed-in");
    fail = false;
    await session.signOutEverywhere();
    expect(gateway.callsTo("POST /v1/auth/logout-all").at(-1)?.headers.get("Authorization")).toBe("Bearer access-1");
    expect(session.getSnapshot()).toEqual({ status: "signed-out", reason: "everywhere" });
  });
});

describe("refresh and retry", () => {
  function expiringGateway(extra: Record<string, unknown> = {}) {
    let refreshes = 0;
    const gateway = mockGateway({
      "POST /v1/auth/login": tokens,
      "POST /v1/auth/refresh": async () => {
        refreshes += 1;
        await new Promise((resolve) => setTimeout(resolve, 5));
        return json(200, { access_token: `access-new-${String(refreshes)}`, refresh_token: `refresh-new-${String(refreshes)}`, token_type: "bearer" });
      },
      "GET /v1/users/me": (request: Request) =>
        request.headers.get("Authorization") === "Bearer access-1" ? apiError(401, "unauthorized", "Expired") : json(200, { ok: true }),
      ...extra,
    });
    return { gateway, refreshes: () => refreshes };
  }

  it("refreshes once on a 401 and retries the call once, with the new token", async () => {
    const { gateway, refreshes } = expiringGateway();
    const session = makeSession(gateway);
    await session.logIn("a@b.co", "pw");
    const { data, response } = await session.api.GET("/v1/users/me");
    expect(response.status).toBe(200);
    expect(data).toEqual({ ok: true });
    expect(refreshes()).toBe(1);
    const me = gateway.callsTo("GET /v1/users/me");
    expect(me).toHaveLength(2);
    expect(me[1]?.headers.get("Authorization")).toBe("Bearer access-new-1");
  });

  it("is single-flight: concurrent 401s share one refresh", async () => {
    const { gateway, refreshes } = expiringGateway();
    const crossTab = fakeCrossTab();
    const session = makeSession(gateway, { crossTab });
    await session.logIn("a@b.co", "pw");
    const results = await Promise.all([session.api.GET("/v1/users/me"), session.api.GET("/v1/users/me"), session.api.GET("/v1/users/me")]);
    expect(results.map((result) => result.response.status)).toEqual([200, 200, 200]);
    expect(refreshes()).toBe(1);
    expect(crossTab.exclusive).toBe(1);
  });

  it("doesn't refresh again when the token was renewed while the call was in flight", async () => {
    const { gateway, refreshes } = expiringGateway({
      // Slow: its 401 arrives after another call has already refreshed.
      "GET /v1/users/me/settings": async (request: Request) => {
        await new Promise((resolve) => setTimeout(resolve, 40));
        return request.headers.get("Authorization") === "Bearer access-1" ? apiError(401, "unauthorized", "Expired") : json(200, { ok: true });
      },
    });
    const session = makeSession(gateway);
    await session.logIn("a@b.co", "pw");
    const slow = session.api.GET("/v1/users/me/settings");
    const fast = await session.api.GET("/v1/users/me");
    expect(fast.response.status).toBe(200);
    const { response } = await slow;
    expect(response.status).toBe(200);
    expect(refreshes()).toBe(1);
    const settings = gateway.callsTo("GET /v1/users/me/settings");
    expect(settings.map((call) => call.headers.get("Authorization"))).toEqual(["Bearer access-1", "Bearer access-new-1"]);
  });

  it("never retries a request sent while person A was signed in under person B", async () => {
    const gateway = mockGateway({
      "POST /v1/auth/login": async (request: Request) => {
        const { email } = (await request.json()) as { email: string };
        const who = email.startsWith("a") ? "a" : "b";
        return json(200, { access_token: `access-${who}`, refresh_token: `refresh-${who}`, token_type: "bearer" });
      },
      "POST /v1/auth/logout": json(200, { message: "Logged out" }),
      "POST /v1/auth/refresh": json(200, { access_token: "access-b2", refresh_token: "refresh-b2", token_type: "bearer" }),
      // Slow: A's request answers after A signed out and B signed in.
      "GET /v1/users/me": async () => {
        await new Promise((resolve) => setTimeout(resolve, 40));
        return apiError(401, "unauthorized", "Expired");
      },
    });
    const session = makeSession(gateway);
    await session.logIn("a@b.co", "pw");
    const fromA = session.api.GET("/v1/users/me");
    await session.signOut();
    await session.logIn("b@b.co", "pw");
    const { response } = await fromA;
    expect(response.status).toBe(401);
    const me = gateway.callsTo("GET /v1/users/me");
    expect(me.map((call) => call.headers.get("Authorization"))).toEqual(["Bearer access-a"]);
    expect(gateway.callsTo("POST /v1/auth/refresh")).toHaveLength(0);
    expect(session.getSnapshot().status).toBe("signed-in");
  });

  it("retries only once: a second 401 is returned, not looped", async () => {
    const gateway = mockGateway({
      "POST /v1/auth/login": tokens,
      "POST /v1/auth/refresh": tokens,
      "DELETE /v1/users/me": apiError(401, "unauthorized", "Wrong password"),
    });
    const session = makeSession(gateway);
    await session.logIn("a@b.co", "pw");
    const { response } = await session.api.DELETE("/v1/users/me", { body: { password: "wrong" } });
    expect(response.status).toBe(401);
    expect(gateway.callsTo("DELETE /v1/users/me")).toHaveLength(2);
    expect(await gateway.callsTo("DELETE /v1/users/me")[1]?.json()).toEqual({ password: "wrong" });
    expect(session.getSnapshot().status).toBe("signed-in");
  });

  it("ends the session when the refresh is refused", async () => {
    const store = memoryStore();
    const gateway = mockGateway({
      "POST /v1/auth/login": tokens,
      "POST /v1/auth/refresh": apiError(401, "unauthorized", "Revoked"),
      "GET /v1/users/me": apiError(401, "unauthorized", "Expired"),
    });
    const session = makeSession(gateway, { store });
    await session.logIn("a@b.co", "pw");
    const { response } = await session.api.GET("/v1/users/me");
    expect(response.status).toBe(401);
    expect(session.getSnapshot()).toEqual({ status: "signed-out", reason: "expired" });
    expect(store.value).toBeNull();
  });

  it("never refreshes on the auth routes (a 401 there means wrong credentials)", async () => {
    const gateway = mockGateway({
      "POST /v1/auth/login": apiError(401, "unauthorized", "Invalid email or password"),
      "POST /v1/auth/refresh": tokens,
    });
    const session = makeSession(gateway);
    await expect(session.logIn("a@b.co", "nope")).rejects.toMatchObject({ kind: "unauthorized" });
    expect(gateway.callsTo("POST /v1/auth/refresh")).toHaveLength(0);
  });

  it("sends no Authorization header when signed out", async () => {
    const gateway = mockGateway({ "GET /v1/community/impact": json(200, {}) });
    const session = makeSession(gateway);
    await session.api.GET("/v1/community/impact", { params: { query: { period: "today" } } });
    expect(gateway.calls[0]?.headers.get("Authorization")).toBeNull();
  });
});

describe("web (cookie mode)", () => {
  it("logs in with X-Session-Mode: cookie and credentials, and keeps nothing in storage", async () => {
    const store = memoryStore();
    const gateway = mockGateway({ "POST /v1/auth/login": { access_token: "access-1", token_type: "bearer" } });
    const session = makeSession(gateway, { mode: "cookie", store });
    await session.logIn("a@b.co", "pw");
    const login = gateway.callsTo("POST /v1/auth/login")[0];
    expect(login?.headers.get("X-Session-Mode")).toBe("cookie");
    expect(login?.credentials).toBe("include");
    expect(store.value).toBeNull();
    expect(session.getSnapshot().status).toBe("signed-in");
  });

  it("refreshes with the cookie (no body), under the cross-tab lock", async () => {
    const crossTab = fakeCrossTab();
    const gateway = mockGateway({ "POST /v1/auth/refresh": { access_token: "access-9", token_type: "bearer" } });
    const session = makeSession(gateway, { mode: "cookie", crossTab });
    await session.restore();
    const refresh = gateway.callsTo("POST /v1/auth/refresh")[0];
    expect(refresh?.headers.get("X-Session-Mode")).toBe("cookie");
    expect(refresh?.credentials).toBe("include");
    expect(await refresh?.text()).toBe("");
    expect(crossTab.exclusive).toBe(1);
    expect(session.getSnapshot().status).toBe("signed-in");
  });

  it("a plain expired session makes exactly one refresh call", async () => {
    const gateway = mockGateway({ "POST /v1/auth/refresh": apiError(401, "unauthorized", "No cookie") });
    const session = makeSession(gateway, { mode: "cookie" });
    await session.restore();
    expect(gateway.callsTo("POST /v1/auth/refresh")).toHaveLength(1);
    expect(session.getSnapshot().status).toBe("signed-out");
  });

  it("at launch, waits for another tab at most 5 s and makes one attempt", async () => {
    const crossTab = fakeCrossTab({ waited: true });
    const gateway = mockGateway({ "POST /v1/auth/refresh": apiError(401, "unauthorized", "No cookie") });
    const session = makeSession(gateway, { mode: "cookie", crossTab });
    await session.restore();
    expect(crossTab.lastOptions).toEqual({ maxWaitMs: RESTORE_LOCK_WAIT_MS });
    expect(RESTORE_LOCK_WAIT_MS).toBe(5_000);
    expect(gateway.callsTo("POST /v1/auth/refresh")).toHaveLength(1);
    expect(session.getSnapshot().status).toBe("signed-out");
  });

  it("after waiting for another tab's refresh, tries a refused refresh once more (the cookie just rotated)", async () => {
    let calls = 0;
    const gateway = mockGateway({
      "POST /v1/auth/refresh": () => {
        calls += 1;
        return calls === 1 ? apiError(401, "unauthorized", "Rotated") : json(200, { access_token: "access-2", token_type: "bearer" });
      },
    });
    const session = makeSession(gateway, { mode: "cookie", crossTab: fakeCrossTab({ waited: true }) });
    await expect(session.refresh()).resolves.toBe("access-2");
    expect(calls).toBe(2);
    expect(session.getSnapshot().status).toBe("signed-in");
  });

  it("after waiting, gives up after the second 401", async () => {
    const gateway = mockGateway({ "POST /v1/auth/refresh": apiError(401, "unauthorized", "No cookie") });
    const session = makeSession(gateway, { mode: "cookie", crossTab: fakeCrossTab({ waited: true }) });
    await expect(session.refresh()).resolves.toBeNull();
    expect(gateway.callsTo("POST /v1/auth/refresh")).toHaveLength(2);
  });

  it("follows other tabs: signed out there, signed out here (without echoing)", async () => {
    const crossTab = fakeCrossTab();
    const gateway = mockGateway({ "POST /v1/auth/login": { access_token: "a", token_type: "bearer" } });
    const session = makeSession(gateway, { mode: "cookie", crossTab });
    await session.logIn("a@b.co", "pw");
    crossTab.emit("signed-out");
    await Promise.resolve();
    expect(session.getSnapshot()).toEqual({ status: "signed-out", reason: "other-tab" });
    expect(crossTab.published).toEqual(["signed-in"]);
  });

  it("signs out with the cookie and clears it after the account is deleted", async () => {
    const gateway = mockGateway({ "POST /v1/auth/login": { access_token: "a", token_type: "bearer" }, "POST /v1/auth/logout": json(204) });
    const session = makeSession(gateway, { mode: "cookie" });
    await session.logIn("a@b.co", "pw");
    await session.accountDeleted();
    const logout = gateway.callsTo("POST /v1/auth/logout")[0];
    expect(logout?.headers.get("X-Session-Mode")).toBe("cookie");
    expect(session.getSnapshot()).toEqual({ status: "signed-out", reason: "deleted" });
  });
});

describe("another account on the shared cookie", () => {
  const tokenOf = (sub: string, n: number) => `h.${btoa(JSON.stringify({ sub, n })).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_")}.s`;

  async function refreshedAs(sub: string) {
    const fresh = tokenOf(sub, 2);
    const crossTab = fakeCrossTab();
    const gateway = mockGateway({
      "POST /v1/auth/login": { access_token: tokenOf("ada", 1), token_type: "bearer" },
      "POST /v1/auth/refresh": { access_token: fresh, token_type: "bearer" },
      "GET /v1/users/me": (request: Request) => (request.headers.get("Authorization") === `Bearer ${fresh}` ? json(200, {}) : apiError(401, "unauthorized", "Expired")),
    });
    const session = makeSession(gateway, { mode: "cookie", crossTab });
    await session.logIn("a@b.co", "pw");
    expect(session.person).toBe("ada");
    const { response } = await session.api.GET("/v1/users/me");
    return { gateway, session, crossTab, response };
  }

  it("signs this tab out, sends nothing as the other person, and leaves their tab alone", async () => {
    const { gateway, session, crossTab, response } = await refreshedAs("tom");
    expect(response.status).toBe(401);
    expect(session.getSnapshot()).toEqual({ status: "signed-out", reason: "other-account" });
    expect(session.person).toBeNull();
    expect(gateway.callsTo("GET /v1/users/me")).toHaveLength(1);
    expect(crossTab.published).toEqual(["signed-in"]);
  });

  it("carries on for the same person", async () => {
    const { session, response } = await refreshedAs("ada");
    expect(response.status).toBe(200);
    expect(session.getSnapshot().status).toBe("signed-in");
  });
});
