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

function fakeLocks() {
  const queues = new Map<string, Promise<unknown>>();
  const order: string[] = [];
  return {
    order,
    request: (name: string, task: () => Promise<unknown>) => {
      const previous = queues.get(name) ?? Promise.resolve();
      const next = previous.then(task, task);
      queues.set(name, next.catch(() => undefined));
      order.push(name);
      return next;
    },
  };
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
  it("runs refreshes one at a time under the ecorise-refresh lock", async () => {
    const locks = fakeLocks();
    Object.defineProperty(globalThis.navigator, "locks", { value: locks, configurable: true });
    const tabA = createCrossTab();
    const tabB = createCrossTab();
    const log: string[] = [];
    const slow = (name: string) => async () => {
      log.push(`${name} start`);
      await new Promise((resolve) => setTimeout(resolve, 10));
      log.push(`${name} end`);
      return name;
    };
    const results = await Promise.all([tabA.runExclusive(slow("a")), tabB.runExclusive(slow("b"))]);
    expect(results).toEqual(["a", "b"]);
    expect(log).toEqual(["a start", "a end", "b start", "b end"]);
    expect(locks.order).toEqual(["ecorise-refresh", "ecorise-refresh"]);
  });

  it("still runs the task without Web Locks", async () => {
    Reflect.deleteProperty(globalThis.navigator, "locks");
    await expect(createCrossTab().runExclusive(() => Promise.resolve(7))).resolves.toBe(7);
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
