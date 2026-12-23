// Cheers for you (in Me): how many people cheered what you did, per day and activity, and the
// window's total. Counts only, never who. Nobody cheered yet: a warm line, never a nudge that
// shames.
import type { Schemas } from "@ecorise/api-client";
import { Button, Card, LoadingRegion, Notice, Skeleton, Text, typeScale } from "@ecorise/ui";
import { router } from "expo-router";
import { View } from "react-native";
import { messageFor } from "../api/errors";
import { useCheersReceived } from "../api/queries";
import { formatCount } from "../format";

const WINDOW_DAYS = 30;
const DAY_MS = 86_400_000;
// The device's way of writing dates (as in My impact); UTC because the API counts UTC days.
const weekday = new Intl.DateTimeFormat(undefined, { weekday: "long", timeZone: "UTC" });
const date = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", timeZone: "UTC" });

/** "today", "yesterday", "on Monday" (this week), "on 3 Dec" (UTC days, as the API counts). */
export function dayPhrase(day: string, now: Date = new Date()): string {
  const then = Date.parse(`${day}T00:00:00Z`);
  const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  const ago = Math.round((today - then) / DAY_MS);
  if (ago <= 0) return "today";
  if (ago === 1) return "yesterday";
  if (ago < 7) return `on ${weekday.format(then)}`;
  return `on ${date.format(then)}`;
}

function peopleWord(count: number): string {
  return count === 1 ? "1 person" : `${formatCount(count)} people`;
}

/** "12 people cheered your "Bike ride" on Monday". */
export function cheerLine(item: Schemas["CheersReceived"], now?: Date): string {
  const what = item.title === null ? "an activity that's no longer listed" : `your "${item.title}"`;
  return `${peopleWord(item.cheers)} cheered ${what} ${dayPhrase(item.day, now)}`;
}

/** "In the last 30 days, 31 cheers from 18 people". */
export function windowLine(page: Pick<Schemas["CheersReceivedPage"], "cheers" | "people" | "days">): string {
  const cheers = `${formatCount(page.cheers)} ${page.cheers === 1 ? "cheer" : "cheers"}`;
  return `In the last ${String(page.days)} days, ${cheers} from ${peopleWord(page.people)}`;
}

export function CheersReceived() {
  const query = useCheersReceived(WINDOW_DAYS);

  let body;
  if (query.isPending) {
    body = (
      <LoadingRegion label="Loading your cheers">
        <Skeleton height={typeScale.body.lineHeight} width="70%" />
        <Skeleton height={typeScale.body.lineHeight} width="55%" />
      </LoadingRegion>
    );
  } else if (query.isError && !query.data) {
    body = (
      <Notice
        tone="danger"
        message={`We couldn't load your cheers. ${messageFor(query.error)}`}
        action={{ label: "Try again", loading: query.isFetching, onPress: () => void query.refetch() }}
      />
    );
  } else {
    const first = query.data.pages[0];
    const items = query.data.pages.flatMap((page) => page.items);
    if (!first || items.length === 0) {
      body = (
        <View className="gap-3" testID="cheers-empty">
          <Text variant="body">
            No cheers in the last {String(WINDOW_DAYS)} days yet. When people cheer something you did, it shows up here.
          </Text>
          <Text variant="small" tone="muted">
            Cheers go to everyone who did the same thing that day, and you can send some too, from Together.
          </Text>
          <Button
            variant="secondary"
            label="See what people did today"
            onPress={() => {
              router.navigate("/together");
            }}
          />
        </View>
      );
    } else {
      body = (
        <View className="gap-3" testID="cheers-list">
          <Text variant="body" numeric>
            {windowLine(first)}.
          </Text>
          <View>
            {items.map((item) => (
              <Text key={`${item.day}-${item.activity_id}`} variant="small" numeric className="border-t border-border-subtle py-2">
                {cheerLine(item)}.
              </Text>
            ))}
          </View>
          {query.isFetchNextPageError ? <Notice tone="danger" message={`We couldn't load more. ${messageFor(query.error)}`} /> : null}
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
    <Card testID="cheers-received">
      <Text variant="heading">Cheers for you</Text>
      {body}
    </Card>
  );
}
