// Helpers for the gateway's error format, `{"error": {"code", "message", "fields"?}}`.
// Branch on `code` (stable); `message` is safe to show people but may change.
import type { ErrorResponse } from "./types.js";

/** The body of every error answer (the spec's `ErrorResponse`). */
export type ApiError = ErrorResponse;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/** True when `value` has the gateway's error shape (e.g. the `error` from a client call). */
export function isApiError(value: unknown): value is ApiError {
  if (!isRecord(value)) return false;
  const detail = value["error"];
  if (!isRecord(detail)) return false;
  if (typeof detail["code"] !== "string" || typeof detail["message"] !== "string") return false;
  const fields = detail["fields"];
  return fields === undefined || Array.isArray(fields);
}

/** The error's `code` (`not_found`, `daily_limit_reached`, ...), or undefined if `value` isn't one. */
export function errorCode(value: unknown): string | undefined {
  return isApiError(value) ? value.error.code : undefined;
}

/**
 * A 422's per-field messages, keyed by field without the `body.` prefix (`body.email` becomes
 * `email`; `query.limit` stays as is), so a form can show each one next to its input. The first
 * message for a field wins. Empty for anything that isn't an error with `fields`.
 */
export function fieldErrors(value: unknown): Record<string, string> {
  const result: Record<string, string> = {};
  if (!isApiError(value)) return result;
  for (const item of value.error.fields ?? []) {
    const key = item.field.startsWith("body.") ? item.field.slice("body.".length) : item.field;
    result[key] ??= item.message;
  }
  return result;
}

const SECONDS = /^\s*(\d+)\s*$/;
/** Looks numeric but isn't whole seconds ("-5", "1.5"): unreadable, not a date. */
const NUMERIC = /^\s*[-+.\d]/;

/**
 * Seconds to wait from a response's `Retry-After` header (429 limits and cooldowns, 503
 * `avatars_busy`). Accepts both forms the header allows: a number of seconds or an HTTP date
 * (counted from `now`, never negative). Undefined when the header is missing or unreadable.
 */
export function retryAfterSeconds(
  source: Response | Headers | null | undefined,
  now: number = Date.now(),
): number | undefined {
  if (!source) return undefined;
  const headers = source instanceof Headers ? source : source.headers;
  const value = headers.get("Retry-After");
  if (value === null) return undefined;
  const seconds = SECONDS.exec(value);
  if (seconds?.[1] !== undefined) return Number.parseInt(seconds[1], 10);
  if (NUMERIC.test(value)) return undefined;
  const at = Date.parse(value);
  if (Number.isNaN(at)) return undefined;
  return Math.max(0, Math.ceil((at - now) / 1000));
}
