// The tab bar, drawn by us so Log can be the main action and wide screens get a side
// navigation (see app/(tabs)/_layout.tsx). Each item is a tab (iOS: a button, as React
// Navigation does) with its selected state, 44 pt or larger, with a visible focus ring.
import Ionicons from "@expo/vector-icons/Ionicons";
import { motion, SproutMark, Text, sizes, useFeedback, useFocusRing, useTheme } from "@ecorise/ui";
import type { BottomTabBarProps } from "expo-router/js-tabs";
import { Animated, Platform, Pressable, View } from "react-native";

type IoniconName = keyof typeof Ionicons.glyphMap;

const ICONS: Record<string, { on: IoniconName; off: IoniconName }> = {
  together: { on: "people", off: "people-outline" },
  circles: { on: "people-circle", off: "people-circle-outline" },
  log: { on: "add", off: "add" },
  me: { on: "person-circle", off: "person-circle-outline" },
};

export interface AppTabBarProps extends BottomTabBarProps {
  wide: boolean;
  /** Tabs to leave out entirely, by route name (circles while they're switched off). */
  hidden?: readonly string[];
}

export function AppTabBar({ state, descriptors, emitter, navigateToTab, insets, wide, hidden = [] }: AppTabBarProps) {
  const { colors, shadows } = useTheme();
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
    return (
      <View
        style={{ width: sizes.sideNav, paddingTop: insets.top + 24, paddingBottom: insets.bottom + 24, paddingLeft: insets.left + 16 }}
        className="gap-6 border-r border-border-subtle bg-surface-elevated pr-4"
      >
        <View className="flex-row items-center gap-2 px-3">
          <SproutMark size={28} leaf={colors.primary} stem={colors.accent} />
          <Text variant="subheading" className="font-display">
            EcoRise
          </Text>
        </View>
        <View role="tablist" className="gap-1">
          {items.map((item) => (
            <SideItem key={item.id} {...item} />
          ))}
        </View>
      </View>
    );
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

interface ItemProps {
  name: string;
  title: string;
  focused: boolean;
  onPress: () => void;
}

const role = Platform.OS === "ios" ? "button" : "tab";

function BottomItem({ name, title, focused, onPress }: ItemProps) {
  const { colors } = useTheme();
  const ring = useFocusRing();
  const feedback = useFeedback();
  const icon = ICONS[name] ?? ICONS.together;
  const primary = name === "log";
  return (
    <View {...feedback.hoverProps} className={`flex-1 items-center rounded-lg ${ring.ringClass}`}>
      <Animated.View style={[{ width: "100%" }, feedback.style]}>
        <Pressable
          role={role}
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

function SideItem({ name, title, focused, onPress }: ItemProps) {
  const { colors } = useTheme();
  const ring = useFocusRing();
  const feedback = useFeedback({ lift: name === "log" ? motion.hover.lift : 0 });
  const icon = ICONS[name] ?? ICONS.together;
  const primary = name === "log";
  const background = primary ? (feedback.hovered ? "bg-primary-hover" : "bg-primary") : focused || feedback.hovered ? "bg-accent-soft" : "active:bg-surface-sunken";
  const tint = primary ? colors.onPrimary : focused ? colors.accent : colors.textMuted;
  // The name says what's shown (WCAG 2.5.3) and still starts with the tab's title.
  const label = primary ? "Log something good" : title;
  return (
    <View {...feedback.hoverProps} className={`rounded-full ${ring.ringClass} ${primary ? "my-2" : ""}`}>
      <Animated.View style={feedback.style}>
        <Pressable
          role={role}
          aria-selected={focused}
          accessibilityLabel={label}
          testID={`tab-${name}`}
          onPress={onPress}
          onFocus={ring.onFocus}
          onBlur={ring.onBlur}
          {...feedback.pressProps}
          className={`min-h-touch flex-row items-center gap-2 rounded-full px-3 py-2 ${background}`}
        >
          <Animated.View style={feedback.iconStyle}>
            <Ionicons name={focused ? (icon?.on ?? "ellipse") : (icon?.off ?? "ellipse-outline")} size={sizes.icon} color={tint} />
          </Animated.View>
          <Text variant="body" tone={primary ? "onPrimary" : focused ? "accent" : "default"} className="font-semibold">
            {label}
          </Text>
        </Pressable>
      </Animated.View>
    </View>
  );
}
