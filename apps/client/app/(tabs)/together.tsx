// Together: everyone's shared counters over a period, and what people did. On wide screens the
// numbers and the list sit side by side.
import { SegmentedControl, Screen, sizes, Text, useTheme } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { RefreshControl, useWindowDimensions, View } from "react-native";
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
  const wide = useWindowDimensions().width >= sizes.wide;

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
      width="page"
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
      <View className={wide ? "flex-row items-end justify-between gap-8" : "gap-6"}>
        <View className="min-w-0 shrink gap-2">
          <Text variant="title">Together</Text>
          <Text variant="body" tone="muted">
            Everything everyone has logged {PERIOD_PHRASE[period]}. Nobody is named: you're all part of the count.
          </Text>
        </View>
        <View className={wide ? "w-full max-w-content shrink" : ""}>
          <SegmentedControl accessibilityLabel="Period" options={OPTIONS} value={period} onChange={setPeriod} />
        </View>
      </View>
      <OfflineNotice />
      <View className={wide ? "flex-row items-start gap-8" : "gap-6"}>
        <View className={wide ? "min-w-0 flex-1" : ""}>
          <PanelBoundary what="the shared numbers">
            <ImpactPanel period={period} units={units} />
          </PanelBoundary>
        </View>
        <View className={wide ? "min-w-0 flex-1" : ""}>
          <PanelBoundary what="what people did">
            <ActivitiesPanel
              period={period}
              units={units}
              onSeeAllTime={() => {
                setPeriod("all");
              }}
            />
          </PanelBoundary>
        </View>
      </View>
    </Screen>
  );
}
