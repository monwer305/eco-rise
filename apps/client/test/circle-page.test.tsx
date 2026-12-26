// A circle's page under its band: the weeks, who is there, and what's left out without numbers.
import { fireEvent, screen } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import CirclePage from "../app/(tabs)/circles/[id]";
import { type CircleDetail, weekRows } from "../src/features/circleWords";
import { circle, none, shown, week } from "./circleSample";
import { makeSession, memoryStore, mockGateway, renderWithApp, tokens } from "./helpers";

async function show(one: CircleDetail) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": { items: [one], total: 1, limit: 200, offset: 0 }, "GET /v1/circles/c1": one });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  await renderWithApp(<CirclePage />, session);
  await screen.findByRole("button", { name: /^\d+ (people|person)$/ });
}

it("shows each week for itself, and opens who is here", async () => {
  await show(circle());
  expect(await screen.findByText("This week so far")).toBeOnTheScreen();
  expect(screen.getByText("14 logs")).toBeOnTheScreen();
  expect(screen.getByText("Last week")).toBeOnTheScreen();
  expect(screen.getByText("Updated once a day. Today's logs join after midnight.")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "6 people" }));
  expect(router.push).toHaveBeenCalledWith({ pathname: "/circles/[id]/people", params: { id: "c1" } });
});

it("says from when for someone who joined this week, without a week they can't see", () => {
  expect(weekRows(circle({ numbers: { ...shown, this_week: week(11, "2026-12-22"), last_week: null } }))).toEqual([{ label: "This week, from Tuesday", logs: "11 logs" }]);
});

it("says only once when today's logs join", async () => {
  await show(circle({}, { logs: 0 }));
  expect(await screen.findByText(/^Today's logs join at/)).toBeOnTheScreen();
  expect(screen.getByText("Updated once a day.")).toBeOnTheScreen();
});

it("shows no weeks while numbers are hidden, and says to invite someone when I'm alone", async () => {
  await show(circle({ numbers: { state: "too_few_members", ...none }, member_count: 1 }, null));
  expect(await screen.findByText("Good things are better together. Invite someone.")).toBeOnTheScreen();
  expect(screen.queryByTestId("circle-weeks")).toBeNull();
  expect(screen.queryByText(/Updated once a day/)).toBeNull();
});
