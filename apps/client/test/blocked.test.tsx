// Blocked people in Settings: no trace while circles are off or unknown; unblocking asks first.
import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { circleKeys } from "../src/api/circles";
import { BlockedSection } from "../src/features/BlockedSection";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const page = (...items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const LIST = "GET /v1/circles";
const BLOCKS = "GET /v1/blocks";
const UNBLOCK = "DELETE /v1/blocks/b1";
const tom = { id: "b1", name_then: "Tom", created_at: "2026-12-20T10:00:00Z" };

async function show(routes: Record<string, Handler | object>) {
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, [LIST]: page(), [BLOCKS]: page(tom, { ...tom, id: "b2", name_then: null }), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(<BlockedSection />, session)) };
}
const press = (name: string | RegExp) => fireEvent.press(screen.getByRole("button", { name }));

it.each([
  ["off", () => apiError(404, "not_found", "Not Found")],
  ["unknown", () => apiError(503, "unavailable", "x")],
])("isn't there, and asks for nothing, while circles are %s", async (_name, answer) => {
  const { gateway, queryClient } = await show({ [LIST]: answer });
  await waitFor(() => {
    expect(queryClient.getQueryState(circleKeys.list)?.fetchStatus).toBe("idle");
  });
  expect(screen.queryByTestId("blocked-people")).toBeNull();
  expect(gateway.callsTo(BLOCKS)).toHaveLength(0);
});

it("lists them as I knew them, and unblocks after asking", async () => {
  const { gateway } = await show({ [UNBLOCK]: () => json(204) });
  // The first screen of the file: slow on a cold machine.
  expect(await screen.findByText("Tom", {}, { timeout: 5000 })).toBeOnTheScreen();
  expect(screen.getByText("A member")).toBeOnTheScreen();
  await press(/^Unblock: Tom, Blocked .*2026/);
  expect(screen.getByText(/^Unblock Tom\? You may see each other's names again\./)).toBeOnTheScreen();
  expect(screen.getByText(/With a code, they can join circles you own, and you can join theirs\./)).toBeOnTheScreen();
  await press("Cancel");
  expect(gateway.callsTo(UNBLOCK)).toHaveLength(0);
  await press(/^Unblock: Tom/);
  gateway.routes[BLOCKS] = page();
  await press("Unblock");
  expect(await screen.findByText("You haven't blocked anyone.")).toBeOnTheScreen();
  expect(gateway.callsTo(UNBLOCK)).toHaveLength(1);
});

it("keeps someone blocked, and says so, when it fails", async () => {
  await show({ [UNBLOCK]: () => Promise.reject(new TypeError("no network")) });
  await screen.findByText("Tom");
  await press(/^Unblock: Tom/);
  await press("Unblock");
  expect(await screen.findByText(/^We can't reach EcoRise/)).toBeOnTheScreen();
  expect(screen.getByText(/^Unblock Tom\?/)).toBeOnTheScreen();
});
