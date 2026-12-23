// Warn before leaving a form with unsaved changes: the browser's own prompt on web, a dialog
// before the screen is removed on iOS and Android.
import { usePreventRemove, useNavigation } from "expo-router";
import { useEffect } from "react";
import { Alert, Platform } from "react-native";

export function useUnsavedChangesWarning(dirty: boolean): void {
  const navigation = useNavigation();
  useEffect(() => {
    if (Platform.OS !== "web" || !dirty) return undefined;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener("beforeunload", handler);
    return () => {
      window.removeEventListener("beforeunload", handler);
    };
  }, [dirty]);
  usePreventRemove(Platform.OS !== "web" && dirty, ({ data }) => {
    Alert.alert("Leave without saving?", "What you typed here will be lost.", [
      { text: "Stay", style: "cancel" },
      {
        text: "Leave",
        style: "destructive",
        onPress: () => {
          navigation.dispatch(data.action);
        },
      },
    ]);
  });
}
