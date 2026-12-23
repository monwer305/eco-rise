// What people did over the period, per activity, most people first. Nobody is named: these
// are counts. Paged with "Show more"; each item says what the activity is (title is null when
// it's no longer listed).
import type { Schemas } from "@ecorise/api-client";
import { Button, Card, LoadingRegion, Notice, Skeleton, Text, typeScale } from "@ecorise/ui";
import { View } from "react-native";
import { messageFor } from "../api/errors";
import { useCommunityActivities } from "../api/queries";
import { impactLines, nothingYet, people, times, type Period, type Units } from "../format";

type Item = Schemas["CommunityActivity"];

/**
 * Activities that are no longer listed all look the same, so they're one line: their logs and
 * impact added up (not their people: one person may have done several of them).
 */
export function collapseUnlisted(items: readonly Item[]): (Item | { unlisted: true; logs: number; impact: Record<string, number> })[] {
  const rows: (Item | { unlisted: true; logs: number; impact: Record<string, number> })[] = [];
  let unlisted: { unlisted: true; logs: number; impact: Record<string, number> } | null = null;
  for (const item of items) {
    if (item.title !== null) {
      rows.push(item);
      continue;
    }
    if (!unlisted) {
      unlisted = { unlisted: true, logs: 0, impact: {} };
      rows.push(unlisted);
    }
    unlisted.logs += item.logs;
    for (const [metric, value] of Object.entries(item.impact)) unlisted.impact[metric] = (unlisted.impact[metric] ?? 0) + value;
  }
  return rows;
}

function UnlistedRow({ logs, impact, units }: { logs: number; impact: Record<string, number>; units: Units }) {
  const lines = impactLines(impact, units);
  return (
    <View testID="community-activity-unlisted" className="gap-1 border-t border-border-subtle py-3">
      <Text variant="subheading">Activities that are no longer listed</Text>
      <Text variant="small" tone="muted" numeric>
        Logged {times(logs)}
      </Text>
      {lines.length > 0 ? (
        <Text variant="small" numeric>
          {lines.join(" · ")}
        </Text>
      ) : null}
    </View>
  );
}

function ActivityRow({ item, units }: { item: Item; units: Units }) {
  const title = item.title ?? "An activity that's no longer listed";
  const lines = impactLines(item.impact, units);
  return (
    <View testID="community-activity" className="gap-1 border-t border-border-subtle py-3">
      <Text variant="subheading">{title}</Text>
      <Text variant="small" tone="muted" numeric>
        {people(item.people)}, {times(item.logs)}
      </Text>
      {lines.length > 0 ? (
        <Text variant="small" numeric>
          {lines.join(" · ")}
        </Text>
      ) : null}
    </View>
  );
}

export function ActivitiesPanel({ period, units, onSeeAllTime }: { period: Period; units: Units; onSeeAllTime: () => void }) {
  const query = useCommunityActivities(period);

  let content;
  if (query.isPending) {
    content = (
      <LoadingRegion label="Loading what people did">
        {[0, 1, 2].map((key) => (
          <View key={key} className="gap-2 py-3">
            <Skeleton height={typeScale.subheading.lineHeight} width="60%" />
            <Skeleton height={typeScale.small.lineHeight} width="40%" />
          </View>
        ))}
      </LoadingRegion>
    );
  } else if (query.isError && !query.data) {
    content = (
      <Notice
        tone="danger"
        message={`We couldn't load what people did. ${messageFor(query.error)}`}
        action={{
          label: "Try again",
          loading: query.isFetching,
          onPress: () => {
            void query.refetch();
          },
        }}
      />
    );
  } else {
    const items = query.data.pages.flatMap((page) => page.items);
    if (items.length === 0) {
      content = (
        <View testID="activities-empty" className="gap-3">
          <Text variant="body">{nothingYet("Nothing logged", period)}. Be the first.</Text>
          {period !== "all" ? <Button variant="secondary" label="See all time" onPress={onSeeAllTime} /> : null}
        </View>
      );
    } else {
      content = (
        <View>
          {collapseUnlisted(items).map((row) =>
            "unlisted" in row ? (
              <UnlistedRow key="unlisted" logs={row.logs} impact={row.impact} units={units} />
            ) : (
              <ActivityRow key={row.activity_id} item={row} units={units} />
            ),
          )}
          {query.isFetchNextPageError ? (
            <Notice tone="danger" message={`We couldn't load more. ${messageFor(query.error)}`} />
          ) : null}
          {query.hasNextPage ? (
            <Button
              variant="secondary"
              label="Show more"
              loading={query.isFetchingNextPage}
              onPress={() => {
                void query.fetchNextPage();
              }}
            />
          ) : null}
        </View>
      );
    }
  }

  return (
    <Card testID="activities">
      <Text variant="heading">What people did</Text>
      {content}
    </Card>
  );
}
