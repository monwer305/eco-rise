// Web: tabs share one refresh cookie, and every refresh rotates it, so two tabs refreshing at
// once would race (one gets a 401). Refreshes queue behind a Web Lock; sign-in and sign-out are
// announced on a BroadcastChannel so every tab follows. Only the events travel, never a token.
import { REQUEST_TIMEOUT_MS } from "../config";
import type { CrossTab, CrossTabEvent } from "./session";

const LOCK = "ecorise-refresh";
const CHANNEL = "ecorise-session";

function isEvent(value: unknown): value is CrossTabEvent {
  return value === "signed-in" || value === "signed-out";
}

/** Longest wait for another tab's refresh: its request timeout plus a margin. */
export const LOCK_WAIT_MS = REQUEST_TIMEOUT_MS + 5_000;

export function createCrossTab(waitMs = LOCK_WAIT_MS): CrossTab {
  const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel(CHANNEL);
  const locks = typeof navigator !== "undefined" && "locks" in navigator ? navigator.locks : undefined;
  async function runExclusive<T>(task: (waited: boolean) => Promise<T>, options?: { maxWaitMs?: number }): Promise<T> {
    if (!locks) return task(false);
    // Free right now: take it without waiting.
    const now = await locks.request(LOCK, { ifAvailable: true }, async (lock) => (lock ? { value: await task(false) } : null));
    if (now) return now.value;
    // Another tab is refreshing: wait for it, but not forever (a frozen or suspended tab can hold
    // the lock). After the wait, refresh anyway: a rare double refresh beats a stuck app.
    // Safari 15.4 to 15.x has Web Locks but not AbortSignal.timeout: the call below throws before
    // the lock is requested, and the catch runs the task without the lock (as without Web Locks).
    const state = { ran: false };
    try {
      const later = await locks.request(LOCK, { signal: AbortSignal.timeout(options?.maxWaitMs ?? waitMs) }, async () => {
        state.ran = true;
        return { value: await task(true) };
      });
      return later.value;
    } catch (thrown) {
      if (state.ran) throw thrown; // the task itself failed
      return task(true);
    }
  }

  return {
    runExclusive,
    publish: (event) => {
      channel?.postMessage(event);
    },
    subscribe: (listener) => {
      if (!channel) return () => undefined;
      const handler = (message: MessageEvent) => {
        if (isEvent(message.data)) listener(message.data);
      };
      channel.addEventListener("message", handler);
      return () => {
        channel.removeEventListener("message", handler);
      };
    },
  };
}
