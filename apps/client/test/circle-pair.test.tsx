// A circle of two: my agreement to show its numbers, with the warning next to it.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { useLocalSearchParams } from "expo-router";
import CirclePage from "../app/(tabs)/circles/[id]";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const ONE = "GET /v1/circles/c1";
const SHOW = "PUT /v1/circles/c1/pair-totals";
const circle = (mine: boolean, state = "pair_not_agreed", people = 2) => ({
  ...{ id: "c1", name: "Ada and Tom", member_count: people, my_role: "member", invite_expires_at: null, show_pair_totals: mine },
  ...{ numbers: { state }, challenge: null, previous_challenge: null },
});

async function show(one: object, routes: Record<string, Handler | object> = {}) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": { items: [one], total: 1, limit: 200, offset: 0 }, [ONE]: one, ...routes });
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
  expect(screen.getByText("With two of you, a total shows each what the other did. Numbers show only if you both agree.")).toBeOnTheScreen();
  await fireEvent.press(await box());
  await fireEvent.press(await box());
  expect(await box()).toBeChecked();
  expect(gateway.callsTo(SHOW)).toHaveLength(1);
  expect(await gateway.callsTo(SHOW)[0]?.json()).toEqual({ show: true });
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

it.each([
  ["the network fails", () => Promise.reject(new TypeError("no network")), /nothing changed\. We can't reach EcoRise/],
  ["there aren't two of us now", () => apiError(409, "not_a_pair", "x"), /This is only for a circle of two\.$/],
])("goes back when %s", async (_name, refuse, message) => {
  await show(circle(false), { [SHOW]: refuse });
  await fireEvent.press(await box());
  expect(await screen.findByText(message)).toBeOnTheScreen();
  expect(await box()).not.toBeChecked();
});
