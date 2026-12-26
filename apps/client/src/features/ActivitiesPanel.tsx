// What people did over the period, per activity, most people first. Nobody is named: these
// are counts. Paged with "Show more"; each item says what the activity is (title is null when
// it's no longer listed). Today, each one can be cheered: a cheer goes to everyone who did it,
// never to one person.
import type { Schemas } from "@ecorise/api-client";
import { Button, Card, CategoryBadge, IconBadge, LoadingRegion, Notice, Skeleton, Text, typeScale } from "@ecorise/ui";
import { View } from "react-native";
import { AppError, messageFor } from "../api/errors";
import { useCheer, useCommunityActivities } from "../api/queries";
import { formatCount, impactLines, nothingYet, people, shownImpact, times, type Period, type Units } from "../format";
import { cheerHaptic } from "./haptics";

type Item = Schemas["CommunityActivity"];
interface Unlisted {
  unlisted: true;
  amounts: { logs: number; impact: Record<string, number> } | null;
}

/**
 * Activities that are no longer listed all look the same, so they're one line: their logs and
 * impact added up (not their people: one person may have done several of them). Null amounts: one
 * of them isn't shown, so there's no sum.
 */
export function collapseUnlisted(items: readonly Item[]): (Item | Unlisted)[] {
  const rows: (Item | Unlisted)[] = [];
  let unlisted: Unlisted | null = null;
  for (const item of items) {
    if (item.title !== null) {
      rows.push(item);
      continue;
    }
    if (!unlisted) {
      unlisted = { unlisted: true, amounts: { logs: 0, impact: {} } };
      rows.push(unlisted);
    }
    const impact = shownImpact(item);
    if (!impact || !unlisted.amounts) {
      unlisted.amounts = null;
      continue;
    }
    unlisted.amounts.logs += item.logs;
    const sum = unlisted.amounts.impact;
    for (const [metric, value] of Object.entries(impact)) sum[metric] = (sum[metric] ?? 0) + value;
  }
  return rows;
}

function UnlistedRow({ amounts, units }: { amounts: Unlisted["amounts"]; units: Units }) {
  const lines = amounts ? impactLines(amounts.impact, units) : [];
  return (
    <View testID="community-activity-unlisted" className="flex-row gap-3 border-t border-border-subtle py-4">
      <IconBadge icon="sprout" tint="neutral" />
      <View className="min-w-0 flex-1 gap-1">
        <Text variant="subheading">Activities that are no longer listed</Text>
        <Text variant="small" tone="muted" numeric>
          {amounts ? `Logged ${times(amounts.logs)}` : "Still part of what people did."}
        </Text>
        {lines.length > 0 ? (
          <Text variant="small" numeric>
            {lines.join(" · ")}
          </Text>
        ) : null}
      </View>
    </View>
  );
}

/**
 * Who a cheer goes to, said as a group, never a person: everyone else who did it today
 * (`others`, filled when signed in). Without `others` (no token), simply everyone, with no
 * number that could wrongly include you. Null when there's nobody else to cheer.
 */
export function cheerWho(item: Pick<Item, "people" | "others">): string | null {
  if (item.others === null) return item.people > 0 ? "everyone" : null;
  const others = item.others;
  if (others <= 0) return null;
  if (others < item.people) return others === 1 ? "the 1 other person" : `the ${formatCount(others)} other people`;
  return others === 1 ? "the 1 person" : `the ${formatCount(others)} people`;
}

function cheerProblem(error: unknown): string {
  if (error instanceof AppError && error.code === "nothing_to_cheer") return "Nobody has logged this today any more, so there's no one to cheer.";
  return `That cheer didn't go through, so nothing changed. ${messageFor(error)}`;
}

/**
 * A toggle: cheer everyone who did it today, or take the cheer back. The label stays the same
 * either way (screen readers hear "pressed"); the look and the line under it show the state.
 * Once cheered it stays, even if nobody else is left to cheer, so the cheer can be taken back.
 */
function CheerButton({ item, title }: { item: Item; title: string }) {
  const cheer = useCheer();
  const cheered = item.cheered === true;
  const who = cheerWho(item);
  if (who === null && !cheered) return null;
  const label = who === null ? "Take back your cheer" : `Cheer ${who}`;
  return (
    <View className="gap-2 pt-1">
      <Button
        variant={cheered ? "primary" : "secondary"}
        label={cheered ? `✓ ${label}` : label}
        accessibilityLabel={who === null ? `Take back your cheer for "${title}"` : `Cheer ${who} who did "${title}" today`}
        testID="cheer"
        pressed={cheered}
        disabled={cheer.isPending}
        onPress={() => {
          if (cheer.isPending) return;
          if (!cheered) cheerHaptic();
          cheer.mutate({ activityId: item.activity_id, cheer: !cheered });
        }}
      />
      {cheered && !cheer.isError ? (
        <Text variant="small" tone="muted">
          You cheered them. They'll see how many people cheered, never who. Tap again to take it back.
        </Text>
      ) : null}
      {cheer.isError ? <Notice tone="danger" message={cheerProblem(cheer.error)} /> : null}
    </View>
  );
}

function ActivityRow({ item, units, canCheer }: { item: Item; units: Units; canCheer: boolean }) {
  const title = item.title ?? "An activity that's no longer listed";
  const impact = shownImpact(item);
  const lines = impact ? impactLines(impact, units) : [];
  return (
    <View testID="community-activity" className="flex-row gap-3 border-t border-border-subtle py-4">
      <CategoryBadge category={item.category ?? ""} />
      <View className="min-w-0 flex-1 gap-1">
        <Text variant="subheading">{title}</Text>
        <Text variant="small" tone="muted" numeric>
          {people(item.people)}
          {impact ? `, ${times(item.logs)}` : ""}
          {item.cheers > 0 ? `, ${formatCount(item.cheers)} ${item.cheers === 1 ? "cheer" : "cheers"}` : ""}
        </Text>
        {lines.length > 0 ? (
          <Text variant="small" numeric>
            {lines.join(" · ")}
          </Text>
        ) : null}
        {canCheer && item.title !== null ? <CheerButton item={item} title={title} /> : null}
      </View>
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
              <UnlistedRow key="unlisted" amounts={row.amounts} units={units} />
            ) : (
              <ActivityRow key={row.activity_id} item={row} units={units} canCheer={period === "today"} />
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
