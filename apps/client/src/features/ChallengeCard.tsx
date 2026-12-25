// The circle's challenge in a sentence, for now. Its owner calls it off on the People page.
import type { Schemas } from "@ecorise/api-client";
import { Button, Card, Text } from "@ecorise/ui";
import { router } from "expo-router";
import { counted, isOver, whenWords } from "./challengeWords";

type Circle = Schemas["CircleDetail"];

export function ChallengeCard({ circle }: { circle: Circle }) {
  const { challenge } = circle;
  const owner = circle.my_role === "owner";
  const start = (
    <Button
      variant="secondary"
      label="New challenge"
      onPress={() => {
        router.push({ pathname: "/circles/[id]/challenge", params: { id: circle.id } });
      }}
    />
  );
  if (!challenge) {
    return owner ? (
      <Card testID="challenge-none">
        <Text variant="body">Pick one thing to do together for a while, with a goal for all of you.</Text>
        {start}
      </Card>
    ) : null;
  }
  return (
    <Card testID="challenge">
      <Text variant="label" tone="muted">
        {isOver(challenge) ? "Our last challenge" : "Our challenge"}
      </Text>
      <Text variant="heading">{challenge.activity_title}</Text>
      <Text variant="body" numeric>
        {`Our goal: ${counted(challenge.target, challenge.activity_noun)}. ${whenWords(challenge)}`}
      </Text>
      {owner && isOver(challenge) ? start : null}
    </Card>
  );
}
