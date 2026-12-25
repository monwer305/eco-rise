// Blocking someone I share a circle with: we stop seeing each other's names, everywhere.
import { Button, Notice, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { blocksKey, type Member } from "../api/circles";
import { unwrap } from "../api/errors";
import { SheetStep } from "../components/SheetStep";
import { useApi } from "../session/SessionProvider";
import { useAction } from "./useAction";

export function BlockForm({ circleId, member, onReport }: { circleId: string; member: Member; onReport: () => void }) {
  const api = useApi();
  const client = useQueryClient();
  const action = useAction();
  const [blocked, setBlocked] = useState(false);

  async function block() {
    const params = { path: { circle_id: circleId, member_id: member.id } };
    const worked = await action.run(
      () => unwrap(api.POST("/v1/circles/{circle_id}/members/{member_id}/block", { params })),
      (error) => (error.kind === "not_found" ? "This person can't be blocked from here any more." : undefined),
    );
    if (!worked) return;
    setBlocked(true);
    // Names change in every circle we share.
    void client.invalidateQueries({ queryKey: ["circles"] });
    void client.invalidateQueries({ queryKey: blocksKey });
  }

  return (
    <SheetStep step={blocked ? "blocked" : "ask"}>
      {blocked ? (
        <>
          <Text variant="body">Blocked. You can unblock them in Settings. If something's wrong, you can report it to EcoRise too.</Text>
          <Button block variant="secondary" label="Report to EcoRise" onPress={onReport} />
        </>
      ) : (
        <>
          <Text variant="body">
            You'll each appear to the other as "A member" in circles you share. They aren't told, but may notice. If you or they own a circle, the other can't join it.
          </Text>
          {action.problem ? <Notice tone="danger" message={action.problem} /> : null}
          <Button block variant="danger" label="Block" loading={action.busy} onPress={() => void block()} />
        </>
      )}
    </SheetStep>
  );
}
