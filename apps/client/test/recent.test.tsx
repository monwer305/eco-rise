// "Lately, together" on Together: loading, empty, can't load (with and without older rows),
// rows with known and unknown titles in the API's order, and what screen readers hear.
import type { Schemas } from "@ecorise/api-client";
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { router } from "expo-router";
import Together from "../app/(tabs)/together";
import { recentWords } from "../src/features/LatelyTogether";
import { apiError, json, makeSession, memoryStore, mockGateway, profile, renderWithApp, together, tokens, type Handler } from "./helpers";

type Group = Schemas["RecentGroup"];

const page = (items: Group[]) => ({ items, total: items.length, limit: 5, offset: 0 });
const cycle: Group = { activity_id: "a-1", people: 4, window: "last_hour", title: "Cycle instead of driving", category: "TRANSPORT" };
const unlisted: Group = { activity_id: "a-2", people: 1204, window: "earlier", title: null, category: null };
const tree: Group = { activity_id: "a-3", people: 3, window: "earlier", title: "Plant a tree", category: "NATURE" };

async function shown(recent: Handler | object) {
  const gateway = mockGateway({
    "POST /v1/auth/refresh": tokens,
    "GET /v1/users/me": profile,
    "GET /v1/community/impact": together("today", 12),
    "GET /v1/community/activities": { items: [], total: 0, limit: 20, offset: 0 },
    "GET /v1/community/recent": recent,
  });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, ...(await renderWithApp(<Together />, session)) };
}

describe("a recent row's words", () => {
  it("title, then people and time; unknown titles are something green; odd counts read as none", () => {
    expect(recentWords(cycle)).toEqual({ title: "Cycle instead of driving", detail: "4 people · in the last hour", label: "Cycle instead of driving: 4 people, in the last hour" });
    expect(recentWords(unlisted)).toEqual({ title: "Something green", detail: "1,204 people · earlier today", label: "Something green: 1,204 people, earlier today" });
    expect(recentWords({ ...cycle, people: 1 }).detail).toBe("1 person · in the last hour");
    for (const people of [0, -2, Number.NaN, Number.POSITIVE_INFINITY]) expect(recentWords({ ...cycle, people }).detail).toBe("0 people · in the last hour");
  });
});

describe("Lately, together", () => {
  it("loading: the header at once, then a quiet loading region", async () => {
    await shown(() => new Promise<Response>(() => undefined));
    expect(await screen.findByRole("header", { name: "Lately, together" })).toBeOnTheScreen();
    expect(screen.getByText("What people are doing today. Nobody is named.")).toBeOnTheScreen();
    expect(screen.getByLabelText("Loading what people are doing lately")).toBeOnTheScreen();
  });

  it("empty: an invitation to log, never an error", async () => {
    const { gateway } = await shown(page([]));
    expect(await screen.findByText("It's quiet right now. Log something and be part of today.")).toBeOnTheScreen();
    expect(gateway.callsTo("GET /v1/community/recent")[0]?.url).toMatch(/\?limit=5$/);
    await fireEvent.press(screen.getByRole("button", { name: "Log something good" }));
    expect(router.navigate).toHaveBeenCalledWith("/log");
  });

  it("rows in the API's order: a known title opens it, an unknown one is just words", async () => {
    await shown(page([cycle, unlisted, { ...tree, people: 1 }]));
    const link = await screen.findByRole("link", { name: "Cycle instead of driving: 4 people, in the last hour" });
    expect(link.props).toMatchObject({ accessibilityHint: "Opens the form to log it" });
    expect(screen.getAllByTestId("recent-row").map((row) => row.props.accessibilityLabel as string)).toEqual([
      "Cycle instead of driving: 4 people, in the last hour",
      "Something green: 1,204 people, earlier today",
      "Plant a tree: 1 person, earlier today",
    ]);
    expect(screen.getByText("4 people · in the last hour")).toBeOnTheScreen();
    expect(screen.getByText("1 person · earlier today")).toBeOnTheScreen();
    expect(screen.queryByRole("link", { name: /^Something green/ })).toBeNull();
    expect(screen.getAllByRole("link", { name: /people|person/ })).toHaveLength(2);
    expect(screen.queryByText(/#1|most|top|popular|trending|just now|ago/i)).toBeNull();
    await fireEvent.press(link);
    expect(router.push).toHaveBeenCalledWith({ pathname: "/log/[id]", params: { id: "a-1" } });
  });

  it("can't load, with nothing to show: a quiet line and Try again, the other cards still there", async () => {
    let fail = true;
    await shown(() => (fail ? apiError(503, "unavailable", "upstream down") : json(200, page([cycle]))));
    expect(await screen.findByText("Couldn't load this just now.")).toBeOnTheScreen();
    expect(screen.getByText("people took part today")).toBeOnTheScreen();
    expect(screen.queryByText(/upstream down/)).toBeNull();
    fail = false;
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Cycle instead of driving")).toBeOnTheScreen();
    expect(screen.queryByText("Couldn't load this just now.")).toBeNull();
  });

  it("coming back to the screen refreshes it once it's stale, never on the first focus", async () => {
    const { mockFocusAgain } = jest.requireMock<{ mockFocusAgain: () => void }>("expo-router");
    const { gateway } = await shown(page([cycle]));
    expect(await screen.findByText("Cycle instead of driving")).toBeOnTheScreen();
    expect(gateway.callsTo("GET /v1/community/recent")).toHaveLength(1);
    await act(() => {
      mockFocusAgain();
    });
    expect(gateway.callsTo("GET /v1/community/recent")).toHaveLength(1);
    const now = Date.now();
    const later = jest.spyOn(Date, "now").mockReturnValue(now + 31_000);
    try {
      await act(() => {
        mockFocusAgain();
      });
      await waitFor(() => {
        expect(gateway.callsTo("GET /v1/community/recent")).toHaveLength(2);
      });
    } finally {
      later.mockRestore();
    }
  });

  it("can't refresh, with older rows: they stay, with no error line", async () => {
    let fail = false;
    const { queryClient } = await shown(() => (fail ? apiError(503, "unavailable", "upstream down") : json(200, page([cycle]))));
    expect(await screen.findByText("Cycle instead of driving")).toBeOnTheScreen();
    fail = true;
    await act(() => queryClient.refetchQueries({ queryKey: ["community"] }));
    await waitFor(() => {
      expect(queryClient.getQueryState(["community", "recent"])?.status).toBe("error");
    });
    expect(screen.getByText("Cycle instead of driving")).toBeOnTheScreen();
    expect(screen.queryByText("Couldn't load this just now.")).toBeNull();
  });
});
