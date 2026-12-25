// Joining a circle with a code: every refusal looks the same, nobody joins without the words
// they agree to, and the code stays out of routes, the query cache and logs.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { onlineManager, type QueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import JoinCircle from "../app/(tabs)/circles/join";
import { queryKeys } from "../src/api/queries";
import { apiError, json, makeSession, memoryStore, mockGateway, profile, renderWithApp, tokens, type Handler } from "./helpers";

const CODE = "7K3M-Q9TX-2BVC-8HNR";
const REFUSED = "This invite doesn't work. Check the code, or ask for a new one.";
const PREVIEW = "POST /v1/circles/invites/preview";
const JOIN = "POST /v1/circles/join";
const ME = "GET /v1/users/me";
const preview = { name: "The Okafor family", member_count: 6, owner_name: "Grace Okafor", consent_version: 1, already_member: false };
const circle = { id: "c1", name: "The Okafor family", member_count: 7, my_role: "member" };
const nameless = { ...profile, display_name: null };

async function show(routes: Record<string, Handler | object>) {
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, [ME]: profile, [PREVIEW]: preview, [JOIN]: () => json(201, circle), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(<JoinCircle />, session)) };
}
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));
async function lookUp() {
  await fireEvent.changeText(screen.getByLabelText("Invite code"), CODE);
  await press("Look up the code");
}
async function agree() {
  await fireEvent.press(await screen.findByRole("checkbox", { name: "I understand and want to join" }));
}
const navigation = jest.requireMock<{ mockBlur: () => void; mockFocusAgain: () => void }>("expo-router");
const blur = () => act(() => { navigation.mockBlur(); });
const focusAgain = () => act(() => { navigation.mockFocusAgain(); });
/** Everything the query cache holds: keys, answers, and what mutations were called with. */
const cached = (client: QueryClient) =>
  JSON.stringify([client.getQueryCache().getAll().map((query) => [query.queryKey, query.state]), client.getMutationCache().getAll().map((mutation) => mutation.state)]);

const logs = (["log", "info", "warn", "error"] as const).map((level) => jest.spyOn(console, level));
afterEach(() => {
  onlineManager.setOnline(true);
  expect(JSON.stringify(logs.map((spy) => spy.mock.calls))).not.toContain(CODE);
  jest.clearAllMocks();
});

it("shows whose circle it is and the draft agreement, then joins once, with the version the API gave", async () => {
  let arrive: () => void = () => undefined;
  const slow = () =>
    new Promise<Response>((done) => {
      arrive = () => {
        done(json(201, circle));
      };
    });
  const { gateway, queryClient } = await show({ [JOIN]: slow });
  await lookUp();
  expect(await screen.findByText("Grace Okafor's circle · 6 people")).toBeOnTheScreen();
  expect(screen.getByText("Draft wording, not final")).toBeOnTheScreen();
  expect(screen.getByText(/two circles with nearly the same people/)).toBeOnTheScreen();
  expect(await screen.findByText("Members will see you as Ada.")).toBeOnTheScreen();
  expect(screen.getByRole("button", { name: "Join this circle" })).toBeDisabled();
  await agree();
  await press("Join this circle");
  await press("Join this circle");
  await waitFor(() => {
    expect(gateway.callsTo(JOIN)).toHaveLength(1);
  });
  arrive();
  expect(await screen.findByText("You're in")).toBeOnTheScreen();
  expect(gateway.callsTo(JOIN)).toHaveLength(1);
  expect(await gateway.callsTo(JOIN)[0]?.json()).toEqual({ code: CODE, consent_version: 1 });
  expect(cached(queryClient)).not.toContain(CODE);
  expect(gateway.calls.map((call) => call.url).join()).not.toContain(CODE);
  await press("Open the circle");
  expect(router.replace).toHaveBeenCalledWith({ pathname: "/circles/[id]", params: { id: "c1" } });
});

it.each([
  ["wrong, expired, turned off, removed or blocked", () => apiError(404, "invite_not_found", "This invite doesn't work")],
  ["not a code at all", () => apiError(422, "validation_error", "Too long", { fields: [{ field: "code", message: "Too long" }] })],
])("says the same for a code that is %s, at the look-up and at the join", async (_name, refuse) => {
  const { gateway } = await show({ [PREVIEW]: refuse, [JOIN]: refuse });
  await lookUp();
  expect(await screen.findByText(REFUSED)).toBeOnTheScreen();
  expect(screen.queryByText(/Too long/)).toBeNull();
  gateway.routes[PREVIEW] = preview;
  await press("Look up the code");
  await agree();
  await press("Join this circle");
  expect(await screen.findByText(REFUSED)).toBeOnTheScreen();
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
  expect(screen.queryByRole("checkbox")).toBeNull();
  await press("See my circles");
  expect(router.dismissTo).toHaveBeenCalledWith("/circles");
});

it("asks for a name in place, saves it, and only then joins", async () => {
  const { gateway, queryClient } = await show({ [ME]: nameless, "PATCH /v1/users/me": () => apiError(422, "validation_error", "Invalid") });
  await lookUp();
  await agree();
  await press("Join this circle");
  expect(await screen.findByText(/^Add your name:/)).toBeOnTheScreen();
  await fireEvent.changeText(screen.getByLabelText("Your name"), " Ada ");
  await press("Join this circle");
  await waitFor(() => {
    expect(gateway.callsTo("PATCH /v1/users/me")).toHaveLength(1);
  });
  expect(gateway.callsTo(JOIN)).toHaveLength(0);
  gateway.routes["PATCH /v1/users/me"] = { message: "Saved" };
  await press("Join this circle");
  expect(await screen.findByText("You're in")).toBeOnTheScreen();
  expect(await gateway.callsTo("PATCH /v1/users/me")[1]?.json()).toEqual({ display_name: "Ada" });
  expect(queryClient.getQueryData(queryKeys.me)).toMatchObject({ display_name: "Ada" });
});

const PUBLIC = /Your profile is public, so everyone on EcoRise will see this name too\./;
it.each(["public", "anonymous"])("says who else sees the name when the profile is %s", async (visibility) => {
  await show({ [ME]: { ...nameless, visibility } });
  await lookUp();
  await screen.findByLabelText("Your name");
  expect(screen.queryAllByText(PUBLIC)).toHaveLength(visibility === "public" ? 1 : 0);
});

it.each(["going back", "switching tabs"])("doesn't join someone who leaves by %s while their name is saved", async (how) => {
  let saved: () => void = () => undefined;
  const slow = () =>
    new Promise<Response>((done) => {
      saved = () => {
        done(json(200, { message: "Saved" }));
      };
    });
  const { gateway, unmount } = await show({ [ME]: nameless, "PATCH /v1/users/me": slow });
  await lookUp();
  await agree();
  await fireEvent.changeText(screen.getByLabelText("Your name"), "Ada");
  await press("Join this circle");
  await waitFor(() => {
    expect(gateway.callsTo("PATCH /v1/users/me")).toHaveLength(1);
  });
  expect(screen.getByRole("button", { name: "Not now" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Back" })).toBeDisabled();
  if (how === "going back") await unmount();
  else await blur();
  await act(async () => {
    saved();
    await new Promise((done) => setTimeout(done, 20));
  });
  expect(gateway.callsTo(JOIN)).toHaveLength(0);
});

it("forgets the code, name and tick on another tab, but keeps the result of a join on its way", async () => {
  let arrive: () => void = () => undefined;
  const slow = () =>
    new Promise<Response>((done) => {
      arrive = () => {
        done(json(201, circle));
      };
    });
  const { gateway } = await show({ [JOIN]: slow });
  await lookUp();
  await agree();
  await blur();
  await focusAgain();
  expect(screen.getByLabelText("Invite code").props.value).toBe("");
  expect(screen.queryByRole("checkbox")).toBeNull();
  await lookUp();
  expect(await screen.findByRole("checkbox")).not.toBeChecked();
  await agree();
  await press("Join this circle");
  await waitFor(() => {
    expect(gateway.callsTo(JOIN)).toHaveLength(1);
  });
  await blur();
  arrive();
  expect(await screen.findByText("You're in")).toBeOnTheScreen();
});

it("asks for a name when only the server knows there is none", async () => {
  await show({ [JOIN]: () => apiError(409, "display_name_required", "Choose a display name first") });
  await lookUp();
  await agree();
  await press("Join this circle");
  expect(await screen.findByLabelText("Your name")).toBeOnTheScreen();
});

it("shows the agreement again when it has changed, and never asks for a yes to words it doesn't have", async () => {
  const { gateway } = await show({ [JOIN]: () => apiError(409, "consent_outdated", "The text has changed") });
  await lookUp();
  await agree();
  await press("Join this circle");
  expect(await screen.findByText("What you agree to has just changed. Please read it again.")).toBeOnTheScreen();
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  gateway.routes[PREVIEW] = { ...preview, consent_version: 2 };
  await agree();
  await press("Join this circle");
  expect(await screen.findByText(/doesn't have the new words/)).toBeOnTheScreen();
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByRole("button", { name: "Join this circle" })).toBeNull();
});

it.each([
  ["a full circle", () => apiError(409, "circle_full", "x"), /^This circle is full\./],
  ["too many circles", () => apiError(409, "too_many_circles", "x"), /^You're in as many circles/],
  ["too many tries", () => apiError(429, "rate_limited", "x").text().then((body) => new Response(body, { status: 429, headers: { "Retry-After": "600" } })), /Please wait about 10 minutes/],
  ["no answer", () => Promise.reject(new TypeError("no network")), /^We can't reach EcoRise/],
])("explains %s, keeps the answers, and lets them try again", async (_name, refuse, message) => {
  const { gateway } = await show({ [JOIN]: refuse });
  await lookUp();
  await agree();
  await press("Join this circle");
  expect(await screen.findByText(message)).toBeOnTheScreen();
  expect(screen.getByRole("checkbox")).toBeChecked();
  gateway.routes[JOIN] = circle; // 200: the first try had got through
  await press("Join this circle");
  expect(await screen.findByText("You're in")).toBeOnTheScreen();
});

it("doesn't go on without a preview", async () => {
  onlineManager.setOnline(false);
  await show({ [PREVIEW]: () => Promise.reject(new TypeError("no network")) });
  await lookUp();
  expect(await screen.findByText(/^You seem to be offline/)).toBeOnTheScreen();
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.getByRole("button", { name: "Look up the code" })).toBeEnabled();
});
