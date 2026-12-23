// The welcome screen's live shared number: today's people, falling back to everyone so far on
// a quiet day. A quiet day is warm ("be the first"), never "0 people".
import { Card, IconBadge, LoadingRegion, Notice, Skeleton, Tally, Text, typeScale } from "@ecorise/ui";
import { messageFor } from "../api/errors";
import { useCommunityImpact } from "../api/queries";
import { formatCount, people } from "../format";

export function SharedCount() {
  const today = useCommunityImpact("today");
  const quietToday = today.data?.people === 0;
  const all = useCommunityImpact("all", { enabled: quietToday });

  if (today.isPending || (quietToday && all.isPending)) {
    return (
      <Card>
        <LoadingRegion label="Loading what everyone did today">
          <Skeleton height={typeScale.display.lineHeight} width="40%" />
          <Skeleton height={typeScale.body.lineHeight} width="80%" />
        </LoadingRegion>
      </Card>
    );
  }

  const failed = today.isError ? today : quietToday && all.isError ? all : null;
  if (failed) {
    return (
      <Notice
        tone="info"
        title="Everyone's count will be back soon"
        message={messageFor(failed.error)}
        action={{
          label: "Try again",
          loading: failed.isFetching,
          onPress: () => {
            void failed.refetch();
          },
        }}
      />
    );
  }

  if (!quietToday && today.data) {
    const count = today.data.people;
    return (
      <Card testID="shared-count">
        <IconBadge icon="people" tint="green" size={36} />
        <Tally value={count} format={formatCount} accessibilityLabel={`${people(count)} did something good for the planet today`} />
        <Text variant="body">{count === 1 ? "person did something good for the planet today." : "people did something good for the planet today."}</Text>
      </Card>
    );
  }

  const total = all.data?.people ?? 0;
  if (total > 0) {
    return (
      <Card testID="shared-count">
        <IconBadge icon="people" tint="green" size={36} />
        <Tally value={total} format={formatCount} accessibilityLabel={`${people(total)} have joined in so far`} />
        <Text variant="body">{total === 1 ? "person has joined in so far." : "people have joined in so far."}</Text>
        <Text variant="small" tone="muted">
          Today is still quiet. The first good thing done today could be yours.
        </Text>
      </Card>
    );
  }

  return (
    <Card testID="shared-count">
      <Text variant="heading">Be the first to start the count.</Text>
      <Text variant="body" tone="muted">
        Every bike ride, every bag of litter, every tree adds up here, together.
      </Text>
    </Card>
  );
}
