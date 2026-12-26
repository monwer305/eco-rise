// The top of a circle's page: its name, what we did, and the meadow that grows from it. Words
// take the number's place while there's none to show (circleWords.ts).
import { Band, fieldUnit, LoadingRegion, Meadow, MEADOW_MAX, sizes, Skeleton, Tally, Text, typeScale } from "@ecorise/ui";
import { useWindowDimensions, View } from "react-native";
import { BackButton } from "../components/BackButton";
import { type CircleDetail, exact, heroWords, nounFor } from "./circleWords";

export interface CircleBandProps {
  /** Undefined while loading, when nothing knows it yet. */
  name: string | undefined;
  /** Undefined until the circle itself has answered. */
  detail: CircleDetail | undefined;
  loading: boolean;
}

export function CircleBand({ name, detail, loading }: CircleBandProps) {
  const wide = useWindowDimensions().width >= sizes.wide;
  const words = detail ? heroWords(detail) : null;
  const meadow = words?.meadow;
  const count = words?.count ?? null;
  const foot =
    words && meadow !== undefined ? (
      <Meadow
        testID="circle-meadow"
        tufts
        people={meadow && count}
        noun={meadow?.noun}
        unit={meadow ? fieldUnit(meadow.target, MEADOW_MAX) : 1}
        peopleLabel={meadow && count !== null ? `${exact(count)} ${nounFor(count, meadow.noun)}` : ""}
        phrase={detail?.challenge?.counted_from ? "since you joined" : "so far"}
        height={wide ? 160 : 112}
      />
    ) : null;
  return (
    <Band testID="circle-band" foot={foot}>
      <BackButton fallback="/circles" onBand />
      {name === undefined ? null : (
        <View className="gap-1">
          <Text variant="heading" tone="onBand" numberOfLines={3}>
            {name}
          </Text>
          <Text variant="small" tone="onBand">
            Only this circle sees this
          </Text>
        </View>
      )}
      {loading ? (
        <LoadingRegion label="Loading the circle">
          {name === undefined ? <Skeleton height={typeScale.heading.lineHeight} width="60%" /> : null}
          <Skeleton height={(wide ? typeScale.hero : typeScale.heroPhone).lineHeight} width="35%" />
          <Skeleton height={typeScale.subheading.lineHeight} width="60%" />
        </LoadingRegion>
      ) : null}
      {words && count === null ? (
        <View className="gap-1" testID="circle-words">
          <Text variant="subheading" tone="onBand">
            {words.lead}
          </Text>
          {words.detail ? (
            <Text variant="small" tone="onBand">
              {words.detail}
            </Text>
          ) : null}
        </View>
      ) : null}
      {words && count !== null ? (
        <View className="gap-3" testID="circle-number">
          <Tally size="hero" value={count} format={exact} tone="bandAccent" accessibilityLabel={`${exact(count)} ${words.lead}`} />
          {/* The number's label says it all: not read twice. */}
          <Text variant="subheading" tone="onBand" aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
            {words.lead}
          </Text>
        </View>
      ) : null}
    </Band>
  );
}
