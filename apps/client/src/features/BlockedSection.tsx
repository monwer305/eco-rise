// People I blocked, in Settings. Blocking happens in a circle, so without circles this isn't there.
import { Card, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { blocksKey, useBlocks, useCirclesOn } from "../api/circles";
import { unwrap } from "../api/errors";
import { useApi } from "../session/SessionProvider";
import { PastPeople } from "./PastPeople";

export function BlockedSection() {
  return useCirclesOn() ? <Blocked /> : null;
}

function Blocked() {
  const api = useApi();
  const client = useQueryClient();
  const blocks = useBlocks();
  return (
    <Card testID="blocked-people">
      <Text variant="heading">Blocked people</Text>
      <Text variant="small" tone="muted">
        In circles you share, you each appear to the other as "A member". They aren't told.
      </Text>
      <PastPeople
        query={blocks}
        people={blocks.data?.map(({ id, name_then, created_at }) => ({ id, name: name_then, at: created_at }))}
        what="Blocked"
        empty="You haven't blocked anyone."
        undo="Unblock"
        confirm={(name) =>
          `Unblock ${name}? You may see each other's names again. With a code, they can join circles you own, and you can join theirs. To block them again, you'd need to share a circle.`
        }
        onUndo={({ id }) => unwrap(api.DELETE("/v1/blocks/{block_id}", { params: { path: { block_id: id } } }))}
        onSettled={() => {
          void client.invalidateQueries({ queryKey: blocksKey });
          void client.invalidateQueries({ queryKey: ["circles"] });
        }}
      />
    </Card>
  );
}
