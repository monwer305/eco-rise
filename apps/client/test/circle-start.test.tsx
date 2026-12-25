// Starting a circle: its name, the agreement with the version of today, my name, then the invite.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { router } from "expo-router";
import StartCircle from "../app/(tabs)/circles/new";
import { clearStartKey, startKeyFor } from "../src/features/startKey";
import { apiError, json, makeSession, memoryStore, mockGateway, profile, renderWithApp, tokens, type Handler } from "./helpers";

const LIST = "GET /v1/circles";
const START = "POST /v1/circles";
const ME = "GET /v1/users/me";
const SAVE = "PATCH /v1/users/me";
const circle = { id: "c1", name: "Maple Street", member_count: 1, my_role: "owner", invite_expires_at: null };
const list = (version: number | null, ...items: object[]) => ({ items, total: items.length, limit: 200, offset: 0, consent_version: version });

async function show(routes: Record<string, Handler | object> = {}) {
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, [ME]: profile, [LIST]: list(1), [START]: () => json(201, circle), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(<StartCircle />, session)) };
}
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));
const agree = async () => fireEvent.press(await screen.findByRole("checkbox", { name: "I understand and want to start a circle" }));
async function fill(name = " Maple Street ") {
  await fireEvent.changeText(screen.getByLabelText("Circle name"), name);
  await agree();
}
const navigation = jest.requireMock<{ mockBlur: () => void }>("expo-router");

afterEach(() => {
  clearStartKey();
  jest.clearAllMocks();
});

it("starts one, once, in this device's time zone, and offers the invite", async () => {
  let arrive: () => void = () => undefined;
  const slow = () =>
    new Promise<Response>((done) => {
      arrive = () => {
        done(json(201, circle));
      };
    });
  const { gateway } = await show({ [START]: slow });
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  expect(screen.getByText(new RegExp(`starts at midnight in this device's time zone, ${zone.replace(/_/g, " ")}, for everyone`))).toBeOnTheScreen();
  expect(await screen.findByText("Draft wording, not final")).toBeOnTheScreen();
  expect(await screen.findByText("Members will see you as Ada. Anyone with the invite code sees your name too.")).toBeOnTheScreen();
  expect(screen.getByRole("button", { name: "Start the circle" })).toBeDisabled();
  await fill();
  await press("Start the circle");
  await press("Start the circle");
  await waitFor(() => {
    expect(gateway.callsTo(START)).toHaveLength(1);
  });
  arrive();
  expect(await screen.findByText("Your circle is here")).toBeOnTheScreen();
  expect(gateway.callsTo(START)).toHaveLength(1);
  expect(await gateway.callsTo(START)[0]?.json()).toEqual({ name: "Maple Street", time_zone: zone, consent_version: 1 });
  await press("Invite people");
  await fireEvent.press(await screen.findByRole("button", { name: "Close" }));
  expect(router.replace).toHaveBeenCalledWith({ pathname: "/circles/[id]", params: { id: "c1" } });
});

it("checks the name before sending anything", async () => {
  const { gateway } = await show();
  await fill("  ");
  await press("Start the circle");
  expect(screen.getByText("Give the circle a name.")).toBeOnTheScreen();
  await fireEvent.changeText(screen.getByLabelText("Circle name"), "🌻".repeat(41));
  await press("Start the circle");
  expect(screen.getByText("Keep it to 40 characters or fewer.")).toBeOnTheScreen();
  expect(gateway.callsTo(START)).toHaveLength(0);
});

it.each([
  ["one this app doesn't have", () => json(200, list(2)), /doesn't have the new words/],
  ["none", () => json(200, list(null)), /^We couldn't load what you agree to\./],
  ["no answer", () => apiError(503, "unavailable", "x"), /^We couldn't load what you agree to\./],
])("doesn't ask for a yes when the agreement's version is %s", async (_name, answer, message) => {
  await show({ [LIST]: answer });
  expect(await screen.findByText(message)).toBeOnTheScreen();
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByRole("button", { name: "Start the circle" })).toBeNull();
});

it("asks again when the agreement has just changed", async () => {
  const { gateway } = await show({ [START]: () => apiError(409, "consent_outdated", "x") });
  await fill();
  await press("Start the circle");
  expect(await screen.findByText("What you agree to has just changed. Please read it again.")).toBeOnTheScreen();
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  gateway.routes[LIST] = list(2);
  await agree();
  await press("Start the circle");
  expect(await screen.findByText(/doesn't have the new words/)).toBeOnTheScreen();
});

it.each([
  ["public", 1],
  ["anonymous", 0],
])("asks for my name in place when the profile is %s, and saves it first", async (visibility, sentences) => {
  const { gateway } = await show({ [ME]: { ...profile, display_name: null, visibility }, [SAVE]: { message: "Saved" } });
  await fill();
  await press("Start the circle");
  expect(await screen.findByText(/^Add your name:/)).toBeOnTheScreen();
  await fireEvent.changeText(screen.getByLabelText("Your name"), " Ada ");
  expect(screen.queryAllByText(/Your profile is public, so everyone on EcoRise will see this name too\./)).toHaveLength(sentences);
  await press("Start the circle");
  expect(await screen.findByText("Your circle is here")).toBeOnTheScreen();
  expect(await gateway.callsTo(SAVE)[0]?.json()).toEqual({ display_name: "Ada" });
});

it("doesn't start one for someone who left while their name was saved", async () => {
  let saved: () => void = () => undefined;
  const slow = () =>
    new Promise<Response>((done) => {
      saved = () => {
        done(json(200, { message: "Saved" }));
      };
    });
  const { gateway } = await show({ [ME]: { ...profile, display_name: null }, [SAVE]: slow });
  await fill();
  await fireEvent.changeText(await screen.findByLabelText("Your name"), "Ada");
  await press("Start the circle");
  await waitFor(() => {
    expect(gateway.callsTo(SAVE)).toHaveLength(1);
  });
  await act(() => {
    navigation.mockBlur();
  });
  await act(async () => {
    saved();
    await new Promise((done) => setTimeout(done, 20));
  });
  expect(gateway.callsTo(START)).toHaveLength(0);
});

it.each([
  ["owns 3", () => apiError(409, "too_many_owned_circles", "x"), /^You look after 3 circles/],
  ["is in 10", () => apiError(409, "too_many_circles", "x"), /^You're in 10 circles/],
  ["can't be named", () => apiError(503, "names_unavailable", "x"), /^We can't look up names just now\. Please try again/],
  ["got no answer", () => Promise.reject(new TypeError("no network")), /^No answer came, so your circle may have started\. Try again: you won't get a second one\.$/],
  ["has a refused name", () => apiError(422, "validation_error", "x", { fields: [{ field: "name", message: "Choose another name" }] }), /^Choose another name$/],
  ["has no name by now", () => apiError(409, "display_name_required", "x"), /^Add your name:/],
])("explains when someone %s, and keeps what they typed", async (_name, refuse, message) => {
  await show({ [START]: refuse });
  await fill();
  await press("Start the circle");
  expect(await screen.findByText(message)).toBeOnTheScreen();
  expect(screen.getByLabelText("Circle name").props.value).toBe(" Maple Street ");
  expect(screen.getByRole("checkbox")).toBeChecked();
});

it("says at the start when there's no room for another", async () => {
  await show({ [LIST]: list(1, ...["a", "b", "c"].map((id) => ({ ...circle, id }))) });
  expect(await screen.findByText(/^You look after 3 circles, the most one person can\./)).toBeOnTheScreen();
});

describe("one key per circle", () => {
  const lost = () => Promise.reject(new TypeError("no network"));
  const keys = (gateway: ReturnType<typeof mockGateway>) => gateway.callsTo(START).map((request) => request.headers.get("Idempotency-Key"));

  it("sends the same one after a lost answer, a refusal, another name and another visit, and gets the circle", async () => {
    const { gateway, unmount } = await show({ [START]: lost });
    await fill();
    await press("Start the circle");
    await screen.findByText(/^No answer came/);
    gateway.routes[START] = () => apiError(503, "names_unavailable", "x");
    await press("Start the circle");
    await screen.findByText(/^We can't look up names/);
    // Refused before the server looked at the key: the first try may still have started one.
    gateway.routes[START] = () => apiError(409, "consent_outdated", "x");
    await press("Start the circle");
    await screen.findByText(/has just changed/);
    await unmount();
    const again = await show({ [START]: () => json(200, circle, { "Idempotent-Replayed": "true" }) });
    await fill("Maple Road");
    await press("Start the circle");
    expect(await screen.findByText("Your circle is here")).toBeOnTheScreen();
    const sent = [...keys(gateway), ...keys(again.gateway)];
    expect(sent).toHaveLength(4);
    expect(sent[0]).toBeTruthy();
    expect(new Set(sent).size).toBe(1);
  });

  it("says the circle already started when the name changed meanwhile; the next start is another circle", async () => {
    const { gateway } = await show({ [START]: lost });
    await fill();
    await press("Start the circle");
    await screen.findByText(/^No answer came/);
    await fireEvent.changeText(screen.getByLabelText("Circle name"), "Maple Road");
    gateway.routes[START] = () => apiError(409, "idempotency_key_reused", "x");
    const listed = gateway.callsTo(LIST).length;
    await press("Start the circle");
    expect(await screen.findByText("Your circle already started. You'll find it in My circles.")).toBeOnTheScreen();
    await waitFor(() => {
      expect(gateway.callsTo(LIST).length).toBeGreaterThan(listed);
    });
    gateway.routes[START] = () => json(201, circle);
    await press("Start the circle");
    expect(await screen.findByText("Your circle is here")).toBeOnTheScreen();
    const [first, second, third] = keys(gateway);
    expect(second).toBe(first);
    expect(third).not.toBe(first);
  });

  it("uses a new one after a success", async () => {
    const { gateway, unmount } = await show();
    await fill();
    await press("Start the circle");
    await screen.findByText("Your circle is here");
    await unmount();
    const next = await show();
    await fill();
    await press("Start the circle");
    await screen.findByText("Your circle is here");
    expect(keys(next.gateway)[0]).not.toBe(keys(gateway)[0]);
  });

  it("is never another account's, and is gone after signing out", () => {
    let n = 0;
    const make = () => `key-${String((n += 1))}`;
    expect(startKeyFor("ada", make)).toBe("key-1");
    expect(startKeyFor("ada", make)).toBe("key-1");
    expect(startKeyFor("tom", make)).toBe("key-2");
    expect(startKeyFor("ada", make)).toBe("key-3");
    clearStartKey();
    expect(startKeyFor("ada", make)).toBe("key-4");
  });
});
