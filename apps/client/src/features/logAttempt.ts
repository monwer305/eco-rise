// One Idempotency-Key per log (docs/frontend-guidelines.md section 2): made when the person taps
// "Log it", sent again on every retry of the same log, so a retry after a timeout or a lost
// answer never counts twice, even if the person left the screen meanwhile. Changing what's
// logged (another value) is a new log, with a new key: the server answers 409
// `idempotency_key_reused` if a key comes back with other content.
import { newIdempotencyKey } from "@ecorise/api-client";

/** JSON with object keys sorted, so the same content always compares equal. */
export function stableStringify(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stableStringify).join(",")}]`;
  if (value !== null && typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>)
      .filter(([, item]) => item !== undefined)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    return `{${entries.map(([key, item]) => `${JSON.stringify(key)}:${stableStringify(item)}`).join(",")}}`;
  }
  if (value === undefined) return "null";
  return JSON.stringify(value);
}

export class LogAttempt {
  private current: { key: string; fingerprint: string } | null = null;

  constructor(private readonly generate: () => string) {}

  /** The key for this content: the same one again while the content is unchanged. */
  keyFor(payload: unknown): string {
    const fingerprint = stableStringify(payload);
    if (this.current?.fingerprint !== fingerprint) {
      this.current = { key: newIdempotencyKey(this.generate), fingerprint };
    }
    return this.current.key;
  }

  /**
   * The log with `key` is done (or the server refused the key): the next tap is a new log.
   * Without a key, whatever is current is dropped.
   */
  settle(key?: string): void {
    if (key === undefined || this.current?.key === key) this.current = null;
  }
}

/**
 * The attempts live above the screens, one per activity, so leaving the form while a log is on
 * its way and coming back to send the same thing again reuses its key: the server answers with
 * the first log instead of counting it twice. Cleared on sign-out.
 */
const attempts = new Map<string, LogAttempt>();

export function attemptFor(activityId: string, generate: () => string): LogAttempt {
  let attempt = attempts.get(activityId);
  if (!attempt) {
    attempt = new LogAttempt(generate);
    attempts.set(activityId, attempt);
  }
  return attempt;
}

/** Settles the attempt of `activityId` if `key` is still its current key. */
export function settleAttempt(activityId: string, key: string): void {
  attempts.get(activityId)?.settle(key);
}

export function clearLogAttempts(): void {
  attempts.clear();
}
