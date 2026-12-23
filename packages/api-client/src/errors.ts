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
/** An IMF-fixdate, the HTTP date form: `Sun, 06 Nov 1994 08:49:37 GMT`. */
const IMF_FIXDATE =
  /^\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), \d{2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{4} \d{2}:\d{2}:\d{2} GMT\s*$/;

/**
 * The longest wait `retryAfterSeconds` returns (one day). Larger values are clamped, so a
 * bogus header can't overflow `setTimeout` (about 24.8 days, 2^31 - 1 ms).
 */
export const MAX_RETRY_AFTER_SECONDS = 86_400;

/**
 * Seconds to wait from a response's `Retry-After` header (429 limits and cooldowns, 503
 * `avatars_busy`). Accepts both forms the header allows: whole seconds, or an HTTP date
 * (IMF-fixdate, counted from `now`, never negative). The result is at most
 * `MAX_RETRY_AFTER_SECONDS`. Undefined when the header is missing or in any other form.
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
  if (seconds?.[1] !== undefined) return Math.min(MAX_RETRY_AFTER_SECONDS, Number.parseInt(seconds[1], 10));
  if (!IMF_FIXDATE.test(value)) return undefined;
  const at = Date.parse(value);
  if (Number.isNaN(at)) return undefined;
  return Math.min(MAX_RETRY_AFTER_SECONDS, Math.max(0, Math.ceil((at - now) / 1000)));
}
