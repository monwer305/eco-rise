// The owner takes someone out of the circle. Nobody else is told.
import { Button, Notice, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import type { Member } from "../api/circles";
import { unwrap } from "../api/errors";
import { useApi } from "../session/SessionProvider";
import { useAction } from "./useAction";

export function RemoveForm({ circleId, member, onDone }: { circleId: string; member: Member; onDone: () => void }) {
  const api = useApi();
  const client = useQueryClient();
  const action = useAction();

  async function remove() {
    const params = { path: { circle_id: circleId, member_id: member.id } };
    const worked = await action.run(
      () => unwrap(api.DELETE("/v1/circles/{circle_id}/members/{member_id}", { params })),
      // They may have left, or an earlier try got through: the list, loaded again, shows who's here.
      (error) => (error.kind === "not_found" ? "This person can't be removed from here any more." : undefined),
    );
    void client.invalidateQueries({ queryKey: ["circles"] });
    if (worked) onDone();
  }

  return (
    <>
      <Text variant="body">They can't rejoin unless you allow it. Make a new code if others shouldn't get in.</Text>
      {action.problem ? <Notice tone="danger" message={action.problem} /> : null}
      <Button block variant="danger" label="Remove" loading={action.busy} onPress={() => void remove()} />
    </>
  );
}
