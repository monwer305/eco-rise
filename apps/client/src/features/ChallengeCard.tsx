// The circle's challenge in a sentence, and calling it off for its owner. Temporary, like the
// page it's on: no count, bar or picture until the owner has picked the circle screen's look.
import type { Schemas } from "@ecorise/api-client";
import { Button, Card, Notice, Sheet, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { circleKeys } from "../api/circles";
import { unwrap } from "../api/errors";
import { useSheet } from "../components/useSheet";
import { useApi } from "../session/SessionProvider";
import { type Challenge, counted, isOver, whenWords } from "./challengeWords";
import { useAction } from "./useAction";

type Circle = Schemas["CircleDetail"];

function CancelSheet({ circle, challenge, onClose }: { circle: Circle; challenge: Challenge; onClose: () => void }) {
  const api = useApi();
  const client = useQueryClient();
  const action = useAction();

  async function cancel() {
    const path = { circle_id: circle.id, challenge_id: challenge.id };
    const worked = await action.run(
      () => unwrap(api.DELETE("/v1/circles/{circle_id}/challenges/{challenge_id}", { params: { path } })),
      (error) => {
        if (error.code === "challenge_not_found") return "This challenge is already over or cancelled.";
        return error.code === "owner_only" ? "Only the circle's owner can cancel it." : undefined;
      },
    );
    if (worked) {
      client.setQueryData<Circle | null>(circleKeys.one(circle.id), (now) => now && { ...now, challenge: null });
      onClose();
    }
    void client.invalidateQueries({ queryKey: circleKeys.one(circle.id) });
  }

  return (
    <Sheet visible title="Cancel this challenge?" onClose={onClose} closeLabel="Keep it" testID="cancel-challenge">
      <Text variant="body">{`${challenge.activity_title} stops being the circle's challenge, for everyone. What was counted for it is deleted, and it can't be undone. What each of you logged stays.`}</Text>
      {action.problem ? <Notice tone="danger" message={action.problem} /> : null}
      <Button block variant="danger" label="Cancel the challenge" loading={action.busy} onPress={() => void cancel()} />
    </Sheet>
  );
}

export function ChallengeCard({ circle }: { circle: Circle }) {
  const sheet = useSheet<true>();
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
      {owner && !isOver(challenge) ? (
        <Button
          variant="quiet"
          inline
          label="Cancel the challenge"
          onPress={() => {
            sheet.show(true);
          }}
        />
      ) : null}
      {owner && isOver(challenge) ? start : null}
      {sheet.open && owner && !isOver(challenge) ? <CancelSheet circle={circle} challenge={challenge} onClose={sheet.close} /> : null}
    </Card>
  );
}
