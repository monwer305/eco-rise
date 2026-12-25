// Circles: no trace while they're off or unknown, my circles, and one circle's (temporary) page.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { onlineManager } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { Text } from "react-native";
import CirclesLayout from "../app/(tabs)/circles/_layout";
import CirclePage from "../app/(tabs)/circles/[id]";
import MyCircles from "../app/(tabs)/circles/index";
import { circleKeys, useCirclesOn } from "../src/api/circles";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const circle = {
  id: "11111111-1111-4111-8111-111111111111",
  name: "The Okafor family",
  time_zone: "Europe/Berlin",
  created_at: "2026-12-20T10:00:00Z",
  member_count: 6,
  my_role: "member",
  my_member_id: "22222222-2222-4222-8222-222222222222",
  show_pair_totals: false,
  invite_expires_at: null,
  ...{ numbers: { state: "too_few_members", first_shown_on: null, updated_on: null, this_week: null, last_week: null }, challenge: null, previous_challenge: null },
};
const list = (...items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const off = () => apiError(404, "not_found", "Not Found");
const broken = () => apiError(503, "unavailable", "Service unavailable");
const LIST = "GET /v1/circles";
const ONE = `GET /v1/circles/${circle.id}`;

async function show(ui: React.ReactElement, routes: Record<string, Handler | object>) {
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(ui, session)) };
}

function Probe() {
  return <Text>{useCirclesOn() ? "on" : "off"}</Text>;
}

afterEach(() => {
  onlineManager.setOnline(true);
  jest.clearAllMocks();
});

describe("whether circles are on", () => {
  it.each([
    ["switched off", off],
    ["failing", broken],
    ["not answering", () => Promise.reject(new TypeError("no network"))],
  ])("isn't on while the list is %s", async (_name, answer) => {
    const { gateway, queryClient } = await show(<Probe />, { [LIST]: answer });
    await waitFor(() => {
      expect(gateway.callsTo(LIST)).toHaveLength(1);
      expect(queryClient.isFetching()).toBe(0);
    });
    expect(screen.getByText("off")).toBeOnTheScreen();
  });

  it("isn't on before the first answer, stays on when a later one fails, and goes off with a 404", async () => {
    let arrive: () => void = () => undefined;
    let answer: Handler = () =>
      new Promise((done) => {
        arrive = () => {
          done(json(200, list()));
        };
      });
    const { queryClient } = await show(<Probe />, { [LIST]: (request: Request) => answer(request) });
    expect(screen.getByText("off")).toBeOnTheScreen();
    arrive();
    expect(await screen.findByText("on")).toBeOnTheScreen();
    const again = () => act(() => queryClient.refetchQueries({ queryKey: circleKeys.list }));
    answer = broken;
    await again();
    expect(queryClient.getQueryState(circleKeys.list)?.status).toBe("error");
    expect(screen.getByText("on")).toBeOnTheScreen();
    answer = off;
    await again();
    expect(await screen.findByText("off")).toBeOnTheScreen();
  });
});

describe("a link into circles", () => {
  it("says they aren't available yet when they're off", async () => {
    await show(<CirclesLayout />, { [LIST]: off });
    expect(await screen.findByText("Circles aren't available yet.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Go to Together" }));
    expect(router.replace).toHaveBeenCalledWith("/together");
  });

  it("doesn't name them while loading, offline or failing, and offers another try", async () => {
    onlineManager.setOnline(false);
    let answer: Handler = broken;
    await show(<CirclesLayout />, { [LIST]: (request: Request) => answer(request) });
    expect(screen.getByLabelText("Loading")).toBeOnTheScreen();
    expect(screen.getByText("You're offline")).toBeOnTheScreen();
    await act(() => {
      onlineManager.setOnline(true);
    });
    expect(await screen.findByText("We couldn't load this page")).toBeOnTheScreen();
    expect(screen.queryByText(/circle/i)).toBeNull();
    answer = () => json(200, list(circle));
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => {
      expect(screen.queryByTestId("circles-unknown")).toBeNull();
    });
    expect(screen.queryByTestId("circles-off")).toBeNull();
  });
});

describe("My circles", () => {
  it("lists them by name, with how many people, and opens one", async () => {
    await show(<MyCircles />, { [LIST]: list(circle, { ...circle, id: "b", name: "Cycling club", member_count: 1 }) });
    const rows = await screen.findAllByTestId("circle-row");
    expect(rows.map((row) => row.props.accessibilityLabel as string)).toEqual(["Cycling club, 1 person", "The Okafor family, 6 people"]);
    await fireEvent.press(screen.getByRole("button", { name: "The Okafor family, 6 people" }));
    expect(router.push).toHaveBeenCalledWith({ pathname: "/circles/[id]", params: { id: circle.id } });
  });

  it("is warm when there are none", async () => {
    await show(<MyCircles />, { [LIST]: list() });
    expect(await screen.findByTestId("circles-empty")).toBeOnTheScreen();
    expect(screen.queryByTestId("circle-row")).toBeNull();
    await fireEvent.press(screen.getByRole("button", { name: "Start a circle" }));
    expect(router.push).toHaveBeenCalledWith("/circles/new");
  });

  it("keeps the list when a refresh fails, and says so", async () => {
    let answer: Handler = () => json(200, list(circle));
    const { queryClient } = await show(<MyCircles />, { [LIST]: (request: Request) => answer(request) });
    await screen.findByTestId("circle-row");
    answer = broken;
    await act(() => queryClient.refetchQueries({ queryKey: circleKeys.list }));
    expect(await screen.findByTestId("circles-stale")).toBeOnTheScreen();
    expect(screen.getByTestId("circle-row")).toBeOnTheScreen();
  });
});

describe("one circle", () => {
  beforeEach(() => {
    jest.mocked(useLocalSearchParams).mockReturnValue({ id: circle.id });
  });

  it("shows its name, people and numbers", async () => {
    const numbers = { state: "shown", first_shown_on: null, updated_on: "2026-12-25", this_week: { starts_on: "2026-12-21", ends_on: "2026-12-27", counted_from: null, logs: 987 }, last_week: null };
    await show(<CirclePage />, { [LIST]: list(circle), [ONE]: { ...circle, numbers, challenge: null, previous_challenge: null } });
    expect(await screen.findByRole("header", { name: "The Okafor family" })).toBeOnTheScreen();
    expect(screen.getByText("6 people")).toBeOnTheScreen();
    expect(screen.getByLabelText("987 logs this week so far")).toBeOnTheScreen();
    expect(screen.getByText("987 logs")).toBeOnTheScreen();
  });

  it.each([
    ["gone, never mine or removed", off],
    ["an id that can't be one", () => apiError(422, "validation_error", "Invalid id")],
  ])("says the same for %s, even if the list still had it", async (_name, answer) => {
    let arrive: () => void = () => undefined;
    const late = () =>
      new Promise<Response>((done) => {
        arrive = () => {
          done(answer());
        };
      });
    const { gateway } = await show(<CirclePage />, { [LIST]: list(circle), [ONE]: late });
    expect(await screen.findByText("The Okafor family")).toBeOnTheScreen();
    await waitFor(() => {
      expect(gateway.callsTo(ONE)).toHaveLength(1);
    });
    arrive();
    expect(await screen.findByText("This circle isn't available to you")).toBeOnTheScreen();
    expect(screen.queryByText("The Okafor family")).toBeNull();
    await waitFor(() => {
      expect(gateway.callsTo(LIST).length).toBeGreaterThan(1);
    });
    await fireEvent.press(screen.getByRole("button", { name: "See my circles" }));
    expect(router.dismissTo).toHaveBeenCalledWith("/circles");
  });

  it("offers another try when it can't load", async () => {
    let answer: Handler = broken;
    await show(<CirclePage />, { [LIST]: list(), [ONE]: (request: Request) => answer(request) });
    expect(await screen.findByText(/^We couldn't load this circle\./)).toBeOnTheScreen();
    answer = () => json(200, circle);
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("6 people")).toBeOnTheScreen();
  });
});
