// What you can do about someone in a circle.
import { Button, Sheet } from "@ecorise/ui";
import { useState } from "react";
import type { Member } from "../api/circles";
import { SheetStep } from "../components/SheetStep";
import { BlockForm } from "./BlockForm";
import { ReportForm } from "./ReportForm";

type Step = "menu" | "report" | "block";

export function MemberSheet({ circleId, member, name, onClose }: { circleId: string; member: Member; name: string; onClose: () => void }) {
  const [step, setStep] = useState<Step>("menu");
  const them = name === "A member" ? "this person" : name;
  const titles: Record<Step, string> = { menu: name, report: `Report ${them}`, block: `Block ${them}?` };
  const go = (next: Step) => () => {
    setStep(next);
  };
  return (
    <Sheet visible title={titles[step]} onClose={onClose} testID="member-sheet">
      <SheetStep step={step}>
        {step === "report" ? <ReportForm circleId={circleId} memberId={member.id} /> : null}
        {step === "block" ? <BlockForm circleId={circleId} member={member} onReport={go("report")} /> : null}
        {step === "menu" ? (
          <>
            <Button block variant="secondary" label="Report to EcoRise" onPress={go("report")} />
            <Button block variant="secondary" label="Block" onPress={go("block")} />
          </>
        ) : null}
      </SheetStep>
    </Sheet>
  );
}
