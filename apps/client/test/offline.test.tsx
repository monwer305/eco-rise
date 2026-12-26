// The offline queue in the app (iOS here): a log made offline is saved with its key and
// content, shown as waiting to send, sent with the same key once back online, can be
// cancelled, shows a 429 on its own row, and is mentioned before signing out.
import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, renderHook, screen, waitFor, within } from "@testing-library/react-native";
import { useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { Pressable } from "react-native";
import Me from "../app/(tabs)/me";
import LogOne from "../app/log/[id]";
import { clearLogAttempts } from "../src/features/logAttempt";
import { savedAt, WaitingToSend } from "../src/features/WaitingToSend";
import { logQueue, OfflineQueueConnector, useQueueFollowsSession } from "../src/offline/OfflineQueue";
import type { SessionStatus, SignOutReason } from "../src/session/session";
import { apiError, json, makeSession, memoryStore, mockGateway, profile, renderWithApp, together, tokens, type Handler } from "./helpers";

// Plain memory here (the encryption is tested in queueStorage.test.ts). Made inside the factory:
// the app imports it before this file's own code runs.
jest.mock("../src/offline/queueStorage", () => {
  const storage = {
    text: null as string | null,
    fail: false,
    read: () => Promise.resolve(storage.text),
    write: (text: string) => {
      if (storage.fail) return Promise.reject(new Error("disk full"));
      storage.text = text;
      return Promise.resolve();
    },
    clear: () => {
      storage.text = null;
      return Promise.resolve();
    },
  };
  return { queueStorage: storage };
});

const mockStorage = jest.requireMock<{ queueStorage: { text: string | null; fail: boolean } }>("../src/offline/queueStorage").queueStorage;

const bike = {
  id: "a-bike",
  title: "Cycled instead of driving",
  description: null,
  category: "ENERGY",
  points: 5,
  image_url: null,
  metadata_schema: { type: "object", properties: { distance_km: { type: "number", minimum: 0.1, maximum: 500 } }, required: ["distance_km"] },
  impact: { co2_kg: { per: "distance_km", amount: 0.21 } },
  scoring_rule: "fixed",
  daily_limit: null,
  cooldown_seconds: null,
  is_active: true,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};

const logged = {
  id: "s-1",
  user_id: profile.id,
  activity_id: bike.id,
  earned_points: 5,
  impact: { co2_kg: 1.5 },
  proof_url: null,
  notes: "To the market",
  created_at: "2026-12-23T08:00:00Z",
  attributes: { distance_km: 7 },
  today: null,
  together: { ...together("today", 5), activity_id: bike.id, others: 4, includes_this_log: true, cheered: false },
};

async function signedIn(routes: Record<string, Handler | object>) {
  const gateway = mockGateway({
    "POST /v1/auth/refresh": tokens,
    "GET /v1/users/me": profile,
    "GET /v1/activities/a-bike": bike,
    "GET /v1/me/cheers": { items: [], total: 0, limit: 20, offset: 0, days: 30, since: "2026-11-24", cheers: 0, people: 0 },
    ...routes,
  });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, session };
}

/** The connector and the waiting list, with the log form that can be closed (unmounted). */
function App() {
  const [open, setOpen] = useState(true);
  return (
    <>
      <OfflineQueueConnector />
      <WaitingToSend />
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Close the form"
        onPress={() => {
          setOpen(false);
        }}
      />
      {open ? <LogOne /> : null}
    </>
  );
}

async function goOffline() {
  await act(() => {
    onlineManager.setOnline(false);
  });
}

async function goOnline() {
  await act(() => {
    onlineManager.setOnline(true);
  });
}

async function logOffline() {
  await waitFor(() => {
    expect(logQueue.getSnapshot().ready).toBe(true);
  });
  await goOffline();
  await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "7");
  await fireEvent.changeText(screen.getByLabelText("Anything to add? (optional)"), "To the market");
  await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
  expect(await screen.findByText("Saved, it'll be counted when you're back online.")).toBeOnTheScreen();
}

beforeEach(() => {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: bike.id });
});

afterEach(async () => {
  mockStorage.fail = false;
  await goOnline();
  await logQueue.detach(false);
  clearLogAttempts();
  jest.clearAllMocks();
});

describe("logging offline on a phone", () => {
  it("saves the log with its key and content, then sends it with the same key when back online", async () => {
    const { gateway, session } = await signedIn({ "POST /v1/activities/log": json(201, logged) });
    await renderWithApp(<App />, session);
    await logOffline();
    expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(0);
    const waiting = screen.getByTestId("waiting-to-send");
    expect(within(waiting).getByText("Cycled instead of driving")).toBeOnTheScreen();
    expect(within(waiting).getByText(/Waiting until you're back online/)).toBeOnTheScreen();
    const [item] = logQueue.getSnapshot().items;
    expect(item).toMatchObject({ activityId: bike.id, attributes: { distance_km: 7 }, notes: "To the market" });
    expect(mockStorage.text).toContain(item?.key);

    await goOnline();
    expect(await screen.findByText("The log you made offline is counted now.")).toBeOnTheScreen();
    const [request] = gateway.callsTo("POST /v1/activities/log");
    expect(request?.headers.get("Idempotency-Key")).toBe(item?.key);
    // The exact age has its own tests below; queuedAt itself isn't sent.
    expect(await request?.json()).toEqual({
      activity_id: bike.id,
      attributes: { distance_km: 7 },
      notes: "To the market",
      done_seconds_ago: expect.any(Number) as number,
    });
    expect(mockStorage.text).toBeNull();
    await fireEvent.press(screen.getByRole("button", { name: "OK" }));
    expect(screen.queryByTestId("waiting-to-send")).toBeNull();
  });

  describe("how long ago it was done", () => {
    const savedAtMs = Date.parse("2026-12-20T10:00:00.000Z");

    /** Only the date is fake: timers keep running. */
    beforeEach(() => {
      jest.useFakeTimers({
        now: savedAtMs,
        doNotFake: [
          "hrtime", "nextTick", "performance", "queueMicrotask", "requestAnimationFrame", "cancelAnimationFrame",
          "requestIdleCallback", "cancelIdleCallback", "setImmediate", "clearImmediate", "setInterval", "clearInterval",
          "setTimeout", "clearTimeout",
        ],
      });
    });

    afterEach(() => {
      jest.useRealTimers();
    });

    it("is the age at each send: larger on the second attempt, with the same key", async () => {
      let down = true;
      const { gateway, session } = await signedIn({
        "POST /v1/activities/log": () => (down ? apiError(503, "service_unavailable", "down") : json(201, logged)),
      });
      await renderWithApp(<App />, session);
      await logOffline();
      expect(logQueue.getSnapshot().items[0]?.queuedAt).toBe("2026-12-20T10:00:00.000Z");
      jest.setSystemTime(savedAtMs + 90_900);
      await goOnline();
      expect(await screen.findByText(/We'll try again when your connection changes/)).toBeOnTheScreen();
      down = false;
      jest.setSystemTime(savedAtMs + 3_600_000);
      await fireEvent.press(screen.getByRole("button", { name: "Send now" }));
      expect(await screen.findByText("The log you made offline is counted now.")).toBeOnTheScreen();

      const requests = gateway.callsTo("POST /v1/activities/log");
      const content = { activity_id: bike.id, attributes: { distance_km: 7 }, notes: "To the market" };
      expect(await Promise.all(requests.map((request) => request.json()))).toEqual([
        { ...content, done_seconds_ago: 90 },
        { ...content, done_seconds_ago: 3600 },
      ]);
      const [first, second] = requests.map((request) => request.headers.get("Idempotency-Key"));
      expect(first).toBeTruthy();
      expect(second).toBe(first);
    });

    it("is left out when the phone's clock was moved back, and the log is still sent", async () => {
      const { gateway, session } = await signedIn({ "POST /v1/activities/log": json(201, logged) });
      await renderWithApp(<App />, session);
      await logOffline();
      jest.setSystemTime(savedAtMs - 60_000);
      await goOnline();
      expect(await screen.findByText("The log you made offline is counted now.")).toBeOnTheScreen();
      const body: unknown = await gateway.callsTo("POST /v1/activities/log")[0]?.json();
      expect(body).toStrictEqual({ activity_id: bike.id, attributes: { distance_km: 7 }, notes: "To the market" });
    });
  });

  it("a log that can't reach EcoRise while online is saved too", async () => {
    let down = true;
    const { gateway, session } = await signedIn({
      "POST /v1/activities/log": () => {
        if (down) throw new TypeError("Network request failed");
        return json(201, logged);
      },
    });
    await renderWithApp(<App />, session);
    await waitFor(() => {
      expect(logQueue.getSnapshot().ready).toBe(true);
    });
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "7");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(await screen.findByText("Saved, it'll be counted as soon as EcoRise can be reached.")).toBeOnTheScreen();
    expect(screen.getByTestId("waiting-to-send")).toBeOnTheScreen();
    const sentKey = gateway.callsTo("POST /v1/activities/log")[0]?.headers.get("Idempotency-Key");
    down = false;
    await fireEvent.press(screen.getByRole("button", { name: "Send now" }));
    expect(await screen.findByText("The log you made offline is counted now.")).toBeOnTheScreen();
    expect(gateway.callsTo("POST /v1/activities/log")[1]?.headers.get("Idempotency-Key")).toBe(sentKey);
  });

  it("a log still on its way when the screen closes is queued if it then times out, with its key", async () => {
    let fail: (error: Error) => void = () => undefined;
    const { gateway, session } = await signedIn({
      "POST /v1/activities/log": () =>
        new Promise<Response>((_resolve, reject) => {
          fail = reject;
        }),
    });
    await renderWithApp(<App />, session);
    await waitFor(() => {
      expect(logQueue.getSnapshot().ready).toBe(true);
    });
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "7");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await waitFor(() => {
      expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(1);
    });
    const key = gateway.callsTo("POST /v1/activities/log")[0]?.headers.get("Idempotency-Key");
    await fireEvent.press(screen.getByRole("button", { name: "Close the form" }));
    expect(screen.queryByTestId("log-activity")).toBeNull();
    const timeout = new Error("timed out");
    timeout.name = "TimeoutError";
    await act(() => {
      fail(timeout);
    });
    await waitFor(() => {
      expect(logQueue.getSnapshot().items.map((item) => item.key)).toEqual([key]);
    });
    expect(within(screen.getByTestId("waiting-to-send")).getByText("Cycled instead of driving")).toBeOnTheScreen();
  });

  it("if this phone can't save it, says so and keeps what was entered", async () => {
    const { gateway, session } = await signedIn({});
    await renderWithApp(<App />, session);
    await waitFor(() => {
      expect(logQueue.getSnapshot().ready).toBe(true);
    });
    await goOffline();
    mockStorage.fail = true;
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "7");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(await screen.findByText(/This phone couldn't save it to send later/)).toBeOnTheScreen();
    expect(screen.getByLabelText("Distance (km)")).toHaveDisplayValue("7");
    expect(logQueue.getSnapshot().items).toEqual([]);
    expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(0);
  });

  it("after a stall it says when it'll try again, and offers to send now", async () => {
    let down = true;
    const { session } = await signedIn({
      "POST /v1/activities/log": () => (down ? apiError(503, "service_unavailable", "down") : json(201, logged)),
    });
    await renderWithApp(<App />, session);
    await logOffline();
    await goOnline();
    const waiting = screen.getByTestId("waiting-to-send");
    expect(await within(waiting).findByText(/We'll try again when your connection changes or you come back to EcoRise/)).toBeOnTheScreen();
    expect(within(waiting).queryByText("They'll be sent in a moment.")).toBeNull();
    down = false;
    await fireEvent.press(within(waiting).getByRole("button", { name: "Send now" }));
    expect(await screen.findByText("The log you made offline is counted now.")).toBeOnTheScreen();
  });

  it("'Log another' after a saved log is a new log, with a new key", async () => {
    const { session } = await signedIn({});
    await renderWithApp(<App />, session);
    await logOffline();
    // Not counted yet: a seed, not a sprout.
    expect(screen.getByTestId("ground-mine-seed", { includeHiddenElements: true })).toBeTruthy();
    expect(screen.queryByTestId("ground-mine-sprout", { includeHiddenElements: true })).toBeNull();
    await fireEvent.press(screen.getByRole("button", { name: "Log another" }));
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "7");
    await fireEvent.changeText(screen.getByLabelText("Anything to add? (optional)"), "To the market");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await screen.findByText("Saved, it'll be counted when you're back online.");
    const keys = logQueue.getSnapshot().items.map((item) => item.key);
    expect(keys).toHaveLength(2);
    expect(new Set(keys).size).toBe(2);
  });

  it("can be cancelled, after a confirmation, and is then never sent", async () => {
    const { gateway, session } = await signedIn({ "POST /v1/activities/log": json(201, logged) });
    await renderWithApp(<App />, session);
    await logOffline();
    await fireEvent.press(screen.getByRole("button", { name: 'Cancel "Cycled instead of driving"' }));
    expect(screen.getByText("Cancel this log? It won't be counted.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Keep it" }));
    expect(logQueue.getSnapshot().items).toHaveLength(1);
    await fireEvent.press(screen.getByRole("button", { name: 'Cancel "Cycled instead of driving"' }));
    await fireEvent.press(screen.getByRole("button", { name: "Yes, cancel it" }));
    await waitFor(() => {
      expect(screen.queryByTestId("waiting-to-send")).toBeNull();
    });
    await goOnline();
    expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(0);
  });

  it("429 on replay shows on that log, and waits for the person to send it again", async () => {
    let limited = true;
    const { gateway, session } = await signedIn({
      "POST /v1/activities/log": () =>
        limited ? apiError(429, "rate_limited", "Too many requests", {}) : json(201, logged),
    });
    await renderWithApp(<App />, session);
    await logOffline();
    await goOnline();
    const waiting = screen.getByTestId("waiting-to-send");
    expect(await within(waiting).findByText(/Not sent yet/)).toBeOnTheScreen();
    expect(within(waiting).getByText(/That's a lot of tries in a short time/)).toBeOnTheScreen();
    expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(1);
    // Coming back online again doesn't loop it.
    await goOffline();
    await goOnline();
    expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(1);
    limited = false;
    await fireEvent.press(within(waiting).getByRole("button", { name: 'Send "Cycled instead of driving" again' }));
    expect(await screen.findByText("The log you made offline is counted now.")).toBeOnTheScreen();
  });

  it("422 on replay says it can't be counted, and offers to cancel it", async () => {
    const { session } = await signedIn({ "POST /v1/activities/log": apiError(422, "validation_error", "distance_km: too big") });
    await renderWithApp(<App />, session);
    await logOffline();
    await goOnline();
    expect(await screen.findByText(/Some of its details weren't accepted/)).toBeOnTheScreen();
    expect(screen.queryByText(/distance_km: too big/)).toBeNull();
    expect(screen.getByText(/Not counted/)).toBeOnTheScreen();
  });

  it("before signing out, says waiting logs will be removed; signing out clears them", async () => {
    const { session } = await signedIn({ "POST /v1/auth/logout": json(200, {}) });
    await renderWithApp(<App />, session);
    await logOffline();
    await renderWithApp(<Me />, session);
    expect(await screen.findByText(/1 log is still waiting to send from this phone. Signing out removes it/)).toBeOnTheScreen();
    await logQueue.detach(false);
    expect(mockStorage.text).toBeNull();
  });

  it("follows the session: kept when it expired, removed on sign-out, untouched at a signed-out launch", async () => {
    await logQueue.attach(profile.id);
    await logQueue.enqueue("k-1", { activityId: bike.id, title: bike.title, attributes: {}, notes: null });
    const hook = await renderHook(({ status, reason }: { status: SessionStatus; reason: SignOutReason | null }) => {
      useQueueFollowsSession(status, reason);
    }, { initialProps: { status: "signed-out" as SessionStatus, reason: null as SignOutReason | null } });
    // A launch without a session: the device's queue stays for its owner.
    expect(mockStorage.text).toContain("k-1");
    await hook.rerender({ status: "signed-in", reason: null });
    await hook.rerender({ status: "signed-out", reason: "expired" });
    await waitFor(() => {
      expect(logQueue.getSnapshot().ready).toBe(false);
    });
    expect(mockStorage.text).toContain("k-1");
    // The reason being cleared later changes nothing.
    await hook.rerender({ status: "signed-out", reason: null });
    expect(mockStorage.text).toContain("k-1");
    await logQueue.attach(profile.id);
    await hook.rerender({ status: "signed-in", reason: null });
    await hook.rerender({ status: "signed-out", reason: "signed-out" });
    await waitFor(() => {
      expect(mockStorage.text).toBeNull();
    });
  });

  it("says when each log was saved", () => {
    const now = new Date("2026-12-23T15:00:00");
    const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
    const day = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" });
    const today = new Date("2026-12-23T10:42:00");
    const before = new Date("2026-12-21T10:42:00");
    expect(savedAt(today.toISOString(), now)).toBe(`Saved at ${time.format(today)}`);
    expect(savedAt(before.toISOString(), now)).toBe(`Saved ${day.format(before)}, ${time.format(before)}`);
  });
});
