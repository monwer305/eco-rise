// Leaving a circle, with a report if something was wrong: afterwards it's too late for one. An
// owner first says who takes over, or closes the circle for everyone.
import { Button, Checkbox, ChipGroup, Notice, Sheet, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useState } from "react";
import { circleKeys, type Circle, type Member } from "../api/circles";
import { type AppError, unwrap } from "../api/errors";
import { SheetStep } from "../components/SheetStep";
import { useApi } from "../session/SessionProvider";
import { nameOf } from "./MemberRow";
import { type Reason, ReasonPicker, tooManyReports } from "./ReportForm";
import { useAction } from "./useAction";

/** `members`: undefined while they can't be loaded. */
export interface LeaveSheetProps {
  circle: Circle;
  members: Member[] | undefined;
  /** Straight to closing it for everyone. */
  close?: boolean;
  onClose: () => void;
}

/** One choice each: several people without a name are numbered. */
function successors(members: Member[]) {
  const others = members.filter((member) => !member.is_me);
  const unnamed = others.filter((member) => member.name === null);
  return others.map((member) => ({
    value: member.id,
    label: member.name === null && unnamed.length > 1 ? `${nameOf(member)} (${String(unnamed.indexOf(member) + 1)})` : nameOf(member),
  }));
}

export function LeaveSheet({ circle, members, close: closeOnly = false, onClose }: LeaveSheetProps) {
  const api = useApi();
  const client = useQueryClient();
  const action = useAction();
  const [closing, setClosing] = useState(closeOnly);
  const [successor, setSuccessor] = useState<string | undefined>();
  const [reporting, setReporting] = useState(false);
  const [reason, setReason] = useState<Reason | undefined>();
  const params = { path: { circle_id: circle.id } };
  const owner = circle.my_role === "owner";
  const people = members ? successors(members) : [];
  const alone = owner && members !== undefined && people.length === 0;
  const chosen = people.some((person) => person.value === successor) ? successor : undefined;

  function gone() {
    client.setQueryData<Circle[] | null>(circleKeys.list, (list) => list?.filter((one) => one.id !== circle.id) ?? list);
    router.dismissTo("/circles");
    client.removeQueries({ queryKey: circleKeys.one(circle.id) });
    client.removeQueries({ queryKey: circleKeys.members(circle.id) });
    void client.invalidateQueries({ queryKey: circleKeys.list });
  }

  /** Not in it any more, whatever the reason: also when an earlier try got through unnoticed. */
  const outAlready = (error: AppError) => error.kind === "not_found" && error.code !== "successor_not_found";

  async function leave() {
    const report = reporting && reason ? { reason } : null;
    const worked = await action.run(
      async () => {
        try {
          await unwrap(api.POST("/v1/circles/{circle_id}/leave", { params, body: { successor_id: chosen ?? null, report } }));
        } catch (thrown) {
          // With a report, the page says the circle isn't available and still offers one.
          if (!report && outAlready(thrown as AppError)) return;
          throw thrown;
        }
      },
      (error) => {
        void client.invalidateQueries({ queryKey: ["circles"] });
        if (error.code === "successor_required") return "Choose who takes over first.";
        if (error.code === "successor_not_found") return "They can't take over now. Choose someone else.";
        const refused = tooManyReports(error);
        return refused ? `You haven't left yet. ${refused}` : undefined;
      },
    );
    if (worked) gone();
  }

  async function close() {
    const worked = await action.run(async () => {
      try {
        await unwrap(api.DELETE("/v1/circles/{circle_id}", { params }));
      } catch (thrown) {
        if (!outAlready(thrown as AppError)) throw thrown;
      }
    });
    if (worked) gone();
  }

  const problem = action.problem ? <Notice tone="danger" message={action.problem} /> : null;
  const closeForAll = closing || alone;
  let body;
  if (closeForAll) {
    body = (
      <>
        <Text variant="body">
          {closing ? "Nobody can open it any more, and it can't be undone." : "You're the only one here, so leaving closes it. This can't be undone."}
        </Text>
        {problem}
        {/* Alone, it's still a "leave": if someone has just joined, the API asks who takes over. */}
        <Button block variant="danger" label="Close the circle" loading={action.busy} onPress={() => void (closing ? close() : leave())} />
      </>
    );
  } else {
    body = (
      <>
        <Text variant="body">What's already counted stays in the total. You can come back with an invite.</Text>
        {owner && members ? (
          <>
            <Text variant="label">Who takes over?</Text>
            <ChipGroup options={people} value={chosen} onChange={setSuccessor} accessibilityLabel="Who takes over?" required />
          </>
        ) : null}
        {owner && !members ? <Notice message="We couldn't load who's here, so you can't choose who takes over just now." /> : null}
        <Checkbox
          label="Report this circle to EcoRise too"
          hint="Once you've left, you can't report it or anyone in it."
          checked={reporting}
          onChange={setReporting}
        />
        {reporting ? <ReasonPicker value={reason} onChange={setReason} /> : null}
        {problem}
        <Button block label="Leave" disabled={(owner && !chosen) || (reporting && !reason)} loading={action.busy} onPress={() => void leave()} />
        {owner ? (
          <Button
            variant="quiet"
            label="Close it for everyone instead"
            disabled={action.busy}
            onPress={() => {
              setClosing(true);
            }}
          />
        ) : null}
      </>
    );
  }
  return (
    <Sheet visible title={closeForAll ? "Close this circle?" : "Leave this circle?"} onClose={onClose} closeLabel="Cancel" testID="leave-sheet">
      <SheetStep step={closeForAll ? "close" : "leave"}>{body}</SheetStep>
    </Sheet>
  );
}
