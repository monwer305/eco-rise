// One circle: what we did together and the meadow it grew, then the challenge, the weeks and who
// is here (docs/frontend-guidelines.md section 4). Only its members ever see it.
import { Notice, Screen, sizes, Skeleton, Text, typeScale, useTheme } from "@ecorise/ui";
import { useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { RefreshControl, useWindowDimensions, View } from "react-native";
import { messageFor } from "../../../src/api/errors";
import { useCircle, useCircles } from "../../../src/api/circles";
import { BackButton } from "../../../src/components/BackButton";
import { OfflineNotice } from "../../../src/components/OfflineNotice";
import { useSheet } from "../../../src/components/useSheet";
import { ChallengeCard } from "../../../src/features/ChallengeCard";
import { CircleBand } from "../../../src/features/CircleBand";
import { PeopleCard, WeeksCard } from "../../../src/features/CircleCards";
import { CircleGone } from "../../../src/features/CircleGone";
import { heroWords, weekRows } from "../../../src/features/circleWords";
import { InviteSheet } from "../../../src/features/InviteSheet";
import { PairNumbers } from "../../../src/features/PairNumbers";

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
  const challenge = detail && (detail.challenge || detail.my_role === "owner") ? <ChallengeCard circle={detail} /> : null;
  const weeks = detail && weekRows(detail).length > 0 ? <WeeksCard circle={detail} /> : null;
  const loading = !detail && !query.isError;
  const first = loading ? <Skeleton height={typeScale.subheading.lineHeight * 7} rounded="md" /> : (challenge ?? weeks);
  return (
    <Screen
      testID="circle"
      edges={wide ? ["top", "left", "right"] : ["left", "right"]}
      width="page"
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} tintColor={colors.accent} colors={[colors.accent]} />}
    >
      <CircleBand name={circle?.name} detail={detail} loading={loading} />
      <OfflineNotice />
      {query.isError ? (
        <Notice
          tone={detail ? "warning" : "danger"}
          message={`We couldn't ${detail ? "refresh" : "load"} this circle. ${messageFor(query.error)}`}
          action={{ label: "Try again", loading: query.isFetching, onPress: () => void query.refetch() }}
        />
      ) : null}
      {circle ? (
        <View className={wide ? "flex-row items-start gap-8" : "gap-6"}>
          {first ? <View className={wide ? "min-w-0 flex-1" : ""}>{first}</View> : null}
          <View key="rest" className={wide ? "min-w-0 flex-1 gap-6" : "gap-6"}>
            {challenge ? weeks : null}
            {detail ? <PairNumbers circle={detail} /> : null}
            <PeopleCard
              circle={circle}
              starting={detail?.numbers.state === "starting"}
              onInvite={() => {
                invite.show(true);
              }}
            />
          </View>
        </View>
      ) : null}
      {detail?.numbers.state === "shown" ? (
        <Text variant="small" tone="muted">
          {heroWords(detail)?.saysWhen ? "Updated once a day." : "Updated once a day. Today's logs join after midnight."}
        </Text>
      ) : null}
      {circle && invite.open && circle.my_role === "owner" ? <InviteSheet circle={circle} onClose={invite.close} /> : null}
    </Screen>
  );
}
