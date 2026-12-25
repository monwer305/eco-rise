// A circle's challenge on its (temporary) page: in words, never a count; its owner can cancel it.
import { fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import CirclePage from "../app/(tabs)/circles/[id]";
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

async function show(one: object, routes: Record<string, Handler | object> = {}) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": { items: [one], total: 1, limit: 200, offset: 0 }, [ONE]: one, ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  await renderWithApp(<CirclePage />, session);
  await screen.findByText("3 people");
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
  const gateway = await show(circle("owner", challenge), { [CANCEL]: () => apiError(503, "unavailable", "x") });
  await fireEvent.press(await screen.findByRole("button", { name: "Cancel the challenge" }));
  expect(screen.getByRole("header", { name: "Cancel this challenge?" })).toBeOnTheScreen();
  expect(gateway.callsTo(CANCEL)).toHaveLength(0);
  const confirm = () => fireEvent.press(within(screen.getByTestId("cancel-challenge")).getByRole("button", { name: "Cancel the challenge" }));
  await confirm();
  expect(await screen.findByText(/^EcoRise is taking a short break/)).toBeOnTheScreen();
  expect(screen.getByTestId("challenge")).toBeOnTheScreen();
  gateway.routes[CANCEL] = () => json(204);
  gateway.routes[ONE] = circle("owner", null);
  await confirm();
  await waitFor(() => {
    expect(screen.queryByTestId("challenge")).toBeNull();
  });
  expect(screen.queryByTestId("cancel-challenge")).toBeNull();
});

it.each([
  ["it's over or gone", () => apiError(404, "challenge_not_found", "x"), "This challenge is already over or cancelled."],
  ["they don't own the circle any more", () => apiError(403, "owner_only", "x"), "Only the circle's owner can cancel it."],
])("says when %s", async (_name, refuse, message) => {
  await show(circle("owner", challenge), { [CANCEL]: refuse });
  await fireEvent.press(await screen.findByRole("button", { name: "Cancel the challenge" }));
  await fireEvent.press(within(screen.getByTestId("cancel-challenge")).getByRole("button", { name: "Cancel the challenge" }));
  expect(await screen.findByText(message)).toBeOnTheScreen();
});

it("doesn't offer to cancel one that is over", async () => {
  await show(circle("owner", { ...challenge, state: "closing" }));
  expect(await screen.findByText("Our last challenge")).toBeOnTheScreen();
  expect(screen.queryByRole("button", { name: "Cancel the challenge" })).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "New challenge" }));
  expect(router.push).toHaveBeenCalledWith({ pathname: "/circles/[id]/challenge", params: { id: "c1" } });
});

it("offers a first one to the owner only", async () => {
  await show(circle("member", null));
  await screen.findByRole("button", { name: "See who's here" });
  expect(screen.queryByRole("button", { name: "New challenge" })).toBeNull();
});
