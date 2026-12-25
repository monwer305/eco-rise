// Circles I'm no longer in and can still report, below my circles.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import MyCircles from "../app/(tabs)/circles/index";
import { circleKeys } from "../src/api/circles";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, tokens, type Handler } from "./helpers";

const LIST = "GET /v1/circles";
const REPORTABLE = "GET /v1/circles/reportable";
const REPORT = "POST /v1/circles/c1/reports";
const page = (...items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
const gone = (id: string, name: string) => ({ circle_id: id, name, report_until: "2027-01-22T12:00:00Z" });
const broken = () => apiError(503, "unavailable", "x");
const until = `You can report it until ${new Intl.DateTimeFormat(undefined, { day: "numeric", month: "long", year: "numeric" }).format(new Date("2027-01-22T12:00:00Z"))}.`;

async function show(routes: Record<string, Handler | object>) {
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, [LIST]: page(), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(<MyCircles />, session)) };
}
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));
const settled = () => new Promise((done) => setTimeout(done, 20));
async function sendReport() {
  await fireEvent.press(await screen.findByRole("button", { name: "Report: Old club" }));
  await fireEvent.press(screen.getByRole("radio", { name: "Spam" }));
  await press("Report to EcoRise");
}

it("lists them by name with the last day, and never says why", async () => {
  const rtl = "عائلة الحي الأخضر";
  await show({ [REPORTABLE]: page(gone("c1", "Old club"), gone("c2", rtl), gone("c3", "W".repeat(40))) });
  expect(await screen.findByRole("header", { name: "Circles you're no longer in" })).toBeOnTheScreen();
  expect(screen.getAllByText(until)).toHaveLength(3);
  expect(screen.getByText(rtl)).toBeOnTheScreen();
  expect(screen.getByRole("button", { name: `Report: ${"W".repeat(40)}` })).toBeOnTheScreen();
  expect(screen.queryByText(/remov|rejoin|join again|owner/i)).toBeNull();
});

it("asks only once circles are known to be on, and shows nothing while it waits or when there are none", async () => {
  let list: (answer: Response) => void = () => undefined;
  let some: (answer: Response) => void = () => undefined;
  const { gateway } = await show({
    [LIST]: () => new Promise((done) => (list = done)),
    [REPORTABLE]: () => new Promise((done) => (some = done)),
  });
  expect(gateway.callsTo(REPORTABLE)).toHaveLength(0);
  await act(async () => {
    list(json(200, page()));
    await settled();
  });
  await waitFor(() => {
    expect(gateway.callsTo(REPORTABLE)).toHaveLength(1);
  });
  expect(screen.queryByText("Circles you're no longer in")).toBeNull();
  await act(async () => {
    some(json(200, page()));
    await settled();
  });
  expect(screen.queryByText("Circles you're no longer in")).toBeNull();
  expect(gateway.callsTo(REPORTABLE)).toHaveLength(1);
});

it("never asks while circles are off", async () => {
  const { gateway, queryClient } = await show({ [LIST]: () => apiError(404, "not_found", "x") });
  await waitFor(() => {
    expect(queryClient.getQueryData(circleKeys.list)).toBeNull();
  });
  expect(gateway.callsTo(REPORTABLE)).toHaveLength(0);
});

it("keeps the page when it can't be loaded, and tries again", async () => {
  const { gateway } = await show({ [REPORTABLE]: broken });
  expect(await screen.findByText(/^We couldn't check for circles you're no longer in\./)).toBeOnTheScreen();
  expect(screen.getByRole("button", { name: "Start a circle" })).toBeOnTheScreen();
  gateway.routes[REPORTABLE] = page(gone("c1", "Old club"));
  await press("Try again");
  expect(await screen.findByText("Old club")).toBeOnTheScreen();
  expect(screen.queryByTestId("reportable-failed")).toBeNull();
});

it("follows the list, reads every page, and goes with the rest at sign-out", async () => {
  const { gateway, queryClient } = await show({ [REPORTABLE]: page() });
  await waitFor(() => {
    expect(queryClient.getQueryData(circleKeys.reportable)).toEqual([]);
  });
  const all = [gone("c1", "Old club"), gone("c2", "Book club"), gone("c3", "Choir")];
  gateway.routes[REPORTABLE] = (request: Request) => {
    const offset = Number(new URL(request.url).searchParams.get("offset"));
    return json(200, { items: all.slice(offset, offset + 2), total: 3, limit: 2, offset });
  };
  // The list's newer answer comes in the very millisecond of the last one here: that counts as newer too.
  const moment = (queryClient.getQueryState(circleKeys.list)?.dataUpdatedAt ?? 0) + 1000;
  await act(() => queryClient.setQueryData(circleKeys.reportable, [], { updatedAt: moment }));
  const clock = jest.spyOn(Date, "now").mockReturnValue(moment);
  await act(() => queryClient.refetchQueries({ queryKey: circleKeys.list }));
  clock.mockRestore();
  await waitFor(() => {
    expect(screen.getAllByTestId("reportable-row")).toHaveLength(3);
  });
  expect(gateway.callsTo(REPORTABLE)).toHaveLength(3);
  // What signing out keeps (app/_layout.tsx) is only the shared numbers.
  expect(["community", "activity"]).not.toContain(circleKeys.reportable[0]);
});

it("reports the circle, never a person, also when a report is open already", async () => {
  const { gateway } = await show({ [REPORTABLE]: page(gone("c1", "Old club")), [REPORT]: () => new Response(null, { status: 204 }) });
  await sendReport();
  expect(await screen.findByText("Thanks. EcoRise will look at it.")).toBeOnTheScreen();
  expect(await gateway.callsTo(REPORT)[0]?.json()).toEqual({ reason: "spam" });
});

it("says so when it's too late by now, and brings the list up to date", async () => {
  const { gateway } = await show({ [REPORTABLE]: page(gone("c1", "Old club")), [REPORT]: () => apiError(404, "not_found", "x") });
  await screen.findByText("Old club");
  gateway.routes[REPORTABLE] = page();
  await sendReport();
  const sheet = within(screen.getByTestId("report-sheet"));
  expect(await sheet.findByText("It's too late to report this circle, so your report wasn't sent.")).toBeOnTheScreen();
  expect(sheet.queryByRole("button", { name: "Report to EcoRise" })).toBeNull();
  await waitFor(() => {
    expect(screen.queryByTestId("reportable-row")).toBeNull();
  });
  expect(sheet.getByText("Old club")).toBeOnTheScreen();
  await press("Close");
  expect(screen.queryByTestId("report-sheet")).toBeNull();
});
