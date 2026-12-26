// Amounts need three people (ADR 0016): until the server says they're shown, `logs`, `impact`
// and `progress` are stand-ins. The mocks send numbers no screen may show (77, 88.8).
import type { Schemas } from "@ecorise/api-client";
import { screen } from "@testing-library/react-native";
import Together from "../app/(tabs)/together";
import { collapseUnlisted } from "../src/features/ActivitiesPanel";
import { goalWords } from "../src/features/CommunityGoal";
import { MyImpact } from "../src/features/MyImpact";
import { momentWords } from "../src/features/TogetherMoment";
import { shownImpact } from "../src/format";
import { makeSession, memoryStore, mockGateway, profile, renderWithApp, together, tokens } from "./helpers";

const standIns = { logs: 77, impact: { co2_kg: 88.8 } };
const hidden = { ...standIns, amounts_shown: false };

async function open(ui: React.ReactElement, routes: Record<string, object>) {
  const session = makeSession(
    mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/users/me": profile, "GET /v1/community/activities": { items: [], total: 0, limit: 20, offset: 0 }, ...routes }),
    { store: memoryStore("refresh-1") },
  );
  await session.restore();
  await renderWithApp(ui, session);
}
const standInShown = () => screen.queryAllByText(/77|88|NaN|good thing|\b0 (kg|times)/, { includeHiddenElements: true }).map((node) => node.props.children as unknown);

it("no flag, or no answer, means hidden", () => {
  expect(shownImpact({ impact: { co2_kg: 1 } })).toBeNull();
  expect(shownImpact({ amounts_shown: false, impact: { co2_kg: 1 } })).toBeNull();
  expect(shownImpact(undefined)).toBeNull();
  expect(shownImpact({ amounts_shown: true, impact: { co2_kg: 1 } })).toEqual({ co2_kg: 1 });
});

describe("the moment", () => {
  type Logged = Parameters<typeof momentWords>[0];
  const words = (counters: Record<string, unknown>, mine: Record<string, number> = { co2_kg: 0.85 }) =>
    momentWords({ impact: mine, today: { day: "2026-12-26", logs: 1, impact: mine }, together: { includes_this_log: true, others_impact: null, ...hidden, ...counters } } as unknown as Logged, "Biked", "metric");

  it("one other: says when it will add up, then your part", () => {
    expect(words({ people: 2, others: 1 })).toMatchObject({
      headline: 'You and 1 other did "Biked" today.',
      together: ["We'll add it up once three of us have joined\u00A0in."],
      yoursLabel: "Your part:",
      yours: ["0.9 kg CO₂ saved"],
    });
  });
  it("nothing to add up: no promise", () => {
    expect(words({ people: 2, others: 1 }, {}).together).toEqual([]);
  });
  it("first, or hidden with more people: no amounts and no explanation", () => {
    expect(words({ people: 1, others: 0 })).toMatchObject({ lead: "You're the first", together: [] });
    expect(words({ people: 5, others: 4 })).toMatchObject({ headline: 'You and 4 others did "Biked" today.', together: [], yours: ["0.9 kg CO₂ saved"] });
    expect(words({ people: 5, others: 4, amounts_shown: undefined }).together).toEqual([]);
  });
  it("yours alone is never 'together': a metric missing from everyone else's stays out", () => {
    const stale = { people: 5, others: 5, includes_this_log: false, amounts_shown: true, others_impact: { water_l: 10 } };
    expect(words(stale, { co2_kg: 0.85, water_l: 2 }).together).toEqual(["Together that's 12 L of water saved"]);
  });
});

describe("Together", () => {
  it.each([
    [1, 0, "person took part today", null],
    [2, 1, "people took part today", "1 cheer given"],
  ])("%d taking part: people, cheers and when totals show; no tiles, no comparison", async (count, cheers, took, cheer) => {
    await open(<Together />, { "GET /v1/community/impact": together("today", count, { ...hidden, cheers }) });
    expect(await screen.findByText(took)).toBeOnTheScreen();
    expect(screen.getByText("Totals show once three people have joined in.")).toBeOnTheScreen();
    if (cheer) expect(screen.getByText(cheer.replace(/ /g, "\u00A0"))).toBeOnTheScreen();
    else expect(screen.queryByText(/cheer/)).toBeNull();
    expect(screen.queryAllByTestId(/^(metric-|impact-tiles|comparison)/)).toHaveLength(0);
    expect(standInShown()).toEqual([]);
  });

  it("three taking part: totals, no explanation; a missing metric leaves no tile or comparison", async () => {
    await open(<Together />, { "GET /v1/community/impact": together("today", 3, { impact: { waste_kg: 4 } }) });
    expect(await screen.findByText("6 good things done together".replace(/ /g, "\u00A0"))).toBeOnTheScreen();
    expect(screen.getAllByTestId(/^metric-/).map((tile) => tile.props.testID as string)).toEqual(["metric-waste_kg"]);
    expect(screen.queryByTestId("comparison")).toBeNull();
    expect(screen.queryByText(/Totals show/)).toBeNull();
  });

  it("rows: people and cheers only, also with five people; unlisted ones without a sum", async () => {
    const row = (activity_id: string, title: string | null, people: number, extra: object) => ({ ...together("today", people), activity_id, title, category: "OTHER", others: null, cheered: null, ...extra });
    const items = [row("a", "Biked", 5, hidden), row("b", "Picked up litter", 2, { ...hidden, cheers: 1 }), row("c", null, 4, {}), row("d", null, 1, hidden), row("e", null, 3, {})];
    await open(<Together />, { "GET /v1/community/impact": together("today", 5), "GET /v1/community/activities": { items, total: 5, limit: 20, offset: 0 } });
    expect(await screen.findByText("5 people")).toBeOnTheScreen();
    expect(screen.getByText("2 people, 1 cheer")).toBeOnTheScreen();
    expect(screen.getByText("Still part of what people did.")).toBeOnTheScreen();
    expect(screen.queryByText(/^Logged/)).toBeNull();
    expect(screen.queryAllByText(/77|88|once three/)).toHaveLength(0);
    expect(collapseUnlisted(items as unknown as Schemas["CommunityActivity"][])).toHaveLength(3);
  });
});

it("Me: no part of a total that isn't shown", async () => {
  await open(<MyImpact units="metric" />, {
    "GET /v1/activities/my/stats": { total_points: 0, total_logs: 2, impact: { co2_kg: 3 } },
    "GET /v1/community/impact": together("all", 2, hidden),
    "GET /v1/activities/my": { items: [], total: 0, limit: 5, offset: 0 },
    "GET /v1/activities/": { items: [], total: 0, limit: 200, offset: 0 },
  });
  expect(await screen.findByText("3 kg CO₂ saved")).toBeOnTheScreen();
  expect(screen.queryByText(/by everyone together/)).toBeNull();
});

describe("the goal", () => {
  const base = { id: "g", title: "A tonne together", metric: "co2_kg", target: 10000, starts_on: "2026-01-01", ends_on: new Date(Date.now() + 11 * 86_400_000).toISOString().slice(0, 10), progress_shown: false } as const;

  it.each([
    ["in_progress", 0, "Our goal: 10 t CO₂", "The total shows once three people have added to it. · 12 days to go"],
    ["reached", 10000, "We did it: we reached our 10 t goal", "Thank you, everyone who joined in."],
    ["ended", 0, "This goal has ended", "Thank you, everyone who joined in."],
  ] as const)("%s, progress hidden: its words, no bar and no percentage", async (state, progress, lead, detail) => {
    await open(<Together />, { "GET /v1/community/impact": together("today", 2, hidden), "GET /v1/community/goal": { goal: { ...base, state, progress } } });
    expect(await screen.findByText(lead)).toBeOnTheScreen();
    expect(screen.getByText(detail)).toBeOnTheScreen();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.queryByText(/%|0 of|saved together$/)).toBeNull();
  });

  it("no flag means hidden too", () => {
    expect(goalWords({ ...base, state: "in_progress", progress: 6400, progress_shown: undefined }, "imperial")).toMatchObject({ valueText: null, lead: "Our goal: 22K lb CO₂" });
  });
});
