// A visible focus ring for keyboard users (web, and hardware keyboards on tablets): a 2 px ring
// 2 px outside the control (the wrapper's border and padding), deep green on the page or the
// band's text colour on the band, 3:1 or more against what's behind it. Only for keyboard focus:
// on web a click or tap doesn't show it (`:focus-visible`); on iOS and Android, controls only
// receive focus from a keyboard or switch access anyway.
import { useCallback, useState } from "react";
import { Platform } from "react-native";

/** Whether a focus event came from the keyboard (web: `:focus-visible`; native: always). */
function fromKeyboard(event: unknown): boolean {
  if (Platform.OS !== "web") return true;
  const target = (event as { target?: unknown } | undefined)?.target as { matches?: (selector: string) => boolean } | undefined;
  if (!target || typeof target.matches !== "function") return true;
  try {
    return target.matches(":focus-visible");
  } catch {
    return true;
  }
}

export function useFocusRing(tone: "page" | "band" = "page"): {
  focused: boolean;
  onFocus: (event?: unknown) => void;
  onBlur: () => void;
  ringClass: string;
  /** The same ring drawn over a `relative` wrapper's edge, taking no room (tight rows). */
  overlayClass: string;
} {
  const [focused, setFocused] = useState(false);
  const onFocus = useCallback((event?: unknown) => {
    setFocused(fromKeyboard(event));
  }, []);
  const onBlur = useCallback(() => {
    setFocused(false);
  }, []);
  const colour = tone === "band" ? "border-on-band" : "border-accent";
  // p-[2px] is the ring's offset (2 px, like its width): always there, so nothing moves on focus.
  return {
    focused,
    onFocus,
    onBlur,
    ringClass: `border-2 p-[2px] ${focused ? colour : "border-transparent"}`,
    overlayClass: `pointer-events-none absolute -inset-1 border-2 ${focused ? colour : "border-transparent"}`,
  };
}
