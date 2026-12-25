// A circle of two: my agreement to show its numbers, with the warning next to it.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { onlineManager } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import CirclePage from "../app/(tabs)/circles/[id]";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const ONE = "GET /v1/circles/c1";
const SHOW = "PUT /v1/circles/c1/pair-totals";
const circle = (mine: boolean, state = "pair_not_agreed", people = 2) => ({
  ...{ id: "c1", name: "Ada and Tom", created_at: "2026-12-20T10:00:00Z", time_zone: "UTC", member_count: people, my_role: "member", invite_expires_at: null, show_pair_totals: mine },
  ...{ numbers: { state }, challenge: null, previous_challenge: null },
});

const MEMBERS = "GET /v1/circles/c1/members";
const page = (...items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const me = { id: "m-me", name: "Ada", role: "member", is_me: true };
const tom = { id: "m-tom", name: "Tom", role: "owner", is_me: false };

async function show(one: object, routes: Record<string, Handler | object> = {}) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": page(one), [ONE]: one, [MEMBERS]: page(me, tom), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  await renderWithApp(<CirclePage />, session);
  await screen.findByText("Ada and Tom");
  return gateway;
}
const box = () => screen.findByRole("checkbox", { name: "Show our numbers" });

it("is only for two people", async () => {
  await show(circle(false, "shown", 3));
  await waitFor(() => {
    expect(screen.getByText("3 people")).toBeOnTheScreen();
  });
  expect(screen.queryByTestId("pair-numbers")).toBeNull();
});

it("warns, ticks at once, sends it once and says who we wait for", async () => {
  let arrive: () => void = () => undefined;
  const slow = () =>
    new Promise<Response>((done) => {
      arrive = () => {
        done(json(200, circle(true)));
      };
    });
  const gateway = await show(circle(false), { [SHOW]: slow });
  expect(await box()).not.toBeChecked();
  expect(screen.getByRole("header", { name: "Just you and Tom" })).toBeOnTheScreen();
  expect(screen.getByText("With two of you, a total shows each what the other did. Numbers show only if you both agree.")).toBeOnTheScreen();
  await fireEvent.press(await box());
  await fireEvent.press(await box());
  expect(await box()).toBeChecked();
  await waitFor(() => {
    expect(gateway.callsTo(SHOW)).toHaveLength(1);
  });
  expect(await gateway.callsTo(SHOW)[0]?.json()).toEqual({ show: true, other_member_id: "m-tom" });
  gateway.routes[ONE] = circle(true);
  await act(async () => {
    arrive();
    await Promise.resolve();
  });
  expect(await screen.findByText("You've agreed. Numbers show once you both have.")).toBeOnTheScreen();
});

it("lets me take it back once we both agreed", async () => {
  const gateway = await show(circle(true, "shown"), { [SHOW]: circle(false) });
  expect(await screen.findByText(/^You've both agreed\./)).toBeOnTheScreen();
  gateway.routes[ONE] = circle(false);
  await fireEvent.press(await box());
  await waitFor(() => {
    expect(screen.queryByText(/^You've both agreed\./)).toBeNull();
  });
  expect(await box()).not.toBeChecked();
  expect(await gateway.callsTo(SHOW)[0]?.json()).toEqual({ show: false });
});

it("doesn't claim anything when no answer comes, until one does", async () => {
  const gateway = await show(circle(false), { [SHOW]: () => Promise.reject(new TypeError("no network")) });
  await box();
  const answers = gateway.routes[ONE];
  // The check before agreeing still gets through; everything after it fails.
  let left = 1;
  gateway.routes[ONE] = () => {
    left -= 1;
    return left >= 0 ? json(200, answers) : apiError(503, "unavailable", "x");
  };
  await fireEvent.press(await box());
  expect(await screen.findByText("We couldn't check whether that was saved.")).toBeOnTheScreen();
  expect(await box()).toBeChecked();
  expect(screen.queryByText(/othing changed/)).toBeNull();
  await fireEvent.press(await screen.findByRole("button", { name: "Check again" }));
  expect(screen.getByText("We couldn't check whether that was saved.")).toBeOnTheScreen();
  gateway.routes[ONE] = circle(true);
  await fireEvent.press(await screen.findByRole("button", { name: "Check again" }));
  expect(await screen.findByText("You've agreed. Numbers show once you both have.")).toBeOnTheScreen();
  expect(screen.queryByText("We couldn't check whether that was saved.")).toBeNull();
  expect(await box()).toBeChecked();
});

it("goes back when it's refused", async () => {
  await show(circle(false), { [SHOW]: () => apiError(400, "bad_request", "That isn't possible") });
  await fireEvent.press(await box());
  expect(await screen.findByText("Nothing changed. That isn't possible")).toBeOnTheScreen();
  expect(await box()).not.toBeChecked();
});

it.each([
  ["someone else is there", { [MEMBERS]: page(me, { ...tom, id: "m-sam", name: "Sam" }) }],
  ["a third person joined", { [ONE]: circle(false, "starting", 3), [MEMBERS]: page(me, tom, { ...tom, id: "m-sam" }) }],
])("stops, without agreeing, when %s now", async (_name, now) => {
  const gateway = await show(circle(false));
  await box();
  Object.assign(gateway.routes, now);
  await fireEvent.press(await box());
  expect(await screen.findByText(/^This circle has changed, so your agreement wasn't saved\./)).toBeOnTheScreen();
  expect(gateway.callsTo(SHOW)).toHaveLength(0);
  expect(screen.queryByRole("checkbox", { checked: true })).toBeNull();
});

it("says the circle has changed when only the server noticed", async () => {
  await show(circle(false), { [SHOW]: () => apiError(409, "pair_changed", "x") });
  await fireEvent.press(await box());
  expect(await screen.findByText(/^This circle has changed, so your agreement wasn't saved\./)).toBeOnTheScreen();
  expect(await box()).not.toBeChecked();
});

it("counts as taken back when the circle isn't a pair any more", async () => {
  const gateway = await show(circle(true), { [SHOW]: () => apiError(409, "not_a_pair", "x") });
  await box();
  gateway.routes[ONE] = circle(false, "starting", 3);
  await fireEvent.press(await box());
  await waitFor(() => {
    expect(screen.queryByTestId("pair-numbers")).toBeNull();
  });
  expect(screen.queryByText(/changed/)).toBeNull();
});

it("doesn't agree when it can't check who's there, or offline", async () => {
  const gateway = await show(circle(false));
  await box();
  gateway.routes[MEMBERS] = () => apiError(503, "unavailable", "x");
  await fireEvent.press(await box());
  expect(await screen.findByText(/^We couldn't check who's in the circle/)).toBeOnTheScreen();
  expect(gateway.callsTo(SHOW)).toHaveLength(0);
  await act(() => {
    onlineManager.setOnline(false);
  });
  await fireEvent.press(await box());
  expect(await screen.findByText(/^You seem to be offline/)).toBeOnTheScreen();
  expect(await box()).not.toBeChecked();
  await act(() => {
    onlineManager.setOnline(true);
  });
  expect(gateway.callsTo(SHOW)).toHaveLength(0);
});

it("always lets me take it back, also without knowing who's there", async () => {
  const gateway = await show(circle(true), { [SHOW]: circle(false), [MEMBERS]: () => apiError(503, "unavailable", "x") });
  await fireEvent.press(await screen.findByRole("checkbox", { checked: true }));
  await waitFor(() => {
    expect(gateway.callsTo(SHOW)).toHaveLength(1);
  });
  expect(await gateway.callsTo(SHOW)[0]?.json()).toEqual({ show: false });
});
