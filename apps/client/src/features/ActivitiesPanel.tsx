// What people did over the period, per activity, most people first. Nobody is named: these
// are counts. Paged with "Show more"; titles come from the catalogue.
import type { Schemas } from "@ecorise/api-client";
import { Button, Card, LoadingRegion, Notice, Skeleton, Text, typeScale } from "@ecorise/ui";
import { View } from "react-native";
import { messageFor } from "../api/errors";
import { useActivity, useCommunityActivities } from "../api/queries";
import { impactLines, people, PERIOD_PHRASE, times, type Period, type Units } from "../format";

function ActivityRow({ item, units }: { item: Schemas["ActivityTogether"]; units: Units }) {
  const activity = useActivity(item.activity_id);
  const title = activity.isPending ? null : (activity.data?.title ?? "An activity that's no longer listed");
  const lines = impactLines(item.impact, units);
  return (
    <View testID="community-activity" className="gap-1 border-t border-border-subtle py-3">
      {title === null ? (
        <Skeleton height={typeScale.subheading.lineHeight} width="60%" />
      ) : (
        <Text variant="subheading">{title}</Text>
      )}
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
  const phrase = PERIOD_PHRASE[period];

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
          <Text variant="body">Nothing logged {phrase} yet. Be the first.</Text>
          {period !== "all" ? <Button variant="secondary" label="See all time" onPress={onSeeAllTime} /> : null}
        </View>
      );
    } else {
      content = (
        <View>
          {items.map((item) => (
            <ActivityRow key={item.activity_id} item={item} units={units} />
          ))}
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
