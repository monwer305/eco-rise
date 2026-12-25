// Leaving a circle, with a report if something was wrong: afterwards it's too late for one. An
// owner first says who takes over, or closes the circle for everyone; a report goes before that,
// and refused, it stops the closing. Once it has gone, only the closing is tried again.
import { Button, Checkbox, ChipGroup, Notice, Sheet, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useState } from "react";
import { circleKeys, type Circle, type Member } from "../api/circles";
import { type AppError, unwrap } from "../api/errors";
import { SheetStep } from "../components/SheetStep";
import { useApi } from "../session/SessionProvider";
import { distinctNames } from "./memberNames";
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

/** Everyone but me, by the same name or number as in the list. */
function successors(members: Member[]) {
  const names = distinctNames(members);
  return members.map(({ id, is_me }, index) => ({ value: id, label: names[index] ?? "A member", is_me })).filter((person) => !person.is_me);
}

export function LeaveSheet({ circle, members, close: closeOnly = false, onClose }: LeaveSheetProps) {
  const api = useApi();
  const client = useQueryClient();
  const action = useAction();
  const [closing, setClosing] = useState(closeOnly);
  const [confirming, setConfirming] = useState(false);
  const [successor, setSuccessor] = useState<string | undefined>();
  const [reporting, setReporting] = useState(false);
  const [reason, setReason] = useState<Reason | undefined>();
  const [reported, setReported] = useState(false);
  const params = { path: { circle_id: circle.id } };
  const owner = circle.my_role === "owner";
  const people = members ? successors(members) : [];
  const alone = owner && members !== undefined && people.length === 0;
  const chosen = people.find((person) => person.value === successor);
  const report = reporting && reason ? { reason } : null;

  function gone() {
    client.setQueryData<Circle[] | null>(circleKeys.list, (list) => list?.filter((one) => one.id !== circle.id) ?? list);
    router.dismissTo("/circles");
    client.removeQueries({ queryKey: circleKeys.one(circle.id) });
    client.removeQueries({ queryKey: circleKeys.members(circle.id) });
    client.removeQueries({ queryKey: circleKeys.removals(circle.id) });
    void client.invalidateQueries({ queryKey: circleKeys.list });
  }

  /** Not in it any more, whatever the reason: also when an earlier try got through unnoticed. */
  const outAlready = (error: AppError) => error.kind === "not_found" && error.code !== "successor_not_found";

  async function leave() {
    const worked = await action.run(
      async () => {
        try {
          await unwrap(api.POST("/v1/circles/{circle_id}/leave", { params, body: { successor_id: chosen?.value ?? null, report } }));
        } catch (thrown) {
          // With a report, the page says the circle isn't available and still offers one.
          if (!report && outAlready(thrown as AppError)) return;
          throw thrown;
        }
      },
      (error) => {
        void client.invalidateQueries({ queryKey: ["circles"] });
        setConfirming(false);
        if (error.code === "successor_required") return "Choose who takes over first.";
        if (error.code === "successor_not_found") return "They can't take over now. Choose someone else.";
        const refused = tooManyReports(error);
        return refused ? `You haven't left yet. ${refused}` : undefined;
      },
    );
    if (worked) gone();
  }

  async function close() {
    let sending = false;
    const worked = await action.run(
      async () => {
        // Afterwards there's no circle to report. Sent again after a failure, it stays one report.
        if (report && !reported) {
          sending = true;
          await unwrap(api.POST("/v1/circles/{circle_id}/reports", { params, body: report }));
          sending = false;
          setReported(true);
        }
        try {
          await unwrap(api.DELETE("/v1/circles/{circle_id}", { params }));
        } catch (thrown) {
          if (!outAlready(thrown as AppError)) throw thrown;
        }
      },
      (error) => {
        void client.invalidateQueries({ queryKey: ["circles"] });
        if (!sending) return undefined;
        // Closed by an earlier try, or by someone else: we can't tell.
        if (error.kind === "not_found") return "We couldn't send your report: this circle isn't available to you any more.";
        return `The circle isn't closed. ${tooManyReports(error) ?? "We couldn't send your report. Try again."}`;
      },
    );
    if (worked) gone();
  }

  const problem = action.problem ? <Notice tone="danger" message={action.problem} /> : null;
  const closeForAll = closing || alone;
  const askReport = (hint: string) => (
    <>
      <Checkbox label="Report this circle to EcoRise too" hint={hint} checked={reporting} onChange={setReporting} />
      {reporting ? <ReasonPicker value={reason} onChange={setReason} /> : null}
    </>
  );
  const unfinished = reporting && !reason;
  let body;
  if (closeForAll) {
    body = (
      <>
        <Text variant="body">
          {closing ? "Nobody can open it any more." : "You're the only one here, so leaving closes it."} Once it's closed, nobody can report it, and it can't be undone.
        </Text>
        {reported ? <Text variant="body">EcoRise has your report.</Text> : askReport("It goes to EcoRise before the circle closes.")}
        {problem}
        {/* Alone, it's still a "leave": if someone has just joined, the API asks who takes over. */}
        <Button block variant="danger" label="Close the circle" disabled={unfinished} loading={action.busy} onPress={() => void (closing ? close() : leave())} />
      </>
    );
  } else if (confirming && chosen) {
    body = (
      <>
        <Text variant="body">
          {`${chosen.label} becomes the owner: they can rename the circle, remove people and close it. The invite code you have now stops working; if they make a new one, anyone who has it sees their name.`}
        </Text>
        {problem}
        <Button block label="Hand over and leave" loading={action.busy} onPress={() => void leave()} />
      </>
    );
  } else {
    body = (
      <>
        <Text variant="body">What's already counted stays in the total. You can come back with an invite.</Text>
        {owner && members ? (
          <>
            <Text variant="label">Who takes over?</Text>
            <ChipGroup options={people} value={chosen?.value} onChange={setSuccessor} accessibilityLabel="Who takes over?" required />
          </>
        ) : null}
        {owner && !members ? <Notice message="We couldn't load who's here, so you can't choose who takes over just now." /> : null}
        {askReport("Once you've left, you can't report it or anyone in it.")}
        {problem}
        <Button
          block
          label="Leave"
          disabled={(owner && !chosen) || unfinished}
          loading={action.busy}
          onPress={() => {
            if (owner) setConfirming(true);
            else void leave();
          }}
        />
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
  const step = closeForAll ? "close" : confirming && chosen ? "confirm" : "leave";
  const title = { close: "Close this circle?", confirm: `Hand over to ${chosen?.label ?? ""}?`, leave: "Leave this circle?" }[step];
  return (
    <Sheet visible title={title} onClose={onClose} closeLabel="Cancel" testID="leave-sheet">
      <SheetStep step={step}>{body}</SheetStep>
    </Sheet>
  );
}
