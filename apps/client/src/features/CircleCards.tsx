// Under a circle's band: what was logged by week, and who is in it.
import { Button, Card, Icon, IconBadge, sizes, Text, useFocusRing, useTheme } from "@ecorise/ui";
import { router } from "expo-router";
import { Pressable, useWindowDimensions, View } from "react-native";
import type { Circle } from "../api/circles";
import { people } from "../format";
import { type CircleDetail, weekRows } from "./circleWords";

/** Each week for itself: never compared, no arrows. */
export function WeeksCard({ circle }: { circle: CircleDetail }) {
  return (
    <Card testID="circle-weeks">
      <Text variant="heading">What we logged</Text>
      <View>
        {weekRows(circle).map(({ label, logs }, index, rows) => (
          <View
            key={label}
            className={`flex-row items-center justify-between gap-3 pt-3 ${index > 0 ? "border-t border-border-subtle" : ""} ${index < rows.length - 1 ? "pb-3" : ""}`}
          >
            <Text variant="small" tone="muted" className="min-w-0 flex-1">
              {label}
            </Text>
            <Text variant="heading" numeric accessibilityRole="none">
              {logs}
            </Text>
          </View>
        ))}
      </View>
    </Card>
  );
}

export function PeopleCard({ circle, starting, onInvite }: { circle: Circle; starting: boolean; onInvite: () => void }) {
  const ring = useFocusRing();
  const { colors } = useTheme();
  const wide = useWindowDimensions().width >= sizes.wide;
  const count = people(circle.member_count);
  return (
    <Card testID="circle-people-card">
      <View className="relative">
        <View aria-hidden className={`rounded-lg ${ring.overlayClass}`} />
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={count}
          accessibilityHint="Shows who is here"
          onFocus={ring.onFocus}
          onBlur={ring.onBlur}
          onPress={() => {
            router.push({ pathname: "/circles/[id]/people", params: { id: circle.id } });
          }}
          className="min-h-touch flex-row items-center gap-3 rounded-md active:bg-surface-sunken"
        >
          <IconBadge icon="people" tint="green" />
          <Text variant="subheading" numeric className="min-w-0 flex-1">
            {count}
          </Text>
          <Icon name="chevron" size={16} color={colors.textMuted} />
        </Pressable>
      </View>
      {circle.my_role === "owner" ? (
        <>
          {circle.member_count === 1 ? <Text variant="body">Good things are better together. Invite someone.</Text> : null}
          <Button label="Invite" variant={starting ? "primary" : "secondary"} block={!wide} onPress={onInvite} />
        </>
      ) : null}
    </Card>
  );
}
