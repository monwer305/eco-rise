// Who is in a circle, by name.
import { Button, Card, LoadingRegion, Notice, Screen, Skeleton, Text, typeScale } from "@ecorise/ui";
import { router, useLocalSearchParams } from "expo-router";
import { View } from "react-native";
import { useCircle, useCircles, useMembers } from "../../../../src/api/circles";
import { messageFor } from "../../../../src/api/errors";
import { BackButton } from "../../../../src/components/BackButton";
import { OfflineNotice } from "../../../../src/components/OfflineNotice";
import { MemberRow } from "../../../../src/features/MemberRow";

export default function CirclePeople() {
  const { id = "" } = useLocalSearchParams<{ id?: string }>();
  const members = useMembers(id);
  const one = useCircle(id);
  const listed = useCircles().data?.find((circle) => circle.id === id);
  const circle = one.data ?? listed;
  const people = members.data;
  const retry = { label: "Try again", loading: members.isFetching, onPress: () => void members.refetch() };

  if (people === null || one.data === null) {
    return (
      <Screen testID="circle-people" edges={["top", "left", "right"]}>
        <BackButton fallback="/circles" />
        <Text variant="title">This circle isn't available to you</Text>
        <Button
          label="See my circles"
          onPress={() => {
            router.dismissTo("/circles");
          }}
        />
      </Screen>
    );
  }
  return (
    <Screen testID="circle-people" edges={["top", "left", "right"]}>
      <BackButton fallback={{ pathname: "/circles/[id]", params: { id } }} />
      <View className="gap-2">
        <Text variant="title">People</Text>
        {circle ? (
          <Text variant="body" tone="muted">
            {circle.name}
          </Text>
        ) : null}
      </View>
      <OfflineNotice />
      {members.isError ? (
        <Notice tone={people ? "warning" : "danger"} message={`We couldn't ${people ? "refresh" : "load"} who's here. ${messageFor(members.error)}`} action={retry} />
      ) : null}
      {people?.every((member) => member.name === null) ? <Notice message="Names can't be loaded just now." action={retry} /> : null}
      {people ? (
        <Card>
          <View>
            {people.map((member) => (
              <MemberRow key={member.id} member={member} />
            ))}
          </View>
        </Card>
      ) : members.isError ? null : (
        <LoadingRegion label="Loading who's here">
          <Skeleton height={typeScale.body.lineHeight * 8} rounded="md" />
        </LoadingRegion>
      )}
    </Screen>
  );
}
