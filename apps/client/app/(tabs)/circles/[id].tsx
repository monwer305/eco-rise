// Temporary: a plain page (name and people) until the owner has picked the circle screen's look.
import { Button, Card, IconBadge, LoadingRegion, Notice, Screen, Skeleton, Text, typeScale } from "@ecorise/ui";
import { router, useFocusEffect, useLocalSearchParams } from "expo-router";
import { useCallback, useState } from "react";
import { View } from "react-native";
import { messageFor } from "../../../src/api/errors";
import { useCircle, useCircles } from "../../../src/api/circles";
import { BackButton } from "../../../src/components/BackButton";
import { OfflineNotice } from "../../../src/components/OfflineNotice";
import { ChallengeCard } from "../../../src/features/ChallengeCard";
import { CircleGone } from "../../../src/features/CircleGone";
import { InviteSheet } from "../../../src/features/InviteSheet";
import { PairNumbers } from "../../../src/features/PairNumbers";
import { people } from "../../../src/format";

export default function CirclePage() {
  const { id = "" } = useLocalSearchParams<{ id?: string }>();
  const query = useCircle(id);
  const listed = useCircles().data?.find((circle) => circle.id === id);
  // What the list already knows, until the circle itself answers (`null`: not available to me).
  const circle = query.data === undefined ? listed : query.data;

  const [inviting, setInviting] = useState(false);
  // Going elsewhere (the browser's Back) closes the sheet too, and with it goes the code.
  useFocusEffect(
    useCallback(
      () => () => {
        setInviting(false);
      },
      [],
    ),
  );

  let body;
  if (circle) {
    body = (
      <>
        <Text variant="title" numberOfLines={3}>
          {circle.name}
        </Text>
        {query.isError ? (
          <Notice
            tone="warning"
            message={`We couldn't refresh this circle. ${messageFor(query.error)}`}
            action={{ label: "Try again", loading: query.isFetching, onPress: () => void query.refetch() }}
          />
        ) : null}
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
                  setInviting(true);
                }}
              />
            </>
          ) : null}
        </Card>
        {query.data ? <ChallengeCard circle={query.data} /> : null}
        {query.data ? <PairNumbers circle={query.data} /> : null}
        {inviting && circle.my_role === "owner" ? (
          <InviteSheet
            circle={circle}
            onClose={() => {
              setInviting(false);
            }}
          />
        ) : null}
      </>
    );
  } else if (circle === null) {
    body = <CircleGone id={id} />;
  } else if (query.isError) {
    body = (
      <Notice
        tone="danger"
        message={`We couldn't load this circle. ${messageFor(query.error)}`}
        action={{ label: "Try again", loading: query.isFetching, onPress: () => void query.refetch() }}
      />
    );
  } else {
    body = (
      <LoadingRegion label="Loading the circle">
        <Skeleton height={typeScale.title.lineHeight} width="60%" />
        <Skeleton height={typeScale.subheading.lineHeight * 3} rounded="md" />
      </LoadingRegion>
    );
  }

  return (
    <Screen testID="circle" edges={["top", "left", "right"]}>
      <BackButton fallback="/circles" />
      <OfflineNotice />
      {body}
    </Screen>
  );
}
