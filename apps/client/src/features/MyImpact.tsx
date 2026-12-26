// My impact (in Me): what my logs add up to in real units, my part of what everyone has done
// together, and my latest logs. Never a rank. Someone who hasn't logged yet is invited to.
import { Button, Card, LoadingRegion, Notice, Skeleton, Tally, Text, typeScale } from "@ecorise/ui";
import { router } from "expo-router";
import { View } from "react-native";
import { messageFor } from "../api/errors";
import { useCatalogue, useCommunityImpact, useMyLogs, useMyStats } from "../api/queries";
import { formatCount, formatImpact, hasImpact, IMPACT_METRICS, impactLines, shownImpact, times, type ImpactMetric, type Units } from "../format";

/** "2%", "less than 1%", or null when there's no shared number to compare with. */
export function shareOf(mine: number, everyone: number): string | null {
  if (!(everyone > 0) || !(mine > 0)) return null;
  const percent = Math.min((mine / everyone) * 100, 100);
  if (percent < 1) return "less than 1%";
  return `${String(Math.round(percent))}%`;
}

/** "That's 2% of the 3.4 t CO₂ saved by everyone together." for the first metric both have. */
export function shareLine(mine: Partial<Record<string, number>>, everyone: Partial<Record<string, number>>, units: Units): string | null {
  const metric = IMPACT_METRICS.find((candidate: ImpactMetric) => hasImpact(candidate, mine[candidate]) && hasImpact(candidate, everyone[candidate]));
  if (!metric) return null;
  const share = shareOf(mine[metric] ?? 0, everyone[metric] ?? 0);
  if (!share) return null;
  return `That's ${share} of the ${formatImpact(metric, everyone[metric] ?? 0, units)} by everyone together.`;
}

/** "1 log", "12 logs"; the count-up passes in-between values, so the plural follows what's shown. */
export function logsLabel(value: number): string {
  const shown = formatCount(value);
  return `${shown} ${shown === "1" ? "log" : "logs"}`;
}

const dateFormat = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" });

function RecentLogs({ units }: { units: Units }) {
  const logs = useMyLogs(5);
  const catalogue = useCatalogue();
  if (logs.isPending) {
    return (
      <LoadingRegion label="Loading your latest logs">
        <Skeleton height={typeScale.body.lineHeight} width="70%" />
        <Skeleton height={typeScale.body.lineHeight} width="55%" />
      </LoadingRegion>
    );
  }
  if (logs.isError && !logs.data) {
    return (
      <Notice
        tone="danger"
        message={`We couldn't load your latest logs. ${messageFor(logs.error)}`}
        action={{ label: "Try again", loading: logs.isFetching, onPress: () => void logs.refetch() }}
      />
    );
  }
  if (logs.data.items.length === 0) return null;
  const titles = new Map((catalogue.data?.items ?? []).map((activity) => [activity.id, activity.title]));
  return (
    <View className="gap-2" testID="my-logs">
      <Text variant="subheading">Latest</Text>
      {logs.data.items.map((item) => {
        const title = titles.get(item.activity_id) ?? (catalogue.isPending ? "…" : "An activity that's no longer listed");
        const impact = impactLines(item.impact ?? {}, units);
        return (
          <View key={item.id} className="gap-0.5 border-t border-border-subtle pt-2">
            <View className="flex-row justify-between gap-3">
              <Text variant="body" className="min-w-0 flex-1">
                {title}
              </Text>
              <Text variant="small" tone="muted" numeric>
                {dateFormat.format(new Date(item.created_at))}
              </Text>
            </View>
            {impact.length > 0 ? (
              <Text variant="small" tone="muted" numeric>
                {impact.join(" · ")}
              </Text>
            ) : null}
          </View>
        );
      })}
    </View>
  );
}

export function MyImpact({ units }: { units: Units }) {
  const stats = useMyStats();
  const everyone = useCommunityImpact("all");

  let body;
  if (stats.isPending) {
    body = (
      <LoadingRegion label="Loading your impact">
        <Skeleton height={typeScale.display.lineHeight} width="40%" />
        <Skeleton height={typeScale.body.lineHeight * 2} />
      </LoadingRegion>
    );
  } else if (stats.isError && !stats.data) {
    body = (
      <Notice
        tone="danger"
        message={`We couldn't load your impact. ${messageFor(stats.error)}`}
        action={{ label: "Try again", loading: stats.isFetching, onPress: () => void stats.refetch() }}
      />
    );
  } else if (stats.data.total_logs === 0) {
    body = (
      <View className="gap-3" testID="my-impact-empty">
        <Text variant="body">Nothing logged yet. Your first log joins everyone's count.</Text>
        <Button label="Log something" onPress={() => { router.navigate("/log"); }} />
      </View>
    );
  } else {
    const lines = impactLines(stats.data.impact, units);
    const all = shownImpact(everyone.data);
    const share = all ? shareLine(stats.data.impact, all, units) : null;
    body = (
      <View className="gap-3" testID="my-impact-numbers">
        <Tally
          value={stats.data.total_logs}
          size="title"
          format={logsLabel}
          accessibilityLabel={`You've logged ${times(stats.data.total_logs)}`}
        />
        {lines.length > 0 ? (
          <View className="gap-1" testID="my-impact-totals">
            {lines.map((line) => (
              <Text key={line} variant="body" numeric>
                {line}
              </Text>
            ))}
          </View>
        ) : (
          <Text variant="body">Every one is counted with everyone else's.</Text>
        )}
        {share ? (
          <Text variant="small" tone="muted" numeric>
            {share}
          </Text>
        ) : null}
        <RecentLogs units={units} />
      </View>
    );
  }

  return (
    <Card testID="my-impact">
      <Text variant="heading">Your part</Text>
      {body}
    </Card>
  );
}
