// People in a circle: names and nothing else.
import { fireEvent, screen } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import CirclePeople from "../app/(tabs)/circles/[id]/people";
import { apiError, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const circle = { id: "c1", name: "The Okafor family", member_count: 4, my_role: "member", invite_expires_at: null };
const member = (id: string, name: string | null, more: object = {}) => ({ id, name, role: "member", is_me: false, ...more });
const everyone = [member("m-tom", "Tom"), member("m-me", "Ada", { is_me: true }), member("m-x", null), member("m-grace", "Grace", { role: "owner" })];
const page = (items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const MEMBERS = "GET /v1/circles/c1/members";

async function show(routes: Record<string, Handler | object> = {}) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": page([circle]), "GET /v1/circles/c1": circle, [MEMBERS]: page(everyone), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(<CirclePeople />, session)) };
}

it("lists names, sorted, unnamed people last", async () => {
  await show();
  await screen.findByText("Tom");
  const rows = screen.getAllByTestId("member-row");
  ["Ada", "Grace", "Tom", "A member"].forEach((name, index) => {
    expect(rows[index]).toHaveTextContent(new RegExp(`^${name}`));
  });
  expect(rows[0]).toHaveTextContent(/You$/);
  expect(rows[1]).toHaveTextContent(/Owner$/);
});

it.each([
  ["names", page(everyone.map((one) => ({ ...one, name: null }))), /^Names can't be loaded just now\./],
  ["people", () => apiError(503, "unavailable", "x"), /^We couldn't load who's here\./],
])("says so when %s can't be loaded, and tries again", async (_name, answer, message) => {
  const { gateway } = await show({ [MEMBERS]: answer });
  expect(await screen.findByText(message)).toBeOnTheScreen();
  gateway.routes[MEMBERS] = page(everyone);
  await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Tom")).toBeOnTheScreen();
});

it("is as unavailable as the circle itself", async () => {
  const gone = () => apiError(404, "not_found", "Circle not found");
  await show({ "GET /v1/circles": page([]), "GET /v1/circles/c1": gone, [MEMBERS]: gone });
  expect(await screen.findByText("This circle isn't available to you")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "See my circles" }));
  expect(router.dismissTo).toHaveBeenCalledWith("/circles");
});
