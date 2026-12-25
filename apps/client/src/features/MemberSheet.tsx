// What you can do about someone in a circle.
import { Button, Sheet } from "@ecorise/ui";
import { useState } from "react";
import type { Member } from "../api/circles";
import { SheetStep } from "../components/SheetStep";
import { nameOf } from "./MemberRow";
import { ReportForm } from "./ReportForm";

type Step = "menu" | "report";

export function MemberSheet({ circleId, member, onClose }: { circleId: string; member: Member; onClose: () => void }) {
  const [step, setStep] = useState<Step>("menu");
  return (
    <Sheet visible title={step === "report" ? `Report ${member.name ?? "a member"}` : nameOf(member)} onClose={onClose} testID="member-sheet">
      <SheetStep step={step}>
        {step === "report" ? (
          <ReportForm circleId={circleId} memberId={member.id} />
        ) : (
          <Button
            block
            variant="secondary"
            label="Report to EcoRise"
            onPress={() => {
              setStep("report");
            }}
          />
        )}
      </SheetStep>
    </Sheet>
  );
}
