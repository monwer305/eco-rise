// One catalogue activity as a row you can tap to log it: title, category, a line of
// description. A real button for screen readers and the keyboard, 44 pt or taller.
import { Text, useFocusRing } from "@ecorise/ui";
import { Pressable, View } from "react-native";
import type { Activity } from "../api/queries";
import { categoryLabel } from "./catalogueFilter";

export function ActivityRow({ activity, onPress, testID }: { activity: Activity; onPress: () => void; testID?: string }) {
  const ring = useFocusRing();
  const category = categoryLabel(activity.category);
  return (
    <View className={`rounded-md ${ring.ringClass}`}>
      <Pressable
        testID={testID}
        accessibilityRole="button"
        accessibilityLabel={`${activity.title}. ${category}`}
        accessibilityHint="Opens the form to log it"
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={onPress}
        className="min-h-touch gap-1 rounded-md border-t border-border-subtle px-1 py-3 active:bg-surface-sunken"
      >
        <View className="flex-row items-start justify-between gap-3">
          <Text variant="subheading" className="min-w-0 flex-1">
            {activity.title}
          </Text>
          <Text variant="caption" tone="muted">
            {category}
          </Text>
        </View>
        {activity.description ? (
          <Text variant="small" tone="muted" numberOfLines={2}>
            {activity.description}
          </Text>
        ) : null}
      </Pressable>
    </View>
  );
}
