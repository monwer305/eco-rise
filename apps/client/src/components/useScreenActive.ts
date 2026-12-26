// Whether this screen is the one being looked at: in focus, with the app in the foreground (web: a
// visible tab). Decorative motion stops otherwise, to save battery.
import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { AppState } from "react-native";

export function useScreenActive(): boolean {
  const [focused, setFocused] = useState(true);
  const [foreground, setForeground] = useState(AppState.currentState !== "background");
  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      return () => {
        setFocused(false);
      };
    }, []),
  );
  useEffect(() => {
    // "inactive" (iOS: the app switcher, a call) still shows the app.
    const subscription = AppState.addEventListener("change", (state) => {
      setForeground(state !== "background");
    });
    return () => {
      subscription.remove();
    };
  }, []);
  return focused && foreground;
}
