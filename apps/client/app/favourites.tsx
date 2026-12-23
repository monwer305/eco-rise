// Change your favourites (from the Log tab): the same picker as in onboarding.
import { Screen, Text } from "@ecorise/ui";
import { router } from "expo-router";
import { View } from "react-native";
import { BackButton } from "../src/components/BackButton";
import { OfflineNotice } from "../src/components/OfflineNotice";
import { FavouritesPicker } from "../src/features/FavouritesPicker";

function close() {
  if (router.canGoBack()) router.back();
  else router.replace("/log");
}

export default function Favourites() {
  return (
    <Screen testID="favourites-screen">
      <BackButton fallback="/log" label="Close" />
      <View className="gap-2">
        <Text variant="title">Your favourites</Text>
        <Text variant="body" tone="muted">
          The things you do most, at the top of Log.
        </Text>
      </View>
      <OfflineNotice />
      <FavouritesPicker onDone={close} />
    </Screen>
  );
}
