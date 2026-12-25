// The owner's new challenge: an activity from the catalogue, a goal and a length, and every refusal.
import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import NewChallenge from "../app/(tabs)/circles/[id]/challenge";
import { dayIn, daysAfter, dayWords } from "../src/features/challengeWords";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const ONE = "GET /v1/circles/c1";
const CREATE = "POST /v1/circles/c1/challenges";
const CATALOGUE = "GET /v1/activities/";
const page = (...items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const meal = { id: "a1", title: "Eat a meat-free meal", category: "FOOD", description: null, is_active: true, noun: { one: "meat-free meal", many: "meat-free meals" } };
const walk = { ...meal, id: "a2", title: "Walk instead of driving", noun: null };
const challenge = { id: "ch1", activity_id: "a1", activity_title: meal.title, activity_noun: meal.noun, target: 100, starts_on: "2099-01-01", ends_on: "2099-01-28" };
const circle = (change: object = {}) => ({
  ...{ id: "c1", name: "Maple Street", time_zone: "Pacific/Auckland", member_count: 3, my_role: "owner", show_pair_totals: false },
  ...{ numbers: { state: "shown" }, challenge: null, previous_challenge: null, ...change },
});

async function show(routes: Record<string, Handler | object> = {}) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, [ONE]: circle(), [CATALOGUE]: page(meal, walk), [CREATE]: () => json(201, challenge), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  await renderWithApp(<NewChallenge />, session);
  return gateway;
}
const press = async (name: string | RegExp) => fireEvent.press(await screen.findByRole("button", { name }));
const type = (label: string, text: string) => fireEvent.changeText(screen.getByLabelText(label), text);
async function fill(target = "100", days = "28") {
  await press(/^Eat a meat-free meal/);
  await type("How many meat-free meals?", target);
  await type("For how many days?", days);
}

afterEach(() => {
  jest.clearAllMocks();
});

it("sets it once, saying the goal in words and the last day in the circle's time zone", async () => {
  let arrive: () => void = () => undefined;
  const slow = () =>
    new Promise<Response>((done) => {
      arrive = () => {
        done(json(201, challenge));
      };
    });
  const gateway = await show({ [CREATE]: slow });
  await fill("1,000");
  expect(screen.getByText("Our goal: 1,000 meat-free meals")).toBeOnTheScreen();
  expect(screen.getByText(`Starts at the circle's midnight and runs until ${dayWords(daysAfter(dayIn("Pacific/Auckland"), 28))}.`)).toBeOnTheScreen();
  await press("Set the challenge");
  await press("Set the challenge");
  await waitFor(() => {
    expect(gateway.callsTo(CREATE)).toHaveLength(1);
  });
  gateway.routes[ONE] = circle({ challenge: { ...challenge, state: "upcoming" } });
  arrive();
  await waitFor(() => {
    expect(router.dismissTo).toHaveBeenCalledWith({ pathname: "/circles/[id]", params: { id: "c1" } });
  });
  expect(gateway.callsTo(CREATE)).toHaveLength(1);
  expect(await gateway.callsTo(CREATE)[0]?.json()).toEqual({ activity_id: "a1", target: 1000, days: 28 });
});

it("counts in times when the activity has no noun, and lets me choose something else", async () => {
  await show();
  await press(/^Walk instead of driving/);
  await type("How many times?", "1");
  expect(screen.getByText("Our goal: once")).toBeOnTheScreen();
  await press("Choose something else");
  expect(await screen.findByRole("button", { name: /^Eat a meat-free meal/ })).toBeOnTheScreen();
});

it.each([
  ["", ""],
  ["0", "2"],
  ["100001", "32"],
  ["1.5", "7.5"],
  ["12,34", "-4"],
])("asks again for a goal of '%s' over '%s' days", async (target, days) => {
  const gateway = await show();
  await fill(target, days);
  await press("Set the challenge");
  expect(screen.getByText("Enter a whole number from 1 to 100,000.")).toBeOnTheScreen();
  expect(screen.getByText("Enter a whole number from 3 to 31.")).toBeOnTheScreen();
  expect(gateway.callsTo(CREATE)).toHaveLength(0);
});

it.each([
  ["one is running", () => apiError(409, "challenge_running", "x"), /^This circle already has a challenge\./],
  ["the activity can't be checked", () => apiError(503, "activities_unavailable", "x"), /^We couldn't check the activity just now, so the challenge isn't set\./],
  ["there were too many tries", () => apiError(429, "rate_limited", "x"), /^That's a lot of tries/],
  ["no answer came", () => Promise.reject(new TypeError("no network")), /^No answer came, so the challenge may be set already\./],
  ["they gave the circle away", () => apiError(403, "owner_only", "x"), /^Only the circle's owner can set/],
  ["the server minds the goal", () => apiError(422, "validation_error", "x", { fields: [{ field: "target", message: "Too many" }] }), /^Too many$/],
])("explains when %s, and keeps what was typed", async (_name, refuse, message) => {
  await show({ [CREATE]: refuse });
  await fill();
  await press("Set the challenge");
  expect(await screen.findByText(message)).toBeOnTheScreen();
  expect(screen.getByLabelText("How many meat-free meals?").props.value).toBe("100");
  expect(router.dismissTo).not.toHaveBeenCalled();
});

it("goes back to choosing when the activity is retired, keeping the numbers", async () => {
  const gateway = await show({ [CREATE]: () => apiError(422, "activity_unavailable", "x") });
  await fill();
  gateway.routes[CATALOGUE] = page(walk);
  await press("Set the challenge");
  expect(await screen.findByText("That activity isn't available any more. Choose another one.")).toBeOnTheScreen();
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: /^Eat a meat-free meal/ })).toBeNull();
  });
  await press(/^Walk instead of driving/);
  expect(screen.getByLabelText("How many times?").props.value).toBe("100");
});

it.each([
  ["too_few_members", 1],
  ["pair_not_agreed", 1],
  ["starting", 0],
  ["shown", 0],
])("warns that nothing counts when numbers are %s", async (state, warnings) => {
  await show({ [ONE]: circle({ numbers: { state } }) });
  await screen.findByRole("button", { name: /^Eat a meat-free meal/ });
  expect(screen.queryAllByText(/^Numbers are resting\. .* nothing you do counts for a challenge\.$/)).toHaveLength(warnings);
});

it.each([
  ["one is running", circle({ challenge: { ...challenge, state: "running" } }), /^Eat a meat-free meal\. Our goal: 100 meat-free meals\./],
  ["it isn't my circle", circle({ my_role: "member" }), "Only the circle's owner can set a challenge."],
])("shows no form when %s", async (_name, one, message) => {
  await show({ [ONE]: one });
  expect(await screen.findByText(message)).toBeOnTheScreen();
  expect(screen.queryByTestId("challenge-activity")).toBeNull();
  await press("See the circle");
  expect(router.dismissTo).toHaveBeenCalled();
});

it("says when the circle is gone, can't load, or there's nothing to choose", async () => {
  const gateway = await show({ [ONE]: () => apiError(503, "unavailable", "x"), [CATALOGUE]: () => apiError(503, "unavailable", "x") });
  expect(await screen.findByText(/^We couldn't load this circle\./)).toBeOnTheScreen();
  gateway.routes[ONE] = circle();
  await press("Try again");
  expect(await screen.findByText(/^We couldn't load the activities\./)).toBeOnTheScreen();
  gateway.routes[CATALOGUE] = page();
  await press("Try again");
  expect(await screen.findByText(/^There's nothing to choose from yet\./)).toBeOnTheScreen();
});
