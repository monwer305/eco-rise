// The root: fonts, theme, session, server state, and the navigator. Which screens exist depends
// on the session (Stack.Protected): signed out, the welcome and sign-in screens; signed in,
// onboarding (just after sign-up) and the tabs. Reset and verify links work either way.
// The navigator mounts only once the first restore has an answer, so a reload on /me stays on
// /me (no redirect while we don't know yet); later restores keep the last known answer.
import "../global.css";
import {
  PlusJakartaSans_400Regular,
  PlusJakartaSans_500Medium,
  PlusJakartaSans_600SemiBold,
  PlusJakartaSans_700Bold,
  PlusJakartaSans_800ExtraBold,
} from "@expo-google-fonts/plus-jakarta-sans";
import { Button, LoadingRegion, Screen, Skeleton, Text, ThemeProvider, typeScale, useTheme } from "@ecorise/ui";
import { QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { useFonts } from "expo-font";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect, useRef, useState, type ComponentRef, type RefObject } from "react";
import { Platform, View } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { connectQueryToPlatform, createQueryClient } from "../src/api/queryClient";
import { clearLogAttempts } from "../src/features/logAttempt";
import { OnboardingProvider, useOnboarding } from "../src/features/onboarding";
import { removeStaleExports } from "../src/features/saveExport";
import { OfflineQueueConnector, useQueueFollowsSession } from "../src/offline/OfflineQueue";
import { createAppSession, SessionProvider, useSession, useSessionState } from "../src/session/SessionProvider";

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts({
    PlusJakartaSans_400Regular,
    PlusJakartaSans_500Medium,
    PlusJakartaSans_600SemiBold,
    PlusJakartaSans_700Bold,
    PlusJakartaSans_800ExtraBold,
  });
  const [session] = useState(createAppSession);
  const [queryClient] = useState(createQueryClient);
  useEffect(() => {
    connectQueryToPlatform();
    removeStaleExports();
  }, []);
  return (
    <SafeAreaProvider>
      <ThemeProvider>
        <SessionProvider session={session}>
          <QueryClientProvider client={queryClient}>
            <OnboardingProvider>
              {/* Without the fonts the system font is used: never block on them. */}
              <AppNavigator ready={fontsLoaded || fontError !== null} />
            </OnboardingProvider>
          </QueryClientProvider>
        </SessionProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}

function AppNavigator({ ready }: { ready: boolean }) {
  const { status, reason } = useSessionState();
  const session = useSession();
  const onboarding = useOnboarding();
  const { colors, scheme } = useTheme();
  const queryClient = useQueryClient();
  // The last definite answer (signed in or out). Restoring and unreachable keep it, so nothing
  // redirects until the answer changes. State adjusted during render, not in an effect.
  const [known, setKnown] = useState<"signed-in" | "signed-out" | null>(null);
  if ((status === "signed-in" || status === "signed-out") && status !== known) setKnown(status);
  const signedIn = known === "signed-in";
  const covered = !ready || status === "restoring" || status === "unreachable";
  const content = useRef<ComponentRef<typeof View>>(null);
  useInert(content, covered, known !== null);

  // Signed out: drop everything personal from the cache (the shared numbers can stay). Runs
  // when the status changes, not when onboarding starts (sign-up starts it while signed out).
  const { finish: finishOnboarding } = onboarding;
  useEffect(() => {
    if (status !== "signed-out") return;
    queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "community" && query.queryKey[0] !== "activity" });
    clearLogAttempts();
    finishOnboarding();
  }, [status, queryClient, finishOnboarding]);
  useQueueFollowsSession(status, reason);

  return (
    <View className="flex-1">
      <StatusBar style={scheme === "dark" ? "light" : "dark"} />
      {status === "signed-in" ? <OfflineQueueConnector /> : null}
      {known === null ? null : (
        // Under an overlay, the app is out of reach: no focus, nothing read out.
        <View ref={content} className="flex-1" aria-hidden={covered}>
          <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.surface } }}>
            {/* Each group says where to go when it closes, so the switch happens in one render. */}
            <Stack.Protected guard={!signedIn} redirectTo={onboarding.needed ? "onboarding" : "(tabs)"}>
              <Stack.Screen name="index" options={{ title: "EcoRise" }} />
              <Stack.Screen name="sign-up" options={{ title: "Join EcoRise" }} />
              <Stack.Screen name="log-in" options={{ title: "Log in" }} />
              <Stack.Screen name="forgot-password" options={{ title: "Forgot your password" }} />
            </Stack.Protected>
            <Stack.Protected guard={signedIn && onboarding.needed} redirectTo={signedIn ? "(tabs)" : "index"}>
              <Stack.Screen name="onboarding" options={{ title: "Welcome", gestureEnabled: false }} />
            </Stack.Protected>
            <Stack.Protected guard={signedIn} redirectTo="index">
              <Stack.Screen name="(tabs)" />
              <Stack.Screen name="delete-account" options={{ title: "Delete your account", presentation: "modal" }} />
              <Stack.Screen name="log/[id]" options={{ title: "Log it" }} />
              <Stack.Screen name="favourites" options={{ title: "Your favourites", presentation: "modal" }} />
              <Stack.Screen name="settings" options={{ title: "Privacy and settings" }} />
            </Stack.Protected>
            <Stack.Screen name="reset-password" options={{ title: "Choose a new password" }} />
            <Stack.Screen name="verify-email" options={{ title: "Confirm your email" }} />
          </Stack>
        </View>
      )}
      {!ready || status === "restoring" ? <Opening /> : null}
      {ready && status === "unreachable" ? (
        <Unreachable
          onRetry={() => {
            void session.restore();
          }}
        />
      ) : null}
    </View>
  );
}

/** Web: makes everything under `ref` unfocusable and hidden from assistive tech while `inert`. */
function useInert(ref: RefObject<ComponentRef<typeof View> | null>, inert: boolean, mounted: boolean) {
  useEffect(() => {
    if (Platform.OS !== "web" || !ref.current) return;
    // On web the View is a DOM element; `inert` isn't in React Native's types.
    (ref.current as unknown as { inert: boolean }).inert = inert;
  }, [ref, inert, mounted]);
}

/** While the session is restored: the shape of the app, not a spinner. */
function Opening() {
  return (
    <View className="absolute inset-0 bg-surface">
      <Screen scroll={false}>
        <LoadingRegion label="Opening EcoRise">
          <Skeleton height={typeScale.title.lineHeight} width="60%" />
          <Skeleton height={typeScale.body.lineHeight} width="90%" />
          <Skeleton height={typeScale.display.lineHeight * 2} rounded="md" />
        </LoadingRegion>
      </Screen>
    </View>
  );
}

/** Couldn't reach the server to restore the session: the sign-in is kept, retry. */
function Unreachable({ onRetry }: { onRetry: () => void }) {
  return (
    <View className="absolute inset-0 bg-surface">
      <Screen scroll={false}>
        <Text variant="title">We can't reach EcoRise right now</Text>
        <Text variant="body" tone="muted">
          Nothing is lost. Check your connection, then try again.
        </Text>
        <Button label="Try again" onPress={onRetry} />
      </Screen>
    </View>
  );
}
