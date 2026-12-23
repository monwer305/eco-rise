// The offline queue's rules: order, persistence across restarts, the same key on every replay,
// one person's queue only, cancel, and what each answer on replay does (never a loop).
import { AppError } from "../src/api/errors";
import { LogQueue, MAX_ITEMS, QueueFullError, QueueWriteError, type QueuedLog } from "../src/offline/logQueue";
import type { QueueStorage } from "../src/offline/types";

function memoryStorage(): QueueStorage & { text: string | null; writes: number; fail: boolean } {
  const storage = {
    text: null as string | null,
    writes: 0,
    fail: false,
    read: () => Promise.resolve(storage.text),
    write: (text: string) => {
      if (storage.fail) return Promise.reject(new Error("disk full"));
      storage.text = text;
      storage.writes += 1;
      return Promise.resolve();
    },
    clear: () => {
      storage.text = null;
      return Promise.resolve();
    },
  };
  return storage;
}

const ADA = "user-ada";
const BEN = "user-ben";

function content(title: string, notes: string | null = null) {
  return { activityId: `a-${title}`, title, attributes: { distance_km: 3 }, notes };
}

async function queueFor(userId: string, storage = memoryStorage()) {
  const queue = new LogQueue(storage, () => new Date("2026-12-23T09:00:00Z"));
  await queue.attach(userId);
  return { queue, storage };
}

describe("the offline queue", () => {
  it("keeps logs in the order they were made, with their content and key, once per key", async () => {
    const { queue } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike", "To work"));
    await queue.enqueue("k-2", content("Litter"));
    await queue.enqueue("k-1", content("Bike", "To work"));
    const items = queue.getSnapshot().items;
    expect(items.map((item) => item.key)).toEqual(["k-1", "k-2"]);
    expect(items[0]).toMatchObject({ title: "Bike", notes: "To work", attributes: { distance_km: 3 }, queuedAt: "2026-12-23T09:00:00.000Z", problem: null });
  });

  it("survives a restart: a new queue on the same storage loads it for the same person", async () => {
    const { queue, storage } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.enqueue("k-2", content("Litter"));
    const { queue: restarted } = await queueFor(ADA, storage);
    expect(restarted.getSnapshot().items.map((item) => item.key)).toEqual(["k-1", "k-2"]);
    expect(restarted.getSnapshot().ready).toBe(true);
  });

  it("belongs to one person: someone else signing in removes it unread", async () => {
    const { queue, storage } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    const { queue: other } = await queueFor(BEN, storage);
    expect(other.getSnapshot().items).toEqual([]);
    expect(storage.text).toBeNull();
  });

  it("is deleted on sign-out, kept on the device when the session only expired", async () => {
    const { queue, storage } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.detach(true);
    expect(queue.getSnapshot()).toMatchObject({ ready: false, items: [] });
    expect(storage.text).not.toBeNull();
    await queue.attach(ADA);
    expect(queue.getSnapshot().items).toHaveLength(1);
    await queue.detach(false);
    expect(storage.text).toBeNull();
  });

  it("an unreadable stored queue is removed, never half-read", async () => {
    const storage = memoryStorage();
    storage.text = "{not json";
    const { queue } = await queueFor(ADA, storage);
    expect(queue.getSnapshot().items).toEqual([]);
    expect(storage.text).toBeNull();
  });

  it("replays in order with the same keys, and empties itself when all are counted", async () => {
    const { queue, storage } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.enqueue("k-2", content("Litter"));
    const sent: string[] = [];
    const onSent = jest.fn();
    await queue.replay(async (item) => {
      sent.push(item.key);
      await Promise.resolve();
    }, onSent);
    expect(sent).toEqual(["k-1", "k-2"]);
    expect(queue.getSnapshot()).toMatchObject({ items: [], sent: 2, sending: null });
    expect(onSent).toHaveBeenCalledTimes(1);
    expect(storage.text).toBeNull();
  });

  it("a round already going is joined, not doubled", async () => {
    const { queue } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    const send = jest.fn(() => Promise.resolve());
    await Promise.all([queue.replay(send), queue.replay(send)]);
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("no connection stops the round and keeps everything; the next round sends it with the same key", async () => {
    const { queue } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.enqueue("k-2", content("Litter"));
    const offline = jest.fn(() => Promise.reject(new AppError({ kind: "offline" })));
    await queue.replay(offline);
    expect(offline).toHaveBeenCalledTimes(1);
    expect(queue.getSnapshot().items.map((item) => [item.key, item.problem])).toEqual([
      ["k-1", null],
      ["k-2", null],
    ]);
    expect(queue.getSnapshot().stalled).not.toBeNull();
    const keys: string[] = [];
    await queue.replay((item: QueuedLog) => {
      keys.push(item.key);
      return Promise.resolve();
    });
    expect(keys).toEqual(["k-1", "k-2"]);
  });

  it("429 on replay: shown on that log, the round stops, and it isn't retried by itself", async () => {
    const { queue } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.enqueue("k-2", content("Litter"));
    const limited = jest.fn<Promise<void>, [QueuedLog]>(() =>
      Promise.reject(new AppError({ kind: "rate_limited", status: 429, retryAfter: 120, userMessage: "That's a lot of tries in a short time. Please wait about 2 minutes." })),
    );
    await queue.replay(limited);
    await queue.replay(limited);
    // The first round tried k-1 only; the second skipped it (it waits for the person) and tried k-2.
    expect(limited.mock.calls.map(([item]) => item.key)).toEqual(["k-1", "k-2"]);
    const [first] = queue.getSnapshot().items;
    expect(first?.problem).toEqual({ kind: "rate_limited", message: "That's a lot of tries in a short time. Please wait about 2 minutes. Then send it again." });
    await queue.retry("k-1");
    const ok = jest.fn<Promise<void>, [QueuedLog]>(() => Promise.resolve());
    await queue.replay(ok);
    expect(ok.mock.calls.map(([item]) => item.key)).toEqual(["k-1"]);
  });

  it("422 on replay: that log says why and waits to be cancelled; the others still go", async () => {
    const { queue } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.enqueue("k-2", content("Litter"));
    const send = jest.fn((item: QueuedLog) =>
      item.key === "k-1" ? Promise.reject(new AppError({ kind: "validation", status: 422, userMessage: "Some details aren't right." })) : Promise.resolve(),
    );
    await queue.replay(send);
    expect(queue.getSnapshot().items).toHaveLength(1);
    expect(queue.getSnapshot().items[0]?.problem?.kind).toBe("refused");
    await queue.replay(send);
    expect(send).toHaveBeenCalledTimes(2);
    await queue.cancel("k-1");
    expect(queue.getSnapshot().items).toEqual([]);
  });

  it("401 on replay keeps the queue (for when the same person signs in again)", async () => {
    const { queue, storage } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.replay(() => Promise.reject(new AppError({ kind: "unauthorized", status: 401 })));
    expect(queue.getSnapshot().items[0]?.problem).toBeNull();
    expect(queue.getSnapshot().stalled).toBeNull();
    await queue.detach(true);
    expect(storage.text).toContain("k-1");
  });

  it("can cancel a waiting log, but not the one on its way", async () => {
    const { queue } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.enqueue("k-2", content("Litter"));
    let finish: () => void = () => undefined;
    const round = queue.replay(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve;
        }),
    );
    await Promise.resolve();
    expect(queue.getSnapshot().sending).toBe("k-1");
    await queue.cancel("k-1");
    await queue.cancel("k-2");
    expect(queue.getSnapshot().items.map((item) => item.key)).toEqual(["k-1"]);
    finish();
    await round;
    expect(queue.getSnapshot().items).toEqual([]);
  });

  it("signing out during a round stops it", async () => {
    const { queue, storage } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.enqueue("k-2", content("Litter"));
    const send = jest.fn(async () => {
      await queue.detach(false);
    });
    await queue.replay(send);
    expect(send).toHaveBeenCalledTimes(1);
    expect(storage.text).toBeNull();
  });

  it("loads the valid logs of a damaged queue and drops the malformed ones", async () => {
    const storage = memoryStorage();
    const good = { key: "k-1", activityId: "a", title: "Bike", attributes: {}, notes: null, queuedAt: "2026-12-23T09:00:00Z", problem: null };
    storage.text = JSON.stringify({
      v: 1,
      userId: ADA,
      items: [
        good,
        { ...good, key: "" },
        { ...good, key: "k-2", attributes: [] },
        { ...good, key: "k-3", notes: 5 },
        { ...good, key: "k-4", problem: { kind: "lost", message: "?" } },
        "junk",
        { ...good, key: "k-5", problem: { kind: "refused", message: "Not counted." } },
      ],
    });
    const { queue } = await queueFor(ADA, storage);
    expect(queue.getSnapshot().items.map((item) => item.key)).toEqual(["k-1", "k-5"]);
  });

  it("a log that couldn't be written isn't kept, and says so", async () => {
    const { queue, storage } = await queueFor(ADA);
    storage.fail = true;
    await expect(queue.enqueue("k-1", content("Bike"))).rejects.toBeInstanceOf(QueueWriteError);
    expect(queue.getSnapshot().items).toEqual([]);
    storage.fail = false;
    await queue.enqueue("k-2", content("Litter"));
    expect(queue.getSnapshot().items.map((item) => item.key)).toEqual(["k-2"]);
  });

  it.each([
    ["no connection", "offline"],
    ["a timeout", "timeout"],
    ["a 5xx", "server"],
    ["a 503", "unavailable"],
    ["EcoRise unreachable", "unreachable"],
  ] as const)("%s stops the round, keeps everything and says it'll try again", async (_name, kind) => {
    const { queue } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    await queue.enqueue("k-2", content("Litter"));
    const send = jest.fn(() => Promise.reject(new AppError({ kind })));
    await queue.replay(send);
    expect(send).toHaveBeenCalledTimes(1);
    expect(queue.getSnapshot().items.map((item) => [item.key, item.problem])).toEqual([
      ["k-1", null],
      ["k-2", null],
    ]);
    expect(queue.getSnapshot().stalled).toEqual(expect.any(String));
  });

  it("logs added during a round are sent in the same round, after the others", async () => {
    const { queue } = await queueFor(ADA);
    await queue.enqueue("k-1", content("Bike"));
    const sent: string[] = [];
    await queue.replay(async (item) => {
      sent.push(item.key);
      if (item.key === "k-1") await queue.enqueue("k-2", content("Litter"));
    });
    expect(sent).toEqual(["k-1", "k-2"]);
    expect(queue.getSnapshot().items).toEqual([]);
  });

  it("someone else signing in during a round: the first person's round touches nothing of theirs", async () => {
    const storage = memoryStorage();
    const { queue } = await queueFor(ADA, storage);
    await queue.enqueue("k-ada", content("Bike"));
    let finish: () => void = () => undefined;
    const round = queue.replay(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve;
        }),
    );
    await Promise.resolve();
    await queue.attach(BEN);
    expect(queue.getSnapshot()).toMatchObject({ ready: true, items: [], sending: null, sent: 0 });
    finish();
    await round;
    expect(queue.getSnapshot()).toMatchObject({ items: [], sending: null, sent: 0 });
    expect(storage.text).toBeNull();
  });

  it("while the next person's queue loads, nothing of the last one shows", async () => {
    const storage = memoryStorage();
    const { queue } = await queueFor(ADA, storage);
    await queue.enqueue("k-ada", content("Bike"));
    const snapshots: unknown[] = [];
    const off = queue.subscribe(() => snapshots.push(queue.getSnapshot()));
    await queue.attach(BEN);
    off();
    expect(snapshots[0]).toMatchObject({ ready: false, items: [] });
  });

  it("is capped: a full queue says so instead of growing", async () => {
    const { queue } = await queueFor(ADA);
    for (let index = 0; index < MAX_ITEMS; index += 1) await queue.enqueue(`k-${String(index)}`, content("Bike"));
    await expect(queue.enqueue("one-more", content("Bike"))).rejects.toBeInstanceOf(QueueFullError);
    expect(queue.getSnapshot().items).toHaveLength(MAX_ITEMS);
  });

  it("does nothing without storage (web) or before anyone is signed in", async () => {
    const web = new LogQueue(null);
    expect(web.available).toBe(false);
    await web.attach(ADA);
    await expect(web.enqueue("k", content("Bike"))).rejects.toBeInstanceOf(QueueFullError);
    const nobody = new LogQueue(memoryStorage());
    await expect(nobody.enqueue("k", content("Bike"))).rejects.toBeInstanceOf(QueueFullError);
  });
});
