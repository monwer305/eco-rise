// The moment after logging: "Your part: …, added to our goal" when the log counts towards the
// goal on show (in progress, or just reached by it), with an amount that shows.
import type { Schemas } from "@ecorise/api-client";
import { screen, waitFor } from "@testing-library/react-native";
import { addsToGoal } from "../src/features/GoalContribution";
import { TogetherMoment } from "../src/features/TogetherMoment";
import { makeSession, memoryStore, mockGateway, profile, renderWithApp, tokens } from "./helpers";

type Goal = Schemas["CommunityGoal"];

function goal(extra: Partial<Goal> = {}): Goal {
  return { id: "g-1", title: "A tonne together", metric: "co2_kg", target: 10000, progress: 6400, progress_shown: true, starts_on: "2026-12-01", ends_on: "2026-12-31", state: "in_progress", ...extra };
}

const co2 = (amount: number) => ({ goal_id: "g-1", metric: "co2_kg" as const, amount });

describe("adds to the goal", () => {
  it("only an amount that shows, to the goal on show, in progress or just reached", () => {
    expect(addsToGoal(co2(2.1), goal())).toBe(true);
    expect(addsToGoal(co2(2.1), goal({ state: "reached" }))).toBe(true);
    expect(addsToGoal(co2(2.1), goal({ state: "ended" }))).toBe(false);
    expect(addsToGoal(co2(2.1), goal({ id: "g-other" }))).toBe(false);
    expect(addsToGoal(co2(2.1), null)).toBe(false);
    expect(addsToGoal(null, goal())).toBe(false);
    expect(addsToGoal(co2(0), goal())).toBe(false);
    expect(addsToGoal(co2(Number.NaN), goal())).toBe(false);
    expect(addsToGoal({ goal_id: "g-1", metric: "trees", amount: 0.9 }, goal({ metric: "trees" }))).toBe(false);
    expect(addsToGoal({ goal_id: "g-1", metric: "trees", amount: 1.5 }, goal({ metric: "trees" }))).toBe(true);
  });
});

describe("the moment after logging", () => {
  async function moment(goalOnShow: Goal | null, amount: number | null) {
    const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/users/me": profile, "GET /v1/community/goal": { goal: goalOnShow } });
    const session = makeSession(gateway, { store: memoryStore("refresh-1") });
    await session.restore();
    const logged = {
      id: "s-1",
      user_id: profile.id,
      activity_id: "a-bike",
      earned_points: 5,
      impact: { co2_kg: 2.1 },
      proof_url: null,
      notes: null,
      created_at: "2026-12-23T08:00:00Z",
      attributes: null,
      today: { day: "2026-12-23", logs: 1, impact: { co2_kg: 2.1 } },
      together: null,
      goal_contribution: amount === null ? null : co2(amount),
    } satisfies Schemas["LoggedSubmission"];
    const { queryClient } = await renderWithApp(<TogetherMoment logged={logged} title="Cycled instead of driving" units="metric" />, session);
    // The goal has loaded before anything is checked (the words wait for it).
    await waitFor(() => {
      expect(queryClient.getQueryState(["community", "goal"])?.status).toBe("success");
    });
  }

  it("says it in the 'Your part' line while the goal is in progress, and when this log reached it", async () => {
    await moment(goal(), 2.1);
    expect(await screen.findByText("Your part: 2.1 kg CO₂ saved, added to our goal")).toBeOnTheScreen();
    await screen.unmount();
    await moment(goal({ state: "reached", progress: 10400 }), 2.1);
    expect(await screen.findByText("Your part: 2.1 kg CO₂ saved, added to our goal")).toBeOnTheScreen();
  });

  it("says nothing more without a contribution, with 0 in its metric, or for another goal", async () => {
    for (const [onShow, amount] of [[goal(), null], [goal(), 0], [goal({ id: "g-other" }), 2.1], [null, 2.1]] as const) {
      await moment(onShow, amount);
      expect(await screen.findByText("Your part: 2.1 kg CO₂ saved")).toBeOnTheScreen();
      await screen.unmount();
    }
  });
});
