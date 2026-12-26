// Logging: the Log tab, the form generated from a schema, the Idempotency-Key, limits, the
// moment after, favourites (onboarding and editing), and my impact in Me.
import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import * as Haptics from "expo-haptics";
import { AccessibilityInfo, Animated, Dimensions } from "react-native";
import { motion } from "@ecorise/ui";
import Log from "../app/(tabs)/log";
import LogOne from "../app/log/[id]";
import Onboarding from "../app/onboarding";
import { FavouritesPicker, MAX_FAVOURITES, toggleFavourite } from "../src/features/FavouritesPicker";
import { logsLabel, MyImpact, shareOf } from "../src/features/MyImpact";
import { limitsText } from "../src/features/LogActivity";
import { clearLogAttempts } from "../src/features/logAttempt";
import { momentWords } from "../src/features/TogetherMoment";
import { apiError, json, makeSession, memoryStore, mockGateway, profile, renderWithApp, together, tokens, type Handler } from "./helpers";

function activity(id: string, title: string, extra: Record<string, unknown> = {}) {
  return {
    id,
    title,
    description: null,
    category: "OTHER",
    points: 5,
    image_url: null,
    metadata_schema: null,
    impact: null,
    scoring_rule: "fixed",
    daily_limit: null,
    cooldown_seconds: null,
    is_active: true,
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    ...extra,
  };
}

const bike = activity("a-bike", "Cycled instead of driving", {
  category: "ENERGY",
  description: "Any trip you'd otherwise drive.",
  metadata_schema: {
    type: "object",
    properties: { distance_km: { type: "number", minimum: 0.1, maximum: 500 } },
    required: ["distance_km"],
  },
  impact: { co2_kg: { per: "distance_km", amount: 0.21 } },
  daily_limit: 3,
});
const litter = activity("a-litter", "Picked up litter", { category: "CLEANUP" });

function page(items: unknown[]) {
  return { items, total: items.length, limit: 200, offset: 0 };
}

async function signedIn(routes: Record<string, Handler | object>) {
  const gateway = mockGateway({
    "POST /v1/auth/refresh": tokens,
    "GET /v1/users/me": profile,
    "GET /v1/auth/password-policy": { min_length: 12, max_bytes: 72, requires: [] },
    ...routes,
  });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, session };
}

function logged(extra: Record<string, unknown> = {}) {
  return {
    id: "s-1",
    user_id: profile.id,
    activity_id: bike.id,
    earned_points: 5,
    impact: { co2_kg: 2.1 },
    proof_url: null,
    notes: null,
    created_at: "2026-12-23T08:00:00Z",
    attributes: { distance_km: 10 },
    today: { day: "2026-12-23", logs: 1, impact: { co2_kg: 2.1 } },
    together: {
      ...together("today", 214),
      activity_id: bike.id,
      others: 213,
      cheered: null,
      impact: { co2_kg: 3100 },
      others_logs: 300,
      others_impact: { co2_kg: 3097.9 },
      includes_this_log: true,
    },
    ...extra,
  };
}

afterEach(() => {
  jest.clearAllMocks();
  onlineManager.setOnline(true);
  clearLogAttempts();
});

describe("the Log tab", () => {
  it("lists favourites first, then everything, and opens one to log", async () => {
    const { session } = await signedIn({
      "GET /v1/activities/": page([bike, litter]),
      "GET /v1/me/favourites": { items: [litter] },
    });
    await renderWithApp(<Log />, session);
    const favourites = await screen.findByTestId("favourites");
    expect(await within(favourites).findByText("Picked up litter")).toBeOnTheScreen();
    expect(await screen.findAllByTestId("catalogue-activity")).toHaveLength(2);
    // A short catalogue needs no search.
    expect(screen.queryByLabelText("Search")).toBeNull();
    await fireEvent.press(within(favourites).getByRole("button", { name: /^Picked up litter/ }));
    expect(router.push).toHaveBeenCalledWith({ pathname: "/log/[id]", params: { id: "a-litter" } });
  });

  it("shows the first favourites, then all of them", async () => {
    const picked = Array.from({ length: 12 }, (_, index) => activity(`f-${String(index)}`, `Favourite ${String(index)}`));
    const { session } = await signedIn({ "GET /v1/activities/": page(picked), "GET /v1/me/favourites": { items: picked } });
    await renderWithApp(<Log />, session);
    const first = (await screen.findAllByTestId("favourite")).length;
    expect([4, 8]).toContain(first);
    await fireEvent.press(screen.getByRole("button", { name: "Show all 12 favourites" }));
    expect(screen.getAllByTestId("favourite")).toHaveLength(12);
    await fireEvent.press(screen.getByRole("button", { name: "Change favourites" }));
    expect(router.push).toHaveBeenCalledWith("/favourites");
  });

  it("leaves descriptions to the form, but search still finds their words", async () => {
    const many = Array.from({ length: 8 }, (_, index) => activity(`d-${String(index)}`, `Activity ${String(index)}`));
    const { session } = await signedIn({ "GET /v1/activities/": page([bike, ...many]), "GET /v1/me/favourites": { items: [] } });
    await renderWithApp(<Log />, session);
    await fireEvent.changeText(await screen.findByLabelText("Search"), "otherwise drive");
    expect(screen.getAllByTestId("catalogue-activity")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Cycled instead of driving. Energy" })).toBeOnTheScreen();
    expect(screen.queryByText("Any trip you'd otherwise drive.")).toBeNull();
  });

  it("invites you to pick favourites when you have none", async () => {
    const { session } = await signedIn({ "GET /v1/activities/": page([bike]), "GET /v1/me/favourites": { items: [] } });
    await renderWithApp(<Log />, session);
    const empty = await screen.findByTestId("favourites-empty");
    await fireEvent.press(within(empty).getByRole("button", { name: "Choose favourites" }));
    expect(router.push).toHaveBeenCalledWith("/favourites");
  });

  it("says so kindly when there's nothing to log yet", async () => {
    const { session } = await signedIn({ "GET /v1/activities/": page([]), "GET /v1/me/favourites": { items: [] } });
    await renderWithApp(<Log />, session);
    expect(await screen.findByTestId("catalogue-empty")).toBeOnTheScreen();
  });

  it("shows skeletons while loading, then an error with a retry that works", async () => {
    let fail = true;
    let answer: () => void = () => undefined;
    const { session } = await signedIn({
      "GET /v1/activities/": () =>
        fail
          ? new Promise<Response>((done) => {
              answer = () => {
                done(apiError(503, "service_unavailable", "down"));
              };
            })
          : json(200, page([bike])),
      "GET /v1/me/favourites": { items: [] },
    });
    await renderWithApp(<Log />, session);
    expect(screen.getByLabelText("Loading what you can log")).toBeOnTheScreen();
    await act(async () => {
      answer();
      await Promise.resolve();
    });
    expect(await screen.findByText(/We couldn't load what you can log/)).toBeOnTheScreen();
    fail = false;
    await fireEvent.press(within(screen.getByTestId("catalogue")).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Cycled instead of driving")).toBeOnTheScreen();
  });

  it("says when the catalogue is longer than it shows", async () => {
    const many = Array.from({ length: 1000 }, (_, index) => activity(`c-${String(index)}`, `Activity ${String(index)}`));
    const { session } = await signedIn({
      "GET /v1/activities/": (request: Request) => {
        const offset = Number(new URL(request.url).searchParams.get("offset") ?? 0);
        return json(200, { items: many.slice(offset, offset + 200), total: 1200, limit: 200, offset });
      },
      "GET /v1/me/favourites": { items: [] },
    });
    await renderWithApp(<Log />, session);
    expect(await screen.findByText("Showing the first 1,000 of 1,200. Search finds only these.")).toBeOnTheScreen();
  });

  it("loads every page of a long catalogue and offers search and categories", async () => {
    const many = Array.from({ length: 205 }, (_, index) =>
      activity(`a-${String(index)}`, index === 204 ? "Composted kitchen scraps" : `Activity ${String(index)}`, {
        category: index % 2 === 0 ? "RECYCLING" : "CLEANUP",
      }),
    );
    const { gateway, session } = await signedIn({
      "GET /v1/activities/": (request: Request) => {
        const offset = Number(new URL(request.url).searchParams.get("offset") ?? 0);
        return json(200, { items: many.slice(offset, offset + 200), total: many.length, limit: 200, offset });
      },
      "GET /v1/me/favourites": { items: [] },
    });
    await renderWithApp(<Log />, session);
    // The first 24 tiles; asking for the rest moves the screen reader to the first new one.
    expect(await screen.findAllByTestId("catalogue-activity")).toHaveLength(24);
    const moved = jest.spyOn(AccessibilityInfo, "sendAccessibilityEvent").mockImplementation(() => undefined);
    await fireEvent.press(screen.getByLabelText("Show all 205 activities"));
    expect(screen.getAllByTestId("catalogue-activity")).toHaveLength(205);
    expect(screen.queryByText("Show all 205")).toBeNull();
    expect(moved).toHaveBeenCalledTimes(1);
    await fireEvent.changeText(screen.getByLabelText("Search"), "compost");
    expect(screen.getAllByTestId("catalogue-activity")).toHaveLength(1);
    expect(gateway.callsTo("GET /v1/activities/").map((request) => new URL(request.url).searchParams.get("offset"))).toEqual(["0", "200"]);
    await fireEvent.press(screen.getByRole("radio", { name: "Cleanup" }));
    expect(await screen.findByTestId("catalogue-no-match")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Show everything" }));
    expect(screen.getAllByTestId("catalogue-activity")).toHaveLength(205);
  });
});

describe("logging one activity", () => {
  beforeEach(() => {
    jest.mocked(useLocalSearchParams).mockReturnValue({ id: bike.id });
  });

  it("asks for what the schema needs and checks it before sending", async () => {
    const { gateway, session } = await signedIn({ "GET /v1/activities/a-bike": bike });
    await renderWithApp(<LogOne />, session);
    expect(await screen.findByText("Cycled instead of driving")).toBeOnTheScreen();
    expect(screen.getByText("You can log this up to 3 times a day.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(screen.getByText("Fill this in.")).toBeOnTheScreen();
    await fireEvent.changeText(screen.getByLabelText("Distance (km)"), "900");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(screen.getByText("At most 500 km.")).toBeOnTheScreen();
    expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(0);
  });

  it("logs with an Idempotency-Key, then shows everyone who did the same", async () => {
    const { gateway, session } = await signedIn({ "GET /v1/activities/a-bike": bike, "POST /v1/activities/log": json(201, logged()) });
    await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    expect(screen.getByText("That's about 2.1 kg CO₂ saved.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(await screen.findByText("You and 213 others")).toBeOnTheScreen();
    expect(screen.getByText('did "Cycled instead of driving" today.')).toBeOnTheScreen();
    expect(screen.getByText("Together that's 3.1 t CO₂ saved")).toBeOnTheScreen();
    expect(screen.queryByText(/points|rank/i)).toBeNull();
    const [request] = gateway.callsTo("POST /v1/activities/log");
    expect(request?.headers.get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(await request?.json()).toEqual({ activity_id: bike.id, attributes: { distance_km: 10 }, notes: null, done_seconds_ago: 0 });
    expect(Haptics.notificationAsync).toHaveBeenCalledTimes(1);
  });

  it("reuses the key when retrying after a lost answer, and keeps what was entered", async () => {
    let answers = 0;
    const { gateway, session } = await signedIn({
      "GET /v1/activities/a-bike": bike,
      "POST /v1/activities/log": () => {
        answers += 1;
        return answers === 1 ? apiError(503, "service_unavailable", "down") : json(201, logged(), { "Idempotent-Replayed": "true" });
      },
    });
    await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(await screen.findByText(/Sending it again won't count it twice; changing a value logs a new one/)).toBeOnTheScreen();
    expect(screen.getByLabelText("Distance (km)")).toHaveDisplayValue("10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(await screen.findByTestId("together-moment")).toBeOnTheScreen();
    const keys = gateway.callsTo("POST /v1/activities/log").map((request) => request.headers.get("Idempotency-Key"));
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
  });

  it("a changed value after a failure is a new log, with a new key", async () => {
    const { gateway, session } = await signedIn({
      "GET /v1/activities/a-bike": bike,
      "POST /v1/activities/log": apiError(503, "service_unavailable", "down"),
    });
    await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await screen.findByTestId("log-problem");
    await fireEvent.changeText(screen.getByLabelText("Distance (km)"), "12");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await waitFor(() => {
      expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(2);
    });
    const keys = gateway.callsTo("POST /v1/activities/log").map((request) => request.headers.get("Idempotency-Key"));
    expect(keys[0]).not.toBe(keys[1]);
  });

  it("a double tap sends one log", async () => {
    let resolve: (response: Response) => void = () => undefined;
    const { gateway, session } = await signedIn({
      "GET /v1/activities/a-litter": litter,
      "POST /v1/activities/log": () =>
        new Promise<Response>((done) => {
          resolve = done;
        }),
    });
    jest.mocked(useLocalSearchParams).mockReturnValue({ id: litter.id });
    await renderWithApp(<LogOne />, session);
    const button = await screen.findByRole("button", { name: "Log it" });
    await fireEvent.press(button);
    await fireEvent.press(button);
    await act(async () => {
      resolve(json(201, logged({ activity_id: litter.id, impact: null })));
      await Promise.resolve();
    });
    expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(1);
  });

  it("a daily limit or cooldown shows the server's kind words and how long to wait", async () => {
    const { session } = await signedIn({
      "GET /v1/activities/a-litter": litter,
      "POST /v1/activities/log": json(
        429,
        { error: { code: "cooldown_active", message: "You've just logged this one: it can be logged again shortly." } },
        { "Retry-After": "1800" },
      ),
    });
    jest.mocked(useLocalSearchParams).mockReturnValue({ id: litter.id });
    await renderWithApp(<LogOne />, session);
    await fireEvent.press(await screen.findByRole("button", { name: "Log it" }));
    expect(await screen.findByText("You've just logged this one: it can be logged again shortly. Please wait about 30 minutes.")).toBeOnTheScreen();
  });

  it("offline, it fails at once and keeps what was entered", async () => {
    const { session } = await signedIn({
      "GET /v1/activities/a-bike": bike,
      "POST /v1/activities/log": () => {
        throw new TypeError("Network request failed");
      },
    });
    await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "7");
    await fireEvent.changeText(screen.getByLabelText("Anything to add? (optional)"), "To the market");
    await act(() => {
      onlineManager.setOnline(false);
    });
    expect(screen.getByText("You're offline")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(await screen.findByText(/You're offline. What you entered is still here/)).toBeOnTheScreen();
    expect(screen.getByLabelText("Distance (km)")).toHaveDisplayValue("7");
    expect(screen.getByLabelText("Anything to add? (optional)")).toHaveDisplayValue("To the market");
    await act(() => {
      onlineManager.setOnline(true);
    });
  });

  it("a log still on its way when the screen closes keeps its key: sending it again never counts twice", async () => {
    let answer: (response: Response) => void = () => undefined;
    const answers: ((request: Request) => Response | Promise<Response>)[] = [
      () =>
        new Promise<Response>((done) => {
          answer = done;
        }),
      () => json(201, logged(), { "Idempotent-Replayed": "true" }),
    ];
    const { gateway, session } = await signedIn({
      "GET /v1/activities/a-bike": bike,
      "POST /v1/activities/log": (request: Request) => (answers.shift() ?? (() => apiError(500, "x", "x")))(request),
    });
    const first = await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    // They leave before the answer; the answer is lost (a timeout, a dropped connection).
    await first.unmount();
    await act(async () => {
      answer(apiError(504, "gateway_timeout", "upstream timeout"));
      await Promise.resolve();
    });
    await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(await screen.findByTestId("together-moment")).toBeOnTheScreen();
    const keys = gateway.callsTo("POST /v1/activities/log").map((request) => request.headers.get("Idempotency-Key"));
    expect(keys).toHaveLength(2);
    expect(keys[1]).toBe(keys[0]);
  });

  it("a log that succeeded after the screen closed is settled: the next one is new", async () => {
    let answer: (response: Response) => void = () => undefined;
    let calls = 0;
    const { gateway, session } = await signedIn({
      "GET /v1/activities/a-bike": bike,
      "POST /v1/activities/log": () => {
        calls += 1;
        return calls === 1
          ? new Promise<Response>((done) => {
              answer = done;
            })
          : json(201, logged({ id: "s-2" }));
      },
    });
    const first = await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await first.unmount();
    await act(async () => {
      answer(json(201, logged()));
      await Promise.resolve();
    });
    await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await screen.findByTestId("together-moment");
    const keys = gateway.callsTo("POST /v1/activities/log").map((request) => request.headers.get("Idempotency-Key"));
    expect(keys[1]).not.toBe(keys[0]);
  });

  it("retired while the form was open: kind words and a way back, never the server's text", async () => {
    const { session } = await signedIn({
      "GET /v1/activities/a-litter": litter,
      "POST /v1/activities/log": apiError(404, "activity_not_found", "Activity 1234 not found or inactive"),
    });
    jest.mocked(useLocalSearchParams).mockReturnValue({ id: litter.id });
    await renderWithApp(<LogOne />, session);
    await fireEvent.press(await screen.findByRole("button", { name: "Log it" }));
    expect(await screen.findByText("This one isn't available any more. Everything you logged before still counts.")).toBeOnTheScreen();
    expect(screen.queryByText(/1234/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
    await fireEvent.press(screen.getByRole("button", { name: "See what you can log" }));
    expect(router.dismissTo).toHaveBeenCalledWith("/log");
  });

  it("moves the screen reader to the moment after logging (the field focus on errors is checked on web, in the e2e)", async () => {
    const announce = jest.spyOn(AccessibilityInfo, "sendAccessibilityEvent");
    const { session } = await signedIn({ "GET /v1/activities/a-bike": bike, "POST /v1/activities/log": json(201, logged()) });
    await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await screen.findByTestId("together-moment");
    await waitFor(() => {
      expect(announce).toHaveBeenCalledWith(expect.anything(), "focus");
    });
  });

  it("an optional choice can be cleared again", async () => {
    const choosy = activity("a-commute", "Commuted", {
      metadata_schema: { type: "object", properties: { mode: { type: "string", enum: ["bike", "walk"] } } },
    });
    const { gateway, session } = await signedIn({ "GET /v1/activities/a-commute": choosy, "POST /v1/activities/log": json(201, logged()) });
    jest.mocked(useLocalSearchParams).mockReturnValue({ id: choosy.id });
    await renderWithApp(<LogOne />, session);
    await fireEvent.press(await screen.findByRole("radio", { name: "Bike" }));
    expect(screen.getByRole("radio", { name: "Bike" })).toBeChecked();
    await fireEvent.press(screen.getByRole("button", { name: "Clear mode" }));
    expect(screen.getByRole("radio", { name: "Bike" })).not.toBeChecked();
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await screen.findByTestId("together-moment");
    expect(await gateway.callsTo("POST /v1/activities/log")[0]?.json()).toMatchObject({ attributes: null });
  });

  it("the offline message goes once the device is back online", async () => {
    const { session } = await signedIn({
      "GET /v1/activities/a-litter": litter,
      "POST /v1/activities/log": () => {
        throw new TypeError("Network request failed");
      },
    });
    jest.mocked(useLocalSearchParams).mockReturnValue({ id: litter.id });
    await renderWithApp(<LogOne />, session);
    await act(() => {
      onlineManager.setOnline(false);
    });
    await fireEvent.press(await screen.findByRole("button", { name: "Log it" }));
    expect(await screen.findByTestId("log-problem")).toBeOnTheScreen();
    await act(() => {
      onlineManager.setOnline(true);
    });
    await waitFor(() => {
      expect(screen.queryByTestId("log-problem")).toBeNull();
    });
  });

  it("an activity that's no longer listed says so", async () => {
    const { session } = await signedIn({ "GET /v1/activities/a-bike": apiError(404, "not_found", "Activity not found") });
    await renderWithApp(<LogOne />, session);
    expect(await screen.findByTestId("activity-gone")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "See what you can log" }));
    // Back to the Log tab already underneath, not a second copy of the tabs.
    expect(router.dismissTo).toHaveBeenCalledWith("/log");
  });

  it("'Log another' starts a fresh form", async () => {
    const { session } = await signedIn({ "GET /v1/activities/a-bike": bike, "POST /v1/activities/log": json(201, logged()) });
    await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await fireEvent.press(await screen.findByRole("button", { name: "See everyone together" }));
    expect(router.dismissTo).toHaveBeenCalledWith("/together");
    await fireEvent.press(screen.getByRole("button", { name: "Log another" }));
    expect(screen.getByLabelText("Distance (km)")).toHaveDisplayValue("");
  });
});

describe("the side navigation beside the log form", () => {
  const start = Dimensions.get("window");
  const resize = (width: number) => act(() => { Dimensions.set({ window: { ...start, width }, screen: { ...start, width } }); });
  const items = () => screen.queryAllByTestId(/^nav-/).map((item) => item.props.testID as string);

  beforeEach(() => {
    jest.mocked(useLocalSearchParams).mockReturnValue({ id: bike.id });
  });
  afterEach(() => resize(start.width));

  it("isn't there on a phone, and doesn't ask about circles", async () => {
    const { gateway, session } = await signedIn({ "GET /v1/activities/a-bike": bike });
    await resize(899);
    await renderWithApp(<LogOne />, session);
    await screen.findByLabelText("Distance (km)");
    expect(items()).toEqual([]);
    expect(gateway.callsTo("GET /v1/circles")).toHaveLength(0);
  });

  it("keeps Back, marks Log, and each item closes the form for its tab", async () => {
    const { session } = await signedIn({ "GET /v1/activities/a-bike": bike });
    await resize(900);
    await renderWithApp(<LogOne />, session);
    await screen.findByLabelText("Distance (km)");
    expect(items()).toEqual(["nav-together", "nav-log", "nav-me"]); // circles are off
    expect(screen.getByRole("button", { name: "Back" })).toBeOnTheScreen();
    expect(screen.getByRole("link", { name: "Log something good" })).toBeSelected();
    expect(screen.getByRole("link", { name: "Me" })).not.toBeSelected();
    for (const [name, href] of [["Together", "/together"], ["Log something good", "/log"], ["Me", "/me"]] as const) {
      await fireEvent.press(screen.getByRole("link", { name }));
      expect(router.dismissTo).toHaveBeenLastCalledWith(href);
    }
    expect(router.push).not.toHaveBeenCalled();
  });

  it("has Circles in its place while they're on", async () => {
    const { session } = await signedIn({ "GET /v1/activities/a-bike": bike, "GET /v1/circles": { items: [], total: 0, limit: 200, offset: 0 } });
    await resize(1280);
    await renderWithApp(<LogOne />, session);
    await fireEvent.press(await screen.findByRole("link", { name: "Circles" }));
    expect(router.dismissTo).toHaveBeenLastCalledWith("/circles");
    expect(items()).toEqual(["nav-together", "nav-circles", "nav-log", "nav-me"]);
  });

  it("is there while loading, after an error, when the activity is gone, and beside the moment", async () => {
    let answer: (response: Response) => void = () => undefined;
    const routes: Record<string, Handler | object> = {
      "GET /v1/activities/a-bike": () => new Promise<Response>((resolve) => { answer = resolve; }),
      "POST /v1/activities/log": json(201, logged()),
    };
    const { gateway, session } = await signedIn(routes);
    await resize(1280);
    const view = await renderWithApp(<LogOne />, session);
    expect(await screen.findByLabelText("Loading the activity")).toBeOnTheScreen();
    expect(items()).toHaveLength(3);
    await act(() => { answer(apiError(422, "validation_error", "No")); });
    expect(await screen.findByRole("button", { name: "Try again" })).toBeOnTheScreen();
    expect(items()).toHaveLength(3);
    gateway.routes["GET /v1/activities/a-bike"] = bike;
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    expect(await screen.findByTestId("together-moment")).toBeOnTheScreen();
    expect(items()).toHaveLength(3);
    await view.unmount();
    gateway.routes["GET /v1/activities/a-bike"] = apiError(404, "not_found", "Gone");
    await renderWithApp(<LogOne />, session);
    expect(await screen.findByTestId("activity-gone")).toBeOnTheScreen();
    expect(items()).toHaveLength(3);
  });

  it("a half-filled form keeps its values when the window crosses the breakpoint", async () => {
    const { session } = await signedIn({ "GET /v1/activities/a-bike": bike });
    await resize(1280);
    await renderWithApp(<LogOne />, session);
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "12");
    await resize(390);
    expect(items()).toEqual([]);
    expect(screen.getByLabelText("Distance (km)")).toHaveDisplayValue("12");
    await resize(1280);
    expect(items()).toHaveLength(3);
    expect(screen.getByLabelText("Distance (km)")).toHaveDisplayValue("12");
  });
});

describe("the meadow under the form and the moment", () => {
  const hidden = { includeHiddenElements: true };
  const neighbours = () => screen.queryAllByTestId("ground-neighbour", hidden).length;

  async function logIt(answer: object) {
    const { session } = await signedIn({ "GET /v1/activities/a-bike": bike, "POST /v1/activities/log": json(201, answer) });
    await renderWithApp(<LogOne />, session);
    const form = await screen.findByTestId("log-form");
    // What's being logged is on the form's card, and nothing in its meadow is yours yet.
    expect(within(form).getByText("Any trip you'd otherwise drive.")).toBeOnTheScreen();
    expect(neighbours()).toBeGreaterThan(0);
    expect(screen.queryByTestId("ground-mine-sprout", hidden)).toBeNull();
    await fireEvent.changeText(screen.getByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
    await screen.findByTestId("together-moment");
  }

  it("your sprout stands among the others, and the moment speaks for the activity", async () => {
    await logIt(logged());
    expect(screen.getByTestId("ground-mine-sprout", hidden)).toBeTruthy();
    expect(neighbours()).toBeGreaterThan(0);
    expect(screen.queryByText("Cycled instead of driving")).toBeNull();
    expect(screen.getAllByRole("button").map((button) => (button.props as { accessibilityLabel?: string }).accessibilityLabel)).toEqual(
      expect.arrayContaining(["See everyone together", "Log another"]),
    );
  });

  it("first today: only yours", async () => {
    await logIt(logged({ together: { ...together("today", 1), activity_id: bike.id, others: 0, cheered: null, others_logs: 0, others_impact: {}, includes_this_log: true } }));
    expect(screen.getByTestId("ground-mine-sprout", hidden)).toBeTruthy();
    expect(neighbours()).toBe(0);
  });

  it("counters missing: the full meadow, never as if you were alone", async () => {
    await logIt(logged({ together: null }));
    expect(screen.getByText("It's counted.")).toBeOnTheScreen();
    expect(neighbours()).toBeGreaterThan(0);
  });
});

describe("planting it as you watch", () => {
  const hidden = { includeHiddenElements: true };
  beforeEach(() => {
    jest.mocked(useLocalSearchParams).mockReturnValue({ id: bike.id });
  });
  const submit = async () => {
    await fireEvent.changeText(await screen.findByLabelText("Distance (km)"), "10");
    await fireEvent.press(screen.getByRole("button", { name: "Log it" }));
  };

  it("the words, the focus and the haptic are there while the seed still falls; the next log plants its own", async () => {
    const { gateway, session } = await signedIn({ "GET /v1/activities/a-bike": bike, "POST /v1/activities/log": () => json(201, logged()) });
    // Motion is off in these tests unless asked for. A drop that never ends:
    const reduce = jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(false);
    const timing = jest.spyOn(Animated, "timing").mockReturnValue({ start: jest.fn(), stop: jest.fn(), reset: jest.fn() });
    const focus = jest.spyOn(AccessibilityInfo, "sendAccessibilityEvent").mockImplementation(() => undefined);
    const drops = () => timing.mock.calls.filter(([, config]) => (config as { duration: number }).duration === motion.seedDrop.duration).length;
    await renderWithApp(<LogOne />, session);
    await submit();
    expect(await screen.findByText("You and 213 others")).toBeOnTheScreen();
    expect(screen.getByRole("button", { name: "See everyone together" })).toBeEnabled();
    expect(Haptics.notificationAsync).toHaveBeenCalledTimes(1);
    expect(focus).toHaveBeenCalledWith(expect.anything(), "focus");
    expect(drops()).toBe(1);
    // At once, mid-fall.
    await fireEvent.press(screen.getByRole("button", { name: "Log another" }));
    expect(screen.queryByTestId("ground-falling", hidden)).toBeNull();
    await submit();
    await screen.findByTestId("together-moment");
    expect(drops()).toBe(2);
    expect(gateway.callsTo("POST /v1/activities/log")).toHaveLength(2);
    timing.mockRestore();
    focus.mockRestore();
    reduce.mockResolvedValue(true);
  });

  it("reduce motion: already planted, nothing falls", async () => {
    const { session } = await signedIn({ "GET /v1/activities/a-bike": bike, "POST /v1/activities/log": json(201, logged()) });
    await renderWithApp(<LogOne />, session);
    await submit();
    await screen.findByTestId("together-moment");
    expect(screen.getByTestId("ground-mine-sprout", hidden)).toBeTruthy();
    expect(screen.queryByTestId("ground-falling", hidden)).toBeNull();
  });
});

describe("the moment's words", () => {
  const log = logged() as Parameters<typeof momentWords>[0];
  const counters = { ...logged().together, period: "today" as const };

  it("celebrates together, never a rank: people = you + others, totals that include this log", () => {
    expect(momentWords(log, "Biked", "metric")).toEqual({
      headline: 'You and 213 others did "Biked" today.',
      lead: "You and 213 others",
      rest: 'did "Biked" today.',
      people: 214,
      together: ["Together that's 3.1 t CO₂ saved"],
      yoursLabel: "Your part:",
      yours: ["2.1 kg CO₂ saved"],
    });
  });

  it("when the counters may not include this log, adds your day to everyone else's", () => {
    // Stale counters (around UTC midnight): people and impact without this log.
    const stale = { ...counters, people: 213, impact: { co2_kg: 3000 }, includes_this_log: false };
    const words = momentWords({ ...log, together: stale }, "Biked", "metric");
    expect(words.people).toBe(214);
    expect(words.headline).toBe('You and 213 others did "Biked" today.');
    expect(words.together).toEqual(["Together that's 3.1 t CO₂ saved"]);
    // Absent counts as not included; without everyone else's impact, no total is guessed.
    const unknown = { ...counters, includes_this_log: undefined, others_impact: null };
    expect(momentWords({ ...log, together: unknown }, "Biked", "metric").together).toEqual([]);
    expect(momentWords({ ...log, together: unknown }, "Biked", "metric").people).toBe(214);
  });

  it("your part is your whole day of it", () => {
    const words = momentWords({ ...log, today: { day: "2026-12-23", logs: 3, impact: { co2_kg: 6.3 } } }, "Biked", "metric");
    expect(words.yoursLabel).toBe("Your part today (3 times):");
    expect(words.yours).toEqual(["6.3 kg CO₂ saved"]);
  });

  it("the first today, and one other", () => {
    expect(momentWords({ ...log, together: { ...counters, people: 1, others: 0 } }, "Biked", "metric").headline).toBe(
      'You\'re the first to do "Biked" today. Others will join you.',
    );
    expect(momentWords({ ...log, together: { ...counters, people: 2, others: 1 } }, "Biked", "metric").headline).toBe(
      'You and 1 other did "Biked" today.',
    );
  });

  it("missing counters still say thank you warmly", () => {
    const words = momentWords({ ...log, together: null }, "Biked", "imperial");
    expect(words.headline).toBe("It's counted. Thank you for \"Biked\": it's part of everything people are doing today.");
    expect(words.together).toEqual([]);
    expect(words.yours).toEqual(["4.6 lb CO₂ saved"]);
  });

  it("describes limits", () => {
    expect(limitsText({ daily_limit: 1, cooldown_seconds: 3600 })).toBe("You can log this once a day, with an hour between logs.");
    expect(limitsText({ daily_limit: null, cooldown_seconds: 1800 })).toBe("You can log this with 30 minutes between logs.");
    expect(limitsText({ daily_limit: null, cooldown_seconds: null })).toBeUndefined();
  });
});

describe("favourites", () => {
  it("allows up to 12, in the order picked", () => {
    const twelve = Array.from({ length: MAX_FAVOURITES }, (_, index) => `a-${String(index)}`);
    expect(toggleFavourite(twelve, "a-13")).toEqual({ selected: twelve, full: true });
    expect(toggleFavourite(["a", "b"], "a")).toEqual({ selected: ["b"], full: false });
    expect(toggleFavourite(["b"], "a")).toEqual({ selected: ["b", "a"], full: false });
  });

  it("onboarding's second step saves what you pick", async () => {
    const { gateway, session } = await signedIn({
      "GET /v1/activities/": page([bike, litter]),
      "GET /v1/me/favourites": { items: [] },
      "PUT /v1/me/favourites": json(200, { items: [litter] }),
    });
    await renderWithApp(<Onboarding />, session);
    await fireEvent.press(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("What do you do most?")).toBeOnTheScreen();
    await fireEvent.press(await screen.findByRole("checkbox", { name: /^Picked up litter/ }));
    expect(screen.getByText("1 of 12 picked.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Save and start" }));
    await waitFor(() => {
      expect(gateway.callsTo("PUT /v1/me/favourites")).toHaveLength(1);
    });
    expect(await gateway.callsTo("PUT /v1/me/favourites")[0]?.json()).toEqual({ activity_ids: [litter.id] });
  });

  it("onboarding's second step can be skipped, and handles an empty catalogue", async () => {
    const { gateway, session } = await signedIn({ "GET /v1/activities/": page([]), "GET /v1/me/favourites": { items: [] } });
    await renderWithApp(<Onboarding />, session);
    await fireEvent.press(screen.getByRole("button", { name: "Skip for now" }));
    expect(await screen.findByTestId("favourites-none")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Continue" }));
    expect(gateway.callsTo("PUT /v1/me/favourites")).toHaveLength(0);
  });

  it("starts from the saved favourites, and explains a refused save", async () => {
    const done = jest.fn();
    const { session } = await signedIn({
      "GET /v1/activities/": page([bike, litter]),
      "GET /v1/me/favourites": { items: [bike] },
      "PUT /v1/me/favourites": apiError(422, "unknown_activity", "Unknown activity"),
    });
    await renderWithApp(<FavouritesPicker onDone={done} />, session);
    expect(await screen.findByRole("checkbox", { name: /^Cycled instead of driving/ })).toBeChecked();
    await fireEvent.press(screen.getByRole("button", { name: "Save favourites" }));
    expect(await screen.findByText(/One of those is no longer listed/)).toBeOnTheScreen();
    expect(done).not.toHaveBeenCalled();
  });
});

describe("my impact", () => {
  it("invites someone who hasn't logged yet", async () => {
    const { session } = await signedIn({
      "GET /v1/activities/my/stats": { total_points: 0, total_logs: 0, impact: {} },
      "GET /v1/community/impact": together("all", 10),
    });
    await renderWithApp(<MyImpact units="metric" />, session);
    const empty = await screen.findByTestId("my-impact-empty");
    await fireEvent.press(within(empty).getByRole("button", { name: "Log something" }));
    expect(router.navigate).toHaveBeenCalledWith("/log");
  });

  it("shows my impact in my units, my part of the whole and my latest logs", async () => {
    const { session } = await signedIn({
      "GET /v1/activities/my/stats": { total_points: 40, total_logs: 12, impact: { co2_kg: 30 } },
      "GET /v1/community/impact": { ...together("all", 300), impact: { co2_kg: 1500 } },
      "GET /v1/activities/my": { items: [{ ...logged(), together: undefined }, { ...logged({ id: "s-2", activity_id: "gone", impact: null }), together: undefined }], total: 2, limit: 5, offset: 0 },
      "GET /v1/activities/": page([bike]),
    });
    await renderWithApp(<MyImpact units="imperial" />, session);
    expect(await screen.findByLabelText("You've logged 12 times")).toBeOnTheScreen();
    expect(screen.getByText("66.1 lb CO₂ saved")).toBeOnTheScreen();
    expect(screen.getByText("That's 2% of the 3,307 lb CO₂ saved by everyone together.")).toBeOnTheScreen();
    expect(await screen.findByText("Cycled instead of driving")).toBeOnTheScreen();
    expect(await screen.findByText("An activity that's no longer listed")).toBeOnTheScreen();
    expect(screen.queryByText(/points|rank/i)).toBeNull();
  });

  it("says when it can't load", async () => {
    const { session } = await signedIn({
      "GET /v1/activities/my/stats": apiError(503, "service_unavailable", "down"),
      "GET /v1/community/impact": together("all", 10),
    });
    await renderWithApp(<MyImpact units="metric" />, session);
    expect(await screen.findByText(/We couldn't load your impact/)).toBeOnTheScreen();
  });

  it("says '1 log' even while counting up to it", () => {
    expect(logsLabel(0.97)).toBe("1 log");
    expect(logsLabel(1)).toBe("1 log");
    expect(logsLabel(12)).toBe("12 logs");
    expect(logsLabel(0)).toBe("0 logs");
  });

  it("puts tiny shares kindly", () => {
    expect(shareOf(1, 1000)).toBe("less than 1%");
    expect(shareOf(0, 1000)).toBeNull();
    expect(shareOf(5, 0)).toBeNull();
    expect(shareOf(30, 20)).toBe("100%");
  });
});
