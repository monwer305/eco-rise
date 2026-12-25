// People in a circle: names and nothing else, and reporting, which works without names too.
import { fireEvent, screen } from "@testing-library/react-native";
import { useLocalSearchParams } from "expo-router";
import CirclePeople from "../app/(tabs)/circles/[id]/people";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const circle = { id: "c1", name: "The Okafor family", member_count: 4, my_role: "member", invite_expires_at: null };
const member = (id: string, name: string | null, more: object = {}) => ({ id, name, role: "member", is_me: false, ...more });
const everyone = [member("m-tom", "Tom"), member("m-me", "Ada", { is_me: true }), member("m-x", null), member("m-grace", "Grace", { role: "owner" })];
const page = (items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const MEMBERS = "GET /v1/circles/c1/members";
const REPORT = "POST /v1/circles/c1/reports";

async function show(routes: Record<string, Handler | object> = {}) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": page([circle]), "GET /v1/circles/c1": circle, [MEMBERS]: page(everyone), [REPORT]: () => json(204), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(<CirclePeople />, session)) };
}
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));

it("lists names, sorted, unnamed people last, with nothing to do about myself", async () => {
  await show();
  await screen.findByText("Tom");
  expect(screen.getAllByTestId("member-row").map((row) => row.props.accessibilityLabel as string | undefined)).toEqual([undefined, "Grace, Owner", "Tom", "A member"]);
  expect(screen.getByText("You")).toBeOnTheScreen();
});

it("reports a person once, for a reason, and says thanks without a promise", async () => {
  const { gateway, queryClient } = await show();
  await screen.findByText("Tom");
  await press("Tom");
  await press("Report to EcoRise");
  expect(screen.getByRole("header", { name: "Report Tom" })).toBeOnTheScreen();
  expect(screen.getByRole("button", { name: "Report to EcoRise" })).toBeDisabled();
  await fireEvent.press(screen.getByRole("radio", { name: "Harassment" }));
  await press("Report to EcoRise");
  expect(await screen.findByText("Thanks. EcoRise will look at it.")).toBeOnTheScreen();
  expect(gateway.callsTo(REPORT)).toHaveLength(1);
  expect(await gateway.callsTo(REPORT)[0]?.json()).toEqual({ reason: "harassment", member_id: "m-tom" });
  expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
});

it.each([
  ["names", page(everyone.map((one) => ({ ...one, name: null }))), /^Names can't be loaded just now\./],
  ["people", () => apiError(503, "unavailable", "x"), /^We couldn't load who's here\./],
])("still reports the circle when %s can't be loaded", async (_name, answer, message) => {
  const { gateway } = await show({ [MEMBERS]: answer });
  expect(await screen.findByText(message)).toBeOnTheScreen();
  await press("Report this circle");
  await fireEvent.press(screen.getByRole("radio", { name: "Spam" }));
  await press("Report to EcoRise");
  expect(await screen.findByText("Thanks. EcoRise will look at it.")).toBeOnTheScreen();
  expect(await gateway.callsTo(REPORT)[0]?.json()).toEqual({ reason: "spam" });
});

it.each([
  ["too many open reports", () => apiError(409, "too_many_open_reports", "x"), /^You have as many open reports/],
  ["someone who isn't here now", () => apiError(404, "member_not_found", "That person isn't in this circle any more"), /You can report the circle instead\.$/],
])("explains %s, without saying who left", async (_name, refuse, message) => {
  await show({ [REPORT]: refuse });
  await screen.findByText("Tom");
  await press("Tom");
  await press("Report to EcoRise");
  await fireEvent.press(screen.getByRole("radio", { name: "Hate" }));
  await press("Report to EcoRise");
  expect(await screen.findByText(message)).toBeOnTheScreen();
  expect(screen.queryByText(/isn't in this circle/)).toBeNull();
});

it("offers a report also when the circle isn't available to me, and doesn't say why it is or isn't taken", async () => {
  const gone = () => apiError(404, "not_found", "Circle not found");
  const { gateway } = await show({ "GET /v1/circles": page([]), "GET /v1/circles/c1": gone, [MEMBERS]: gone, [REPORT]: gone });
  await screen.findByTestId("circle-gone");
  await press("Report this circle");
  await fireEvent.press(screen.getByRole("radio", { name: "Something else" }));
  await press("Report to EcoRise");
  expect(await screen.findByText("This circle can't be reported from here.")).toBeOnTheScreen();
  gateway.routes[REPORT] = () => json(204);
  await press("Report to EcoRise");
  expect(await screen.findByText("Thanks. EcoRise will look at it.")).toBeOnTheScreen();
});
