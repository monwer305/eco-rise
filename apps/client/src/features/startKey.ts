// The Idempotency-Key for starting a circle: one until an answer says that the circle started, so
// a retry after a lost answer gets the same circle, also after leaving the screen or changing the
// name. A refusal doesn't end it: the try before, whose answer was lost, may have got through. In
// memory only, and only for the person it was made for; cleared on sign-out.
import { newIdempotencyKey } from "@ecorise/api-client";

let current: { key: string; person: string | null } | null = null;

export function startKeyFor(person: string | null, generate: () => string): string {
  if (current?.person !== person) current = null;
  current ??= { key: newIdempotencyKey(generate), person };
  return current.key;
}

/** The circle with `key` has started: the next one is another. */
export function settleStartKey(key: string): void {
  if (current?.key === key) current = null;
}

export function clearStartKey(): void {
  current = null;
}
