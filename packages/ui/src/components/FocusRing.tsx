// A visible focus ring for keyboard users (web, and hardware keyboards on tablets): a 2 px deep
// green outline around the control, 3:1 or more against every surface in both themes.
import { useCallback, useState } from "react";

export function useFocusRing(): {
  focused: boolean;
  onFocus: () => void;
  onBlur: () => void;
  ringClass: string;
} {
  const [focused, setFocused] = useState(false);
  const onFocus = useCallback(() => {
    setFocused(true);
  }, []);
  const onBlur = useCallback(() => {
    setFocused(false);
  }, []);
  return { focused, onFocus, onBlur, ringClass: focused ? "border-2 border-accent" : "border-2 border-transparent" };
}
