import { Button, Screen, Text } from "@ecorise/ui";
import { router } from "expo-router";

export default function NotFound() {
  return (
    <Screen testID="not-found">
      <Text variant="title">Nothing here</Text>
      <Text variant="body" tone="muted">
        This page doesn't exist, or it has moved.
      </Text>
      <Button
        label="Go to EcoRise"
        onPress={() => {
          router.replace("/");
        }}
      />
    </Screen>
  );
}
