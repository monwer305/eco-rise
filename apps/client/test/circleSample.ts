// A circle for tests, seen on Friday 25 December 2026: the numbers and a challenge half way.
import type { Challenge } from "../src/features/challengeWords";
import type { CircleDetail } from "../src/features/circleWords";

export const TODAY = "2026-12-25"; // a Friday
const RIDES = { one: "bike ride", many: "bike rides" };
export const week = (logs: number, counted_from: string | null = null) => ({ starts_on: "2026-12-21", ends_on: "2026-12-27", counted_from, logs });
export const shown: CircleDetail["numbers"] = { state: "shown", first_shown_on: null, updated_on: TODAY, this_week: week(14), last_week: week(31) };
export const none = { first_shown_on: null, updated_on: null, this_week: null, last_week: null };
const running: Challenge = {
  ...{ id: "ch1", activity_id: "a1", activity_title: "Cycle instead of driving", activity_noun: RIDES, target: 100, impact: {}, reached: false },
  ...{ starts_on: "2026-12-14", ends_on: "2027-01-03", state: "running", counted_from: null, logs: 38 },
};
export const circle = (change: Partial<CircleDetail> = {}, challenge: Partial<Challenge> | null = {}): CircleDetail => ({
  ...{ id: "c1", name: "The Okafor family", time_zone: "UTC", created_at: "2026-12-01T10:00:00Z", member_count: 6, my_role: "owner", my_member_id: "m1" },
  ...{ invite_expires_at: null, show_pair_totals: false, numbers: shown, previous_challenge: null },
  challenge: challenge && { ...running, ...challenge },
  ...change,
});
