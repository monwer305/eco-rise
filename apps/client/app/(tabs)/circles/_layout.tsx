// Everything about circles, inside their tab: the tab bar stays, and Back goes to the list. The
// screens exist only while circles are switched on; until the server has said so, nothing here
// names them, also for someone who typed the address.
import { Button, LoadingRegion, Notice, Screen, Skeleton, Text, typeScale, useTheme } from "@ecorise/ui";
import { router, Stack } from "expo-router";
import { messageFor } from "../../../src/api/errors";
import { useCircles } from "../../../src/api/circles";
import { OfflineNotice } from "../../../src/components/OfflineNotice";

// A link to one circle still has the list behind it.
export const unstable_settings = { initialRouteName: "index" };

export default function CirclesLayout() {
  const { colors } = useTheme();
  const circles = useCircles();
  if (circles.data) return <Stack screenOptions={{ headerShown: false, title: "Circles", contentStyle: { backgroundColor: colors.surface } }} />;
  if (circles.data === null) {
    return (
      <Screen testID="circles-off" edges={["top", "left", "right"]}>
        <Text variant="title">Circles aren't available yet.</Text>
        <Button
          label="Go to Together"
          onPress={() => {
            router.replace("/together");
          }}
        />
      </Screen>
    );
  }
  return (
    <Screen testID="circles-unknown" edges={["top", "left", "right"]}>
      <OfflineNotice />
      {circles.isError ? (
        <Notice
          tone="danger"
          title="We couldn't load this page"
          message={messageFor(circles.error)}
          action={{ label: "Try again", loading: circles.isFetching, onPress: () => void circles.refetch() }}
        />
      ) : (
        <LoadingRegion label="Loading">
          <Skeleton height={typeScale.title.lineHeight} width="50%" />
          <Skeleton height={typeScale.subheading.lineHeight * 3} rounded="md" />
        </LoadingRegion>
      )}
    </Screen>
  );
}
