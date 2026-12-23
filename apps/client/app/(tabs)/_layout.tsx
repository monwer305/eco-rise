// The signed-in tabs: Together, Log and Me.
import Ionicons from "@expo/vector-icons/Ionicons";
import { fonts, sizes, spacing, typeScale, useTheme } from "@ecorise/ui";
import { Tabs } from "expo-router/js-tabs";
import { useSafeAreaInsets } from "react-native-safe-area-context";

// Open on Together (tabs are otherwise ordered by file name).
export const unstable_settings = { initialRouteName: "together" };

export default function TabsLayout() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  // Room for a 44 pt target plus the label's full line height (the default bar squeezes it).
  const barHeight = sizes.touch + typeScale.caption.lineHeight + spacing[2];
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.textMuted,
        tabBarStyle: {
          backgroundColor: colors.surfaceElevated,
          borderTopColor: colors.borderSubtle,
          height: barHeight + insets.bottom,
          paddingTop: spacing[1],
          paddingBottom: insets.bottom + spacing[1],
        },
        tabBarLabelStyle: { fontFamily: fonts.bodyMedium, fontSize: typeScale.caption.fontSize, lineHeight: typeScale.caption.lineHeight },
        sceneStyle: { backgroundColor: colors.surface },
      }}
    >
      <Tabs.Screen
        name="together"
        options={{
          title: "Together",
          tabBarAccessibilityLabel: "Together",
          tabBarIcon: ({ focused }) => (
            <Ionicons name={focused ? "people" : "people-outline"} color={focused ? colors.accent : colors.textMuted} size={sizes.icon} />
          ),
        }}
      />
      <Tabs.Screen
        name="log"
        options={{
          title: "Log",
          tabBarAccessibilityLabel: "Log",
          tabBarIcon: ({ focused }) => (
            <Ionicons name={focused ? "add-circle" : "add-circle-outline"} color={focused ? colors.accent : colors.textMuted} size={sizes.icon} />
          ),
        }}
      />
      <Tabs.Screen
        name="me"
        options={{
          title: "Me",
          tabBarAccessibilityLabel: "Me",
          tabBarIcon: ({ focused }) => (
            <Ionicons
              name={focused ? "person-circle" : "person-circle-outline"}
              color={focused ? colors.accent : colors.textMuted}
              size={sizes.icon}
            />
          ),
        }}
      />
    </Tabs>
  );
}
