// Together's headline. People first: how many took part over the period, drawn as a field of
// sprouts that only grows. Then one tile per metric, always in the same order (never ranked),
// each with its own icon and a gentle count-up; and one honest comparison (CO₂ as distance not
// driven, "about", with how we work it out). Old numbers stay on screen while new ones load.
import { Button, Card, IconBadge, LoadingRegion, Notice, PeopleField, Sheet, Skeleton, sizes, Tally, Text, typeScale, type IconName, type Tint } from "@ecorise/ui";
import { useState } from "react";
import { View } from "react-native";
import { messageFor } from "../api/errors";
import { useCommunityImpact } from "../api/queries";
import {
  CAR_KG_CO2_PER_KM,
  distanceNotDriven,
  formatCount,
  formatImpact,
  IMPACT_METRICS,
  metricDisplay,
  nothingYet,
  people,
  PERIOD_PHRASE,
  type ImpactMetric,
  type Period,
  type Units,
} from "../format";

const METRIC_LOOK: Record<ImpactMetric, { icon: IconName; tint: Tint }> = {
  co2_kg: { icon: "air", tint: "sky" },
  water_l: { icon: "water", tint: "sky" },
  waste_kg: { icon: "waste", tint: "leaf" },
  trees: { icon: "nature", tint: "green" },
};

export function ImpactPanel({ period, units }: { period: Period; units: Units }) {
  const impact = useCommunityImpact(period);
  const phrase = PERIOD_PHRASE[period];

  if (impact.isPending) {
    return (
      <Card>
        <LoadingRegion label="Loading what everyone did">
          <Skeleton height={typeScale.display.lineHeight} width="35%" />
          <Skeleton height={typeScale.body.lineHeight} width="70%" />
          <Skeleton height={typeScale.display.lineHeight} rounded="md" />
        </LoadingRegion>
      </Card>
    );
  }

  if (impact.isError && !impact.data) {
    return (
      <Notice
        tone="danger"
        title="We couldn't load the shared numbers"
        message={messageFor(impact.error)}
        action={{
          label: "Try again",
          loading: impact.isFetching,
          onPress: () => {
            void impact.refetch();
          },
        }}
      />
    );
  }

  const data = impact.data;
  const stale = impact.isError;

  if (data.people === 0) {
    return (
      <Card testID="impact-empty" tone="field">
        <Text variant="heading">Be the first {period === "all" ? "to start the count" : phrase}.</Text>
        <Text variant="body" tone="muted">
          {nothingYet("Nothing's been logged", period)}. Whatever anyone does next starts the count.
        </Text>
      </Card>
    );
  }

  const metrics = IMPACT_METRICS.filter((metric) => (data.impact[metric] ?? 0) > 0);
  const description = `took part ${phrase}`;
  return (
    <View testID="impact" className="gap-4">
      <Card className="gap-4">
        <View className="gap-1">
          <Tally value={data.people} format={formatCount} accessibilityLabel={`${people(data.people)} ${description}`} />
          <Text variant="subheading">
            {data.people === 1 ? "person" : "people"} took part {phrase}
          </Text>
          <Text variant="small" tone="muted" numeric>
            {formatCount(data.logs)} good {data.logs === 1 ? "thing" : "things"} done together
            {data.cheers > 0 ? ` · ${formatCount(data.cheers)} ${data.cheers === 1 ? "cheer" : "cheers"} given` : ""}
          </Text>
        </View>
        <PeopleField people={data.people} peopleLabel={people(data.people)} description={description} testID="people-field" />
      </Card>
      {metrics.length > 0 ? (
        <View className="flex-row flex-wrap gap-3">
          {metrics.map((metric) => (
            <MetricTile key={metric} metric={metric} total={data.impact[metric] ?? 0} units={units} />
          ))}
        </View>
      ) : null}
      <DistanceComparison co2Kg={data.impact.co2_kg ?? 0} units={units} />
      {stale ? (
        <Notice
          tone="warning"
          message="We couldn't refresh these numbers. They're the last ones we had."
          action={{
            label: "Try again",
            loading: impact.isFetching,
            onPress: () => {
              void impact.refetch();
            },
          }}
        />
      ) : null}
    </View>
  );
}

function MetricTile({ metric, total, units }: { metric: ImpactMetric; total: number; units: Units }) {
  const look = METRIC_LOOK[metric];
  const display = metricDisplay(metric, total, units);
  return (
    <Card testID={`metric-${metric}`} className="gap-2 p-4" style={{ flexGrow: 1, flexBasis: "40%", minWidth: sizes.tile }}>
      <IconBadge icon={look.icon} tint={look.tint} size={36} />
      <Tally size="heading" value={total} format={display.format} accessibilityLabel={formatImpact(metric, total, units)} />
      <Text variant="small" tone="muted">
        {display.unit}
      </Text>
    </Card>
  );
}

function DistanceComparison({ co2Kg, units }: { co2Kg: number; units: Units }) {
  const [open, setOpen] = useState(false);
  const distance = distanceNotDriven(co2Kg, units);
  if (!distance) return null;
  return (
    <Card tone="soft" testID="comparison" className="gap-2">
      <View className="flex-row items-center gap-3">
        <IconBadge icon="transport" tint="sky" size={36} />
        <Text variant="subheading" numeric className="min-w-0 flex-1">
          That's {distance}.
        </Text>
      </View>
      <Button
        variant="quiet"
        label="How we work this out"
        onPress={() => {
          setOpen(true);
        }}
      />
      <Sheet
        visible={open}
        title="How we work this out"
        onClose={() => {
          setOpen(false);
        }}
        testID="comparison-sheet"
      >
        <Text variant="body">
          We divide the CO₂ everyone saved by {String(CAR_KG_CO2_PER_KM)} kg, about what an average car emits for each kilometre it's driven.
        </Text>
        <Text variant="body" tone="muted">
          The figure comes from the UK Government's greenhouse gas conversion factors (DESNZ and Defra), for an average car of unknown fuel type. Real cars and journeys vary, so we say "about": it's a sense of size, not a measurement.
        </Text>
      </Sheet>
    </Card>
  );
}
