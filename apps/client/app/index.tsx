// Welcome (signed out): one line of purpose on a soft morning field, the live shared number,
// and the way in. Wide screens put the welcome and the way in side by side.
import { Button, Notice, Screen, sizes, SoftField, SproutMark, SproutScene, Text, useTheme } from "@ecorise/ui";
import { router } from "expo-router";
import { useWindowDimensions, View } from "react-native";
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
  "other-account": "Another account logged in from another window. Log in to use yours here.",
};

export default function Welcome() {
  const { reason } = useSessionState();
  const session = useSession();
  const { colors } = useTheme();
  const wide = useWindowDimensions().width >= sizes.wide;
  return (
    <Screen testID="welcome" width="page">
      <View className="flex-row items-center gap-2">
        <SproutMark size={28} leaf={colors.primary} stem={colors.accent} />
        <Text variant="subheading" tone="accent" className="font-display">
          EcoRise
        </Text>
      </View>
      <View className={wide ? "flex-row items-stretch gap-8" : "gap-6"}>
        <SoftField className={`gap-4 rounded-xl px-6 pt-8 ${wide ? "min-w-0 flex-1 justify-between" : ""}`}>
          <View className="gap-3">
            <Text variant="title">Small things, done together.</Text>
            <Text variant="body" tone="muted">
              Log the good things you do for the planet, and see everyone else doing them with you.
            </Text>
          </View>
          <SproutScene height={wide ? 200 : 140} className="-mx-6" />
        </SoftField>
        <View className={`gap-6 ${wide ? "min-w-0 flex-1 justify-center" : ""}`}>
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
        </View>
      </View>
    </Screen>
  );
}
