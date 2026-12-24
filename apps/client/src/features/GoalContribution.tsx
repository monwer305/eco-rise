// The moment after logging says when the log counts towards the community goal, in the "Your
// part" line ("Your part: 2.1 kg CO₂ saved, added to our goal"): only when it added an amount
// that shows (trees whole, nothing under one tree) to the goal on show, in progress or just
// reached by it. The contribution has no state, so the goal on show says it. Never a share.
import type { Schemas } from "@ecorise/api-client";
import { useCommunityGoal } from "../api/queries";
import { hasImpact } from "../format";

type Contribution = Schemas["GoalContribution"];
type Goal = Schemas["CommunityGoal"];

export function addsToGoal(contribution: Contribution | null | undefined, goal: Goal | null | undefined): boolean {
  if (!contribution || goal?.id !== contribution.goal_id || goal.state === "ended") return false;
  return hasImpact(contribution.metric, contribution.amount);
}

/** `addsToGoal` against the goal on show (false until it has loaded). */
export function useAddsToGoal(contribution: Contribution | null | undefined): boolean {
  return addsToGoal(contribution, useCommunityGoal().data);
}
