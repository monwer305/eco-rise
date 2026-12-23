// The web cross-tab coordination, with fake Web Locks and BroadcastChannel.
import { createCrossTab } from "../src/session/crossTab.web";

class FakeChannel {
  static all: FakeChannel[] = [];
  listeners = new Set<(event: MessageEvent) => void>();
  constructor(readonly name: string) {
    FakeChannel.all.push(this);
  }
  postMessage(data: unknown) {
    for (const other of FakeChannel.all) {
      if (other !== this && other.name === this.name) for (const listener of other.listeners) listener({ data } as MessageEvent);
    }
  }
  addEventListener(_type: string, listener: (event: MessageEvent) => void) {
    this.listeners.add(listener);
  }
  removeEventListener(_type: string, listener: (event: MessageEvent) => void) {
    this.listeners.delete(listener);
  }
}

interface LockOptions {
  ifAvailable?: boolean;
  signal?: AbortSignal;
}

/** Web Locks with one exclusive lock name: queueing, ifAvailable and abort signals. */
function fakeLocks() {
  let held = false;
  const waiting: (() => void)[] = [];
  const names: string[] = [];
  const release = () => {
    const next = waiting.shift();
    if (next) next();
    else held = false;
  };
  const acquire = (signal?: AbortSignal) =>
    new Promise<void>((resolve, reject) => {
      if (!held) {
        held = true;
        resolve();
        return;
      }
      const onAbort = () => {
        waiting.splice(waiting.indexOf(grant), 1);
        reject(new Error("AbortError"));
      };
      const grant = () => {
        signal?.removeEventListener("abort", onAbort);
        resolve();
      };
      signal?.addEventListener("abort", onAbort);
      waiting.push(grant);
    });
  return {
    names,
    /** A frozen tab: takes the lock and never lets go. */
    holdForever: () => {
      held = true;
    },
    request: async (name: string, options: LockOptions, callback: (lock: { name: string } | null) => Promise<unknown>) => {
      names.push(name);
      if (options.ifAvailable === true && held) return callback(null);
      await acquire(options.signal);
      try {
        return await callback({ name });
      } finally {
        release();
      }
    },
  };
}

function useLocks() {
  const locks = fakeLocks();
  Object.defineProperty(globalThis.navigator, "locks", { value: locks, configurable: true });
  return locks;
}

const original = { BroadcastChannel: globalThis.BroadcastChannel, locks: Object.getOwnPropertyDescriptor(globalThis.navigator, "locks") };

beforeEach(() => {
  FakeChannel.all = [];
  Object.assign(globalThis, { BroadcastChannel: FakeChannel });
});

afterEach(() => {
  Object.assign(globalThis, { BroadcastChannel: original.BroadcastChannel });
  if (original.locks) Object.defineProperty(globalThis.navigator, "locks", original.locks);
  else Reflect.deleteProperty(globalThis.navigator, "locks");
});

describe("web cross-tab coordination", () => {
  it("runs refreshes one at a time under the ecorise-refresh lock, and says who waited", async () => {
    const locks = useLocks();
    const tabA = createCrossTab();
    const tabB = createCrossTab();
    const log: string[] = [];
    const slow = (name: string) => async (waited: boolean) => {
      log.push(`${name} start${waited ? " (waited)" : ""}`);
      await new Promise((resolve) => setTimeout(resolve, 10));
      log.push(`${name} end`);
      return name;
    };
    const results = await Promise.all([tabA.runExclusive(slow("a")), tabB.runExclusive(slow("b"))]);
    expect(results).toEqual(["a", "b"]);
    expect(log).toEqual(["a start", "a end", "b start (waited)", "b end"]);
    expect(new Set(locks.names)).toEqual(new Set(["ecorise-refresh"]));
  });

  it("doesn't wait forever for a frozen tab: refreshes anyway after the wait", async () => {
    const locks = useLocks();
    locks.holdForever();
    const task = jest.fn((waited: boolean) => Promise.resolve(waited ? "after waiting" : "at once"));
    await expect(createCrossTab(30).runExclusive(task)).resolves.toBe("after waiting");
    expect(task).toHaveBeenCalledTimes(1);
  });

  it("a caller can wait less than the default (the launch refresh)", async () => {
    const locks = useLocks();
    locks.holdForever();
    const started = Date.now();
    await expect(createCrossTab(60_000).runExclusive((waited) => Promise.resolve(waited), { maxWaitMs: 30 })).resolves.toBe(true);
    expect(Date.now() - started).toBeLessThan(5_000);
  });

  it("passes the task's own failure through without running it again", async () => {
    useLocks();
    const task = jest.fn(() => Promise.reject(new Error("refresh failed")));
    await expect(createCrossTab().runExclusive(task)).rejects.toThrow("refresh failed");
    expect(task).toHaveBeenCalledTimes(1);
  });

  it("still runs the task without Web Locks", async () => {
    Reflect.deleteProperty(globalThis.navigator, "locks");
    await expect(createCrossTab().runExclusive((waited) => Promise.resolve(waited ? 0 : 7))).resolves.toBe(7);
  });

  it("tells other tabs about sign-in and sign-out, nothing else", () => {
    const tabA = createCrossTab();
    const tabB = createCrossTab();
    const heard: string[] = [];
    const stop = tabB.subscribe((event) => heard.push(event));
    tabA.publish("signed-out");
    tabA.publish("signed-in");
    FakeChannel.all[0]?.postMessage({ token: "never" });
    stop();
    tabA.publish("signed-out");
    expect(heard).toEqual(["signed-out", "signed-in"]);
  });
});
