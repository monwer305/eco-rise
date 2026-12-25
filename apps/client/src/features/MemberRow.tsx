// Someone in a circle: a name and nothing else about them, never a number. Another person's row
// opens what you can do.
import { Icon, Text, useFocusRing, useTheme } from "@ecorise/ui";
import { Pressable, View } from "react-native";
import type { Member } from "../api/circles";

/** `name`: from distinctNames, so that two rows never read the same. */
export function MemberRow({ member, name, onPress }: { member: Member; name: string; onPress: () => void }) {
  const ring = useFocusRing();
  const { colors } = useTheme();
  const notes = [...(member.is_me ? ["You"] : []), ...(member.role === "owner" ? ["Owner"] : [])].join(" · ");
  const text = (
    <View className="min-w-0 flex-1 gap-1">
      <Text variant="body">{name}</Text>
      {notes ? (
        <Text variant="small" tone="muted">
          {notes}
        </Text>
      ) : null}
    </View>
  );
  if (member.is_me) {
    return (
      <View testID="member-row" className="min-h-touch flex-row items-center py-2">
        {text}
      </View>
    );
  }
  return (
    <View className={`-mx-3 rounded-lg ${ring.ringClass}`}>
      <Pressable
        testID="member-row"
        accessibilityRole="button"
        accessibilityLabel={notes ? `${name}, ${notes}` : name}
        accessibilityHint="Opens what you can do"
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={onPress}
        className="min-h-touch flex-row items-center gap-3 rounded-lg px-2 py-2 active:bg-surface-sunken web:transition-colors web:duration-150"
      >
        {text}
        <Icon name="chevron" size={16} color={colors.textMuted} />
      </Pressable>
    </View>
  );
}
