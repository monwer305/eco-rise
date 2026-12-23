// Every failure the app can meet, as one AppError with a kind to branch on and a message a
// person can read. Branches on the API's `error.code` (stable), never on its text; a 5xx's text
// is never shown.
import { errorCode, fieldErrors, isApiError, retryAfterSeconds } from "@ecorise/api-client";
import { onlineManager } from "@tanstack/react-query";

export type AppErrorKind =
  | "offline"
  | "unreachable"
  | "timeout"
  | "rate_limited"
  | "validation"
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "conflict"
  | "bad_request"
  | "unavailable"
  | "server";

export class TimeoutError extends Error {
  constructor() {
    super("The request timed out");
    this.name = "TimeoutError";
  }
}

const GENERIC: Record<AppErrorKind, string> = {
  offline: "You seem to be offline. Check your connection and try again.",
  unreachable: "We can't reach EcoRise right now. Please try again in a moment.",
  timeout: "That took too long. Please try again.",
  rate_limited: "That's a lot of tries in a short time. Please wait a moment and try again.",
  validation: "Some details need another look.",
  unauthorized: "Your session has ended. Please log in again.",
  forbidden: "You can't do that from here.",
  not_found: "We couldn't find that. It may have been removed.",
  conflict: "That clashes with something that already exists.",
  bad_request: "That didn't work. Please check and try again.",
  unavailable: "EcoRise is taking a short break. Please try again in a moment.",
  server: "Something went wrong on our side. Please try again in a moment.",
};

export interface AppErrorInit {
  kind: AppErrorKind;
  status?: number | undefined;
  code?: string | undefined;
  userMessage?: string | undefined;
  fields?: Record<string, string>;
  retryAfter?: number | undefined;
}

export class AppError extends Error {
  readonly kind: AppErrorKind;
  readonly status: number | undefined;
  /** The API's stable `error.code`, when the server sent one. */
  readonly code: string | undefined;
  /** Safe to show as is. */
  readonly userMessage: string;
  /** Per-field messages from a 422 (`email`, `password`, ...). */
  readonly fields: Record<string, string>;
  /** Seconds to wait before trying again (429, 503 avatars_busy), clamped to a day. */
  readonly retryAfter: number | undefined;

  constructor(init: AppErrorInit) {
    super(init.code ?? init.kind);
    this.name = "AppError";
    this.kind = init.kind;
    this.status = init.status;
    this.code = init.code;
    this.userMessage = init.userMessage ?? GENERIC[init.kind];
    this.fields = init.fields ?? {};
    this.retryAfter = init.retryAfter;
  }

  /** A failure worth retrying automatically (network, timeout, the server's own trouble). */
  get transient(): boolean {
    return this.kind === "offline" || this.kind === "unreachable" || this.kind === "timeout" || this.kind === "server" || this.kind === "unavailable";
  }
}

function kindForStatus(status: number): AppErrorKind {
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "validation";
  if (status === 429) return "rate_limited";
  if (status === 502 || status === 503 || status === 504) return "unavailable";
  if (status >= 500) return "server";
  return "bad_request";
}

/** A non-2xx answer from the gateway. */
export function fromResponse(body: unknown, response: Response): AppError {
  const status = response.status;
  const kind = kindForStatus(status);
  const code = errorCode(body);
  const serverMessage = isApiError(body) ? body.error.message.trim() : "";
  // 4xx messages are written for people (the API contract says they are safe to show);
  // 5xx text never is. Some codes get a kinder message of our own.
  let userMessage: string | undefined;
  if (status < 500 && serverMessage) userMessage = serverMessage;
  if (code === "export_unavailable") userMessage = "Your download isn't ready right now. Please try again in a few minutes.";
  if (code === "avatars_unavailable" || code === "avatars_busy") userMessage = "Pictures are busy right now. Please try again in a moment.";
  if (kind === "validation" && !serverMessage) userMessage = undefined;
  const retryAfter = retryAfterSeconds(response);
  if (kind === "rate_limited") userMessage = rateLimitMessage(code, serverMessage, retryAfter);
  return new AppError({ kind, status, code, userMessage, fields: fieldErrors(body), retryAfter });
}

/**
 * Mentions a wait already ("try again later", "wait an hour", activity-service's "you can log it
 * again in 90 seconds", "it resets at midnight UTC"): then the wait isn't said a second time.
 */
const SAYS_WAIT = /\b(wait|try again|retry|again in|resets)\b/i;

/**
 * A limit, said once: the server's own words for specific limits (a cooldown, a daily cap),
 * our words for the generic limiter, plus how long to wait unless the words already say it.
 */
function rateLimitMessage(code: string | undefined, serverMessage: string, retryAfter: number | undefined): string {
  const specific = code !== undefined && code !== "rate_limited" && serverMessage !== "";
  const base = specific ? serverMessage : "That's a lot of tries in a short time.";
  if (specific && SAYS_WAIT.test(base)) return base;
  return `${base} ${waitPhrase(retryAfter) ?? "Please wait a moment and try again."}`;
}

/** Anything `fetch` (or our timeout) threw: no answer from the server at all. */
export function fromThrown(thrown: unknown): AppError {
  if (thrown instanceof AppError) return thrown;
  if (thrown instanceof TimeoutError) return new AppError({ kind: "timeout" });
  if (thrown instanceof Error && (thrown.name === "TimeoutError" || thrown.name === "AbortError")) {
    return new AppError({ kind: "timeout" });
  }
  // fetch rejects with a TypeError when the network is down, DNS fails or CORS refuses. Only
  // say "offline" when the device says so; otherwise it's EcoRise that can't be reached.
  return new AppError({ kind: onlineManager.isOnline() ? "unreachable" : "offline" });
}

export interface ApiResult<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/** Awaits a client call: its data, or an AppError (thrown) for any failure. */
export async function unwrap<T>(call: Promise<ApiResult<T>>): Promise<T> {
  let result: ApiResult<T>;
  try {
    result = await call;
  } catch (thrown) {
    throw fromThrown(thrown);
  }
  if (!result.response.ok) throw fromResponse(result.error, result.response);
  return result.data as T;
}

/** "Please wait about 2 minutes", from a Retry-After in seconds. */
export function waitPhrase(seconds: number | undefined): string | undefined {
  if (seconds === undefined || seconds <= 0) return undefined;
  if (seconds < 60) return `Please wait ${String(seconds)} second${seconds === 1 ? "" : "s"}.`;
  const minutes = Math.ceil(seconds / 60);
  if (minutes < 60) return `Please wait about ${String(minutes)} minute${minutes === 1 ? "" : "s"}.`;
  const hours = Math.ceil(minutes / 60);
  return `Please wait about ${String(hours)} hour${hours === 1 ? "" : "s"}.`;
}

/** The message to show for any error (limits already say how long to wait, once). */
export function messageFor(error: unknown): string {
  const appError = error instanceof AppError ? error : fromThrown(error);
  return appError.userMessage;
}
