// One circle: what we did together and the meadow it grew, then the challenge, the weeks and who
// is here (docs/frontend-guidelines.md section 4). Only its members ever see it.
import { Button, Card, IconBadge, Notice, Screen, sizes, Text, useTheme } from "@ecorise/ui";
import { router, useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { RefreshControl, useWindowDimensions, View } from "react-native";
import { messageFor } from "../../../src/api/errors";
import { useCircle, useCircles } from "../../../src/api/circles";
import { BackButton } from "../../../src/components/BackButton";
import { OfflineNotice } from "../../../src/components/OfflineNotice";
import { useSheet } from "../../../src/components/useSheet";
import { ChallengeCard } from "../../../src/features/ChallengeCard";
import { CircleBand } from "../../../src/features/CircleBand";
import { CircleGone } from "../../../src/features/CircleGone";
import { InviteSheet } from "../../../src/features/InviteSheet";
import { PairNumbers } from "../../../src/features/PairNumbers";
import { people } from "../../../src/format";

export default function CirclePage() {
  const { id = "" } = useLocalSearchParams<{ id?: string }>();
  const query = useCircle(id);
  const listed = useCircles().data?.find((circle) => circle.id === id);
  const detail = query.data ?? undefined;
  // What the list already knows, until the circle itself answers (`null`: not available to me).
  const circle = query.data === undefined ? listed : query.data;
  // Going elsewhere (the browser's Back) closes it too, and with it goes the code.
  const invite = useSheet<true>();
  const { colors } = useTheme();
  const [refreshing, setRefreshing] = useState(false);
  const wide = useWindowDimensions().width >= sizes.wide;

  async function refresh() {
    setRefreshing(true);
    try {
      await query.refetch();
    } finally {
      setRefreshing(false);
    }
  }

  if (circle === null) {
    return (
      <Screen testID="circle" edges={["top", "left", "right"]}>
        <BackButton fallback="/circles" />
        <OfflineNotice />
        <CircleGone id={id} />
      </Screen>
    );
  }
  return (
    <Screen
      testID="circle"
      edges={wide ? ["top", "left", "right"] : ["left", "right"]}
      width="page"
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} tintColor={colors.accent} colors={[colors.accent]} />}
    >
      <CircleBand name={circle?.name} detail={detail} loading={!detail && !query.isError} />
      <OfflineNotice />
      {query.isError ? (
        <Notice
          tone={detail ? "warning" : "danger"}
          message={`We couldn't ${detail ? "refresh" : "load"} this circle. ${messageFor(query.error)}`}
          action={{ label: "Try again", loading: query.isFetching, onPress: () => void query.refetch() }}
        />
      ) : null}
      {circle ? (
        <>
          <Card>
            <View className="flex-row items-center gap-3">
              <IconBadge icon="people" tint="green" />
              <Text variant="subheading" numeric className="min-w-0 flex-1">
                {people(circle.member_count)}
              </Text>
            </View>
            <Button
              variant="secondary"
              label="See who's here"
              onPress={() => {
                router.push({ pathname: "/circles/[id]/people", params: { id: circle.id } });
              }}
            />
            {circle.my_role === "owner" ? (
              <>
                {circle.member_count === 1 ? <Text variant="body">Good things are better together. Invite someone.</Text> : null}
                <Button
                  label="Invite people"
                  onPress={() => {
                    invite.show(true);
                  }}
                />
              </>
            ) : null}
          </Card>
          {detail ? <ChallengeCard circle={detail} /> : null}
          {detail ? <PairNumbers circle={detail} /> : null}
        </>
      ) : null}
      {detail?.numbers.state === "shown" ? (
        <Text variant="small" tone="muted">
          Updated once a day. Today's logs join after midnight.
        </Text>
      ) : null}
      {circle && invite.open && circle.my_role === "owner" ? <InviteSheet circle={circle} onClose={invite.close} /> : null}
    </Screen>
  );
}
