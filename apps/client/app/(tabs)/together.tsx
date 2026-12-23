// Together (read-only for now): everyone's shared counters over a period, and what people did.
import { SegmentedControl, Screen, Text, useTheme } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { RefreshControl, View } from "react-native";
import { useProfile } from "../../src/api/queries";
import { OfflineNotice } from "../../src/components/OfflineNotice";
import { PanelBoundary } from "../../src/components/PanelBoundary";
import { ActivitiesPanel } from "../../src/features/ActivitiesPanel";
import { ImpactPanel } from "../../src/features/ImpactPanel";
import { PERIOD_LABEL, PERIOD_PHRASE, type Period } from "../../src/format";

const PERIODS: Period[] = ["today", "week", "month", "all"];
const OPTIONS = PERIODS.map((value) => ({ value, label: PERIOD_LABEL[value] }));

export default function Together() {
  const [period, setPeriod] = useState<Period>("today");
  const [refreshing, setRefreshing] = useState(false);
  const queryClient = useQueryClient();
  const { colors } = useTheme();
  const profile = useProfile();
  const units = profile.data?.settings.units ?? "metric";

  async function refresh() {
    setRefreshing(true);
    try {
      await queryClient.refetchQueries({ queryKey: ["community"] });
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <Screen
      testID="together"
      edges={["top", "left", "right"]}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => {
            void refresh();
          }}
          tintColor={colors.accent}
          colors={[colors.accent]}
        />
      }
    >
      <View className="gap-2">
        <Text variant="title">Together</Text>
        <Text variant="body" tone="muted">
          Everything everyone has logged {PERIOD_PHRASE[period]}. Nobody is named: you're all part of the count.
        </Text>
      </View>
      <SegmentedControl accessibilityLabel="Period" options={OPTIONS} value={period} onChange={setPeriod} />
      <OfflineNotice />
      <PanelBoundary what="the shared numbers">
        <ImpactPanel period={period} units={units} />
      </PanelBoundary>
      <PanelBoundary what="what people did">
        <ActivitiesPanel
          period={period}
          units={units}
          onSeeAllTime={() => {
            setPeriod("all");
          }}
        />
      </PanelBoundary>
    </Screen>
  );
}
