import { describe, expect, it } from "vitest";
import {
  createApiClient,
  errorCode,
  fieldErrors,
  isApiError,
  MAX_RETRY_AFTER_SECONDS,
  retryAfterSeconds,
} from "../src/index.js";
import { ACTIVITY_ID, BASE, apiError, json, mockFetch } from "./helpers.js";

describe("typed error answers", () => {
  it("401: the ErrorResponse body and its code", async () => {
    const mock = mockFetch(apiError(401, "unauthorized", "Not signed in", { "WWW-Authenticate": "Bearer" }));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch });

    const { data, error, response } = await client.GET("/v1/users/me");

    expect(data).toBeUndefined();
    expect(response.status).toBe(401);
    expect(isApiError(error)).toBe(true);
    expect(error?.error.code).toBe("unauthorized");
    expect(errorCode(error)).toBe("unauthorized");
  });

  it("422: field errors map back onto form fields", async () => {
    const mock = mockFetch(
      json(422, {
        error: {
          code: "validation_error",
          message: "The request is invalid",
          fields: [
            { field: "body.email", message: "Not a valid email" },
            { field: "body.email", message: "A second message for the same field" },
            { field: "body.password", message: "Field required" },
            { field: "query.limit", message: "Must be at most 100" },
          ],
        },
      }),
    );
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch });

    const { error } = await client.POST("/v1/auth/register", {
      body: { email: "nope", password: "", display_name: "Sam" },
    });

    expect(errorCode(error)).toBe("validation_error");
    expect(fieldErrors(error)).toEqual({
      email: "Not a valid email",
      password: "Field required",
      "query.limit": "Must be at most 100",
    });
  });

  it("429: the limit's code, its kind message and Retry-After in seconds", async () => {
    const mock = mockFetch(
      apiError(429, "cooldown_active", "You logged this a moment ago; try again in a minute", { "Retry-After": "60" }),
    );
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch, getAccessToken: () => "t" });

    const { error, response } = await client.POST("/v1/activities/log", { body: { activity_id: ACTIVITY_ID } });

    expect(response.status).toBe(429);
    expect(errorCode(error)).toBe("cooldown_active");
    expect(error?.error.message).toBe("You logged this a moment ago; try again in a minute");
    expect(retryAfterSeconds(response)).toBe(60);
  });

  it("a gateway 502 is still the standard shape", async () => {
    const mock = mockFetch(apiError(502, "bad_gateway", "Upstream service error"));
    const client = createApiClient({ baseUrl: BASE, fetch: mock.fetch });

    const { error } = await client.GET("/v1/community/impact", { params: { query: { period: "today" } } });

    expect(errorCode(error)).toBe("bad_gateway");
  });
});

describe("isApiError / errorCode / fieldErrors", () => {
  it.each([null, undefined, "unauthorized", 42, {}, { error: null }, { error: { code: 1, message: "m" } }, {
    error: { code: "c" },
  }, { error: { code: "c", message: "m", fields: "nope" } }])("rejects %j", (value) => {
    expect(isApiError(value)).toBe(false);
    expect(errorCode(value)).toBeUndefined();
    expect(fieldErrors(value)).toEqual({});
  });

  it("accepts the shape with and without fields", () => {
    expect(isApiError({ error: { code: "not_found", message: "Not found" } })).toBe(true);
    expect(isApiError({ error: { code: "validation_error", message: "Invalid", fields: [] } })).toBe(true);
  });
});

describe("retryAfterSeconds", () => {
  const now = Date.parse("2026-12-22T10:00:00Z");

  it("reads delta seconds", () => {
    expect(retryAfterSeconds(new Headers({ "Retry-After": "120" }))).toBe(120);
    expect(retryAfterSeconds(new Headers({ "Retry-After": " 0 " }))).toBe(0);
  });

  it("reads an HTTP date relative to now, never negative", () => {
    expect(retryAfterSeconds(new Headers({ "Retry-After": "Tue, 22 Dec 2026 10:01:30 GMT" }), now)).toBe(90);
    expect(retryAfterSeconds(new Headers({ "Retry-After": "Tue, 22 Dec 2026 09:00:00 GMT" }), now)).toBe(0);
  });

  it("clamps huge values to MAX_RETRY_AFTER_SECONDS (one day)", () => {
    expect(MAX_RETRY_AFTER_SECONDS).toBe(86_400);
    expect(retryAfterSeconds(new Headers({ "Retry-After": "86400" }))).toBe(86_400);
    expect(retryAfterSeconds(new Headers({ "Retry-After": "86401" }))).toBe(86_400);
    expect(retryAfterSeconds(new Headers({ "Retry-After": "99999999999999999999999" }))).toBe(86_400);
    expect(retryAfterSeconds(new Headers({ "Retry-After": "Fri, 31 Dec 9999 23:59:59 GMT" }), now)).toBe(86_400);
  });

  it("accepts only IMF-fixdate dates, not anything Date.parse reads", () => {
    expect(retryAfterSeconds(new Headers({ "Retry-After": "Foo 1" }), now)).toBeUndefined();
    expect(retryAfterSeconds(new Headers({ "Retry-After": "2026-12-22T10:01:00Z" }), now)).toBeUndefined();
    expect(retryAfterSeconds(new Headers({ "Retry-After": "December 22, 2026 10:01:00" }), now)).toBeUndefined();
    expect(retryAfterSeconds(new Headers({ "Retry-After": "Tue, 22 Dec 2026 10:01:00 UTC" }), now)).toBeUndefined();
  });

  it("is undefined when missing or unreadable", () => {
    expect(retryAfterSeconds(new Response(null, { status: 429 }))).toBeUndefined();
    expect(retryAfterSeconds(new Headers({ "Retry-After": "soon" }))).toBeUndefined();
    expect(retryAfterSeconds(new Headers({ "Retry-After": "-5" }))).toBeUndefined();
    expect(retryAfterSeconds(new Headers({ "Retry-After": "1.5" }))).toBeUndefined();
    expect(retryAfterSeconds(null)).toBeUndefined();
  });
});
