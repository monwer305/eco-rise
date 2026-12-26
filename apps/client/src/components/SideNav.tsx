// The side navigation of wide windows: the EcoRise mark, then the tabs with Log as a filled pill.
// One look for two places: the tab bar draws it beside the tabs, and AppSideNav draws it beside a
// screen outside them (the log form). There it's a navigation of links, not a tab list: nothing
// beside it is a tab's panel, and pressing an item leaves the screen.
import Ionicons from "@expo/vector-icons/Ionicons";
import { motion, SproutMark, Text, sizes, useFeedback, useFocusRing, useTheme } from "@ecorise/ui";
import { Link } from "expo-router";
import { Animated, Platform, Pressable, View } from "react-native";
import { useSafeAreaInsets, type EdgeInsets } from "react-native-safe-area-context";
import { useCirclesOn } from "../api/circles";

/** The tabs, in their order everywhere (keyboards and screen readers too). */
export const TABS = [
  { name: "together", title: "Together", href: "/together" },
  { name: "circles", title: "Circles", href: "/circles" },
  { name: "log", title: "Log", href: "/log" },
  { name: "me", title: "Me", href: "/me" },
] as const;

type IoniconName = keyof typeof Ionicons.glyphMap;

export const NAV_ICONS: Record<string, { on: IoniconName; off: IoniconName }> = {
  together: { on: "people", off: "people-outline" },
  circles: { on: "people-circle", off: "people-circle-outline" },
  log: { on: "add", off: "add" },
  me: { on: "person-circle", off: "person-circle-outline" },
};

export interface NavItem {
  name: string;
  title: string;
  focused: boolean;
  onPress?: () => void;
  /** Makes it a link instead of a tab (side navigation only). */
  href?: (typeof TABS)[number]["href"];
}

/** iOS: a button, as React Navigation does. */
export const tabRole = Platform.OS === "ios" ? "button" : "tab";

/** On web a link has no selected state; it's the current one (WAI-ARIA). */
const currentLink = (current: boolean) => (Platform.OS === "web" ? { "aria-current": current ? ("true" as const) : undefined } : { "aria-selected": current });

/** For a screen outside the tabs. Pressing an item closes that screen, as Back does, and shows the tab. */
export function AppSideNav({ current }: { current: (typeof TABS)[number]["name"] }) {
  const insets = useSafeAreaInsets();
  const circlesOn = useCirclesOn();
  const items = TABS.filter((tab) => circlesOn || tab.name !== "circles").map(({ name, title, href }) => ({
    name,
    title,
    focused: name === current,
    href,
  }));
  return <SideNav items={items} insets={insets} />;
}

export function SideNav({ items, insets }: { items: readonly NavItem[]; insets: EdgeInsets }) {
  const { colors } = useTheme();
  const links = items.some((item) => item.href);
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
      <View role={links ? "navigation" : "tablist"} aria-label={links ? "Main" : undefined} className="gap-1">
        {items.map((item) => (
          <SideItem key={item.name} {...item} />
        ))}
      </View>
    </View>
  );
}

function SideItem({ name, title, focused, onPress, href }: NavItem) {
  const { colors } = useTheme();
  const ring = useFocusRing();
  const feedback = useFeedback({ lift: name === "log" ? motion.hover.lift : 0 });
  const icon = NAV_ICONS[name] ?? NAV_ICONS.together;
  const primary = name === "log";
  const background = primary ? (feedback.hovered ? "bg-primary-hover" : "bg-primary") : focused || feedback.hovered ? "bg-accent-soft" : "active:bg-surface-sunken";
  const tint = primary ? colors.onPrimary : focused ? colors.accent : colors.textMuted;
  // The name says what's shown (WCAG 2.5.3) and still starts with the tab's title.
  const label = primary ? "Log something good" : title;
  const item = (
    <Pressable
      {...(href ? currentLink(focused) : { role: tabRole, "aria-selected": focused })}
      accessibilityLabel={label}
      testID={`${href ? "nav" : "tab"}-${name}`}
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
  );
  return (
    <View {...feedback.hoverProps} className={`rounded-full ${ring.ringClass} ${primary ? "my-2" : ""}`}>
      <Animated.View style={feedback.style}>
        {href ? (
          // A real link on web (Enter, open in a new tab). It dismisses: nothing piles up.
          <Link href={href} dismissTo asChild>
            {item}
          </Link>
        ) : (
          item
        )}
      </Animated.View>
    </View>
  );
}
