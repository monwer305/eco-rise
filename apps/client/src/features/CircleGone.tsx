// A circle that isn't available to me: closed, never mine or not mine any more. The API doesn't
// say which, and neither do we. Reporting stays offered: someone its owner removed may still
// report the circle for a while (ADR 0013).
import { Button, Sheet, Text } from "@ecorise/ui";
import { router } from "expo-router";
import { View } from "react-native";
import { useSheet } from "../components/useSheet";
import { ReportForm } from "./ReportForm";

export function CircleGone({ id }: { id: string }) {
  const sheet = useSheet<"report">();
  return (
    <View className="gap-4" testID="circle-gone">
      <Text variant="title">This circle isn't available to you</Text>
      <Button
        label="See my circles"
        onPress={() => {
          router.dismissTo("/circles");
        }}
      />
      <Button
        variant="quiet"
        label="Report this circle"
        onPress={() => {
          sheet.show("report");
        }}
      />
      {sheet.open ? (
        <Sheet visible title="Report this circle" onClose={sheet.close} testID="report-sheet">
          <ReportForm circleId={id} />
        </Sheet>
      ) : null}
    </View>
  );
}
