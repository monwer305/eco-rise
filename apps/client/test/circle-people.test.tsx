// People in a circle: names and nothing else. Reporting works without names too; blocking and leaving.
import { fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import CirclePeople from "../app/(tabs)/circles/[id]/people";
import { distinctNames } from "../src/features/memberNames";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const circle = { id: "c1", name: "The Okafor family", member_count: 4, my_role: "member", invite_expires_at: null };
const member = (id: string, name: string | null, more: object = {}) => ({ id, name, role: "member", is_me: false, ...more });
const everyone = [member("m-tom", "Tom"), member("m-me", "Ada", { is_me: true }), member("m-x", null), member("m-grace", "Grace", { role: "owner" })];
const page = (items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const MEMBERS = "GET /v1/circles/c1/members";
const BLOCK = "POST /v1/circles/c1/members/m-tom/block";
const LEAVE = "POST /v1/circles/c1/leave";
const REPORT = "POST /v1/circles/c1/reports";

async function show(routes: Record<string, Handler | object> = {}) {
  jest.mocked(useLocalSearchParams).mockReturnValue({ id: "c1" });
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/circles": page([circle]), "GET /v1/circles/c1": circle, [MEMBERS]: page(everyone), [REPORT]: () => json(204), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(<CirclePeople />, session)) };
}
afterEach(() => {
  jest.clearAllMocks();
});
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

it("blocks someone after saying what it does, then names are loaded again", async () => {
  const { gateway, queryClient } = await show({ [BLOCK]: () => json(204) });
  await screen.findByText("Tom");
  await press("Tom");
  await press("Block");
  expect(screen.getByRole("header", { name: "Block Tom?" })).toBeOnTheScreen();
  expect(screen.getByText(/They aren't told, but may notice\./)).toBeOnTheScreen();
  expect(gateway.callsTo(BLOCK)).toHaveLength(0);
  gateway.routes[MEMBERS] = page(everyone.map((one) => (one.id === "m-tom" ? { ...one, name: null } : one)));
  await press("Block");
  expect(await screen.findByText(/^Blocked\./)).toBeOnTheScreen();
  expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
  await press("Close");
  expect(await screen.findAllByRole("button", { name: /^A member \([12]\)$/ })).toHaveLength(2);
  expect(screen.queryByText("Tom")).toBeNull();
});

describe("leaving", () => {
  const owned = { ...circle, my_role: "owner" };
  const asOwner = { "GET /v1/circles": page([owned]), "GET /v1/circles/c1": owned };
  const open = async (routes: Record<string, Handler | object> = {}) => {
    const shown = await show({ [LEAVE]: () => json(204), ...routes });
    await screen.findAllByText(/^Tom/);
    await press("Leave this circle");
    return shown;
  };
  const sent = async (gateway: ReturnType<typeof mockGateway>, count = 1) => {
    await waitFor(() => {
      expect(gateway.callsTo(LEAVE)).toHaveLength(count);
    });
    return (await gateway.callsTo(LEAVE)[count - 1]?.json()) as unknown;
  };

  it("leaves, and the circle is gone from my list", async () => {
    const { gateway, queryClient } = await open();
    expect(screen.getByText("What's already counted stays in the total. You can come back with an invite.")).toBeOnTheScreen();
    const gone = () => apiError(404, "not_found", "Circle not found");
    Object.assign(gateway.routes, { "GET /v1/circles": page([]), "GET /v1/circles/c1": gone, [MEMBERS]: gone });
    await press("Leave");
    expect(await sent(gateway)).toEqual({ successor_id: null, report: null });
    await waitFor(() => {
      expect(router.dismissTo).toHaveBeenCalledWith("/circles");
    });
    expect(queryClient.getQueryData(["circles", "list"])).toEqual([]);
  });

  it("reports on the way out, and says so when that kept me in", async () => {
    const { gateway } = await open({ [LEAVE]: () => apiError(409, "too_many_open_reports", "x") });
    await fireEvent.press(screen.getByRole("checkbox"));
    expect(screen.getByRole("button", { name: "Leave" })).toBeDisabled();
    await fireEvent.press(screen.getByRole("radio", { name: "Harassment" }));
    await press("Leave");
    expect(await sent(gateway)).toEqual({ successor_id: null, report: { reason: "harassment" } });
    expect(await screen.findByText(/^You haven't left yet\./)).toBeOnTheScreen();
    expect(router.dismissTo).not.toHaveBeenCalled();
  });

  it("asks an owner who takes over, and again when they can't", async () => {
    const { gateway } = await open({ ...asOwner, [LEAVE]: () => apiError(404, "successor_not_found", "That person isn't in this circle any more") });
    expect(screen.getByRole("button", { name: "Leave" })).toBeDisabled();
    expect(screen.queryByRole("radio", { name: "Ada" })).toBeNull();
    await fireEvent.press(screen.getByRole("radio", { name: "Tom" }));
    await press("Leave");
    expect(gateway.callsTo(LEAVE)).toHaveLength(0);
    expect(screen.getByRole("header", { name: "Hand over to Tom?" })).toBeOnTheScreen();
    expect(screen.getByText("Tom becomes the owner: they can rename the circle, remove people and close it. The invite code you have now stops working; if they make a new one, anyone who has it sees their name.")).toBeOnTheScreen();
    await press("Hand over and leave");
    expect(await sent(gateway)).toEqual({ successor_id: "m-tom", report: null });
    expect(await screen.findByText("They can't take over now. Choose someone else.")).toBeOnTheScreen();
    gateway.routes[LEAVE] = () => json(204);
    await fireEvent.press(screen.getByRole("radio", { name: "Grace" }));
    await press("Leave");
    await press("Hand over and leave");
    expect(await sent(gateway, 2)).toEqual({ successor_id: "m-grace", report: null });
  });

  it("lets an owner close it for everyone, after asking", async () => {
    const CLOSE = "DELETE /v1/circles/c1";
    const { gateway } = await open({ ...asOwner, [CLOSE]: () => json(204) });
    await press("Close it for everyone instead");
    expect(screen.getByText("Nobody can open it any more. Once it's closed, nobody can report it, and it can't be undone.")).toBeOnTheScreen();
    expect(gateway.callsTo(CLOSE)).toHaveLength(0);
    await fireEvent.press(within(screen.getByTestId("leave-sheet")).getByRole("button", { name: "Close the circle" }));
    await waitFor(() => {
      expect(router.dismissTo).toHaveBeenCalledWith("/circles");
    });
    expect(gateway.callsTo(CLOSE)).toHaveLength(1);
    expect(gateway.callsTo(LEAVE)).toHaveLength(0);
  });
  it("gives people who read the same one number, in the list and in the choice", async () => {
    await open({ ...asOwner, [MEMBERS]: page([...everyone, member("m-y", null), member("m-tom2", "Tom")]) });
    const listed = screen.getAllByTestId("member-row").map((row) => row.props.accessibilityLabel as string | undefined);
    expect(listed).toEqual([undefined, "Grace, Owner", "Tom (1)", "Tom (2)", "A member (1)", "A member (2)"]);
    for (const name of ["Tom (1)", "Tom (2)", "A member (1)", "A member (2)"]) expect(screen.getByRole("radio", { name })).toBeOnTheScreen();
  });

  it("never lets two people read the same, whatever they call themselves", () => {
    const shown = distinctNames(["Tom", "Tom", "Tom (1)", "Tom (3)", "Tom\u200b", null, "A member", "Ada"].map((name) => ({ name })));
    expect(shown).toEqual(["Tom (2)", "Tom (4)", "Tom (1)", "Tom (3)", "Tom\u200b (5)", "A member (1)", "A member (2)", "Ada"]);
  });

  it("sends a report before closing, and doesn't close when it's refused", async () => {
    const CLOSE = "DELETE /v1/circles/c1";
    const { gateway } = await open({ ...asOwner, [CLOSE]: () => json(204), [REPORT]: () => apiError(409, "too_many_open_reports", "x") });
    await fireEvent.press(screen.getByRole("checkbox"));
    await fireEvent.press(screen.getByRole("radio", { name: "Hate" }));
    await press("Close it for everyone instead");
    expect(screen.getByRole("checkbox")).toBeChecked();
    const close = () => fireEvent.press(within(screen.getByTestId("leave-sheet")).getByRole("button", { name: "Close the circle" }));
    await close();
    expect(await screen.findByText(/^The circle isn't closed\. You have as many open reports/)).toBeOnTheScreen();
    expect(gateway.callsTo(CLOSE)).toHaveLength(0);
    gateway.routes[REPORT] = () => json(204);
    await close();
    await waitFor(() => {
      expect(gateway.callsTo(CLOSE)).toHaveLength(1);
    });
    expect(await gateway.callsTo(REPORT)[1]?.json()).toEqual({ reason: "hate" });
  });

  it("retries only the closing once the report has gone, and never says a circle it can't see is open", async () => {
    const CLOSE = "DELETE /v1/circles/c1";
    const { gateway } = await open({ ...asOwner, [CLOSE]: () => Promise.reject(new TypeError("no network")), [REPORT]: () => apiError(404, "not_found", "x") });
    await press("Close it for everyone instead");
    await fireEvent.press(screen.getByRole("checkbox"));
    await fireEvent.press(screen.getByRole("radio", { name: "Hate" }));
    const close = () => fireEvent.press(within(screen.getByTestId("leave-sheet")).getByRole("button", { name: "Close the circle" }));
    await close();
    expect(await screen.findByText(/^We couldn't send your report: this circle isn't available/)).toBeOnTheScreen();
    expect(screen.queryByText(/isn't closed/)).toBeNull();
    gateway.routes[REPORT] = () => json(204);
    await close();
    expect(await screen.findByText("EcoRise has your report.")).toBeOnTheScreen();
    expect(await screen.findByText(/^We can't reach EcoRise/)).toBeOnTheScreen();
    gateway.routes[REPORT] = () => apiError(404, "not_found", "x");
    gateway.routes[CLOSE] = () => apiError(404, "not_found", "x"); // the first try had got through
    await close();
    await waitFor(() => {
      expect(router.dismissTo).toHaveBeenCalledWith("/circles");
    });
    expect(gateway.callsTo(REPORT)).toHaveLength(2);
  });
});
