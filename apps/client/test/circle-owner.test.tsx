// What only a circle's owner can do: rename, remove, let someone rejoin, close.
import { fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import CirclePeople from "../app/(tabs)/circles/[id]/people";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const circle = { id: "c1", name: "The Okafor family", member_count: 3, my_role: "owner", invite_expires_at: null };
const people = [
  { id: "m-me", name: "Ada", role: "owner", is_me: true },
  { id: "m-tom", name: "Tom", role: "member", is_me: false },
];
const page = (items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const ONE = "GET /v1/circles/c1";
const RENAME = "PATCH /v1/circles/c1";
const REMOVE = "DELETE /v1/circles/c1/members/m-tom";
const REMOVED = "GET /v1/circles/c1/removals";
const LIFT = "DELETE /v1/circles/c1/removals/r1";

async function show(routes: Record<string, Handler | object> = {}) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": page([circle]), [ONE]: circle, "GET /v1/circles/c1/members": page(people), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  const app = await renderWithApp(<CirclePeople />, session);
  await screen.findByText("Tom");
  return { gateway, ...app };
}
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));
afterEach(() => {
  jest.clearAllMocks();
});

it("offers none of it to anyone else", async () => {
  const member = { ...circle, my_role: "member" };
  await show({ "GET /v1/circles": page([member]), [ONE]: member });
  expect(screen.queryByTestId("owner-card")).toBeNull();
  await press("Tom");
  expect(screen.queryByRole("button", { name: "Remove from the circle" })).toBeNull();
});

it("renames, after checking the name here and on the server", async () => {
  const { gateway } = await show({ [RENAME]: () => apiError(422, "validation_error", "Check the fields", { fields: [{ field: "name", message: "needs at least one visible character" }] }) });
  await press("Rename the circle");
  const field = screen.getByLabelText("Circle name");
  expect(field.props.value).toBe("The Okafor family");
  await fireEvent.changeText(field, "W".repeat(41));
  await press("Save name");
  expect(screen.getByText("Keep it to 40 characters or fewer.")).toBeOnTheScreen();
  expect(gateway.callsTo(RENAME)).toHaveLength(0);
  await fireEvent.changeText(field, " Okafors ");
  await press("Save name");
  expect(await screen.findByText(/at least one visible character/)).toBeOnTheScreen();
  Object.assign(gateway.routes, { [RENAME]: { ...circle, name: "Okafors" }, [ONE]: { ...circle, name: "Okafors" } });
  await press("Save name");
  expect(await screen.findByText("Okafors")).toBeOnTheScreen();
  expect(await gateway.callsTo(RENAME)[1]?.json()).toEqual({ name: "Okafors" });
  expect(screen.queryByTestId("rename-sheet")).toBeNull();
});

it("removes someone after saying what it means", async () => {
  const { gateway } = await show({ [REMOVE]: () => json(204) });
  await press("Tom");
  await press("Remove from the circle");
  expect(screen.getByRole("header", { name: "Remove Tom?" })).toBeOnTheScreen();
  expect(screen.getByText("They can't rejoin unless you allow it. Make a new code if others shouldn't get in.")).toBeOnTheScreen();
  expect(gateway.callsTo(REMOVE)).toHaveLength(0);
  gateway.routes["GET /v1/circles/c1/members"] = page(people.slice(0, 1));
  await press("Remove");
  await waitFor(() => {
    expect(screen.queryByText("Tom")).toBeNull();
  });
  expect(screen.queryByTestId("member-sheet")).toBeNull();
});

it("says so when someone can't be removed any more", async () => {
  await show({ [REMOVE]: () => apiError(404, "member_not_found", "That person isn't in this circle any more") });
  await press("Tom");
  await press("Remove from the circle");
  await press("Remove");
  expect(await screen.findByText("This person can't be removed from here any more.")).toBeOnTheScreen();
});

it("lists removed people, and lets one rejoin even if that was done before", async () => {
  const { gateway } = await show({ [REMOVED]: () => apiError(503, "unavailable", "x"), [LIFT]: () => apiError(404, "removal_not_found", "x") });
  await press("Removed people");
  expect(await screen.findByText(/^We couldn't load this list\./)).toBeOnTheScreen();
  const removed = [{ id: "r1", name_then: "Sam", removed_at: "2026-12-20T10:00:00Z" }, { id: "r2", name_then: null, removed_at: "2026-12-19T10:00:00Z" }, { id: "r3", name_then: null, removed_at: "2026-12-19T10:00:00Z" }];
  gateway.routes[REMOVED] = page(removed);
  await press("Try again");
  expect(await screen.findByText("Sam")).toBeOnTheScreen();
  for (const name of ["A member (1)", "A member (2)"]) expect(screen.getByText(name)).toBeOnTheScreen();
  gateway.routes[REMOVED] = page([]);
  await fireEvent.press(screen.getByRole("button", { name: /^Let them rejoin: Sam, Removed .*2026/ }));
  expect(screen.getByText(/^Let Sam rejoin\? .* they can join again, unless one of you has blocked the other\.$/)).toBeOnTheScreen();
  expect(gateway.callsTo(LIFT)).toHaveLength(0);
  await press("Let them rejoin");
  expect(await screen.findByText("Nobody is kept out of this circle.")).toBeOnTheScreen();
  expect(gateway.callsTo(LIFT)).toHaveLength(1);
});

it("closes the circle after asking", async () => {
  const { gateway } = await show({ "DELETE /v1/circles/c1": () => json(204) });
  await press("Close the circle");
  expect(screen.getByText("Nobody can open it any more. Once it's closed, nobody can report it, and it can't be undone.")).toBeOnTheScreen();
  await fireEvent.press(within(screen.getByTestId("leave-sheet")).getByRole("button", { name: "Close the circle" }));
  await waitFor(() => {
    expect(router.dismissTo).toHaveBeenCalledWith("/circles");
  });
  expect(gateway.callsTo("DELETE /v1/circles/c1")).toHaveLength(1);
});
