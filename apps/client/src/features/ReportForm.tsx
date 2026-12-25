// Reporting a circle or someone in it to EcoRise. Works without names: it needs only a reason.
import type { Schemas } from "@ecorise/api-client";
import { Button, ChipGroup, Notice, Text } from "@ecorise/ui";
import { useState } from "react";
import { type AppError, unwrap } from "../api/errors";
import { SheetStep } from "../components/SheetStep";
import { useApi } from "../session/SessionProvider";
import { useAction } from "./useAction";

export type Reason = Schemas["CircleReportCreate"]["reason"];

const REASONS: readonly { value: Reason; label: string }[] = [
  { value: "harassment", label: "Harassment" },
  { value: "hate", label: "Hate" },
  { value: "sexual_content", label: "Sexual content" },
  { value: "spam", label: "Spam" },
  { value: "other", label: "Something else" },
];

/** The most open reports one person can have. */
export const tooManyReports = (error: AppError) =>
  error.code === "too_many_open_reports" ? "You have as many open reports as one person can have. EcoRise is still looking at them." : undefined;

export function ReasonPicker({ value, onChange }: { value: Reason | undefined; onChange: (reason: Reason) => void }) {
  return (
    <>
      <Text variant="label">What's wrong?</Text>
      <ChipGroup options={REASONS} value={value} onChange={onChange} accessibilityLabel="What's wrong?" required />
      <Text variant="small" tone="muted">
        EcoRise sees your report and who or what it's about. Nobody in the circle is told.
      </Text>
    </>
  );
}

/** Without `memberId`, the report is about the circle. */
export function ReportForm({ circleId, memberId }: { circleId: string; memberId?: string }) {
  const api = useApi();
  const action = useAction();
  const [reason, setReason] = useState<Reason | undefined>();
  const [sent, setSent] = useState(false);

  async function send() {
    if (!reason) return;
    const path = { params: { path: { circle_id: circleId } } };
    const body = memberId ? { reason, member_id: memberId } : { reason };
    const worked = await action.run(
      () => unwrap(api.POST("/v1/circles/{circle_id}/reports", { ...path, body })),
      (error) => {
        if (error.kind !== "not_found") return tooManyReports(error);
        return memberId ? "This person can't be reported from here any more. You can report the circle instead." : "This circle can't be reported from here.";
      },
    );
    if (worked) setSent(true);
  }

  return (
    <SheetStep step={sent ? "sent" : "form"}>
      {sent ? (
        <Text variant="body">Thanks. EcoRise will look at it.</Text>
      ) : (
        <>
          <ReasonPicker value={reason} onChange={setReason} />
          {action.problem ? <Notice tone="danger" message={action.problem} /> : null}
          <Button block label="Report to EcoRise" disabled={!reason} loading={action.busy} onPress={() => void send()} />
        </>
      )}
    </SheetStep>
  );
}
