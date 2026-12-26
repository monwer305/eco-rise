// The community goal: the card on Together in each state (none, in progress, reached, ended
// short, can't load), its words and days left.
import type { Schemas } from "@ecorise/api-client";
import { fireEvent, screen } from "@testing-library/react-native";
import Together from "../app/(tabs)/together";
import { daysLeftWords, goalWords } from "../src/features/CommunityGoal";
import { apiError, json, makeSession, memoryStore, mockGateway, profile, renderWithApp, together, tokens, type Handler } from "./helpers";

type Goal = Schemas["CommunityGoal"];

function goal(extra: Partial<Goal> = {}): Goal {
  return { id: "g-1", title: "A tonne together", metric: "co2_kg", target: 10000, progress: 6400, progress_shown: true, starts_on: "2026-12-01", ends_on: "2026-12-31", state: "in_progress", ...extra };
}

async function signedIn(routes: Record<string, Handler | object>, units: "metric" | "imperial" = "metric") {
  const gateway = mockGateway({
    "POST /v1/auth/refresh": tokens,
    "GET /v1/users/me": { ...profile, settings: { ...profile.settings, units } },
    "GET /v1/me/cheers": { items: [], total: 0, limit: 20, offset: 0, days: 30, since: "2026-11-24", cheers: 0, people: 0 },
    "GET /v1/community/impact": together("today", 12),
    "GET /v1/community/activities": { items: [], total: 0, limit: 20, offset: 0 },
    ...routes,
  });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, session };
}

const DEC_20 = new Date("2026-12-20T23:30:00Z");

describe("days left", () => {
  it("counts UTC days gently, with no countdown", () => {
    expect(daysLeftWords("2026-12-01", "2026-12-31", DEC_20)).toBe("12 days to go");
    expect(daysLeftWords("2026-12-01", "2026-12-21", DEC_20)).toBe("Ends tomorrow");
    expect(daysLeftWords("2026-12-20", "2026-12-20", DEC_20)).toBe("Last day");
    expect(daysLeftWords("2026-12-21", "2026-12-25", DEC_20)).toBe("Starts tomorrow");
    expect(daysLeftWords("2026-12-30", "2027-01-05", DEC_20)).toBe("Starts in 10 days");
    expect(daysLeftWords("2026-01-01", "9999-12-31", DEC_20)).toBe("2.9M days to go");
  });

  it("says nothing for dates that make no sense or a goal that's over", () => {
    expect(daysLeftWords("2026-12-01", "2026-12-19", DEC_20)).toBeNull();
    expect(daysLeftWords("2026-12-31", "2026-12-01", DEC_20)).toBeNull();
    expect(daysLeftWords("soon", "2026-12-31", DEC_20)).toBeNull();
    expect(daysLeftWords("2026-12-01", "2026-12-31", new Date(Number.NaN))).toBeNull();
  });
});

describe("the goal's words", () => {
  it("what we did first, then our goal, on one scale (the target's), in the person's units, trees whole", () => {
    expect(goalWords(goal(), "metric")).toEqual({ valueText: "6.4 of 10 t CO₂", lead: "6.4 t CO₂ saved together", detail: "of our 10 t goal" });
    expect(goalWords(goal({ target: 500, progress: 120.5 }), "metric").lead).toBe("121 kg CO₂ saved together");
    expect(goalWords(goal({ target: 500, progress: 120.5 }), "imperial")).toMatchObject({ valueText: "266 of 1,102 lb CO₂", detail: "of our 1,102 lb goal" });
    expect(goalWords(goal({ metric: "trees", target: 10, progress: 2.9 }), "metric")).toMatchObject({ lead: "2 trees planted together", detail: "of our 10 tree goal" });
    expect(goalWords(goal({ metric: "water_l", target: 2000, progress: 50 }), "imperial").valueText).toBe("13.2 of 528 gal of water");
    expect(goalWords(goal({ metric: "waste_kg", target: 50, progress: 4 }), "metric").lead).toBe("4 kg of waste kept out together");
  });

  it("a small start on a big goal is never 0: its own unit, or 'less than'", () => {
    const words = (extra: Partial<Goal>, units: "metric" | "imperial" = "metric") => goalWords(goal(extra), units);
    expect(words({ progress: 42 })).toEqual({ valueText: "42 kg of 10 t CO₂", lead: "42 kg CO₂ saved together", detail: "of our 10 t goal" });
    expect(words({ progress: 49.9 }).lead).toBe("49.9 kg CO₂ saved together");
    // From 50 kg on it rounds to 0.1 t: the target's unit, as before.
    expect(words({ progress: 50 })).toMatchObject({ valueText: "0.1 of 10 t CO₂", lead: "0.1 t CO₂ saved together" });
    expect(words({ progress: 0.02 })).toMatchObject({ valueText: "less than 0.1 kg of 10 t CO₂", lead: "Less than 0.1 kg CO₂ saved together" });
    expect(words({ progress: 0.02 }, "imperial")).toMatchObject({ valueText: "less than 0.1 of 22K lb CO₂", lead: "Less than 0.1 lb CO₂ saved together" });
    expect(words({ metric: "water_l", target: 2000, progress: 0.1 }, "imperial").lead).toBe("Less than 0.1 gal of water saved together");
    expect(words({ metric: "waste_kg", target: 50, progress: 0.04 }).valueText).toBe("less than 0.1 of 50 kg of waste");
    expect(words({ metric: "trees", target: 10, progress: 0.9 })).toMatchObject({ valueText: "less than 1 of 10 trees", lead: "Less than 1 tree planted together" });
    expect(words({ metric: "trees", target: 10, progress: 1 })).toMatchObject({ valueText: "1 of 10 trees", lead: "1 tree planted together" });
    expect(words({ state: "ended", progress: 0.02 }).lead).toBe("Together we saved less than 0.1 kg CO₂");
    expect(words({ state: "ended", progress: 42 })).toMatchObject({ lead: "Together we saved 42 kg CO₂", detail: "Less than 1% of our 10 t goal. Thank you, everyone who joined in." });
    expect(words({ state: "ended", progress: 100 }).detail).toMatch(/^1% of our 10 t goal/);
    // A real 0 (or no number) stays one.
    expect(words({ progress: 0 })).toMatchObject({ valueText: "0 of 10 t CO₂", lead: "0 t CO₂ saved together" });
    expect(words({ progress: Number.NaN }).valueText).toBe("0 of 10 t CO₂");
  });

  it("celebrates together, past the target too; a missed goal leads with what we did, never 100%", () => {
    expect(goalWords(goal({ state: "reached", progress: 10400 }), "metric").lead).toBe("We did it: 10.4 t CO₂ together");
    expect(goalWords(goal({ state: "ended", progress: 8200 }), "metric")).toMatchObject({
      lead: "Together we saved 8.2 t CO₂",
      detail: "82% of our 10 t goal. Thank you, everyone who joined in.",
    });
    expect(goalWords(goal({ state: "ended", progress: 9999 }), "metric").detail).toMatch(/^99% of our 10 t goal/);
    expect(goalWords(goal({ state: "ended", progress: 0 }), "metric")).toMatchObject({ lead: "This goal has ended", detail: "Thank you, everyone who joined in." });
    expect(goalWords(goal({ state: "ended", target: 0, progress: 5 }), "metric").detail).toMatch(/^0% of our 0 kg goal/);
  });
});

describe("the goal card on Together", () => {
  it("is hidden, with no placeholder, when there's no goal", async () => {
    const { gateway, session } = await signedIn({});
    await renderWithApp(<Together />, session);
    expect(await screen.findByText("people took part today")).toBeOnTheScreen();
    expect(gateway.callsTo("GET /v1/community/goal")).toHaveLength(1);
    expect(screen.queryByTestId(/^goal-/)).toBeNull();
  });

  it("in progress: the title, one bar with its words, the amounts and the days left", async () => {
    const inEleven = new Date(Date.now() + 11 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
    const { session } = await signedIn({ "GET /v1/community/goal": { goal: goal({ starts_on: "2026-01-01", ends_on: inEleven }) } });
    await renderWithApp(<Together />, session);
    expect(await screen.findByTestId("goal-in-progress")).toBeOnTheScreen();
    expect(screen.getByRole("header", { name: "A tonne together" })).toBeOnTheScreen();
    const bar = screen.getByRole("progressbar", { name: "Progress towards A tonne together" });
    expect(bar.props).toMatchObject({ "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": 64, "aria-valuetext": "6.4 of 10 t CO₂" });
    expect(screen.getByText("6.4 t CO₂ saved together")).toBeOnTheScreen();
    expect(screen.getByText("of our 10 t goal · 12 days to go")).toBeOnTheScreen();
    expect(screen.queryByText(/your share|%|Ada/i)).toBeNull();
  });

  it("follows the person's units", async () => {
    const { session } = await signedIn({ "GET /v1/community/goal": { goal: goal({ target: 500, progress: 120, ends_on: new Date().toISOString().slice(0, 10) }) } }, "imperial");
    await renderWithApp(<Together />, session);
    expect(await screen.findByText("265 lb CO₂ saved together")).toBeOnTheScreen();
    expect(screen.getByText("of our 1,102 lb goal · Last day")).toBeOnTheScreen();
  });

  it("reached: warm words, the bar full even past the target", async () => {
    const { session } = await signedIn({ "GET /v1/community/goal": { goal: goal({ state: "reached", progress: 10400 }) } });
    await renderWithApp(<Together />, session);
    expect(await screen.findByText("We did it: 10.4 t CO₂ together")).toBeOnTheScreen();
    expect(screen.getByRole("header", { name: "A tonne together" })).toBeOnTheScreen();
    expect(screen.getByRole("progressbar").props).toMatchObject({ "aria-valuenow": 100 });
    expect(screen.queryByText(/days to go|Last day/)).toBeNull();
  });

  it("ended short: how far we got and thanks, no days left, no shame", async () => {
    const { session } = await signedIn({ "GET /v1/community/goal": { goal: goal({ state: "ended", progress: 8200 }) } });
    await renderWithApp(<Together />, session);
    expect(await screen.findByText("Together we saved 8.2 t CO₂")).toBeOnTheScreen();
    expect(screen.getByText("82% of our 10 t goal. Thank you, everyone who joined in.")).toBeOnTheScreen();
    expect(screen.getByRole("progressbar").props).toMatchObject({ "aria-valuenow": 82 });
    expect(screen.queryByText(/days to go|missed|failed|only/i)).toBeNull();
  });

  it("can't load: says so near where it would be, and retries", async () => {
    let fail = true;
    const { session } = await signedIn({ "GET /v1/community/goal": () => (fail ? apiError(503, "unavailable", "upstream down") : json(200, { goal: goal() })) });
    await renderWithApp(<Together />, session);
    expect(await screen.findByText(/We couldn't load the community goal/)).toBeOnTheScreen();
    expect(screen.queryByText(/upstream down/)).toBeNull();
    fail = false;
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("goal-in-progress")).toBeOnTheScreen();
  });
});
