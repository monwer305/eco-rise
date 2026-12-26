// The system's "reduce motion" setting, live. Count-ups, press scale and skeleton pulses check
// it and turn themselves off.
import { useEffect, useState } from "react";
import { AccessibilityInfo } from "react-native";

/** Null until the system has answered (a moment after mounting): wait with motion that starts by itself. */
export function useReducedMotionSetting(): boolean | null {
  const [reduced, setReduced] = useState<boolean | null>(null);
  useEffect(() => {
    let active = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((value) => {
        if (active) setReduced(value);
      })
      .catch(() => {
        // Not available on this platform: keep motion on, as the system default.
        if (active) setReduced(false);
      });
    const subscription = AccessibilityInfo.addEventListener("reduceMotionChanged", setReduced);
    return () => {
      active = false;
      subscription.remove();
    };
  }, []);
  return reduced;
}

/** For motion that answers a person: on until the system says otherwise. */
export function useReducedMotion(): boolean {
  return useReducedMotionSetting() ?? false;
}
