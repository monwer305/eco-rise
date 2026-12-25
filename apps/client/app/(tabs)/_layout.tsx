// The signed-in tabs: Together (where the app opens), Circles (only while they're
// switched on), Log (the main action) and Me.
// Phones: a bottom bar with Log as a raised green button. Wide screens (tablets
// and desktop web): a side navigation with the EcoRise mark, Log prominent, and the page beside
// it. The order is the same everywhere (Together, Circles, Log, Me), for keyboards and
// screen readers.
import { Tabs } from "expo-router/js-tabs";
import { useWindowDimensions } from "react-native";
import { useCirclesOn } from "../../src/api/circles";
import { AppTabBar } from "../../src/components/AppTabBar";
import { sizes, useTheme } from "@ecorise/ui";

// Open on Together (tabs are otherwise ordered by file name).
export const unstable_settings = { initialRouteName: "together" };

export default function TabsLayout() {
  const { colors } = useTheme();
  const { width } = useWindowDimensions();
  const wide = width >= sizes.wide;
  const circlesOn = useCirclesOn();
  return (
    <Tabs
      tabBar={(props) => <AppTabBar {...props} wide={wide} hidden={circlesOn ? [] : ["circles"]} />}
      screenOptions={{
        headerShown: false,
        tabBarPosition: wide ? "left" : "bottom",
        sceneStyle: { backgroundColor: colors.surface },
      }}
    >
      <Tabs.Screen name="together" options={{ title: "Together" }} />
      <Tabs.Screen name="circles" options={{ title: "Circles" }} />
      <Tabs.Screen name="log" options={{ title: "Log" }} />
      <Tabs.Screen name="me" options={{ title: "Me" }} />
    </Tabs>
  );
}
