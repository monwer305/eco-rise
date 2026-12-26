// Together's numbers. In the hero band: people first (the count, counting up once) and the
// meadow, which only grows. Under it: one tile per metric, always in the same order (never
// ranked), each in its own colour, and one honest comparison (CO₂ as distance not driven, "about",
// with how we work it out). Old numbers stay while new ones load. From `sizes.tilesWide` on the
// tiles are still the plain ones, beside what people did (`ImpactPanel`).
import { Button, Card, Icon, IconBadge, ImpactTile, ImpactTiles, impactTile, LoadingRegion, MeadowScene, Notice, Sheet, Skeleton, sizes, Tally, Text, tintRoles, typeScale, useTheme, type IconName, type ImpactKind, type Tint } from "@ecorise/ui";
import { useState } from "react";
import { useWindowDimensions, View, type Animated } from "react-native";
import { messageFor } from "../api/errors";
import { useCommunityImpact } from "../api/queries";
import { useScreenActive } from "../components/useScreenActive";
import {
  CAR_KG_CO2_PER_KM,
  distanceNotDriven,
  formatCount,
  formatImpact,
  hasImpact,
  IMPACT_METRICS,
  metricDisplay,
  nothingYet,
  people,
  PERIOD_PHRASE,
  type ImpactMetric,
  type Period,
  type Units,
} from "../format";

const METRIC_LOOK: Record<ImpactMetric, { icon: IconName; tint: Tint; name: string; kind: ImpactKind }> = {
  co2_kg: { icon: "air", tint: "sky", name: "CO₂", kind: "co2" },
  water_l: { icon: "water", tint: "sky", name: "Water", kind: "water" },
  waste_kg: { icon: "waste", tint: "leaf", name: "Waste", kind: "waste" },
  trees: { icon: "nature", tint: "leaf", name: "Trees", kind: "trees" },
};

/** A phrase that never breaks inside: its spaces become non-breaking ones. */
function together(phrase: string): string {
  return phrase.replace(/ /g, "\u00A0");
}

/** In the band: how many people took part over the period (or a warm "be the first"). */
export function BandNumbers({ period }: { period: Period }) {
  const impact = useCommunityImpact(period);
  const wide = useWindowDimensions().width >= sizes.wide;
  if (impact.isPending) {
    return (
      <LoadingRegion label="Loading what everyone did">
        <Skeleton height={(wide ? typeScale.hero : typeScale.heroPhone).lineHeight} width="35%" />
        <View className="gap-1">
          <Skeleton height={typeScale.subheading.lineHeight} width="60%" />
          <Skeleton height={typeScale.small.lineHeight} width="75%" />
        </View>
      </LoadingRegion>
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
  // While another period loads, the last numbers stay, with the period they belong to.
  const phrase = PERIOD_PHRASE[data.period];
  if (data.people === 0) {
    return (
      <View testID="impact-empty" className="gap-2">
        <Text variant="heading" tone="onBand">
          Be the first {data.period === "all" ? "to start the count" : phrase}.
        </Text>
        <Text variant="body" tone="onBand">
          {nothingYet("Nothing's been logged", data.period)}. Whatever anyone does next starts the count.
        </Text>
      </View>
    );
  }
  return (
    <View testID="impact" className="gap-3">
      <Tally size="hero" value={data.people} format={formatCount} tone="bandAccent" duration={600} accessibilityLabel={`${people(data.people)} took part ${phrase}`} />
      <View className="gap-1">
        <Text variant="subheading" tone="onBand" className="font-semibold">
          {data.people === 1 ? "person" : "people"} took part {phrase}
        </Text>
        {/* Each fact keeps its words together (non-breaking spaces): the line wraps only at the dot. */}
        <Text variant="small" tone="onBand" numeric>
          {together(`${formatCount(data.logs)} good ${data.logs === 1 ? "thing" : "things"} done together`)}
          {data.cheers > 0 ? ` · ${together(`${formatCount(data.cheers)} ${data.cheers === 1 ? "cheer" : "cheers"} given`)}` : ""}
        </Text>
      </View>
    </View>
  );
}

/** The band's foot: the meadow. Its sprouts and caption come with the count; the hills are always there. */
export function BandMeadow({ period, scrollY }: { period: Period; scrollY?: Animated.Value }) {
  const active = useScreenActive();
  const impact = useCommunityImpact(period);
  const wide = useWindowDimensions().width >= sizes.wide;
  const count = impact.data?.people ?? 0;
  // The period the count belongs to: while another one loads, its sprouts stay as they are.
  const phrase = `took part ${PERIOD_PHRASE[impact.data?.period ?? period]}`;
  return (
    <MeadowScene
      testID="meadow"
      people={count}
      loading={impact.isPending}
      peopleLabel={people(count)}
      phrase={phrase}
      formatCount={formatCount}
      wide={wide}
      active={active}
      scrollY={scrollY}
    />
  );
}

/** The numbers under the band are the last ones we had. Given the query: asking again as it appears would fetch twice. */
function StaleNotice({ impact }: { impact: ReturnType<typeof useCommunityImpact> }) {
  if (!impact.isError) return null;
  return (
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
  );
}

/** Straight under the band: a tile of colour per metric with something to show. */
export function ImpactInColour({ period, units }: { period: Period; units: Units }) {
  const impact = useCommunityImpact(period);
  const row = useWindowDimensions().width >= sizes.tilesRow;
  if (impact.isPending) {
    return (
      <LoadingRegion label="Loading what it adds up to">
        <ImpactTiles row={row}>
          {IMPACT_METRICS.map((metric) => (
            <Skeleton key={metric} height={impactTile.minHeight} rounded="lg" />
          ))}
        </ImpactTiles>
      </LoadingRegion>
    );
  }
  // The band says it when the numbers can't load or nobody took part yet.
  if (!impact.data || impact.data.people === 0) return null;
  const totals = impact.data.impact;
  const metrics = IMPACT_METRICS.filter((metric) => hasImpact(metric, totals[metric]));
  if (metrics.length === 0 && !impact.isError) return null;
  return (
    <View className="gap-4">
      {metrics.length > 0 ? (
        <ImpactTiles testID="impact-tiles" row={row}>
          {metrics.map((metric) => {
            const total = totals[metric] ?? 0;
            const { format, unit } = metricDisplay(metric, total, units);
            const { kind, name } = METRIC_LOOK[metric];
            return <ImpactTile key={metric} testID={`metric-${metric}`} kind={kind} name={name} value={total} format={format} unit={unit} accessibilityLabel={formatImpact(metric, total, units)} />;
          })}
        </ImpactTiles>
      ) : null}
      <StaleNotice impact={impact} />
    </View>
  );
}

/** The one comparison, on its own; nothing while there's no CO₂ to compare. */
export function ImpactComparison({ period, units }: { period: Period; units: Units }) {
  const { data } = useCommunityImpact(period);
  return data && data.people > 0 ? <DistanceComparison co2Kg={data.impact.co2_kg ?? 0} units={units} /> : null;
}

/** On the widest windows, for now: a plain tile per metric and the one comparison. */
export function ImpactPanel({ period, units }: { period: Period; units: Units }) {
  const impact = useCommunityImpact(period);
  if (impact.isPending) {
    return (
      <Card>
        <LoadingRegion label="Loading what it adds up to">
          <Skeleton height={typeScale.title.lineHeight} width="40%" />
          <Skeleton height={typeScale.body.lineHeight} width="60%" />
        </LoadingRegion>
      </Card>
    );
  }
  // The band says it when the numbers can't load or nobody took part yet.
  if (!impact.data || impact.data.people === 0) return null;
  const data = impact.data;
  const metrics = IMPACT_METRICS.filter((metric) => hasImpact(metric, data.impact[metric]));
  return (
    <View testID="impact-tiles" className="gap-4">
      {metrics.length > 0 ? (
        <View className="flex-row flex-wrap gap-3">
          {metrics.map((metric) => (
            <MetricTile key={metric} metric={metric} total={data.impact[metric] ?? 0} units={units} />
          ))}
        </View>
      ) : null}
      <DistanceComparison co2Kg={data.impact.co2_kg ?? 0} units={units} />
      <StaleNotice impact={impact} />
    </View>
  );
}

function MetricTile({ metric, total, units }: { metric: ImpactMetric; total: number; units: Units }) {
  const { colors } = useTheme();
  const look = METRIC_LOOK[metric];
  const roles = tintRoles[look.tint];
  const display = metricDisplay(metric, total, units);
  return (
    <Card testID={`metric-${metric}`} padded={false} style={{ flexGrow: 1, flexBasis: "40%", minWidth: sizes.tile }}>
      {/* A 40 px strip in the metric's tint: its icon, and its name beside it. */}
      <View className="h-10 flex-row items-center gap-2 px-4" style={{ backgroundColor: colors[roles.background] }}>
        <Icon name={look.icon} size={sizes.icon} color={colors[roles.icon]} />
        <Text variant="label" className="font-semibold">
          {look.name}
        </Text>
      </View>
      <View className="gap-1 p-4">
        <Tally size="title" value={total} format={display.format} accessibilityLabel={formatImpact(metric, total, units)} />
        <Text variant="subheading" tone="muted">
          {display.unit}
        </Text>
      </View>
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
        <IconBadge icon="transport" tint="sky" />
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
