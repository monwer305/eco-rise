// The owner's invite: a code is shown once, handed over, replaced or turned off, and forgotten
// when the sheet closes.
import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import type { QueryClient } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import { Share } from "react-native";
import CirclePage from "../app/(tabs)/circles/[id]";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const CODE = "7K3MQ9TX2BVC8HNR";
const SHOWN = "7K3M-Q9TX-2BVC-8HNR";
const ENDS = "2027-01-01T10:00:00Z";
const circle = { id: "c1", name: "The Okafor family", member_count: 6, my_role: "owner", invite_expires_at: null as string | null, time_zone: "UTC", created_at: "2026-12-20T10:00:00Z", numbers: { state: "too_few_members" }, challenge: null };
const live = { ...circle, invite_expires_at: ENDS };
const ONE = "GET /v1/circles/c1";
const MAKE = "PUT /v1/circles/c1/invite";
const OFF = "DELETE /v1/circles/c1/invite";

async function open(one: typeof circle, routes: Record<string, Handler | object> = {}) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const page = { items: [one], total: 1, limit: 200, offset: 0 };
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": page, [ONE]: one, [MAKE]: { code: CODE, expires_at: ENDS }, [OFF]: () => json(204), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  const app = await renderWithApp(<CirclePage />, session);
  await screen.findByText("The Okafor family");
  return { gateway, ...app };
}
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));
const cached = (client: QueryClient) =>
  JSON.stringify([client.getQueryCache().getAll().map((query) => query.state), client.getMutationCache().getAll().map((mutation) => mutation.state)]);

const share = jest.spyOn(Share, "share").mockResolvedValue({ action: "sharedAction", activityType: undefined });
const logs = (["log", "info", "warn", "error"] as const).map((level) => jest.spyOn(console, level));
afterEach(() => {
  expect(JSON.stringify(logs.map((spy) => spy.mock.calls))).not.toMatch(/7K3M/);
  jest.clearAllMocks();
});

it("isn't offered to someone who doesn't own the circle", async () => {
  await open({ ...circle, my_role: "member" });
  expect(screen.queryByRole("button", { name: "Invite people" })).toBeNull();
});

it("makes a code once, shares it without a link, and forgets it when the sheet closes", async () => {
  let arrive: () => void = () => undefined;
  const slow = () =>
    new Promise<Response>((done) => {
      arrive = () => {
        done(json(200, { code: CODE, expires_at: ENDS }));
      };
    });
  const { gateway, queryClient } = await open({ ...circle, member_count: 1 }, { [MAKE]: slow });
  expect(screen.getByText("Good things are better together. Invite someone.")).toBeOnTheScreen();
  await press("Invite people");
  await press("Make a code");
  await press("Make a code");
  await waitFor(() => {
    expect(gateway.callsTo(MAKE)).toHaveLength(1);
  });
  arrive();
  expect(await screen.findByText(SHOWN)).toBeOnTheScreen();
  expect(gateway.callsTo(MAKE)).toHaveLength(1);
  expect(screen.getByText(/^Works until .*1/)).toBeOnTheScreen();
  await press("Share");
  const { message } = share.mock.calls[0]?.[0] as { message: string };
  expect(message).toContain(SHOWN);
  expect(message).not.toMatch(/https?:|:\/\//);
  expect(cached(queryClient)).not.toContain(CODE);
  gateway.routes[ONE] = live;
  await press("Close");
  expect(screen.queryByText(SHOWN)).toBeNull();
  await press("Invite people");
  expect(screen.queryByText(SHOWN)).toBeNull();
  expect(cached(queryClient)).not.toContain(CODE);
});

it("warns before replacing a code, and keeps it if that's not wanted", async () => {
  const { gateway } = await open(live);
  await press("Invite people");
  expect(screen.getByText(/^The code you made works until/)).toBeOnTheScreen();
  await press("Make a new code");
  expect(screen.getByText(/The one you have stops working/)).toBeOnTheScreen();
  await press("Keep the code");
  expect(gateway.callsTo(MAKE)).toHaveLength(0);
  await press("Make a new code");
  await press("Make a new code");
  expect(await screen.findByText(SHOWN)).toBeOnTheScreen();
});

it("turns invites off after asking", async () => {
  await open(live);
  await press("Invite people");
  await press("Turn off invites");
  await press("Turn off invites");
  expect(await screen.findByText(/^Invites are off\./)).toBeOnTheScreen();
  expect(screen.getByRole("button", { name: "Make a code" })).toBeOnTheScreen();
});

it("says so when it can't tell whether the old code still works", async () => {
  const { gateway } = await open(live, { [MAKE]: () => Promise.reject(new TypeError("no network")) });
  await press("Invite people");
  await press("Make a new code");
  await press("Make a new code");
  expect(await screen.findByText(/^We can't reach EcoRise.* The code you had may have stopped working\.$/)).toBeOnTheScreen();
  gateway.routes[MAKE] = { code: CODE, expires_at: ENDS };
  await press("Make a new code");
  expect(await screen.findByText(SHOWN)).toBeOnTheScreen();
});

it("goes when I no longer own the circle", async () => {
  const { gateway } = await open(circle, { [MAKE]: () => apiError(403, "owner_only", "Only the circle's owner can do this") });
  await press("Invite people");
  gateway.routes[ONE] = { ...circle, my_role: "member" };
  await press("Make a code");
  await waitFor(() => {
    expect(screen.queryByTestId("invite-sheet")).toBeNull();
  });
  expect(screen.queryByRole("button", { name: "Invite people" })).toBeNull();
});
