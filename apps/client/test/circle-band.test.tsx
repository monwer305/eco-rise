// The top of a circle's page: the number with its meadow, or the words in its place.
import { screen } from "@testing-library/react-native";
import { CircleBand } from "../src/features/CircleBand";
import type { CircleDetail } from "../src/features/circleWords";
import { circle, none } from "./circleSample";
import { makeSession, mockGateway, renderWithApp } from "./helpers";

const show = (one: CircleDetail | undefined) => renderWithApp(<CircleBand name={one?.name} detail={one} loading={!one} />, makeSession(mockGateway({})));

it("leads with what the challenge counted, and says what each sprout is", async () => {
  await show(circle());
  expect(screen.getByRole("header", { name: "The Okafor family" })).toBeOnTheScreen();
  expect(screen.getByLabelText("38 bike rides together")).toBeOnTheScreen();
  expect(screen.getByLabelText("38 bike rides so far, shown as a meadow. Each sprout is 5 bike rides.")).toBeOnTheScreen();
});

it("says the same out loud to someone who joined late", async () => {
  await show(circle({}, { counted_from: "2026-12-22", logs: 6 }));
  expect(screen.getByLabelText("6 bike rides since you joined, shown as a meadow. Each sprout is 5 bike rides.")).toBeOnTheScreen();
});

it("has a way back while it loads", async () => {
  await show(undefined);
  expect(screen.getByLabelText("Loading the circle")).toBeOnTheScreen();
  expect(screen.getByRole("button", { name: "Back" })).toBeOnTheScreen();
});

it.each(["too_few_members", "pair_not_agreed"] as const)("says why numbers are hidden: %s", async (state) => {
  await show(circle({ numbers: { state, ...none } }, { logs: null, reached: null }));
  expect(screen.getByText("Numbers are hidden for now")).toBeOnTheScreen();
  expect(screen.getByText("They need three people, or two who both agree.")).toBeOnTheScreen();
  expect(screen.queryByTestId("circle-number")).toBeNull();
  expect(screen.queryByLabelText(/meadow/)).toBeNull();
});
