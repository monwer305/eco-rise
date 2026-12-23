// The root: fonts, theme, session, server state, and the navigator. Which screens exist depends
// on the session (Stack.Protected): signed out, the welcome and sign-in screens; signed in,
// onboarding (just after sign-up) and the tabs. Reset and verify links work either way.
import "../global.css";
import { Fraunces_400Regular, Fraunces_600SemiBold } from "@expo-google-fonts/fraunces";
import { Inter_400Regular, Inter_500Medium, Inter_600SemiBold } from "@expo-google-fonts/inter";
import { Button, LoadingRegion, Screen, Skeleton, Text, ThemeProvider, typeScale, useTheme } from "@ecorise/ui";
import { QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { useFonts } from "expo-font";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect, useState } from "react";
import { View } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { connectQueryToPlatform, createQueryClient } from "../src/api/queryClient";
import { OnboardingProvider, useOnboarding } from "../src/features/onboarding";
import { createAppSession, SessionProvider, useSession, useSessionState } from "../src/session/SessionProvider";

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts({
    Fraunces_400Regular,
    Fraunces_600SemiBold,
    Inter_400Regular,
    Inter_500Medium,
    Inter_600SemiBold,
  });
  const [session] = useState(createAppSession);
  const [queryClient] = useState(createQueryClient);
  useEffect(() => {
    connectQueryToPlatform();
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
  const { status } = useSessionState();
  const session = useSession();
  const onboarding = useOnboarding();
  const { colors, scheme } = useTheme();
  const queryClient = useQueryClient();
  const signedIn = status === "signed-in";

  // Signed out: drop everything personal from the cache (the shared numbers can stay). Runs
  // when the status changes, not when onboarding starts (sign-up starts it while signed out).
  const { finish: finishOnboarding } = onboarding;
  useEffect(() => {
    if (status !== "signed-out") return;
    queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "community" && query.queryKey[0] !== "activity" });
    finishOnboarding();
  }, [status, queryClient, finishOnboarding]);

  return (
    <View className="flex-1">
      <StatusBar style={scheme === "dark" ? "light" : "dark"} />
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
        </Stack.Protected>
        <Stack.Screen name="reset-password" options={{ title: "Choose a new password" }} />
        <Stack.Screen name="verify-email" options={{ title: "Confirm your email" }} />
      </Stack>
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
