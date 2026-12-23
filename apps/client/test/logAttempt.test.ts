import { attemptFor, clearLogAttempts, LogAttempt, settleAttempt, stableStringify } from "../src/features/logAttempt";

describe("one Idempotency-Key per log", () => {
  function attempt() {
    let n = 0;
    return new LogAttempt(() => {
      n += 1;
      return `key-${String(n)}`;
    });
  }

  it("reuses the key on a retry of the same log", () => {
    const log = attempt();
    const first = log.keyFor({ activity_id: "a", attributes: { km: 3 }, notes: null });
    // Same content, keys in another order: still the same log.
    expect(log.keyFor({ notes: null, attributes: { km: 3 }, activity_id: "a" })).toBe(first);
  });

  it("makes a new key when what's logged changes, and after it's done", () => {
    const log = attempt();
    const first = log.keyFor({ activity_id: "a", attributes: { km: 3 } });
    const changed = log.keyFor({ activity_id: "a", attributes: { km: 4 } });
    expect(changed).not.toBe(first);
    log.settle();
    expect(log.keyFor({ activity_id: "a", attributes: { km: 4 } })).not.toBe(changed);
  });

  it("settling an older key leaves the current one alone", () => {
    const log = attempt();
    const first = log.keyFor({ km: 3 });
    const second = log.keyFor({ km: 4 });
    log.settle(first);
    expect(log.keyFor({ km: 4 })).toBe(second);
    log.settle(second);
    expect(log.keyFor({ km: 4 })).not.toBe(second);
  });

  it("keeps one attempt per activity above the screens, until sign-out", () => {
    const generate = jest.fn().mockReturnValueOnce("k-1").mockReturnValueOnce("k-2").mockReturnValueOnce("k-3");
    const key = attemptFor("bike", generate).keyFor({ km: 3 });
    // The screen is gone and back: same activity, same content, same key.
    expect(attemptFor("bike", generate).keyFor({ km: 3 })).toBe(key);
    settleAttempt("bike", key);
    expect(attemptFor("bike", generate).keyFor({ km: 3 })).toBe("k-2");
    clearLogAttempts();
    expect(attemptFor("bike", generate).keyFor({ km: 3 })).toBe("k-3");
  });

  it("compares content, not key order", () => {
    expect(stableStringify({ b: 1, a: { d: [1, { f: 2, e: 1 }], c: null } })).toBe('{"a":{"c":null,"d":[1,{"e":1,"f":2}]},"b":1}');
  });
});
