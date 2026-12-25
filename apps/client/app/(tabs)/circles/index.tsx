// My circles: the small groups I'm in, by name. Tapping one opens it.
import { Button, Card, Notice, Screen, SproutScene, Text, useTheme } from "@ecorise/ui";
import { router } from "expo-router";
import { useState } from "react";
import { RefreshControl, View } from "react-native";
import { messageFor } from "../../../src/api/errors";
import { useCircles } from "../../../src/api/circles";
import { OfflineNotice } from "../../../src/components/OfflineNotice";
import { CircleRow } from "../../../src/features/CircleRow";
import { ReportableCircles } from "../../../src/features/ReportableCircles";

const start = () => {
  router.push("/circles/new");
};
const enterCode = () => {
  router.push("/circles/join");
};

export default function MyCircles() {
  const circles = useCircles();
  const { colors } = useTheme();
  const [refreshing, setRefreshing] = useState(false);
  // The layout shows this screen only once the list is there.
  const items = circles.data ?? [];

  async function refresh() {
    setRefreshing(true);
    try {
      await circles.refetch();
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <Screen
      testID="circles"
      edges={["top", "left", "right"]}
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} tintColor={colors.accent} colors={[colors.accent]} />
      }
    >
      <View className="gap-2">
        <Text variant="title">My circles</Text>
        <Text variant="body" tone="muted">
          Small groups of people you know. A circle shows what you did together, not who did what.
        </Text>
      </View>
      <OfflineNotice />
      {circles.isError ? (
        <Notice
          testID="circles-stale"
          tone="warning"
          message={`We couldn't refresh your circles. ${messageFor(circles.error)}`}
          action={{ label: "Try again", loading: circles.isFetching, onPress: () => void circles.refetch() }}
        />
      ) : null}
      {items.length === 0 ? (
        <Card tone="field" testID="circles-empty">
          <Text variant="heading">Good things are better together</Text>
          <Text variant="body">You're not in a circle yet. Friends, family, neighbours, a club: any small group can be one.</Text>
          <Button label="Start a circle" onPress={start} />
          <Button variant="quiet" label="I have a code" onPress={enterCode} />
          <SproutScene height={120} className="-mx-5 -mb-5" />
        </Card>
      ) : (
        <Card>
          <View>
            {items.map((circle) => (
              <CircleRow
                key={circle.id}
                circle={circle}
                onPress={() => {
                  router.push({ pathname: "/circles/[id]", params: { id: circle.id } });
                }}
              />
            ))}
          </View>
          <Button variant="secondary" label="Start a circle" onPress={start} />
          <Button variant="secondary" label="I have a code" onPress={enterCode} />
        </Card>
      )}
      <ReportableCircles />
    </Screen>
  );
}
