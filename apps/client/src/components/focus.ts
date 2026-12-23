// Moving focus for keyboard and screen-reader users: to the first problem in a form, or to the
// result after it's sent. Web focuses the element (it needs tabIndex -1 if it isn't a control);
// iOS and Android move the screen reader's focus.
import type { ComponentRef } from "react";
import { AccessibilityInfo, Platform, type View } from "react-native";

export type FocusTarget = ComponentRef<typeof View>;

export function moveFocus(node: FocusTarget | null): void {
  if (!node) return;
  if (Platform.OS === "web") {
    (node as unknown as { focus: () => void }).focus();
    return;
  }
  AccessibilityInfo.sendAccessibilityEvent(node, "focus");
}
