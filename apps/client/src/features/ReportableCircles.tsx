// Below my circles: the ones I'm no longer in and can still report (ADR 0013). It never says why
// I'm not in one, who did it, or whether I can come back.
import { Button, Card, Notice, Sheet, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { View } from "react-native";
import { circleKeys, useReportableCircles, type ReportableCircle } from "../api/circles";
import { messageFor } from "../api/errors";
import { moveFocus, type FocusTarget } from "../components/focus";
import { useSheet } from "../components/useSheet";
import { ReportForm } from "./ReportForm";

const day = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "long", year: "numeric" });

export function ReportableCircles() {
  const client = useQueryClient();
  const query = useReportableCircles();
  const sheet = useSheet<ReportableCircle>();
  const section = useRef<FocusTarget>(null);
  /** The report came too late, so the button that opened the sheet may be gone when it closes. */
  const tooLate = useRef(false);
  const open = sheet.open !== null;
  useEffect(() => {
    if (open || !tooLate.current) return;
    tooLate.current = false;
    moveFocus(section.current);
  }, [open]);
  const items = query.data ?? [];

  return (
    <View ref={section} testID="reportable-section" tabIndex={-1} className="gap-4 web:outline-none">
      {query.isError ? (
        <Notice
          testID="reportable-failed"
          tone="warning"
          message={`We couldn't check for circles you're no longer in. ${messageFor(query.error)}`}
          action={{ label: "Try again", loading: query.isFetching, onPress: () => void query.refetch() }}
        />
      ) : null}
      {items.length > 0 ? (
        <Card testID="reportable">
          <Text variant="heading">Circles you're no longer in</Text>
          {items.map((circle) => (
            <View key={circle.circle_id} testID="reportable-row" className="flex-row flex-wrap items-center gap-2">
              <View className="min-w-0 flex-1 gap-1">
                <Text variant="body">{circle.name}</Text>
                <Text variant="small" tone="muted">
                  {`You can report it until ${day.format(new Date(circle.report_until))}.`}
                </Text>
              </View>
              <Button
                variant="secondary"
                label="Report"
                accessibilityLabel={`Report: ${circle.name}`}
                onPress={() => {
                  sheet.show(circle);
                }}
              />
            </View>
          ))}
        </Card>
      ) : null}
      {sheet.open ? (
        <Sheet visible title="Report this circle" onClose={sheet.close} testID="report-sheet">
          <Text variant="body">{sheet.open.name}</Text>
          <ReportForm
            circleId={sheet.open.circle_id}
            onTooLate={() => {
              tooLate.current = true;
              void client.invalidateQueries({ queryKey: circleKeys.reportable });
            }}
          />
        </Sheet>
      ) : null}
    </View>
  );
}
