// Idempotency keys for `POST /v1/activities/log`: make one when the person taps "log", keep it
// with the pending log, and send the same key on every retry (also from an offline queue), so the
// server counts the activity once.

/** Returns a new unique key, e.g. a UUID. */
export type IdempotencyKeyGenerator = () => string;

/**
 * A new idempotency key: a v4 UUID from `crypto.randomUUID()`, or from `generate` when given.
 *
 * Browsers (secure contexts) and Node 22 have `crypto.randomUUID`. React Native / Expo may not:
 * pass a generator, e.g. `newIdempotencyKey(() => Crypto.randomUUID())` with `expo-crypto`.
 * Throws when neither is available, rather than falling back to a weak random value.
 */
export function newIdempotencyKey(generate?: IdempotencyKeyGenerator): string {
  if (generate) return generate();
  // The DOM types say `crypto` always exists; on React Native it may not, or lack randomUUID.
  const cryptoApi = (globalThis as { crypto?: Partial<Pick<Crypto, "randomUUID">> }).crypto;
  if (typeof cryptoApi?.randomUUID !== "function") {
    throw new Error(
      "crypto.randomUUID is not available here: pass a generator to newIdempotencyKey() " +
        "(React Native: expo-crypto's randomUUID).",
    );
  }
  return cryptoApi.randomUUID();
}
