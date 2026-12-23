// Together's headline: how many people took part over the period, how many things they did,
// and what it adds up to in real units. Old numbers stay on screen while new ones load.
import { Card, LoadingRegion, Notice, Skeleton, Tally, Text, typeScale } from "@ecorise/ui";
import { View } from "react-native";
import { messageFor } from "../api/errors";
import { useCommunityImpact } from "../api/queries";
import { formatCount, impactLines, nothingYet, people, PERIOD_PHRASE, type Period, type Units } from "../format";

export function ImpactPanel({ period, units }: { period: Period; units: Units }) {
  const impact = useCommunityImpact(period);
  const phrase = PERIOD_PHRASE[period];

  if (impact.isPending) {
    return (
      <Card>
        <LoadingRegion label="Loading what everyone did">
          <Skeleton height={typeScale.display.lineHeight} width="35%" />
          <Skeleton height={typeScale.body.lineHeight} width="70%" />
          <Skeleton height={typeScale.body.lineHeight} width="55%" />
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
      <Card testID="impact-empty">
        <Text variant="heading">Be the first {period === "all" ? "to start the count" : phrase}.</Text>
        <Text variant="body" tone="muted">
          {nothingYet("Nothing's been logged", period)}. Whatever anyone does next starts the count.
        </Text>
      </Card>
    );
  }

  const lines = impactLines(data.impact, units);
  return (
    <Card testID="impact">
      <View className="gap-1">
        <Tally value={data.people} format={formatCount} accessibilityLabel={`${people(data.people)} took part ${phrase}`} />
        <Text variant="body">
          {data.people === 1 ? "person" : "people"} took part {phrase}.
        </Text>
      </View>
      <View className="gap-1">
        <Text variant="body" numeric>
          Together: {formatCount(data.logs)} good {data.logs === 1 ? "thing" : "things"} done
        </Text>
        {lines.map((line) => (
          <Text key={line} variant="body" numeric>
            {line}
          </Text>
        ))}
        {data.cheers > 0 ? (
          <Text variant="small" tone="muted" numeric>
            {formatCount(data.cheers)} {data.cheers === 1 ? "cheer" : "cheers"} given
          </Text>
        ) : null}
      </View>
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
    </Card>
  );
}
