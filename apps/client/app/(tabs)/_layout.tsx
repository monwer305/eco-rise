// The signed-in tabs: Together (where the app opens), Log (the main action) and Me.
// Phones: a bottom bar with Log as a raised green button in the middle. Wide screens (tablets
// and desktop web): a side navigation with the EcoRise mark, Log first and prominent, and the
// page beside it. The order is the same everywhere (Together, Log, Me), for keyboards and
// screen readers.
import { Tabs } from "expo-router/js-tabs";
import { useWindowDimensions } from "react-native";
import { AppTabBar } from "../../src/components/AppTabBar";
import { sizes, useTheme } from "@ecorise/ui";

// Open on Together (tabs are otherwise ordered by file name).
export const unstable_settings = { initialRouteName: "together" };

export default function TabsLayout() {
  const { colors } = useTheme();
  const { width } = useWindowDimensions();
  const wide = width >= sizes.wide;
  return (
    <Tabs
      tabBar={(props) => <AppTabBar {...props} wide={wide} />}
      screenOptions={{
        headerShown: false,
        tabBarPosition: wide ? "left" : "bottom",
        sceneStyle: { backgroundColor: colors.surface },
      }}
    >
      <Tabs.Screen name="together" options={{ title: "Together" }} />
      <Tabs.Screen name="log" options={{ title: "Log" }} />
      <Tabs.Screen name="me" options={{ title: "Me" }} />
    </Tabs>
  );
}
