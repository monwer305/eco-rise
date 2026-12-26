// A circle's challenge: its card on the circle's page, and calling it off on the People page.
import { fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import CirclePage from "../app/(tabs)/circles/[id]";
import CirclePeople from "../app/(tabs)/circles/[id]/people";
import { type Challenge, challengeWords, counted, dayIn, daysAfter, whenWords } from "../src/features/challengeWords";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const ONE = "GET /v1/circles/c1";
const CANCEL = "DELETE /v1/circles/c1/challenges/ch1";
const challenge: Challenge = {
  ...{ id: "ch1", activity_id: "a1", activity_title: "Eat a meat-free meal", activity_noun: { one: "meat-free meal", many: "meat-free meals" } },
  ...{ target: 100, starts_on: "2026-12-26", ends_on: "2027-01-22", state: "running", counted_from: null, logs: 38, impact: { co2_kg: 654 }, reached: false },
};
const circle = (role: string, current: Challenge | null) => ({
  ...{ id: "c1", name: "Maple Street", created_at: "2026-12-01T10:00:00Z", time_zone: "UTC", member_count: 3, my_role: role, invite_expires_at: null, show_pair_totals: false },
  ...{ numbers: { state: "shown", updated_on: "2027-01-13", this_week: null, last_week: null }, challenge: current, previous_challenge: null },
});

const listed = (...items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const CATALOGUE = "GET /v1/activities/";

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
  const when = (change: Partial<Challenge>) => whenWords({ ...challenge, ends_on: "2099-01-22", ...change });
  expect(when({ state: "upcoming", starts_on: daysAfter(today, 1) })).toBe("It starts tomorrow and runs until Thursday 22 January 2099.");
  expect(when({ state: "upcoming", starts_on: "2099-01-02" })).toMatch(/^It starts on Friday 2 January 2099 and runs/);
  expect(when({ state: "running" })).toBe("It runs until Thursday 22 January 2099.");
  for (const state of ["closing", "finished"] as const) expect(when({ state })).toBe("It ended on Thursday 22 January 2099.");
});

const onDay = "2027-01-13"; // a Wednesday
const words = (change: Partial<Challenge>, noun = challenge.activity_noun) => {
  const { bar, ...said } = challengeWords({ ...challenge, activity_noun: noun, ...change }, onDay, "at midnight");
  return [bar?.text ?? null, said.lead, said.detail].map((text) => text?.replace(/\u00A0/g, " ") ?? null);
};
const THANKS = "Thank you, everyone who joined in.";
const ENDED = "It ended on Friday 22 January.";
const LATE = `${ENDED} Late logs still count for a few days.`;

it.each<[string, Partial<Challenge>, (string | null)[]]>([
  ["running", {}, ["38 of 100 meat-free meals", "38 of 100 meat-free meals", "Until Friday 22 January · 10 days to go"]],
  ["on its last day", { ends_on: onDay }, ["38 of 100 meat-free meals", "38 of 100 meat-free meals", "Until Wednesday 13 January · Last day"]],
  ["without any yet", { logs: 0 }, [null, "Our goal is 100 meat-free meals, until Friday 22 January", null]],
  ["for a late joiner", { counted_from: "2027-01-12", reached: null }, [null, "Our goal is 100 meat-free meals, until Friday 22 January", null]],
  ["with hidden numbers", { logs: null, reached: null }, [null, "Our goal is 100 meat-free meals, until Friday 22 January", null]],
  ["reached early", { logs: 104, reached: true }, ["104 of 100 meat-free meals", "We did it: 104 meat-free meals", "Until Friday 22 January · 10 days to go"]],
  ["a goal of one", { target: 1, logs: 1, reached: true }, ["1 of 1 meat-free meal", "We did it: 1 meat-free meal", "Until Friday 22 January · 10 days to go"]],
  ["a huge goal", { target: 100_000 }, ["38 of 100,000 meat-free meals", "38 of 100,000 meat-free meals", "Until Friday 22 January · 10 days to go"]],
  ["about to start", { state: "upcoming", logs: null, starts_on: "2027-01-14" }, [null, "Our goal: 100 meat-free meals", "Starts at midnight, until Friday 22 January"]],
  ["reached and over", { state: "finished", logs: 104, reached: true }, ["104 of 100 meat-free meals", "We did it: 104 meat-free meals", `${THANKS} ${ENDED}`]],
  ["ended short", { state: "closing", logs: 82 }, [null, `Together we did 82 meat-free meals. ${THANKS}`, LATE]],
  ["ended without any", { state: "finished", logs: 0 }, [null, `This challenge has ended. ${THANKS}`, ENDED]],
  ["reached, for a late joiner", { state: "finished", counted_from: "2027-01-12", reached: true }, [null, "We reached our goal of 100 meat-free meals", `${THANKS} ${ENDED}`]],
  ["closing, for a late joiner", { state: "closing", counted_from: "2027-01-12", reached: null }, [null, `This challenge has ended. ${THANKS}`, LATE]],
])("says how it's going: %s", (_name, change, said) => {
  expect(words(change)).toEqual(said);
});

it("says so without a noun too", () => {
  expect(words({}, null)[1]).toBe("38 of 100 times");
  expect(words({ target: 1, logs: 1, reached: true }, null).slice(0, 2)).toEqual(["1 of 1 time", "We did it: once"]);
  expect(words({ state: "finished", logs: 82 }, null)[1]).toBe(`Together we did it 82 times. ${THANKS}`);
});

it("shows a bar that can be read out, and opens Log with the activity", async () => {
  await show(circle("member", challenge), { [CATALOGUE]: listed({ id: "a1", title: "Eat a meat-free meal", category: "FOOD" }) });
  expect(await screen.findByLabelText("Progress towards 100 meat-free meals")).toHaveProp("aria-valuetext", "38 of 100 meat-free meals");
  const card = within(screen.getByTestId("challenge"));
  expect(card.getByRole("header", { name: "Eat a meat-free meal" })).toBeOnTheScreen();
  expect(card.queryByRole("button", { name: /Cancel|New/ })).toBeNull();
  await fireEvent.press(card.getByRole("button", { name: "Log it" }));
  expect(router.push).toHaveBeenCalledWith({ pathname: "/log/[id]", params: { id: "a1" } });
});

it("says when the activity has been retired, but not because the catalogue didn't load", async () => {
  const gateway = await show(circle("member", challenge), { [CATALOGUE]: () => apiError(503, "unavailable", "x") });
  expect(await screen.findByRole("button", { name: "Log it" })).toBeOnTheScreen();
  await waitFor(() => {
    expect(gateway.callsTo(CATALOGUE)).toHaveLength(1);
  });
  expect(screen.getByRole("button", { name: "Log it" })).toBeOnTheScreen();
  await screen.unmount();
  await show(circle("member", challenge), { [CATALOGUE]: listed() });
  expect(await screen.findByText("This activity can't be logged any more. What's counted stays.")).toBeOnTheScreen();
  expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
  await screen.unmount();
  await show(circle("owner", challenge), { [CATALOGUE]: listed() });
  expect(await screen.findByText(/stays\. You can cancel the challenge on the People page, under "Our challenge"\.$/)).toBeOnTheScreen();
});

it.each(["upcoming", "closing", "finished"] as const)("can't be logged while it's %s", async (state) => {
  await show(circle("member", { ...challenge, state }));
  await screen.findByTestId("challenge");
  expect(screen.queryByRole("button", { name: "Log it" })).toBeNull();
  expect(screen.queryByRole("button", { name: "New challenge" })).toBeNull();
});

it("offers a new one to the owner once there's none or it's over", async () => {
  await show(circle("owner", { ...challenge, state: "closing" }));
  await fireEvent.press(await screen.findByRole("button", { name: "New challenge" }));
  expect(router.push).toHaveBeenCalledWith({ pathname: "/circles/[id]/challenge", params: { id: "c1" } });
  await screen.unmount();
  await show(circle("owner", null));
  expect(await screen.findByTestId("challenge-none")).toBeOnTheScreen();
  await screen.unmount();
  await show(circle("member", null));
  await screen.findByRole("button", { name: "3 people" });
  expect(screen.queryByTestId("challenge-none")).toBeNull();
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
  ["it's over or gone", () => apiError(404, "challenge_not_found", "x"), "This challenge is already over or cancelled.", circle("owner", null)],
  ["they don't own the circle any more", () => apiError(403, "owner_only", "x"), "Only the circle's owner can cancel it.", circle("member", challenge)],
])("says when %s, until it's closed", async (_name, refuse, message, now) => {
  const gateway = await show(circle("owner", challenge), {}, <CirclePeople />);
  gateway.routes[CANCEL] = () => {
    gateway.routes[ONE] = now;
    return refuse();
  };
  await fireEvent.press(await screen.findByRole("button", { name: "Cancel the challenge" }));
  await fireEvent.press(within(screen.getByTestId("cancel-challenge")).getByRole("button", { name: "Cancel the challenge" }));
  // The page catches up behind the sheet, which stays with its message.
  await waitFor(() => {
    expect(screen.queryByTestId("owner-challenge", { includeHiddenElements: true })).toBeNull();
  });
  expect(screen.getByText(message)).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Keep it" }));
  expect(screen.queryByTestId("cancel-challenge")).toBeNull();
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
