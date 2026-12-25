// One of my circles as a row: its name (in full, however long) and how many people are in it.
// Never a number of logs here.
import { IconBadge, Text } from "@ecorise/ui";
import { View } from "react-native";
import type { Circle } from "../api/circles";
import { people } from "../format";

export function CircleRow({ circle }: { circle: Circle }) {
  return (
    <View testID="circle-row" className="flex-row items-center gap-3 py-3">
      <IconBadge icon="people" tint="green" />
      <View className="min-w-0 flex-1 gap-1">
        <Text variant="subheading">{circle.name}</Text>
        <Text variant="small" tone="muted" numeric>
          {people(circle.member_count)}
        </Text>
      </View>
    </View>
  );
}
