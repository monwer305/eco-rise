import { MAX_RETRY_AFTER_SECONDS } from "@ecorise/api-client";
import { AppError, fromResponse, fromThrown, messageFor, TimeoutError, unwrap, waitPhrase } from "../src/api/errors";
import { withTimeout } from "../src/api/http";
import { onlineManager } from "@tanstack/react-query";
import { apiError, json } from "./helpers";

async function errorFor(response: Response): Promise<AppError> {
  const body: unknown = await response.clone().json().catch(() => undefined);
  return fromResponse(body, response);
}

describe("API error mapping", () => {
  it("branches on the status and keeps the stable code", async () => {
    const cases: [number, string, AppError["kind"]][] = [
      [400, "bad_request", "bad_request"],
      [401, "unauthorized", "unauthorized"],
      [403, "csrf_rejected", "forbidden"],
      [404, "not_found", "not_found"],
      [409, "conflict", "conflict"],
      [422, "validation_error", "validation"],
      [429, "daily_limit_reached", "rate_limited"],
      [502, "bad_gateway", "unavailable"],
      [503, "service_unavailable", "unavailable"],
      [504, "gateway_timeout", "unavailable"],
      [500, "internal_error", "server"],
    ];
    for (const [status, code, kind] of cases) {
      const error = await errorFor(apiError(status, code, "msg"));
      expect([error.kind, error.code, error.status]).toEqual([kind, code, status]);
    }
  });

  it("shows a 4xx message as is, never the text of a 5xx", async () => {
    expect((await errorFor(apiError(409, "conflict", "Email already in use"))).userMessage).toBe("Email already in use");
    const server = await errorFor(apiError(500, "internal_error", "psycopg.OperationalError: connection refused"));
    expect(server.userMessage).not.toContain("psycopg");
    expect(server.userMessage).toBe("Something went wrong on our side. Please try again in a moment.");
    const gateway = await errorFor(apiError(502, "bad_gateway", "upstream auth-service: Traceback"));
    expect(gateway.userMessage).not.toContain("Traceback");
  });

  it("copes with a body that isn't the error format", () => {
    const error = fromResponse("<html>Bad gateway</html>", new Response("<html>", { status: 502 }));
    expect(error.kind).toBe("unavailable");
    expect(error.code).toBeUndefined();
    expect(error.userMessage).not.toContain("html");
  });

  it("maps 422 fields back to form fields", async () => {
    const error = await errorFor(
      apiError(422, "validation_error", "Invalid request", { fields: [{ field: "body.email", message: "Not a valid email" }] }),
    );
    expect(error.fields).toEqual({ email: "Not a valid email" });
  });

  it("reads Retry-After on a 429, clamped, and says how long to wait", async () => {
    const error = await errorFor(apiError(429, "rate_limited", "Too many attempts.", {}));
    expect(error.retryAfter).toBeUndefined();
    const limited = fromResponse(
      { error: { code: "cooldown_active", message: "You logged this a moment ago." } },
      json(429, {}, { "Retry-After": "90" }),
    );
    expect(limited.retryAfter).toBe(90);
    expect(messageFor(limited)).toBe("You logged this a moment ago. Please wait about 2 minutes.");
    // activity-service's own words already say the wait: it isn't said twice (nor rounded up).
    const cooldown = fromResponse(
      { error: { code: "cooldown_active", message: "You logged this a moment ago. Thanks! You can log it again in 90 seconds." } },
      json(429, {}, { "Retry-After": "90" }),
    );
    expect(messageFor(cooldown)).toBe("You logged this a moment ago. Thanks! You can log it again in 90 seconds.");
    const daily = fromResponse(
      { error: { code: "daily_limit_reached", message: "You've logged this 3 times today, which is all that counts for one day. Thank you! It resets at midnight UTC." } },
      json(429, {}, { "Retry-After": "18000" }),
    );
    expect(messageFor(daily)).not.toMatch(/Please wait/);
    const generic = fromResponse(
      { error: { code: "rate_limited", message: "Rate limit exceeded. Please try again later." } },
      json(429, {}, { "Retry-After": "60" }),
    );
    expect(messageFor(generic)).toBe("That's a lot of tries in a short time. Please wait about 1 minute.");
    const noHeader = fromResponse({ error: { code: "rate_limited", message: "Rate limit exceeded. Please try again later." } }, json(429, {}));
    expect(messageFor(noHeader)).toBe("That's a lot of tries in a short time. Please wait a moment and try again.");
    const saysItsOwn = fromResponse(
      { error: { code: "daily_limit_reached", message: "You've reached today's limit. Try again tomorrow." } },
      json(429, {}, { "Retry-After": "3600" }),
    );
    expect(messageFor(saysItsOwn)).toBe("You've reached today's limit. Try again tomorrow.");
    const huge = fromResponse({ error: { code: "rate_limited", message: "Slow down." } }, json(429, {}, { "Retry-After": "99999999999" }));
    expect(huge.retryAfter).toBe(MAX_RETRY_AFTER_SECONDS);
  });

  it("has kind messages for the export and picture outages", async () => {
    expect((await errorFor(apiError(503, "export_unavailable", "x"))).userMessage).toMatch(/few minutes/);
    expect((await errorFor(apiError(503, "avatars_busy", "x"))).userMessage).toMatch(/in a moment/);
  });

  it("tells offline (the device says so) from unreachable (online, but no answer) and timeout", () => {
    onlineManager.setOnline(false);
    expect(fromThrown(new TypeError("Network request failed")).kind).toBe("offline");
    onlineManager.setOnline(true);
    const unreachable = fromThrown(new TypeError("Failed to fetch"));
    expect(unreachable.kind).toBe("unreachable");
    expect(unreachable.userMessage).toBe("We can't reach EcoRise right now. Please try again in a moment.");
    expect(unreachable.transient).toBe(true);
    expect(fromThrown(new TimeoutError()).kind).toBe("timeout");
    const abort = new Error("aborted");
    abort.name = "AbortError";
    expect(fromThrown(abort).kind).toBe("timeout");
    expect(fromThrown(new AppError({ kind: "conflict" })).kind).toBe("conflict");
  });

  it("marks only network and server trouble as worth retrying", () => {
    expect(new AppError({ kind: "offline" }).transient).toBe(true);
    expect(new AppError({ kind: "unavailable" }).transient).toBe(true);
    expect(new AppError({ kind: "validation" }).transient).toBe(false);
    expect(new AppError({ kind: "rate_limited" }).transient).toBe(false);
  });

  it("unwrap returns data or throws an AppError", async () => {
    await expect(unwrap(Promise.resolve({ data: { a: 1 }, response: json(200, { a: 1 }) }))).resolves.toEqual({ a: 1 });
    await expect(
      unwrap(Promise.resolve({ error: { error: { code: "not_found", message: "Nope" } }, response: json(404) })),
    ).rejects.toMatchObject({ kind: "not_found", userMessage: "Nope" });
    await expect(unwrap(Promise.reject(new TypeError("Failed to fetch")))).rejects.toMatchObject({ kind: "unreachable" });
  });

  it("phrases waits", () => {
    expect(waitPhrase(undefined)).toBeUndefined();
    expect(waitPhrase(1)).toBe("Please wait 1 second.");
    expect(waitPhrase(45)).toBe("Please wait 45 seconds.");
    expect(waitPhrase(60)).toBe("Please wait about 1 minute.");
    expect(waitPhrase(7200)).toBe("Please wait about 2 hours.");
  });
});

describe("timeouts", () => {
  afterEach(() => {
    jest.useRealTimers();
  });

  it("turns a hanging request into a TimeoutError", async () => {
    jest.useFakeTimers();
    const hanging = (_input: Request, init?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new Error("aborted"));
        });
      });
    const fetchWithTimeout = withTimeout(hanging, 1000);
    const pending = fetchWithTimeout(new Request("http://api.test/v1/community/impact"));
    jest.advanceTimersByTime(1001);
    await expect(pending).rejects.toBeInstanceOf(TimeoutError);
  });

  it("times out a body that stalls after the headers arrived", async () => {
    jest.useFakeTimers();
    let signal: AbortSignal | undefined;
    class StalledBody extends Response {
      override arrayBuffer(): Promise<ArrayBuffer> {
        return new Promise((_resolve, reject) => {
          signal?.addEventListener("abort", () => {
            reject(new Error("aborted"));
          });
        });
      }
    }
    const stalling = (_input: Request, init?: RequestInit) => {
      signal = init?.signal ?? undefined;
      return Promise.resolve(new StalledBody("partial", { status: 200 }));
    };
    const pending = withTimeout(stalling, 1000)(new Request("http://api.test/v1/users/me/export"));
    const timedOut = expect(pending).rejects.toBeInstanceOf(TimeoutError);
    await jest.advanceTimersByTimeAsync(1001);
    await timedOut;
  });

  it("keeps status and headers, and copes with an empty 204", async () => {
    const empty = await withTimeout(() => Promise.resolve(new Response(null, { status: 204, headers: { "X-Test": "1" } })), 1000)(
      new Request("http://api.test/x"),
    );
    expect([empty.status, empty.headers.get("X-Test")]).toEqual([204, "1"]);
  });

  it("passes a quick answer through", async () => {
    const fetchWithTimeout = withTimeout(() => Promise.resolve(json(200, { ok: true })), 1000);
    const response = await fetchWithTimeout(new Request("http://api.test/x"));
    expect(response.status).toBe(200);
  });
});
