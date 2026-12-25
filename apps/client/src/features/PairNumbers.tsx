// Two people in a circle: its numbers would show each what the other did, so both have to agree
// first (ADR 0013). My tick is mine alone; whether they agreed shows only in what comes of it.
import type { Schemas } from "@ecorise/api-client";
import { Card, Checkbox, Notice, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { circleKeys } from "../api/circles";
import { unwrap } from "../api/errors";
import { useApi } from "../session/SessionProvider";
import { useAction } from "./useAction";

type Circle = Schemas["CircleDetail"];

function outcome(circle: Circle): string | null {
  if (!circle.show_pair_totals) return null;
  return circle.numbers.state === "pair_not_agreed" ? "You've agreed. Numbers show once you both have." : "You've both agreed. Untick this to hide the numbers from both of you.";
}

export function PairNumbers({ circle }: { circle: Circle }) {
  const api = useApi();
  const client = useQueryClient();
  const action = useAction();
  const key = circleKeys.one(circle.id);
  const said = action.busy ? null : outcome(circle);

  async function agree(show: boolean) {
    if (action.busy) return;
    const tick = (value: boolean) => client.setQueryData<Circle | null>(key, (now) => now && { ...now, show_pair_totals: value });
    // An older answer on its way must not undo the tick.
    await client.cancelQueries({ queryKey: key });
    tick(show);
    const worked = await action.run(
      () => unwrap(api.PUT("/v1/circles/{circle_id}/pair-totals", { params: { path: { circle_id: circle.id } }, body: { show } })),
      (error) => (error.code === "not_a_pair" ? "This is only for a circle of two." : undefined),
    );
    if (!worked) tick(!show);
    void client.invalidateQueries({ queryKey: ["circles"] });
  }

  return (
    <Card testID="pair-numbers">
      <Text variant="heading">Just the two of you</Text>
      <Text variant="body">With two of you, a total shows each what the other did. Numbers show only if you both agree.</Text>
      <Checkbox
        label="Show our numbers"
        hint="This ends when someone joins or leaves."
        checked={circle.show_pair_totals}
        onChange={(show) => void agree(show)}
      />
      <Text variant="small" tone="muted" accessibilityLiveRegion="polite" className={said ? "" : "hidden"}>
        {said}
      </Text>
      {action.problem ? <Notice tone="danger" message={`We couldn't save that, so nothing changed. ${action.problem}`} /> : null}
    </Card>
  );
}
