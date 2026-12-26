// The community goal: one shared target, everyone's logs adding up to it, nobody named and no
// "your share". On Together, a card under the band (on wide screens, above the impact tiles): in
// progress (one bar, what we did first, then the goal and the days left in gentle words, no
// countdown), reached (warm: "We did it"), or ended short of it (what we did, never shame).
// While `progress_shown` isn't true, `progress` is a stand-in: no bar and no amount of ours.
import type { Schemas } from "@ecorise/api-client";
import { Band, Card, Notice, ProgressBar, progressPercent, Text } from "@ecorise/ui";
import { View } from "react-native";
import { messageFor } from "../api/errors";
import { useCommunityGoal } from "../api/queries";
import { useScreenActive } from "../components/useScreenActive";
import { formatCount, goalAmount, hasImpact, type Units } from "../format";

type Goal = Schemas["CommunityGoal"];

const DAY_MS = 24 * 60 * 60 * 1000;

/** A `YYYY-MM-DD` day as days since 1970 (UTC), or null when it isn't one. */
function dayNumber(day: string): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!match) return null;
  const time = Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return Number.isFinite(time) ? Math.round(time / DAY_MS) : null;
}

/**
 * The days left, gently, counted in UTC days like the API ("12 days to go", "Ends tomorrow",
 * "Last day"); before the start, when it starts. Null when the dates make no sense or it's over.
 */
export function daysLeftWords(startsOn: string, endsOn: string, now: Date = new Date()): string | null {
  const start = dayNumber(startsOn);
  const end = dayNumber(endsOn);
  const nowTime = now.getTime();
  if (start === null || end === null || end < start || !Number.isFinite(nowTime)) return null;
  const today = Math.floor(nowTime / DAY_MS);
  if (today < start) return start - today === 1 ? "Starts tomorrow" : `Starts in ${formatCount(start - today)} days`;
  const left = end - today;
  if (left < 0) return null;
  if (left === 0) return "Last day";
  if (left === 1) return "Ends tomorrow";
  return `${formatCount(left + 1)} days to go`;
}

/** How far along, 0 to 1 (a target that isn't above 0 counts as nothing to measure against). */
function share(goal: Goal): number {
  return Number.isFinite(goal.target) && goal.target > 0 ? goal.progress / goal.target : 0;
}

const THANKS = "Thank you, everyone who joined in.";

export interface GoalWords {
  /** The bar's value in words: "6.4 of 10 t CO₂", "42 kg of 10 t CO₂". Null: the progress isn't shown, so no bar. */
  valueText: string | null;
  /** What we did, first and large: "6.4 t CO₂ saved together", "We did it: …", "Together we saved …". */
  lead: string;
  /** Under it, small: "of our 10 t goal" (the card adds the days left), or how far and thanks. */
  detail: string;
}

/** What the card says, as plain sentences. Never a share of anyone's, never shame. */
export function goalWords(goal: Goal, units: Units): GoalWords {
  const target = goalAmount(goal.metric, goal.target, units);
  const ourGoal = `our ${target.amount} ${target.short} goal`;
  if (goal.progress_shown !== true) {
    if (goal.state === "reached") return { valueText: null, lead: `We did it: we reached ${ourGoal}`, detail: THANKS };
    if (goal.state === "ended") return { valueText: null, lead: "This goal has ended", detail: THANKS };
    return { valueText: null, lead: `Our goal: ${target.amount} ${target.unit}`, detail: "The total shows once three people have added to it." };
  }
  const progress = goalAmount(goal.metric, goal.progress, units, goal.target);
  const total = goalAmount(goal.metric, goal.progress, units);
  const inItsUnit = progress.short === target.short ? progress.amount : `${progress.amount} ${progress.short}`;
  const valueText = `${inItsUnit} of ${target.amount} ${target.unit}`;
  if (goal.state === "reached") return { valueText, lead: `We did it: ${total.amount} ${total.unit} together`, detail: THANKS };
  if (goal.state === "ended") {
    // With nothing to show, just thanks; otherwise how far, never 100% (it fell short).
    if (!hasImpact(goal.metric, goal.progress)) return { valueText, lead: "This goal has ended", detail: THANKS };
    const percent = Math.min(progressPercent(share(goal)), 99);
    const part = percent === 0 && share(goal) > 0 ? "Less than 1%" : `${String(percent)}%`;
    return { valueText, lead: `Together we ${total.done} ${total.amount} ${total.unit}`, detail: `${part} of ${ourGoal}. ${THANKS}` };
  }
  const lead = `${progress.amount} ${progress.unit} ${progress.done} together`;
  return { valueText, lead: lead.charAt(0).toUpperCase() + lead.slice(1), detail: `of ${ourGoal}` };
}

function GoalBar({ goal, valueText }: { goal: Goal; valueText: string | null }) {
  const active = useScreenActive();
  if (valueText === null) return null;
  return <ProgressBar arrives active={active} testID="goal-bar" value={share(goal)} accessibilityLabel={`Progress towards ${goal.title}`} valueText={valueText} />;
}

/** On Together, under the band; nothing at all when there's no goal. */
export function GoalCard({ units }: { units: Units }) {
  const query = useCommunityGoal();
  // Most of the time there may be no goal: no placeholder while it loads, so nothing jumps away.
  if (query.isPending) return null;
  if (query.isError && query.data === undefined) {
    return (
      <Notice
        testID="goal-error"
        tone="warning"
        message={`We couldn't load the community goal. ${messageFor(query.error)}`}
        action={{
          label: "Try again",
          loading: query.isFetching,
          onPress: () => {
            void query.refetch();
          },
        }}
      />
    );
  }
  const goal = query.data;
  if (!goal) return null;
  const words = goalWords(goal, units);
  if (goal.state === "reached") {
    return (
      <Card testID="goal-reached" padded={false}>
        <Band variant="strip">
          <View className="gap-1">
            <Text variant="caption" tone="onBand" className="font-semibold">
              Our goal together
            </Text>
            <Text variant="subheading" tone="onBand" accessibilityRole="header">
              {goal.title}
            </Text>
          </View>
          <Text variant="heading" tone="onBand" numeric>
            {words.lead}
          </Text>
        </Band>
        <View className="gap-3 p-5">
          <GoalBar goal={goal} valueText={words.valueText} />
          <Text variant="body">{words.detail}</Text>
        </View>
      </Card>
    );
  }
  const daysLeft = goal.state === "in_progress" ? daysLeftWords(goal.starts_on, goal.ends_on) : null;
  return (
    <Card testID={goal.state === "ended" ? "goal-ended" : "goal-in-progress"}>
      <View className="gap-1">
        <Text variant="caption" tone="muted" className="font-semibold">
          {goal.state === "ended" ? "Our goal has ended" : "Our goal together"}
        </Text>
        <Text variant="subheading" accessibilityRole="header">
          {goal.title}
        </Text>
      </View>
      <GoalBar goal={goal} valueText={words.valueText} />
      <View className="gap-1">
        <Text variant="subheading" tone="accent" numeric>
          {words.lead}
        </Text>
        <Text variant="small" tone="muted" numeric>
          {/* The longer words wrap on phones: never a line that starts with the dot. */}
          {daysLeft ? `${words.detail}${words.valueText === null ? "\u00A0" : " "}· ${daysLeft}` : words.detail}
        </Text>
      </View>
    </Card>
  );
}
