// The circle's challenge under its meadow: how far along we are, together, and logging one more.
import { Button, Card, CategoryBadge, ProgressBar, sizes, Text } from "@ecorise/ui";
import { router } from "expo-router";
import { useWindowDimensions, View } from "react-native";
import { useCatalogue } from "../api/queries";
import { challengeWords, counted, isOver, TIMES } from "./challengeWords";
import { atMidnight, circleDay, type CircleDetail } from "./circleWords";

export function ChallengeCard({ circle }: { circle: CircleDetail }) {
  const catalogue = useCatalogue().data;
  const wide = useWindowDimensions().width >= sizes.wide;
  const { challenge } = circle;
  const start =
    circle.my_role === "owner" && (!challenge || isOver(challenge)) ? (
      <Button
        variant="secondary"
        block={!wide}
        label="New challenge"
        onPress={() => {
          router.push({ pathname: "/circles/[id]/challenge", params: { id: circle.id } });
        }}
      />
    ) : null;
  if (!challenge) {
    return (
      <Card testID="challenge-none">
        <Text variant="body">Pick one thing to do together for a while, with a goal for all of you.</Text>
        {start}
      </Card>
    );
  }
  const activity = catalogue?.items.find((one) => one.id === challenge.activity_id);
  // Only a list with everything in it can say that something isn't there.
  const retired = catalogue !== undefined && !activity && catalogue.items.length >= catalogue.total;
  const words = challengeWords(challenge, circleDay(circle), atMidnight(circle.time_zone));
  let action = start;
  if (challenge.state === "running") {
    action = retired ? (
      <Text variant="body">
        This activity can't be logged any more. What's counted stays.
        {circle.my_role === "owner" ? " You can cancel the challenge on the People page, under \"Our challenge\"." : ""}
      </Text>
    ) : (
      <Button
        className="mt-1"
        block={!wide}
        label="Log it"
        onPress={() => {
          router.push({ pathname: "/log/[id]", params: { id: challenge.activity_id } });
        }}
      />
    );
  }
  return (
    <Card testID="challenge">
      <View className="flex-row items-center gap-3">
        {/* Without its category, the neutral sprout. */}
        <CategoryBadge category={activity?.category ?? ""} />
        <Text variant="subheading" accessibilityRole="header" className="min-w-0 flex-1">
          {challenge.activity_title}
        </Text>
      </View>
      {words.bar ? (
        <ProgressBar
          testID="challenge-bar"
          value={words.bar.value}
          accessibilityLabel={`Progress towards ${counted(challenge.target, challenge.activity_noun ?? TIMES)}`}
          valueText={words.bar.text}
        />
      ) : null}
      <View className="gap-1">
        <Text variant={words.done ? "subheading" : "body"} tone={words.done ? "accent" : "default"} numeric={words.done}>
          {words.lead}
        </Text>
        {words.detail ? (
          <Text variant="small" tone="muted" numeric={words.done}>
            {words.detail}
          </Text>
        ) : null}
      </View>
      {action}
    </Card>
  );
}
