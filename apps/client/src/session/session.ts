// The session, per ADR 0008 and docs/frontend-guidelines.md section 2:
// - the access token lives in this object's memory only (never in storage, URLs or logs);
// - web ("cookie" mode): the refresh token is the gateway's httpOnly cookie. Refresh is
//   single-flight inside the tab and across tabs (Web Locks). A refresh that had to wait for
//   another tab's and then gets a 401 is tried once more (the cookie may have just rotated);
// - mobile ("token" mode): the refresh token is in the platform's secure storage
//   (expo-secure-store: Keychain / Keystore), rotated on every refresh;
// - an API call that gets a 401 is retried once. If the access token changed while it was in
//   flight, the retry uses the new one without refreshing; otherwise it refreshes first. If the
//   refresh is refused the person is signed out.
import { createApiClient, type ApiClient, type SessionMode, type TokenPair } from "@ecorise/api-client";
import { AppError, fromResponse, fromThrown, unwrap } from "../api/errors";
import type { Fetch } from "../api/http";

export type SessionStatus = "restoring" | "signed-in" | "signed-out" | "unreachable";

/** Why the last session ended, so the welcome screen can say something kind. */
export type SignOutReason = "signed-out" | "everywhere" | "expired" | "deleted" | "password-changed" | "other-tab" | "other-account";

export interface SessionSnapshot {
  status: SessionStatus;
  reason: SignOutReason | null;
}

/** Where the refresh token is kept between launches. Web keeps none (the cookie is the store). */
export interface RefreshTokenStore {
  get(): Promise<string | null>;
  set(token: string): Promise<void>;
  clear(): Promise<void>;
}

export type CrossTabEvent = "signed-in" | "signed-out";

/** Coordination between tabs (web); a no-op on mobile, where there is one app instance. */
export interface CrossTab {
  /**
   * Runs `task` while no other tab runs one under the same lock. `waited` says whether another
   * tab held the lock first (so it may have just rotated the shared cookie). `maxWaitMs` caps
   * the wait for another tab; after it the task runs anyway.
   */
  runExclusive<T>(task: (waited: boolean) => Promise<T>, options?: { maxWaitMs?: number }): Promise<T>;
  publish(event: CrossTabEvent): void;
  subscribe(listener: (event: CrossTabEvent) => void): () => void;
}

export interface SessionOptions {
  baseUrl: string;
  mode: SessionMode;
  store: RefreshTokenStore;
  crossTab: CrossTab;
  /** The network (already with a timeout). */
  fetch: Fetch;
}

/**
 * At launch, how long to wait for another tab's refresh before refreshing anyway. With one
 * attempt and the request timeout this bounds the opening screen (see the README).
 */
export const RESTORE_LOCK_WAIT_MS = 5_000;

/** Auth routes answer 401 for wrong credentials, not for an old token: never refresh on them. */
const NO_REFRESH = /\/v1\/auth\/(?!logout-all)/;

/** The user id in an access token, to notice another account; null when it can't be read. Never trusted for more. */
function personIn(token: string): string | null {
  try {
    const claims = JSON.parse(atob((token.split(".")[1] ?? "").replace(/-/g, "+").replace(/_/g, "/"))) as { sub?: unknown };
    return typeof claims.sub === "string" ? claims.sub : null;
  } catch {
    return null;
  }
}

export class Session {
  /** For every app call: adds the access token, refreshes once on a 401. */
  readonly api: ApiClient;
  private readonly raw: ApiClient;
  private readonly mode: SessionMode;
  private readonly store: RefreshTokenStore;
  private readonly crossTab: CrossTab;
  private readonly network: Fetch;
  private accessToken: string | null = null;
  /** The user id of whoever is signed in; null when nobody is, or it isn't known. */
  person: string | null = null;
  private snapshot: SessionSnapshot = { status: "restoring", reason: null };
  private readonly listeners = new Set<() => void>();
  private inflight: Promise<string | null> | null = null;
  /**
   * Which session this is: bumped on every sign-in, sign-out and restore. A request is only
   * retried (or given a token) in the session it started in, so nothing sent while person A was
   * signed in is ever resent with person B's token.
   */
  private generation = 0;

  constructor(options: SessionOptions) {
    this.mode = options.mode;
    this.store = options.store;
    this.crossTab = options.crossTab;
    this.network = options.fetch;
    this.raw = createApiClient({ baseUrl: options.baseUrl, sessionMode: options.mode, fetch: options.fetch });
    this.api = createApiClient({
      baseUrl: options.baseUrl,
      sessionMode: options.mode,
      fetch: (request) => this.authedFetch(request),
    });
    this.crossTab.subscribe((event) => {
      if (event === "signed-out" && this.snapshot.status === "signed-in") {
        void this.endLocally("other-tab", false);
      } else if (event === "signed-in" && this.snapshot.status !== "signed-in") {
        void this.restore();
      }
    });
  }

  // --- state, for useSyncExternalStore ---------------------------------------------------------

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  readonly getSnapshot = (): SessionSnapshot => this.snapshot;

  private set(next: SessionSnapshot): void {
    if (next.status === this.snapshot.status && next.reason === this.snapshot.reason) return;
    this.snapshot = next;
    for (const listener of this.listeners) listener();
  }

  /** Forget why the last session ended (once the welcome screen has said so). */
  clearReason(): void {
    this.set({ ...this.snapshot, reason: null });
  }

  // --- signing in and out -----------------------------------------------------------------------

  /** On launch or page load: turn a stored refresh token (or the cookie) into a session. */
  async restore(): Promise<void> {
    const reason = this.snapshot.reason;
    this.generation += 1;
    this.set({ status: "restoring", reason });
    try {
      if (this.mode === "token" && !(await this.store.get())) {
        this.set({ status: "signed-out", reason });
        return;
      }
      // Bounded: a short wait for another tab, one attempt (the opening screen is waiting).
      const token = await this.refresh({ atLaunch: true });
      if (!token) this.set({ status: "signed-out", reason });
    } catch {
      // No answer (offline, timeout, the gateway down): keep the refresh token and let the
      // person retry, rather than signing them out.
      this.set({ status: "unreachable", reason });
    }
  }

  async logIn(email: string, password: string): Promise<void> {
    const pair = await unwrap(this.raw.POST("/v1/auth/login", { body: { email, password } }));
    this.generation += 1;
    await this.accept(pair);
    this.crossTab.publish("signed-in");
  }

  /** Signs this device out: revokes its refresh token (best effort) and forgets it. */
  async signOut(): Promise<void> {
    try {
      if (this.mode === "cookie") {
        await this.raw.POST("/v1/auth/logout");
      } else {
        const refreshToken = await this.store.get();
        if (refreshToken) await this.raw.POST("/v1/auth/logout", { body: { refresh_token: refreshToken } });
      }
    } catch {
      // Offline: sign out here anyway; the refresh token expires on its own.
    }
    await this.endLocally("signed-out");
  }

  /** Revokes every refresh token of the account, on every device. Throws an AppError on failure. */
  async signOutEverywhere(): Promise<void> {
    await unwrap(this.api.POST("/v1/auth/logout-all"));
    await this.endLocally("everywhere");
  }

  /** After the account is deleted: clear the web cookie, forget everything. */
  async accountDeleted(): Promise<void> {
    if (this.mode === "cookie") {
      try {
        await this.raw.POST("/v1/auth/logout");
      } catch {
        // The account is gone already; the cookie's token is useless.
      }
    }
    await this.endLocally("deleted");
  }

  /** Forget the session here (no server call). */
  async endLocally(reason: SignOutReason, broadcast = true): Promise<void> {
    this.generation += 1;
    this.accessToken = null;
    this.person = null;
    if (this.mode === "token") await this.store.clear();
    this.set({ status: "signed-out", reason });
    if (broadcast) this.crossTab.publish("signed-out");
  }

  private async accept(pair: TokenPair): Promise<void> {
    if (this.mode === "token") {
      if (!pair.refresh_token) throw new AppError({ kind: "server" });
      await this.store.set(pair.refresh_token);
    }
    this.accessToken = pair.access_token;
    this.person = personIn(pair.access_token);
    this.set({ status: "signed-in", reason: null });
  }

  // --- refreshing -------------------------------------------------------------------------------

  /**
   * A new access token, or null if the session can't be renewed (signed out elsewhere, expired,
   * password changed). Throws an AppError when the server can't be reached. Concurrent calls
   * share one request; across tabs they queue behind one lock. `atLaunch`: wait for another tab
   * at most RESTORE_LOCK_WAIT_MS and make a single attempt.
   */
  refresh({ atLaunch = false } = {}): Promise<string | null> {
    this.inflight ??= this.crossTab
      .runExclusive((waited) => this.doRefresh(waited && !atLaunch), atLaunch ? { maxWaitMs: RESTORE_LOCK_WAIT_MS } : undefined)
      .finally(() => {
        this.inflight = null;
      });
    return this.inflight;
  }

  private async doRefresh(retryAfterWait: boolean): Promise<string | null> {
    // One call, except on web after waiting for another tab: its rotation may not have reached
    // this tab's request yet, so a 401 then is worth one more try (not at launch).
    const attempts = this.mode === "cookie" && retryAfterWait ? 2 : 1;
    for (let attempt = 0; attempt < attempts; attempt += 1) {
      const refreshToken = this.mode === "token" ? await this.store.get() : null;
      if (this.mode === "token" && !refreshToken) return null;
      const call =
        this.mode === "token" && refreshToken
          ? this.raw.POST("/v1/auth/refresh", { body: { refresh_token: refreshToken } })
          : this.raw.POST("/v1/auth/refresh");
      let result: Awaited<typeof call>;
      try {
        result = await call;
      } catch (thrown) {
        throw fromThrown(thrown);
      }
      const pair = result.data;
      if (result.response.ok && pair) {
        // Tabs share the cookie: another account may have logged in elsewhere while this tab, not
        // told, still shows this one's data. End here, which clears it, rather than mix the two.
        const person = personIn(pair.access_token);
        if (this.person !== null && person !== null && person !== this.person) {
          await this.endLocally("other-account", false);
          return null;
        }
        await this.accept(pair);
        return pair.access_token;
      }
      if (result.response.status !== 401) throw fromResponse(result.error, result.response);
      // 401: the session is over (or, after waiting, try once more).
    }
    if (this.mode === "token") await this.store.clear();
    return null;
  }

  // --- the authenticated fetch -----------------------------------------------------------------

  /**
   * Sends with the current access token; says which token that was. A request from an earlier
   * session (the generation moved on while it waited) goes without a token.
   */
  private async send(request: Request, generation: number): Promise<{ response: Response; usedToken: string | null }> {
    if (this.inflight) await this.inflight.catch(() => null);
    const usedToken = generation === this.generation ? this.accessToken : null;
    if (usedToken && !request.headers.has("Authorization")) {
      request.headers.set("Authorization", `Bearer ${usedToken}`);
    }
    return { response: await this.network(request), usedToken };
  }

  private async authedFetch(request: Request): Promise<Response> {
    const refreshable = !NO_REFRESH.test(new URL(request.url).pathname);
    const copy = refreshable ? request.clone() : null;
    const generation = this.generation;
    const first = await this.send(request, generation);
    if (first.response.status !== 401 || !copy || this.snapshot.status !== "signed-in") return first.response;
    // Someone signed out or in while this was in flight: it belonged to that earlier session.
    if (this.generation !== generation) return first.response;
    // Renewed while this request was in flight (another call refreshed): just use the new one.
    // Refreshing again would rotate the refresh token for nothing.
    if (this.accessToken !== null && this.accessToken !== first.usedToken) {
      return (await this.send(copy, generation)).response;
    }
    const token = await this.refresh(); // throws an AppError when unreachable
    if (this.generation !== generation) return first.response;
    if (!token) {
      await this.endLocally("expired");
      return first.response;
    }
    return (await this.send(copy, generation)).response;
  }
}
