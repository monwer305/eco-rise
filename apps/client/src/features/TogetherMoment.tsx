// The moment after logging: not points, not a rank, but who else did the same today and what
// it adds up to together ("You and 214 others did this today. Together that's 3.1 t CO₂
// saved."). When the counters couldn't be loaded (the gateway's TOGETHER_TIMEOUT_SECONDS), it
// still says thank you warmly: the log itself has succeeded.
import type { Schemas } from "@ecorise/api-client";
import { Card, Tally, Text } from "@ecorise/ui";
import { useEffect } from "react";
import { AccessibilityInfo, Platform, View } from "react-native";
import { formatCount, impactLines, type Units } from "../format";

type Logged = Schemas["LoggedSubmission"];

/** What the moment says, as plain sentences (also announced to screen readers). */
export function momentWords(logged: Logged, title: string, units: Units): { headline: string; together: string[]; yours: string[] } {
  const yours = impactLines(logged.impact ?? {}, units);
  const counters = logged.together;
  if (!counters) {
    return { headline: `It's counted. Thank you for "${title}": it's part of everything people are doing today.`, together: [], yours };
  }
  const others = counters.others ?? Math.max(counters.people - 1, 0);
  const headline =
    others === 0
      ? `You're the first to do "${title}" today. Others will join you.`
      : `You and ${formatCount(others)} ${others === 1 ? "other" : "others"} did "${title}" today.`;
  const lines = impactLines(counters.impact, units);
  const together = others > 0 && lines.length > 0 ? [`Together that's ${lines[0] ?? ""}`, ...lines.slice(1)] : [];
  return { headline, together, yours };
}

export function TogetherMoment({ logged, title, units }: { logged: Logged; title: string; units: Units }) {
  const words = momentWords(logged, title, units);
  const counters = logged.together;
  const people = counters ? Math.max(counters.people, 1) : null;

  // iOS has no live regions: say it once when it appears (web and Android use the live region).
  useEffect(() => {
    if (Platform.OS === "ios") AccessibilityInfo.announceForAccessibility(words.headline);
  }, [words.headline]);

  return (
    <Card testID="together-moment" accessibilityLiveRegion="polite" className="gap-4">
      <Text variant="label" tone="accent">
        Counted. Thank you.
      </Text>
      {people !== null && people > 1 ? (
        <Tally value={people} format={formatCount} accessibilityLabel={`${formatCount(people)} people did this today, you included`} />
      ) : null}
      <Text variant="heading">{words.headline}</Text>
      {words.together.length > 0 ? (
        <View className="gap-1">
          {words.together.map((line) => (
            <Text key={line} variant="body" numeric>
              {line}
            </Text>
          ))}
        </View>
      ) : null}
      {words.yours.length > 0 ? (
        <Text variant="small" tone="muted" numeric>
          Your part: {words.yours.join(" · ")}
        </Text>
      ) : null}
    </Card>
  );
}
