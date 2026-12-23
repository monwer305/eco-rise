// Logs made offline, waiting to send (in Log, iOS and Android only). Each one says how it's
// doing; any can be cancelled until it's on its way; one the server turned away says why and
// waits for the person. Once they're all sent, a line says so until it's acknowledged.
import { Button, Card, Notice, Text } from "@ecorise/ui";
import { useState } from "react";
import { View } from "react-native";
import { useOnline } from "../api/queryClient";
import type { QueuedLog } from "../offline/logQueue";
import { logQueue, sendWaiting, useLogQueue } from "../offline/OfflineQueue";

// The device's way of writing times and dates.
const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const day = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" });

/** "Saved at 10:42" today, "Saved Mon, 21 Dec, 10:42" before. */
export function savedAt(iso: string, now: Date = new Date()): string {
  const when = new Date(iso);
  const sameDay = when.toDateString() === now.toDateString();
  return sameDay ? `Saved at ${time.format(when)}` : `Saved ${day.format(when)}, ${time.format(when)}`;
}

function QueuedRow({ item, sending, online }: { item: QueuedLog; sending: boolean; online: boolean }) {
  const [confirming, setConfirming] = useState(false);
  let status: string;
  if (sending) status = "Sending now…";
  else if (item.problem) status = item.problem.kind === "refused" ? "Not counted" : "Not sent yet";
  else status = online ? "Waiting to send" : "Waiting until you're back online";

  return (
    <View testID="queued-log" className="gap-2 border-t border-border-subtle py-3">
      <Text variant="subheading">{item.title}</Text>
      <Text variant="small" tone="muted" numeric>
        {savedAt(item.queuedAt)} · {status}
      </Text>
      {item.problem ? <Notice tone="warning" message={item.problem.message} /> : null}
      {confirming ? (
        <View className="gap-3 rounded-md border border-border-subtle bg-surface-sunken p-4" testID="confirm-cancel">
          <Text variant="label">Cancel this log? It won't be counted.</Text>
          <View className="flex-row flex-wrap gap-3">
            <Button
              variant="danger"
              label="Yes, cancel it"
              disabled={sending}
              onPress={() => {
                void logQueue.cancel(item.key);
              }}
            />
            <Button
              variant="quiet"
              label="Keep it"
              onPress={() => {
                setConfirming(false);
              }}
            />
          </View>
        </View>
      ) : (
        <View className="flex-row flex-wrap gap-3">
          {item.problem?.kind === "rate_limited" && online ? (
            <Button
              variant="secondary"
              label="Send it again"
              accessibilityLabel={`Send "${item.title}" again`}
              onPress={() => {
                void logQueue.retry(item.key).then(sendWaiting);
              }}
            />
          ) : null}
          <Button
            variant="quiet"
            label="Cancel"
            accessibilityLabel={`Cancel "${item.title}"`}
            disabled={sending}
            onPress={() => {
              setConfirming(true);
            }}
          />
        </View>
      )}
    </View>
  );
}

export function WaitingToSend() {
  const queue = useLogQueue();
  const online = useOnline();
  if (!queue.ready || (queue.items.length === 0 && queue.sent === 0)) return null;

  if (queue.items.length === 0) {
    return (
      <Card testID="waiting-to-send">
        <Text variant="body" tone="success" accessibilityLiveRegion="polite">
          {queue.sent === 1 ? "The log you made offline is counted now." : "The logs you made offline are counted now."}
        </Text>
        <Button
          variant="quiet"
          label="OK"
          onPress={() => {
            logQueue.acknowledgeSent();
          }}
        />
      </Card>
    );
  }

  const waiting = queue.items.filter((item) => !item.problem).length;
  let summary: string;
  if (queue.sending) summary = "Sending them now, in the order you made them.";
  else if (!online) summary = "Saved on this phone. They'll be sent, in order, when you're back online.";
  else if (waiting > 0 && queue.stalled) {
    summary = "We'll try again when your connection changes or you come back to EcoRise. You can also send them now.";
  } else if (waiting > 0) summary = "They'll be sent in a moment.";
  else summary = "These need you: see each one below.";

  return (
    <Card testID="waiting-to-send">
      <Text variant="heading">Waiting to send</Text>
      <Text variant="small" tone="muted" accessibilityLiveRegion="polite">
        {summary}
      </Text>
      {queue.stalled && !queue.sending ? <Notice tone="warning" message={`We couldn't send them yet. ${queue.stalled}`} /> : null}
      <View>
        {queue.items.map((item) => (
          <QueuedRow key={item.key} item={item} sending={queue.sending === item.key} online={online} />
        ))}
      </View>
      {online && waiting > 0 && !queue.sending ? (
        <Button
          variant="secondary"
          label="Send now"
          onPress={() => {
            void sendWaiting();
          }}
        />
      ) : null}
    </Card>
  );
}
