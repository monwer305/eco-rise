// One of my circles as a row you can tap: its name (in full, however long) and how many people
// are in it. Never a number of logs here.
import { Icon, IconBadge, Text, useFocusRing, useTheme } from "@ecorise/ui";
import { Pressable, View } from "react-native";
import type { Circle } from "../api/circles";
import { people } from "../format";

export function CircleRow({ circle, onPress }: { circle: Circle; onPress: () => void }) {
  const ring = useFocusRing();
  const { colors } = useTheme();
  const count = people(circle.member_count);
  return (
    // -mx-3 lines the badge up with the card's edge, as in ActivityRow.
    <View className={`-mx-3 rounded-lg ${ring.ringClass}`}>
      <Pressable
        testID="circle-row"
        accessibilityRole="button"
        accessibilityLabel={`${circle.name}, ${count}`}
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={onPress}
        className="min-h-touch flex-row items-center gap-3 rounded-lg px-2 py-3 active:bg-surface-sunken web:transition-colors web:duration-150"
      >
        <IconBadge icon="people" tint="green" />
        <View className="min-w-0 flex-1 gap-1">
          <Text variant="subheading">{circle.name}</Text>
          <Text variant="small" tone="muted" numeric>
            {count}
          </Text>
        </View>
        <Icon name="chevron" size={16} color={colors.textMuted} />
      </Pressable>
    </View>
  );
}
