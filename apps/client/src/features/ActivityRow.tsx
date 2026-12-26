// One catalogue activity as a row you can tap to log it: its category's icon, title, category
// and a line of description. A real button for screen readers and the keyboard, 44 pt or taller.
import Ionicons from "@expo/vector-icons/Ionicons";
import { CategoryBadge, motion, Text, sizes, useFeedback, useFocusRing, useTheme } from "@ecorise/ui";
import { Animated, Pressable, View } from "react-native";
import type { Activity } from "../api/queries";
import { categoryLabel } from "./catalogueFilter";

export function ActivityRow({ activity, onPress, testID, hint = "Opens the form to log it" }: { activity: Activity; onPress: () => void; testID?: string; hint?: string }) {
  const ring = useFocusRing();
  const feedback = useFeedback({ press: motion.rowPressScale });
  const { colors } = useTheme();
  const category = categoryLabel(activity.category);
  return (
    // -mx-3 undoes the ring (4 px) and the row's own padding (8 px): the tile lines up with the
    // card's heading, while the pressed background still reaches past it.
    <View {...feedback.hoverProps} className={`-mx-3 rounded-lg ${ring.ringClass}`}>
      <Animated.View style={feedback.style}>
        <Pressable
          testID={testID}
          accessibilityRole="button"
          accessibilityLabel={`${activity.title}. ${category}`}
          accessibilityHint={hint}
          onFocus={ring.onFocus}
          onBlur={ring.onBlur}
          onPress={onPress}
          {...feedback.pressProps}
          className={`min-h-touch flex-row items-start gap-3 rounded-lg px-2 py-3 active:bg-surface-sunken ${feedback.hovered ? "bg-accent-soft" : ""}`}
        >
          <Animated.View style={feedback.badgeStyle}>
            <CategoryBadge category={activity.category} />
          </Animated.View>
          <View className="min-w-0 flex-1 gap-1">
            <Text variant="subheading">{activity.title}</Text>
            <Text variant="caption" tone="muted">
              {category}
            </Text>
            {activity.description ? (
              <Text variant="small" tone="muted" numberOfLines={2}>
                {activity.description}
              </Text>
            ) : null}
          </View>
          <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" aria-hidden className="-ml-1 self-center">
            <Animated.View style={feedback.chevronStyle}>
              <Ionicons name="chevron-forward" size={sizes.icon - 4} color={feedback.hovered ? colors.accent : colors.textMuted} />
            </Animated.View>
          </View>
        </Pressable>
      </Animated.View>
    </View>
  );
}
