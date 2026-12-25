// Joining a circle with a code: every refusal looks the same, and the code stays out of routes, the query cache and logs.
import { fireEvent, screen } from "@testing-library/react-native";
import { onlineManager, type QueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import JoinCircle from "../app/(tabs)/circles/join";
import { apiError, makeSession, memoryStore, mockGateway, profile, renderWithApp, tokens, type Handler } from "./helpers";

const CODE = "7K3M-Q9TX-2BVC-8HNR";
const REFUSED = "This invite doesn't work. Check the code, or ask for a new one.";
const PREVIEW = "POST /v1/circles/invites/preview";
const ME = "GET /v1/users/me";
const preview = { name: "The Okafor family", member_count: 6, owner_name: "Grace Okafor", consent_version: 1, already_member: false };

async function show(routes: Record<string, Handler | object>) {
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, [ME]: profile, [PREVIEW]: preview, ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(<JoinCircle />, session)) };
}
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));
async function lookUp() {
  await fireEvent.changeText(screen.getByLabelText("Invite code"), CODE);
  await press("Look up the code");
}
/** Everything the query cache holds: keys, answers, and what mutations were called with. */
const cached = (client: QueryClient) =>
  JSON.stringify([client.getQueryCache().getAll().map((query) => [query.queryKey, query.state]), client.getMutationCache().getAll().map((mutation) => mutation.state)]);

const logs = (["log", "info", "warn", "error"] as const).map((level) => jest.spyOn(console, level));
afterEach(() => {
  onlineManager.setOnline(true);
  expect(JSON.stringify(logs.map((spy) => spy.mock.calls))).not.toContain(CODE);
  jest.clearAllMocks();
});

it("shows whose circle it is, and keeps the code out of the cache and addresses", async () => {
  const { gateway, queryClient } = await show({});
  await lookUp();
  expect(await screen.findByText("Grace Okafor's circle · 6 people")).toBeOnTheScreen();
  expect(await gateway.callsTo(PREVIEW)[0]?.json()).toEqual({ code: CODE });
  expect(cached(queryClient)).not.toContain(CODE);
  expect(gateway.calls.map((call) => call.url).join()).not.toContain(CODE);
});

it.each([
  ["wrong, expired, turned off, removed or blocked", () => apiError(404, "invite_not_found", "This invite doesn't work")],
  ["not a code at all", () => apiError(422, "validation_error", "Too long", { fields: [{ field: "code", message: "Too long" }] })],
])("says the same for a code that is %s", async (_name, refuse) => {
  await show({ [PREVIEW]: refuse });
  await lookUp();
  expect(await screen.findByText(REFUSED)).toBeOnTheScreen();
  expect(screen.queryByText(/Too long/)).toBeNull();
  expect(screen.queryByText("The Okafor family")).toBeNull();
});

it("asks for a code before looking anything up, and another code drops the last circle", async () => {
  const { gateway } = await show({});
  await press("Look up the code");
  expect(screen.getByText("Enter the code you were sent.")).toBeOnTheScreen();
  expect(gateway.callsTo(PREVIEW)).toHaveLength(0);
  await lookUp();
  await screen.findByText("The Okafor family");
  await fireEvent.changeText(screen.getByLabelText("Invite code"), "ABCD");
  expect(screen.queryByText("The Okafor family")).toBeNull();
  await press("Not now");
  expect(router.dismissTo).toHaveBeenCalledWith("/circles");
});

it("doesn't join someone who is in already, or name an owner without a name", async () => {
  await show({ [PREVIEW]: { ...preview, already_member: true, owner_name: null } });
  await lookUp();
  expect(await screen.findByText("You're already in this circle.")).toBeOnTheScreen();
  expect(screen.getByText("6 people")).toBeOnTheScreen();
  await press("See my circles");
  expect(router.dismissTo).toHaveBeenCalledWith("/circles");
});

it("doesn't go on without a preview", async () => {
  onlineManager.setOnline(false);
  await show({ [PREVIEW]: () => Promise.reject(new TypeError("no network")) });
  await lookUp();
  expect(await screen.findByText(/^You seem to be offline/)).toBeOnTheScreen();
  expect(screen.getByRole("button", { name: "Look up the code" })).toBeEnabled();
});
