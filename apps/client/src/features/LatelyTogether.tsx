// "Lately, together": on Together, under the goal, groups of people who did one activity in
// the last hour or earlier today. Only a count, never who, in the API's order (never by count),
// with no rank and no score look; a row only moves to answer a press or a pointer. Always today,
// whatever the period switch says. Refreshes when the screen comes back into focus and on pull-to-refresh, never by polling.
import type { Schemas } from "@ecorise/api-client";
import { Button, Card, CategoryBadge, Icon, LoadingRegion, motion, Skeleton, Text, typeScale, useFeedback, useFocusRing, useTheme, type Feedback } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useRef } from "react";
import { Animated, Pressable, View } from "react-native";
import { queryKeys, RECENT_FRESH_MS, useCommunityRecent } from "../api/queries";
import { people } from "../format";

type Group = Schemas["RecentGroup"];

const WHEN: Record<Group["window"], string> = { last_hour: "in the last hour", earlier: "earlier today" };

/** What a row says: the title (or "Something green"), and who and when, visible and spoken. */
export function recentWords(group: Pick<Group, "people" | "window" | "title">): { title: string; detail: string; label: string } {
  const title = group.title ?? "Something green";
  const when = WHEN[group.window];
  const who = people(Number.isFinite(group.people) && group.people > 0 ? group.people : 0);
  return { title, detail: `${who} · ${when}`, label: `${title}: ${who}, ${when}` };
}

const MAX_ROWS = 5;

/**
 * The rows to show, in the API's order: activities no longer listed (no title) are left out, as
 * the gateway may not filter them (ADR 0011). When none has a title (names unavailable, or all
 * retired) they stay as "Something green": people did take part, so the card mustn't say it's quiet.
 */
export function recentRows(groups: readonly Group[]): Group[] {
  const listed = groups.filter((group) => group.title !== null);
  return (listed.length > 0 ? listed : groups).slice(0, MAX_ROWS);
}

function RowBody({ group, badgeStyle }: { group: Group; badgeStyle?: Feedback["badgeStyle"] }) {
  const words = recentWords(group);
  return (
    <>
      <Animated.View style={badgeStyle}>
        <CategoryBadge category={group.category ?? ""} size={36} />
      </Animated.View>
      <View className="min-w-0 flex-1 gap-1">
        <Text variant="body" className="font-medium">
          {words.title}
        </Text>
        <Text variant="small" tone="muted" numeric>
          {words.detail}
        </Text>
      </View>
    </>
  );
}

function RecentRow({ group, first }: { group: Group; first: boolean }) {
  const ring = useFocusRing();
  const feedback = useFeedback({ press: motion.rowPressScale });
  const { colors } = useTheme();
  const words = recentWords(group);
  const separator = first ? "" : "border-t border-border-subtle";
  // Without a catalogue entry there's nothing to open: just the words.
  if (group.title === null) {
    return (
      <View testID="recent-row" role="listitem" accessible accessibilityLabel={words.label} className={`min-h-touch flex-row items-center gap-3 py-3 ${separator}`}>
        <RowBody group={group} />
      </View>
    );
  }
  return (
    <View role="listitem" className={separator}>
      {/* -mx-3 undoes the ring (4 px) and the row's padding (8 px): the pressed wash reaches past the content, not the card's edge. */}
      <View {...feedback.hoverProps} className={`-mx-3 rounded-md ${ring.ringClass}`}>
        <Animated.View style={feedback.style}>
          <Pressable
            testID="recent-row"
            accessibilityRole="link"
            accessibilityLabel={words.label}
            accessibilityHint="Opens the form to log it"
            onFocus={ring.onFocus}
            onBlur={ring.onBlur}
            onPress={() => {
              router.push({ pathname: "/log/[id]", params: { id: group.activity_id } });
            }}
            {...feedback.pressProps}
            className={`min-h-touch flex-row items-center gap-3 rounded-md px-2 py-3 active:bg-surface-sunken ${feedback.hovered ? "bg-accent-soft" : ""}`}
          >
            <RowBody group={group} badgeStyle={feedback.badgeStyle} />
            <Animated.View style={feedback.chevronStyle}>
              <Icon name="chevron" size={16} color={feedback.hovered ? colors.accent : colors.textMuted} />
            </Animated.View>
          </Pressable>
        </Animated.View>
      </View>
    </View>
  );
}

export function LatelyTogether({ wide }: { wide: boolean }) {
  const query = useCommunityRecent();
  const { refetch } = query;
  const queryClient = useQueryClient();
  // Coming back to the screen refreshes it once it's stale (older than its 30 s), like the
  // gateway's cache; the first focus is the mount's own fetch.
  const focused = useRef(false);
  useFocusEffect(
    useCallback(() => {
      // (Checked by time now: the `stale` filter reads the observer's flag, which lags behind.)
      if (focused.current) void queryClient.refetchQueries({ queryKey: queryKeys.recent, predicate: (cached) => cached.isStaleByTime(RECENT_FRESH_MS) });
      focused.current = true;
    }, [queryClient]),
  );

  let content;
  if (query.isPending) {
    content = (
      <LoadingRegion label="Loading what people are doing lately">
        {[0, 1, 2].map((key) => (
          <View key={key} className="flex-row gap-3 py-3">
            <Skeleton width={36} height={36} rounded="md" />
            <View className="min-w-0 flex-1 gap-1">
              <Skeleton height={typeScale.body.lineHeight} width="70%" />
              <Skeleton height={typeScale.small.lineHeight} width="35%" />
            </View>
          </View>
        ))}
      </LoadingRegion>
    );
  } else if (query.data === undefined) {
    // An error with nothing to show; with older rows, they stay and the next focus retries.
    content = (
      <View testID="recent-error" className="flex-row flex-wrap items-center gap-x-2">
        <Text variant="small">Couldn't load this just now.</Text>
        <Button
          inline
          variant="quiet"
          label="Try again"
          loading={query.isFetching}
          onPress={() => {
            void refetch();
          }}
        />
      </View>
    );
  } else if (query.data.items.length === 0) {
    content = (
      <View testID="recent-empty" className="gap-3">
        <Text variant="body">It's quiet right now. Log something and be part of today.</Text>
        <Button
          variant="secondary"
          label="Log something good"
          block={!wide}
          onPress={() => {
            router.navigate("/log");
          }}
        />
      </View>
    );
  } else {
    content = (
      <View role="list">
        {recentRows(query.data.items).map((group, index) => (
          <RecentRow key={`${group.window}-${group.activity_id}`} group={group} first={index === 0} />
        ))}
      </View>
    );
  }

  return (
    <Card testID="recent">
      <View className="gap-1">
        <Text variant="heading">Lately, together</Text>
        <Text variant="small" tone="muted">
          What people are doing today. Nobody is named.
        </Text>
      </View>
      {content}
    </Card>
  );
}
