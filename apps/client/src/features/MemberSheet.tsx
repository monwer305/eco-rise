// What you can do about someone in a circle.
import { Button, Sheet } from "@ecorise/ui";
import { useState } from "react";
import type { Member } from "../api/circles";
import { SheetStep } from "../components/SheetStep";
import { BlockForm } from "./BlockForm";
import { RemoveForm } from "./RemoveForm";
import { ReportForm } from "./ReportForm";

type Step = "menu" | "report" | "block" | "remove";

export interface MemberSheetProps {
  circleId: string;
  member: Member;
  /** From distinctNames, as in the list. */
  name: string;
  /** I own the circle, so I can also take them out. */
  owner: boolean;
  onClose: () => void;
}

export function MemberSheet({ circleId, member, name, owner, onClose }: MemberSheetProps) {
  const [step, setStep] = useState<Step>("menu");
  const them = name === "A member" ? "this person" : name;
  const titles: Record<Step, string> = { menu: name, report: `Report ${them}`, block: `Block ${them}?`, remove: `Remove ${them}?` };
  const go = (next: Step) => () => {
    setStep(next);
  };
  return (
    <Sheet visible title={titles[step]} onClose={onClose} testID="member-sheet">
      <SheetStep step={step}>
        {step === "report" ? <ReportForm circleId={circleId} memberId={member.id} /> : null}
        {step === "block" ? <BlockForm circleId={circleId} member={member} onReport={go("report")} /> : null}
        {step === "remove" ? <RemoveForm circleId={circleId} member={member} onDone={onClose} /> : null}
        {step === "menu" ? (
          <>
            <Button block variant="secondary" label="Report to EcoRise" onPress={go("report")} />
            <Button block variant="secondary" label="Block" onPress={go("block")} />
            {owner ? <Button block variant="secondary" label="Remove from the circle" onPress={go("remove")} /> : null}
          </>
        ) : null}
      </SheetStep>
    </Sheet>
  );
}
