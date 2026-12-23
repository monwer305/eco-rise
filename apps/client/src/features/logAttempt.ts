// One Idempotency-Key per log (docs/frontend-guidelines.md section 2): made when the person taps
// "Log it", sent again on every retry of the same log, so a retry after a timeout or a lost
// answer never counts twice. Changing what's logged (another value) is a new log, with a new
// key: the server answers 409 `idempotency_key_reused` if a key comes back with other content.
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

  /** The log is done (or the server refused this key): the next tap is a new log. */
  settle(): void {
    this.current = null;
  }
}
