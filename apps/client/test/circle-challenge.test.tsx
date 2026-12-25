// A circle's challenge on its (temporary) page: in words, never a count; its owner cancels it on the People page.
import { fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import CirclePage from "../app/(tabs)/circles/[id]";
import CirclePeople from "../app/(tabs)/circles/[id]/people";
import { type Challenge, counted, dayIn, daysAfter, whenWords } from "../src/features/challengeWords";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const ONE = "GET /v1/circles/c1";
const CANCEL = "DELETE /v1/circles/c1/challenges/ch1";
const challenge: Challenge = {
  ...{ id: "ch1", activity_id: "a1", activity_title: "Eat a meat-free meal", activity_noun: { one: "meat-free meal", many: "meat-free meals" } },
  ...{ target: 100, starts_on: "2026-12-26", ends_on: "2027-01-22", state: "running", counted_from: null, logs: 987, impact: { co2_kg: 654 }, reached: false },
};
const circle = (role: string, current: Challenge | null) => ({
  ...{ id: "c1", name: "Maple Street", time_zone: "UTC", member_count: 3, my_role: role, invite_expires_at: null, show_pair_totals: false },
  ...{ numbers: { state: "shown" }, challenge: current, previous_challenge: null },
});

const listed = (...items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });

async function show(one: object, routes: Record<string, Handler | object> = {}, page = <CirclePage />) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": listed(one), [ONE]: one, "GET /v1/circles/c1/members": listed({ id: "m1", name: "Ada", role: "owner", is_me: true }), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  await renderWithApp(page, session);
  return gateway;
}

it("says what is counted, with or without a noun", () => {
  const ride = { one: "bike ride", many: "bike rides" };
  expect([counted(100, ride), counted(1, ride), counted(12_345, ride)]).toEqual(["100 bike rides", "1 bike ride", "12,345 bike rides"]);
  expect([counted(100, null), counted(1, null), counted(100, undefined)]).toEqual(["100 times", "once", "100 times"]);
});

it("knows the day somewhere else, and counts on across months", () => {
  expect(dayIn("Pacific/Kiritimati")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  expect(daysAfter("2026-12-25", 28)).toBe("2027-01-22");
});

it("says when it runs", () => {
  const today = dayIn();
  const words = (change: Partial<Challenge>) => whenWords({ ...challenge, ends_on: "2099-01-22", ...change });
  expect(words({ state: "upcoming", starts_on: daysAfter(today, 1) })).toBe("It starts tomorrow and runs until Thursday 22 January 2099.");
  expect(words({ state: "upcoming", starts_on: "2099-01-02" })).toMatch(/^It starts on Friday 2 January 2099 and runs/);
  expect(words({ state: "running" })).toBe("It runs until Thursday 22 January 2099.");
  for (const state of ["closing", "finished"] as const) expect(words({ state })).toBe("It ended on Thursday 22 January 2099.");
});

it("shows a member the challenge in words, without any count", async () => {
  await show(circle("member", challenge));
  const card = await screen.findByTestId("challenge");
  expect(within(card).getByText("Eat a meat-free meal")).toBeOnTheScreen();
  expect(within(card).getByText(/^Our goal: 100 meat-free meals\. It runs until /)).toBeOnTheScreen();
  expect(screen.queryByText(/987|654|reached/)).toBeNull();
  expect(within(card).queryByRole("button")).toBeNull();
});

it("cancels it for its owner, only after asking", async () => {
  const gateway = await show(circle("owner", challenge), { [CANCEL]: () => apiError(503, "unavailable", "x") }, <CirclePeople />);
  const section = within(await screen.findByTestId("owner-challenge"));
  expect(section.getByRole("header", { name: "Our challenge" })).toBeOnTheScreen();
  expect(section.getByText("Eat a meat-free meal")).toBeOnTheScreen();
  await fireEvent.press(section.getByRole("button", { name: "Cancel the challenge" }));
  expect(screen.getByRole("header", { name: "Cancel this challenge?" })).toBeOnTheScreen();
  expect(gateway.callsTo(CANCEL)).toHaveLength(0);
  const confirm = () => fireEvent.press(within(screen.getByTestId("cancel-challenge")).getByRole("button", { name: "Cancel the challenge" }));
  await confirm();
  expect(await screen.findByText(/^EcoRise is taking a short break/)).toBeOnTheScreen();
  gateway.routes[CANCEL] = () => json(204);
  gateway.routes[ONE] = circle("owner", null);
  await confirm();
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: "Cancel the challenge" })).toBeNull();
  });
  expect(screen.queryByTestId("cancel-challenge")).toBeNull();
});

it.each([
  ["it's over or gone", () => apiError(404, "challenge_not_found", "x"), "This challenge is already over or cancelled."],
  ["they don't own the circle any more", () => apiError(403, "owner_only", "x"), "Only the circle's owner can cancel it."],
])("says when %s", async (_name, refuse, message) => {
  await show(circle("owner", challenge), { [CANCEL]: refuse }, <CirclePeople />);
  await fireEvent.press(await screen.findByRole("button", { name: "Cancel the challenge" }));
  await fireEvent.press(within(screen.getByTestId("cancel-challenge")).getByRole("button", { name: "Cancel the challenge" }));
  expect(await screen.findByText(message)).toBeOnTheScreen();
});

it("says when the challenge can't be checked, and tries again", async () => {
  const gateway = await show(circle("owner", challenge), { [ONE]: () => apiError(503, "unavailable", "x") }, <CirclePeople />);
  const notice = await screen.findByText("We couldn't check for a challenge.");
  expect(screen.queryByRole("button", { name: "Cancel the challenge" })).toBeNull();
  gateway.routes[ONE] = circle("owner", challenge);
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("button", { name: "Cancel the challenge" })).toBeOnTheScreen();
  expect(notice).not.toBeOnTheScreen();
});

it("isn't offered for one that is over", async () => {
  await show(circle("owner", { ...challenge, state: "closing" }), {}, <CirclePeople />);
  expect(await screen.findByRole("button", { name: "Rename the circle" })).toBeOnTheScreen();
  await waitFor(() => {
    expect(screen.getByText("Maple Street")).toBeOnTheScreen();
  });
  expect(screen.queryByRole("button", { name: "Cancel the challenge" })).toBeNull();
});

it("offers a new one once it is over", async () => {
  await show(circle("owner", { ...challenge, state: "closing" }));
  expect(await screen.findByText("Our last challenge")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "New challenge" }));
  expect(router.push).toHaveBeenCalledWith({ pathname: "/circles/[id]/challenge", params: { id: "c1" } });
});

it("offers a first one to the owner only", async () => {
  await show(circle("member", null));
  await screen.findByRole("button", { name: "3 people" });
  expect(screen.queryByRole("button", { name: "New challenge" })).toBeNull();
});
