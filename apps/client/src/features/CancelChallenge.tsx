// Calling off a circle's challenge, for its owner, after asking.
import { Button, Notice, Sheet, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { circleKeys } from "../api/circles";
import { unwrap } from "../api/errors";
import { useApi } from "../session/SessionProvider";
import type { Challenge } from "./challengeWords";
import type { CircleDetail } from "./circleWords";
import { useAction } from "./useAction";

export function CancelChallenge({ circleId, challenge, onClose }: { circleId: string; challenge: Challenge; onClose: () => void }) {
  const api = useApi();
  const client = useQueryClient();
  const action = useAction();

  async function cancel() {
    const path = { circle_id: circleId, challenge_id: challenge.id };
    const worked = await action.run(
      () => unwrap(api.DELETE("/v1/circles/{circle_id}/challenges/{challenge_id}", { params: { path } })),
      (error) => {
        if (error.code === "challenge_not_found") return "This challenge is already over or cancelled.";
        return error.code === "owner_only" ? "Only the circle's owner can cancel it." : undefined;
      },
    );
    if (worked) {
      client.setQueryData<CircleDetail | null>(circleKeys.one(circleId), (now) => now && { ...now, challenge: null });
      onClose();
    }
    void client.invalidateQueries({ queryKey: circleKeys.one(circleId) });
  }

  return (
    <Sheet visible title="Cancel this challenge?" onClose={onClose} closeLabel="Keep it" testID="cancel-challenge">
      <Text variant="body">{`${challenge.activity_title} stops being the circle's challenge, for everyone. What was counted for it is deleted, and it can't be undone. What each of you logged stays.`}</Text>
      {action.problem ? <Notice tone="danger" message={action.problem} /> : null}
      <Button block variant="danger" label="Cancel the challenge" loading={action.busy} onPress={() => void cancel()} />
    </Sheet>
  );
}
