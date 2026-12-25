// One catalogue activity as a row you can tap to log it: its category's icon, title, category
// and a line of description. A real button for screen readers and the keyboard, 44 pt or taller.
import Ionicons from "@expo/vector-icons/Ionicons";
import { CategoryBadge, Text, sizes, useFocusRing, useTheme } from "@ecorise/ui";
import { Pressable, View } from "react-native";
import type { Activity } from "../api/queries";
import { categoryLabel } from "./catalogueFilter";

export function ActivityRow({ activity, onPress, testID, hint = "Opens the form to log it" }: { activity: Activity; onPress: () => void; testID?: string; hint?: string }) {
  const ring = useFocusRing();
  const { colors } = useTheme();
  const category = categoryLabel(activity.category);
  return (
    // -mx-3 undoes the ring (4 px) and the row's own padding (8 px): the tile lines up with the
    // card's heading, while the pressed background still reaches past it.
    <View className={`-mx-3 rounded-lg ${ring.ringClass}`}>
      <Pressable
        testID={testID}
        accessibilityRole="button"
        accessibilityLabel={`${activity.title}. ${category}`}
        accessibilityHint={hint}
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={onPress}
        className="min-h-touch flex-row items-start gap-3 rounded-lg px-2 py-3 active:bg-surface-sunken web:transition-colors web:duration-150"
      >
        <CategoryBadge category={activity.category} />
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
          <Ionicons name="chevron-forward" size={sizes.icon - 4} color={colors.textMuted} />
        </View>
      </Pressable>
    </View>
  );
}
