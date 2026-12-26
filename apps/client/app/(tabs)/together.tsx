// Together: everyone's shared counters over a period, and what people did. On wide screens the
// numbers and the list sit side by side.
import { Band, SegmentedControl, Screen, sizes, Text, useTheme } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Animated, RefreshControl, useWindowDimensions, View } from "react-native";
import { useProfile } from "../../src/api/queries";
import { OfflineNotice } from "../../src/components/OfflineNotice";
import { PanelBoundary } from "../../src/components/PanelBoundary";
import { ActivitiesPanel } from "../../src/features/ActivitiesPanel";
import { GoalCard } from "../../src/features/CommunityGoal";
import { BandMeadow, BandNumbers, ImpactComparison, ImpactInColour, ImpactPanel } from "../../src/features/ImpactPanel";
import { LatelyTogether } from "../../src/features/LatelyTogether";
import { PERIOD_LABEL, PERIOD_SHORT, type Period } from "../../src/format";

const PERIODS: Period[] = ["today", "week", "month", "all"];
const OPTIONS = PERIODS.map((value) => ({ value, label: PERIOD_SHORT[value], accessibilityLabel: PERIOD_LABEL[value] }));

export default function Together() {
  const [period, setPeriod] = useState<Period>("today");
  const [scrollY] = useState(() => new Animated.Value(0));
  const [refreshing, setRefreshing] = useState(false);
  const queryClient = useQueryClient();
  const { colors } = useTheme();
  const profile = useProfile();
  const units = profile.data?.settings.units ?? "metric";
  const { width } = useWindowDimensions();
  const wide = width >= sizes.wide;
  const inColour = width < sizes.tilesWide;
  const comparison = inColour ? (
    <PanelBoundary what="the comparison">
      <ImpactComparison period={period} units={units} />
    </PanelBoundary>
  ) : null;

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
      edges={wide ? ["top", "left", "right"] : ["left", "right"]}
      width="page"
      scrollY={scrollY}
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
      {/* The hero band: who we are together right now, with the meadow along its foot. */}
      <Band testID="together-band" sky foot={<BandMeadow period={period} scrollY={scrollY} />}>
        <View className="gap-1">
          <Text variant="heading" tone="onBand">
            Together
          </Text>
          <Text variant="small" tone="onBand">
            Everything everyone logged. Nobody is named.
          </Text>
        </View>
        <SegmentedControl accessibilityLabel="Period" tone="band" options={OPTIONS} value={period} onChange={setPeriod} />
        <PanelBoundary what="the shared numbers">
          <BandNumbers period={period} />
        </PanelBoundary>
      </Band>
      <OfflineNotice />
      {inColour ? (
        <PanelBoundary what="what it adds up to">
          <ImpactInColour period={period} units={units} />
        </PanelBoundary>
      ) : null}
      <View className={wide ? "flex-row items-start gap-8" : "gap-6"}>
        {/* The goal first: on wide screens it heads the numbers' column, at the column's width. */}
        <View className={wide ? "min-w-0 flex-1 gap-6" : "gap-6"}>
          <PanelBoundary what="the community goal">
            <GoalCard units={units} />
          </PanelBoundary>
          {/* Then the people doing it now: always today, whatever the period. */}
          <PanelBoundary what="what people are doing lately">
            <LatelyTogether wide={wide} />
          </PanelBoundary>
          {inColour ? null : (
            <PanelBoundary what="what it adds up to">
              <ImpactPanel period={period} units={units} />
            </PanelBoundary>
          )}
          {wide ? null : comparison}
        </View>
        <View className={wide ? "min-w-0 flex-1 gap-6" : ""}>
          {wide ? comparison : null}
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
