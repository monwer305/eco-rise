// One step of a sheet. When another replaces it, the button just pressed is gone: focus moves to
// the new step (opening the sheet is its own job). With `focus`, already when it
// appears, for a question that takes a button's place.
import { useEffect, useRef, type ReactNode } from "react";
import { View } from "react-native";
import { moveFocus, type FocusTarget } from "./focus";

export function SheetStep({ step = "", focus = false, children }: { step?: string; focus?: boolean; children: ReactNode }) {
  const content = useRef<FocusTarget>(null);
  const last = useRef<string | null>(focus ? null : step);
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
