// An inline message next to what it's about: an error with a one-tap retry, a gentle info line,
// a warning. Errors are announced as alerts; the rest politely.
import { useEffect } from "react";
import { AccessibilityInfo, Platform, View } from "react-native";
import { Button } from "./Button";
import { Text, type TextTone } from "./Text";

export type NoticeTone = "info" | "success" | "warning" | "danger";

const borderClass: Record<NoticeTone, string> = {
  info: "border-info",
  success: "border-success",
  warning: "border-warning",
  danger: "border-danger",
};

export interface NoticeProps {
  tone?: NoticeTone;
  title?: string;
  message: string;
  action?: { label: string; onPress: () => void; loading?: boolean };
  testID?: string;
}

export function Notice({ tone = "info", title, message, action, testID }: NoticeProps) {
  const textTone: TextTone = tone;
  // iOS has no live regions: announce an error when it appears (web and Android use the role).
  useEffect(() => {
    if (tone === "danger" && Platform.OS === "ios") AccessibilityInfo.announceForAccessibility(message);
  }, [tone, message]);
  return (
    <View
      testID={testID}
      accessibilityRole={tone === "danger" ? "alert" : "summary"}
      accessibilityLiveRegion={tone === "danger" ? "assertive" : "polite"}
      className={`gap-2 rounded-lg border-l-4 bg-surface-elevated p-4 ${borderClass[tone]}`}
    >
      {title ? (
        <Text variant="label" tone={textTone}>
          {title}
        </Text>
      ) : null}
      <Text variant="small">{message}</Text>
      {action ? <Button variant="secondary" label={action.label} onPress={action.onPress} loading={action.loading ?? false} /> : null}
    </View>
  );
}
