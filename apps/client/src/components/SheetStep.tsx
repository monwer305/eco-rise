// One step of a sheet. When another replaces it, the button just pressed is gone: focus moves to
// the new step (opening the sheet is its own job).
import { useEffect, useRef, type ReactNode } from "react";
import { View } from "react-native";
import { moveFocus, type FocusTarget } from "./focus";

export function SheetStep({ step, children }: { step: string; children: ReactNode }) {
  const content = useRef<FocusTarget>(null);
  const last = useRef(step);
  useEffect(() => {
    if (last.current !== step) moveFocus(content.current);
    last.current = step;
  }, [step]);
  return (
    <View ref={content} tabIndex={-1} accessibilityLiveRegion="polite" className="gap-4 web:outline-none">
      {children}
    </View>
  );
}
