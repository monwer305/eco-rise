// Together's numbers. In the hero band: people first (the count, counting up once) and the
// meadow, which only grows. Under it, or beside the number from `sizes.tilesWide` on: one tile per
// metric, always in the same order (never ranked), each in its own colour. Then one honest
// comparison (CO₂ as distance not driven, "about", with how we work it out). Old numbers stay
// while new ones load.
import { Button, Card, IconBadge, ImpactTile, ImpactTiles, impactTile, LoadingRegion, MeadowScene, Notice, Sheet, Skeleton, sizes, Tally, Text, typeScale, type ImpactKind } from "@ecorise/ui";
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
  MIN_PEOPLE,
  nothingYet,
  people,
  PERIOD_PHRASE,
  shownImpact,
  type ImpactMetric,
  type Period,
  type Units,
} from "../format";

const METRIC_LOOK: Record<ImpactMetric, { name: string; kind: ImpactKind }> = {
  co2_kg: { name: "CO₂", kind: "co2" },
  water_l: { name: "Water", kind: "water" },
  waste_kg: { name: "Waste", kind: "waste" },
  trees: { name: "Trees", kind: "trees" },
};

type Impact = ReturnType<typeof useCommunityImpact>;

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
  // Each fact keeps its words together (non-breaking spaces): the line wraps only at the dot.
  const facts = [
    ...(shownImpact(data) ? [`${formatCount(data.logs)} good ${data.logs === 1 ? "thing" : "things"} done together`] : []),
    ...(data.cheers > 0 ? [`${formatCount(data.cheers)} ${data.cheers === 1 ? "cheer" : "cheers"} given`] : []),
  ].map(together);
  return (
    <View testID="impact" className="gap-3">
      <Tally size="hero" value={data.people} format={formatCount} tone="bandAccent" duration={600} accessibilityLabel={`${people(data.people)} took part ${phrase}`} />
      <View className="gap-1">
        <Text variant="subheading" tone="onBand" className="font-semibold">
          {data.people === 1 ? "person" : "people"} took part {phrase}
        </Text>
        {facts.length > 0 ? (
          <Text variant="small" tone="onBand" numeric>
            {facts.join(" · ")}
          </Text>
        ) : null}
        {!shownImpact(data) && data.people < MIN_PEOPLE ? (
          <Text variant="small" tone="onBand">
            Totals show once three people have joined in.
          </Text>
        ) : null}
      </View>
    </View>
  );
}

/** The band's foot: the meadow. Its sprouts and caption come with the count; the hills are always there. */
export function BandMeadow({ period, scrollY }: { period: Period; scrollY?: Animated.Value }) {
  const active = useScreenActive();
  const impact = useCommunityImpact(period);
  const { width } = useWindowDimensions();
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
      wide={width >= sizes.wide}
      captionRoom={width >= sizes.tilesWide}
      active={active}
      scrollY={scrollY}
    />
  );
}

/** The numbers under the band are the last ones we had. Given the query: asking again as it appears would fetch twice. */
function StaleNotice({ impact }: { impact: Impact }) {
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

/** The metrics with something to show, in their fixed order; none while amounts aren't shown. */
function metricsOf({ data }: Impact): ImpactMetric[] {
  const totals = shownImpact(data);
  return totals && data && data.people > 0 ? IMPACT_METRICS.filter((metric) => hasImpact(metric, totals[metric])) : [];
}

/** Whether there are tiles, or there may be in a moment. If not, the moon keeps the band's corner. */
export function useHasTiles(period: Period): boolean {
  const impact = useCommunityImpact(period);
  return impact.isPending || metricsOf(impact).length > 0;
}

/** A tile of colour per metric with something to show. The band says it when there's nothing, or an error. */
function Tiles({ impact, units, inBand = false }: { impact: Impact; units: Units; inBand?: boolean }) {
  const row = useWindowDimensions().width >= sizes.tilesRow && !inBand;
  if (impact.isPending) {
    return (
      <LoadingRegion label="Loading what it adds up to">
        <ImpactTiles row={row}>
          {IMPACT_METRICS.map((metric) => (
            <Skeleton key={metric} height={inBand ? impactTile.inBand : impactTile.minHeight} rounded="lg" />
          ))}
        </ImpactTiles>
      </LoadingRegion>
    );
  }
  const metrics = metricsOf(impact);
  if (!impact.data || metrics.length === 0) return null;
  const totals = impact.data.impact;
  return (
    <ImpactTiles testID="impact-tiles" row={row}>
      {metrics.map((metric) => {
        const total = totals[metric] ?? 0;
        const { format, unit } = metricDisplay(metric, total, units);
        return <ImpactTile key={metric} testID={`metric-${metric}`} {...METRIC_LOOK[metric]} inBand={inBand} value={total} format={format} unit={unit} accessibilityLabel={formatImpact(metric, total, units)} />;
      })}
    </ImpactTiles>
  );
}

/** On the widest windows: the tiles, inside the band. */
export function ImpactInBand({ period, units }: { period: Period; units: Units }) {
  return <Tiles inBand impact={useCommunityImpact(period)} units={units} />;
}

/** Straight under the band: the tiles, unless they're in it, and a word when the numbers are old. */
export function ImpactUnderBand({ period, units, tilesInBand }: { period: Period; units: Units; tilesInBand: boolean }) {
  const impact = useCommunityImpact(period);
  const tiles = !tilesInBand && (impact.isPending || metricsOf(impact).length > 0);
  const stale = impact.isError && impact.data !== undefined && impact.data.people > 0;
  if (!tiles && !stale) return null;
  return (
    <View className="gap-4">
      {tiles ? <Tiles impact={impact} units={units} /> : null}
      {stale ? <StaleNotice impact={impact} /> : null}
    </View>
  );
}

/** The one comparison, on its own; nothing while there's no CO₂ to compare. */
export function ImpactComparison({ period, units }: { period: Period; units: Units }) {
  const { data } = useCommunityImpact(period);
  return data && data.people > 0 ? <DistanceComparison co2Kg={shownImpact(data)?.co2_kg ?? 0} units={units} /> : null;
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
