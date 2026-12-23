// The offline queue (mobile only; docs/frontend-guidelines.md section 2). A log made without a
// connection waits here with its content and its Idempotency-Key, and is sent in the order it
// was made once the device is back online: the same key every time, so a log the server
// already counted (its answer lost on the way) is never counted twice.
//
// - It belongs to one person: kept with their user id, sent only while they're signed in.
//   Signing out (or deleting the account) clears it; a session that simply expired keeps it
//   for when the same person signs in again. Someone else signing in removes it unread.
// - A log the server refuses (422, a retired activity, 409) stays with the reason, for the
//   person to cancel; too many logs at once (429) waits until they send it again. Neither is
//   retried by itself, so nothing loops. No connection, a 5xx or a 401 stop the round and keep
//   the rest for the next one.
// - It's capped (MAX_ITEMS, MAX_BYTES): a full queue says so instead of growing.
// - Persisted through QueueStorage (encrypted, see queueStorage.ts); every change is written
//   before it's reported done.
import { fromThrown, messageFor, type AppError } from "../api/errors";
import type { QueueStorage } from "./types";

export const MAX_ITEMS = 50;
export const MAX_BYTES = 256 * 1024;

export interface QueuedLogContent {
  activityId: string;
  /** Shown in the list; the server never sees it. */
  title: string;
  attributes: Record<string, unknown>;
  notes: string | null;
}

export interface QueueProblem {
  /** refused: the server won't take it as it is; rate_limited: send it again later. */
  kind: "refused" | "rate_limited";
  message: string;
}

export interface QueuedLog extends QueuedLogContent {
  key: string;
  queuedAt: string;
  problem: QueueProblem | null;
}

export interface QueueSnapshot {
  /** False on web (no queue) and until a signed-in person's queue is loaded. */
  ready: boolean;
  items: readonly QueuedLog[];
  /** The key being sent now, if any. */
  sending: string | null;
  /** How many waiting logs were sent and counted since this person signed in. */
  sent: number;
  /** The last round stopped early (no connection, server trouble): it'll try again. */
  stalled: string | null;
}

interface Persisted {
  v: 1;
  userId: string;
  items: QueuedLog[];
}

export type SendLog = (item: QueuedLog) => Promise<unknown>;

export class QueueFullError extends Error {
  constructor() {
    super("queue full");
  }
}

const EMPTY: QueueSnapshot = { ready: false, items: [], sending: null, sent: 0, stalled: null };

function isPersisted(value: unknown): value is Persisted {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Partial<Persisted>;
  return record.v === 1 && typeof record.userId === "string" && Array.isArray(record.items);
}

/** What happened to one log when it was sent. */
type Outcome = "sent" | "refused" | "rate_limited" | "stop";

function outcomeOf(error: AppError): Outcome {
  switch (error.kind) {
    case "offline":
    case "unreachable":
    case "timeout":
    case "unavailable":
    case "server":
    case "unauthorized":
      return "stop";
    case "rate_limited":
      return "rate_limited";
    default:
      return "refused";
  }
}

function refusedMessage(error: AppError): string {
  if (error.kind === "not_found" || error.code?.endsWith("_not_found") === true) {
    return "This activity isn't available any more, so this log can't be counted. Cancel it to clear it.";
  }
  if (error.kind === "validation") return "Some of its details weren't accepted, so it can't be counted as it is. Cancel it, then log it again.";
  return `This log couldn't be counted. ${messageFor(error)} Cancel it to clear it.`;
}

/** The limit's own words (with how long to wait), and what to do then, said once. */
function limitedMessage(error: AppError): string {
  const message = messageFor(error);
  return /\b(try|send)( it)? again\b/i.test(message) ? message : `${message} Then send it again.`;
}

export class LogQueue {
  private userId: string | null = null;
  private snapshot: QueueSnapshot = EMPTY;
  private readonly listeners = new Set<() => void>();
  private writes: Promise<void> = Promise.resolve();
  private round: Promise<void> | null = null;
  private generation = 0;

  constructor(
    private readonly storage: QueueStorage | null,
    private readonly now: () => Date = () => new Date(),
  ) {}

  /** Whether this platform has a queue at all (not on web). */
  get available(): boolean {
    return this.storage !== null;
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  getSnapshot = (): QueueSnapshot => this.snapshot;

  private set(change: Partial<QueueSnapshot>): void {
    this.snapshot = { ...this.snapshot, ...change };
    for (const listener of this.listeners) listener();
  }

  /** Writes the current items (in order with other writes); never throws. */
  private persist(): Promise<void> {
    const storage = this.storage;
    const userId = this.userId;
    if (!storage || !userId) return Promise.resolve();
    const items = [...this.snapshot.items];
    this.writes = this.writes
      .then(() => (items.length === 0 ? storage.clear() : storage.write(JSON.stringify({ v: 1, userId, items } satisfies Persisted))))
      .catch(() => undefined);
    return this.writes;
  }

  /**
   * The signed-in person is `userId`: loads their queue. One left by somebody else is removed
   * unread.
   */
  async attach(userId: string): Promise<void> {
    if (!this.storage || this.userId === userId) return;
    this.generation += 1;
    const generation = this.generation;
    this.userId = userId;
    await this.writes;
    let items: QueuedLog[] = [];
    try {
      const text = await this.storage.read();
      const stored: unknown = text ? JSON.parse(text) : null;
      if (isPersisted(stored) && stored.userId === userId) items = stored.items;
      else if (stored !== null) await this.storage.clear();
    } catch {
      await this.storage.clear().catch(() => undefined);
    }
    if (generation !== this.generation) return;
    this.set({ ready: true, items, sending: null, sent: 0, stalled: null });
  }

  /**
   * The person is signed out. `keep` (the session only expired): the queue stays on the device
   * for them; otherwise it's deleted.
   */
  async detach(keep: boolean): Promise<void> {
    if (!this.storage) return;
    this.generation += 1;
    this.userId = null;
    this.set(EMPTY);
    await this.writes;
    if (!keep) await this.storage.clear().catch(() => undefined);
  }

  /** Adds a log (once per key). Throws QueueFullError when the queue is full. */
  async enqueue(key: string, content: QueuedLogContent): Promise<void> {
    if (!this.storage || !this.userId || !this.snapshot.ready) throw new QueueFullError();
    if (this.snapshot.items.some((item) => item.key === key)) return;
    const item: QueuedLog = { ...content, key, queuedAt: this.now().toISOString(), problem: null };
    const items = [...this.snapshot.items, item];
    if (items.length > MAX_ITEMS || JSON.stringify(items).length > MAX_BYTES) throw new QueueFullError();
    this.set({ items, stalled: null });
    await this.persist();
  }

  /** Removes a waiting log; it won't be sent. One being sent right now can't be taken back. */
  async cancel(key: string): Promise<void> {
    if (this.snapshot.sending === key) return;
    this.set({ items: this.snapshot.items.filter((item) => item.key !== key) });
    await this.persist();
  }

  /** The person has seen that their waiting logs were counted. */
  acknowledgeSent(): void {
    if (this.snapshot.sent > 0) this.set({ sent: 0 });
  }

  /** Lets a log that was turned away be tried again in the next round. */
  async retry(key: string): Promise<void> {
    this.set({ items: this.snapshot.items.map((item) => (item.key === key ? { ...item, problem: null } : item)) });
    await this.persist();
  }

  private async update(key: string, problem: QueueProblem | null, remove: boolean): Promise<void> {
    const items = remove
      ? this.snapshot.items.filter((item) => item.key !== key)
      : this.snapshot.items.map((item) => (item.key === key ? { ...item, problem } : item));
    this.set({ items });
    await this.persist();
  }

  /**
   * Sends the waiting logs in the order they were made, one at a time. A round already going
   * is joined, not doubled. Resolves when the round is over.
   */
  replay(send: SendLog, onSent?: () => void): Promise<void> {
    if (!this.storage || !this.userId || !this.snapshot.ready) return Promise.resolve();
    if (this.round) return this.round;
    const generation = this.generation;
    const run = async () => {
      let sentAny = false;
      let stalled: string | null = null;
      for (const item of this.snapshot.items) {
        if (generation !== this.generation) return;
        if (item.problem) continue; // waits for the person
        if (!this.snapshot.items.some((candidate) => candidate.key === item.key)) continue; // cancelled meanwhile
        this.set({ sending: item.key });
        let outcome: Outcome = "sent";
        let error: AppError | null = null;
        try {
          await send(item);
        } catch (thrown) {
          error = fromThrown(thrown);
          outcome = outcomeOf(error);
        }
        if (generation !== this.generation) return;
        if (outcome === "sent") {
          sentAny = true;
          this.set({ sent: this.snapshot.sent + 1 });
          await this.update(item.key, null, true);
        } else if (error && outcome === "refused") {
          await this.update(item.key, { kind: "refused", message: refusedMessage(error) }, false);
        } else if (error && outcome === "rate_limited") {
          await this.update(item.key, { kind: "rate_limited", message: limitedMessage(error) }, false);
          break; // the rest would be turned away too
        } else {
          stalled = error?.kind === "unauthorized" ? null : error ? messageFor(error) : null;
          break;
        }
      }
      if (generation !== this.generation) return;
      this.set({ sending: null, stalled });
      if (sentAny) onSent?.();
    };
    this.round = run().finally(() => {
      this.round = null;
      if (generation === this.generation && this.snapshot.sending !== null) this.set({ sending: null });
    });
    return this.round;
  }
}
