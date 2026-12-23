// Web: tabs share one refresh cookie, and every refresh rotates it, so two tabs refreshing at
// once would race (one gets a 401). Refreshes queue behind a Web Lock; sign-in and sign-out are
// announced on a BroadcastChannel so every tab follows. Only the events travel, never a token.
import type { CrossTab, CrossTabEvent } from "./session";

const LOCK = "ecorise-refresh";
const CHANNEL = "ecorise-session";

function isEvent(value: unknown): value is CrossTabEvent {
  return value === "signed-in" || value === "signed-out";
}

export function createCrossTab(): CrossTab {
  const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel(CHANNEL);
  const locks = typeof navigator !== "undefined" && "locks" in navigator ? navigator.locks : undefined;
  async function runExclusive<T>(task: () => Promise<T>): Promise<T> {
    if (!locks) return task();
    let result: { value: T } | undefined;
    await locks.request(LOCK, async () => {
      result = { value: await task() };
    });
    if (!result) throw new Error("The refresh lock finished without running");
    return result.value;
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
