// The app's offline queue (see logQueue.ts): one per app, given to the signed-in person, sent
// when the device comes back online or the app comes back to the front.
import { focusManager, onlineManager, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useSyncExternalStore } from "react";
import { unwrap } from "../api/errors";
import { queryKeys, useProfile } from "../api/queries";
import { useApi } from "../session/SessionProvider";
import type { SessionStatus, SignOutReason } from "../session/session";
import { doneSecondsAgo } from "./doneAgo";
import { logQueue } from "./instance";
import type { QueuedLog, QueueSnapshot } from "./logQueue";

export { logQueue };

let sendRound: (() => Promise<void>) | null = null;

/** Sends what's waiting now (if anyone is signed in and the queue is loaded). */
export function sendWaiting(): Promise<void> {
  return sendRound ? sendRound() : Promise.resolve();
}

export function useLogQueue(): QueueSnapshot {
  return useSyncExternalStore(logQueue.subscribe, logQueue.getSnapshot, logQueue.getSnapshot);
}

/**
 * Mounted while someone is signed in: loads their queue once their profile (and so their id)
 * is known, and sends it whenever the device is online and the app in front.
 */
export function OfflineQueueConnector() {
  const api = useApi();
  const client = useQueryClient();
  const profile = useProfile();
  const userId = profile.data?.id ?? null;
  const { ready } = useLogQueue();

  useEffect(() => {
    if (!logQueue.available || !userId) return;
    const send = (item: QueuedLog) =>
      unwrap(
        api.POST("/v1/activities/log", {
          body: {
            activity_id: item.activityId,
            attributes: Object.keys(item.attributes).length > 0 ? item.attributes : null,
            notes: item.notes,
            ...doneSecondsAgo(item.queuedAt, new Date()),
          },
          params: { header: { "Idempotency-Key": item.key } },
        }),
      );
    const onSent = () => {
      void client.invalidateQueries({ queryKey: queryKeys.myStats });
      void client.invalidateQueries({ queryKey: queryKeys.myLogs });
      void client.invalidateQueries({ queryKey: ["community"] });
    };
    sendRound = () => logQueue.replay(send, onSent);
    void logQueue.attach(userId);
    return () => {
      sendRound = null;
    };
  }, [api, client, userId]);

  useEffect(() => {
    if (!ready) return;
    const sendIfOnline = () => {
      if (onlineManager.isOnline() && focusManager.isFocused()) void sendWaiting();
    };
    sendIfOnline();
    const offOnline = onlineManager.subscribe(sendIfOnline);
    const offFocus = focusManager.subscribe(sendIfOnline);
    return () => {
      offOnline();
      offFocus();
    };
  }, [ready]);

  return null;
}

/**
 * Logs waiting to send are personal: gone when a session ends here (sign-out, everywhere,
 * account deleted, password changed), kept only when it merely expired, for the same person to
 * sign in again. A launch without a session leaves the device's queue alone.
 */
export function useQueueFollowsSession(status: SessionStatus, reason: SignOutReason | null): void {
  const wasSignedIn = useRef(false);
  useEffect(() => {
    if (status === "signed-in") {
      wasSignedIn.current = true;
      return;
    }
    if (status !== "signed-out" || !wasSignedIn.current) return;
    wasSignedIn.current = false;
    void logQueue.detach(reason === "expired");
  }, [status, reason]);
}
