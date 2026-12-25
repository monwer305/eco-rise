// What only the owner can do: call off the challenge, rename the circle, let removed people
// rejoin, close it.
import { Button, Card, Sheet, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { circleKeys, useRemovals, type Circle, type Member } from "../api/circles";
import { unwrap } from "../api/errors";
import { useSheet } from "../components/useSheet";
import { useApi } from "../session/SessionProvider";
import { CancelChallenge } from "./CancelChallenge";
import { type Challenge, isOver } from "./challengeWords";
import { LeaveSheet } from "./LeaveSheet";
import { PastPeople } from "./PastPeople";
import { RenameForm } from "./RenameForm";

function Removed({ circleId }: { circleId: string }) {
  const api = useApi();
  const client = useQueryClient();
  const removals = useRemovals(circleId);
  return (
    <>
      <Text variant="small" tone="muted">
        They can't join again until you allow it. Then they need an invite code, like anyone.
      </Text>
      <PastPeople
        query={removals}
        people={removals.data?.map(({ id, name_then, removed_at }) => ({ id, name: name_then, at: removed_at }))}
        what="Removed"
        empty="Nobody is kept out of this circle."
        undo="Let them rejoin"
        confirm={(name) => `Let ${name} rejoin? With an invite code, they can join again, unless one of you has blocked the other.`}
        onUndo={({ id }) => unwrap(api.DELETE("/v1/circles/{circle_id}/removals/{removal_id}", { params: { path: { circle_id: circleId, removal_id: id } } }))}
        onSettled={() => void client.invalidateQueries({ queryKey: circleKeys.removals(circleId) })}
      />
    </>
  );
}

export function OwnerCard({ circle, challenge, members }: { circle: Circle; challenge: Challenge | null | undefined; members: Member[] | undefined }) {
  const sheet = useSheet<"cancel" | "rename" | "removed" | "close">();
  const show = (which: "cancel" | "rename" | "removed" | "close") => () => {
    sheet.show(which);
  };
  const current = challenge && !isOver(challenge) ? challenge : null;
  return (
    <Card testID="owner-card">
      <Text variant="heading">Looking after the circle</Text>
      <Button variant="secondary" label="Rename the circle" onPress={show("rename")} />
      <Button variant="secondary" label="Removed people" onPress={show("removed")} />
      <Button variant="secondary" label="Close the circle" onPress={show("close")} />
      {current ? <Button variant="secondary" label="Cancel the challenge" onPress={show("cancel")} /> : null}
      {sheet.open === "cancel" && current ? <CancelChallenge circleId={circle.id} challenge={current} onClose={sheet.close} /> : null}
      {sheet.open === "rename" ? (
        <Sheet visible title="Rename the circle" onClose={sheet.close} testID="rename-sheet">
          <RenameForm circle={circle} onDone={sheet.close} />
        </Sheet>
      ) : null}
      {sheet.open === "removed" ? (
        <Sheet visible title="Removed people" onClose={sheet.close} testID="removed-sheet">
          <Removed circleId={circle.id} />
        </Sheet>
      ) : null}
      {sheet.open === "close" ? <LeaveSheet close circle={circle} members={members} onClose={sheet.close} /> : null}
    </Card>
  );
}
