// The tab bar, drawn by us so Log can be the main action and wide screens get a side
// navigation (SideNav.tsx; see app/(tabs)/_layout.tsx). Each item is a tab (iOS: a button, as React
// Navigation does) with its selected state, 44 pt or larger, with a visible focus ring.
import Ionicons from "@expo/vector-icons/Ionicons";
import { Text, sizes, useFeedback, useFocusRing, useTheme } from "@ecorise/ui";
import type { BottomTabBarProps } from "expo-router/js-tabs";
import { Animated, Pressable, View } from "react-native";
import { NAV_ICONS, SideNav, tabRole, type NavItem } from "./SideNav";

export interface AppTabBarProps extends BottomTabBarProps {
  wide: boolean;
  /** Tabs to leave out entirely, by route name (circles while they're switched off). */
  hidden?: readonly string[];
}

export function AppTabBar({ state, descriptors, emitter, navigateToTab, insets, wide, hidden = [] }: AppTabBarProps) {
  const { shadows } = useTheme();
  const items = state.routes.filter((route) => !hidden.includes(route.name)).map((route) => {
    const focused = route.key === state.routes[state.index]?.key;
    const title = descriptors[route.key]?.options.title ?? route.name;
    const onPress = () => {
      const event = emitter.emit({ type: "tabPress", target: route.key, canPreventDefault: true });
      if (!focused && !event.defaultPrevented) navigateToTab(route.key);
    };
    return { id: route.key, name: route.name, title, focused, onPress };
  });

  if (wide) {
    return <SideNav items={items} insets={insets} />;
  }

  // Behind the rounded corners: the canvas's bottom colour, so the page runs on under them.
  return (
    <View className="bg-canvas-to">
      <View
        style={{ paddingBottom: insets.bottom + 4, paddingLeft: insets.left, paddingRight: insets.right, boxShadow: shadows.raised }}
        className="rounded-t-xl bg-surface-elevated pt-2"
      >
        <View role="tablist" className="flex-row items-end justify-around">
          {items.map((item) => (
            <BottomItem key={item.id} {...item} />
          ))}
        </View>
      </View>
    </View>
  );
}

function BottomItem({ name, title, focused, onPress }: NavItem) {
  const { colors } = useTheme();
  const ring = useFocusRing();
  const feedback = useFeedback();
  const icon = NAV_ICONS[name] ?? NAV_ICONS.together;
  const primary = name === "log";
  return (
    <View {...feedback.hoverProps} className={`flex-1 items-center rounded-lg ${ring.ringClass}`}>
      <Animated.View style={[{ width: "100%" }, feedback.style]}>
        <Pressable
          role={tabRole}
          aria-selected={focused}
          accessibilityLabel={title}
          testID={`tab-${name}`}
          onPress={onPress}
          onFocus={ring.onFocus}
          onBlur={ring.onBlur}
          {...feedback.pressProps}
          className="min-h-touch w-full items-center gap-1 pb-1"
        >
          {primary ? (
            <View
              testID="log-action"
              style={{ width: sizes.tabAction, height: sizes.tabAction }}
              className={`-mt-6 items-center justify-center rounded-full border-4 border-surface-elevated ${feedback.hovered ? "bg-primary-hover" : "bg-primary"}`}
            >
              <Animated.View style={feedback.iconStyle}>
                <Ionicons name="add" size={30} color={colors.onPrimary} />
              </Animated.View>
            </View>
          ) : (
            <View className={`h-8 w-16 items-center justify-center rounded-full ${focused || feedback.hovered ? "bg-accent-soft" : ""}`}>
              <Animated.View style={feedback.iconStyle}>
                <Ionicons name={focused ? (icon?.on ?? "ellipse") : (icon?.off ?? "ellipse-outline")} size={sizes.icon} color={focused ? colors.accent : colors.textMuted} />
              </Animated.View>
            </View>
          )}
          <Text variant="caption" tone={focused ? "accent" : "muted"} className={focused ? "font-semibold" : "font-medium"}>
            {title}
          </Text>
        </Pressable>
      </Animated.View>
    </View>
  );
}
