// Welcome (signed out): one line of purpose, the live shared number, and the way in.
import { Button, Notice, Screen, Text } from "@ecorise/ui";
import { router } from "expo-router";
import { View } from "react-native";
import { OfflineNotice } from "../src/components/OfflineNotice";
import { SharedCount } from "../src/features/SharedCount";
import { useSession, useSessionState } from "../src/session/SessionProvider";
import type { SignOutReason } from "../src/session/session";

const FAREWELL: Record<SignOutReason, string> = {
  "signed-out": "You've signed out. See you soon.",
  everywhere: "You've signed out on every device.",
  expired: "Your session ended. Log in again to carry on.",
  deleted: "Your account is deleted. Thank you for everything you did with EcoRise.",
  "password-changed": "Your password is changed. Log in with the new one.",
  "other-tab": "You signed out in another window.",
};

export default function Welcome() {
  const { reason } = useSessionState();
  const session = useSession();
  return (
    <Screen testID="welcome">
      <Text variant="label" tone="accent">
        EcoRise
      </Text>
      <View className="gap-3">
        <Text variant="title">Small things, done together.</Text>
        <Text variant="body" tone="muted">
          Log the good things you do for the planet, and see everyone else doing them with you.
        </Text>
      </View>
      {reason ? (
        <Notice
          tone={reason === "expired" ? "warning" : "info"}
          message={FAREWELL[reason]}
          action={{
            label: "OK",
            onPress: () => {
              session.clearReason();
            },
          }}
        />
      ) : null}
      <OfflineNotice />
      <SharedCount />
      <View className="gap-3">
        <Button
          block
          label="Join EcoRise"
          onPress={() => {
            router.push("/sign-up");
          }}
        />
        <Button
          block
          variant="secondary"
          label="I already have an account"
          onPress={() => {
            router.push("/log-in");
          }}
        />
      </View>
    </Screen>
  );
}
