// The moment after logging: not points, not a rank, but who else did the same today and what
// it adds up to together ("You and 213 others did this today. Together that's 3.1 t CO₂
// saved."). Every number comes from a field documented to include this log:
// - people = you + `others` (everyone but you, so it never depends on timing);
// - the shared impact is `together.impact` when `includes_this_log` is true, otherwise
//   `others_impact` plus your own day (`today`), and left out if neither is there, or if the
//   server doesn't show amounts yet (`amounts_shown`): with one other, it says when it will;
// - "your part" is `today` (your logs of this activity today, this one included).
// When the counters couldn't be loaded, it still says thank you warmly: the log has succeeded.
// It's the emotional peak, so it's the calmest, warmest screen: the band's green, the people front
// and centre, your own part small, and your sprout among the others. No points, no rank, no confetti.
import type { Schemas } from "@ecorise/api-client";
import { Band, Card, MeadowGround, meadowGround, sizes, Text } from "@ecorise/ui";
import { useState, type ReactNode, type Ref } from "react";
import { Platform, useWindowDimensions, View } from "react-native";
import type { FocusTarget } from "../components/focus";
import { useScreenActive } from "../components/useScreenActive";
import type { QueuedReason } from "../offline/logQueue";
import { useAddsToGoal } from "./GoalContribution";
import { formatCount, impactLines, MIN_PEOPLE, shownImpact, times, type Units } from "../format";

type Logged = Schemas["LoggedSubmission"];
type Impact = Partial<Record<string, number>>;

/** Everyone else's with yours, only for metrics theirs has: a missing one isn't shown, and yours alone isn't "together". */
function withMine(others: Record<string, number>, mine: Impact): Record<string, number> {
  return Object.fromEntries(Object.entries(others).map(([metric, value]) => [metric, value + (mine[metric] ?? 0)]));
}

export interface MomentWords {
  /** The whole sentence: `lead` then `rest`. */
  headline: string;
  /** Its first words, shown large: "You and 213 others". */
  lead: string;
  rest: string;
  /** Everyone who did it today, you included; null when unknown. */
  people: number | null;
  /** What it adds up to together, or when that will show; empty when there's nothing to say. */
  together: string[];
  yoursLabel: string;
  yours: string[];
}

function sentence(lead: string, rest: string): { headline: string; lead: string; rest: string } {
  return { headline: `${lead} ${rest}`, lead, rest };
}

/** What the moment says, as plain sentences. */
export function momentWords(logged: Logged, title: string, units: Units): MomentWords {
  const mine: Impact = logged.today?.impact ?? logged.impact ?? {};
  const myLogs = logged.today?.logs ?? 1;
  const yours = impactLines(mine, units);
  const yoursLabel = myLogs > 1 ? `Your part today (${times(myLogs)}):` : "Your part:";
  const counters = logged.together;
  const includes = counters?.includes_this_log === true;
  const others = counters ? (counters.others ?? (includes ? Math.max(counters.people - 1, 0) : null)) : null;
  if (!counters || others === null) {
    return {
      ...sentence("It's counted.", `Thank you for "${title}": it's part of everything people are doing today.`),
      people: null,
      together: [],
      yoursLabel,
      yours,
    };
  }
  if (others === 0) {
    return { ...sentence("You're the first", `to do "${title}" today. Others will join you.`), people: 1, together: [], yoursLabel, yours };
  }
  const shown = shownImpact(counters);
  const shared = shown && (includes ? shown : counters.others_impact ? withMine(counters.others_impact, mine) : null);
  const lines = shared ? impactLines(shared, units) : [];
  // Only while it's true (more than one other can be hidden too), and when there's something to add up.
  const soon = !shown && others + 1 < MIN_PEOPLE && yours.length > 0;
  return {
    ...sentence(`You and ${formatCount(others)} ${others === 1 ? "other" : "others"}`, `did "${title}" today.`),
    people: others + 1,
    // "joined in" stays together: no line with only "in.".
    together: soon ? ["We'll add it up once three of us have joined\u00A0in."] : lines.length > 0 ? [`Together that's ${lines[0] ?? ""}`, ...lines.slice(1)] : [],
    yoursLabel,
    yours,
  };
}

/** The moment's card: a line of thanks, its words, and the meadow with your sprout (or seed) in it. */
function MomentCard({ testID, thanks, mine, drop, alone = false, children }: { testID: string; thanks: string; mine: "sprout" | "seed"; drop: boolean; alone?: boolean; children: ReactNode }) {
  const wide = useWindowDimensions().width >= sizes.wide;
  const active = useScreenActive();
  const [tall, setTall] = useState(false);
  return (
    <Card testID={testID} padded={false}>
      <Band variant="strip" sky={!tall} foot={<MeadowGround wide={wide} mine={mine} neighbours={!alone} drop={drop} active={active} />}>
        {/* The band's own padding is 16 above and below. */}
        <View style={{ minHeight: meadowGround.words - 32 }} className="justify-center">
          <View
            className="items-center gap-4"
            onLayout={(event) => {
              setTall(event.nativeEvent.layout.height > meadowGround.skyWords);
            }}
          >
            <Text variant="label" tone="onBand" className="text-center font-semibold">
              {thanks}
            </Text>
            {children}
          </View>
        </View>
      </Band>
    </Card>
  );
}

export function TogetherMoment({
  logged,
  title,
  units,
  drop = false,
  headingRef,
}: {
  logged: Logged;
  title: string;
  units: Units;
  /** Your sprout is planted as you watch. */
  drop?: boolean;
  /** Focus moves here once it appears (web: tabIndex -1; native: screen reader focus). */
  headingRef?: Ref<FocusTarget>;
}) {
  const words = momentWords(logged, title, units);
  const toGoal = useAddsToGoal(logged.goal_contribution);
  return (
    <MomentCard testID="together-moment" thanks="Counted. Thank you." mine="sprout" drop={drop} alone={words.people === 1}>
      {/* One sentence, said once: the lead large, the rest under it. */}
      <View ref={headingRef} tabIndex={-1} accessible={Platform.OS !== "web"} testID="moment-heading" className="w-full items-center gap-1">
        <Text variant="title" tone="bandAccent" numeric className="text-center">
          {words.lead}
        </Text>
        <Text variant="subheading" tone="onBand" numberOfLines={6} className="text-center">
          {words.rest}
        </Text>
      </View>
      {words.together.length > 0 ? (
        <View className="items-center gap-1">
          {words.together.map((line) => (
            <Text key={line} variant="body" tone="onBand" numeric className="text-center">
              {line}
            </Text>
          ))}
        </View>
      ) : null}
      {words.yours.length > 0 ? (
        <Text variant="small" tone="onBand" numeric className="text-center">
          {`${words.yoursLabel} ${words.yours.join(" · ")}${toGoal ? ", added to our goal" : ""}`}
        </Text>
      ) : null}
    </MomentCard>
  );
}

/** What the moment says for a log saved to send later. */
export function queuedWords(reason: QueuedReason, title: string): { headline: string; detail: string } {
  return {
    headline: reason === "offline" ? "Saved, it'll be counted when you're back online." : "Saved, it'll be counted as soon as EcoRise can be reached.",
    detail: `"${title}" is waiting to send, under Log. You can cancel it there until it's sent.`,
  };
}

/** The moment for a log made offline: saved on this phone, a seed until it's sent. */
export function QueuedMoment({ reason, title, drop = false, headingRef }: { reason: QueuedReason; title: string; drop?: boolean; headingRef?: Ref<FocusTarget> }) {
  const words = queuedWords(reason, title);
  return (
    <MomentCard testID="queued-moment" thanks="Saved on this phone" mine="seed" drop={drop}>
      <View ref={headingRef} tabIndex={-1} accessible={Platform.OS !== "web"} testID="moment-heading">
        <Text variant="heading" tone="bandAccent" className="text-center">
          {words.headline}
        </Text>
      </View>
      <Text variant="body" tone="onBand" className="text-center">
        {words.detail}
      </Text>
    </MomentCard>
  );
}
