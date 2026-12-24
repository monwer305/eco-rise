// Log: everything you can log, your favourites one tap away at the top. Tapping one opens its
// form (log/[id]); logging joins everyone's count. Logs made offline wait at the top (mobile).
import { Button, Card, LoadingRegion, Notice, Screen, Skeleton, sizes, Text, typeScale, useTheme } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useState } from "react";
import { RefreshControl, useWindowDimensions, View } from "react-native";
import { messageFor } from "../../src/api/errors";
import { queryKeys, useCatalogue, useFavourites, type Activity } from "../../src/api/queries";
import { OfflineNotice } from "../../src/components/OfflineNotice";
import { formatCount } from "../../src/format";
import { PanelBoundary } from "../../src/components/PanelBoundary";
import { ActivityRow } from "../../src/features/ActivityRow";
import { useCatalogueFilter } from "../../src/features/CatalogueSearch";
import { WaitingToSend } from "../../src/features/WaitingToSend";

function open(activity: Activity) {
  router.push({ pathname: "/log/[id]", params: { id: activity.id } });
}

function RowsSkeleton({ label }: { label: string }) {
  return (
    <LoadingRegion label={label}>
      {[0, 1, 2].map((key) => (
        <View key={key} className="gap-2 py-3">
          <Skeleton height={typeScale.subheading.lineHeight} width="65%" />
          <Skeleton height={typeScale.small.lineHeight} width="45%" />
        </View>
      ))}
    </LoadingRegion>
  );
}

function Favourites() {
  const favourites = useFavourites();
  let body;
  if (favourites.isPending) {
    body = <RowsSkeleton label="Loading your favourites" />;
  } else if (favourites.isError && !favourites.data) {
    body = (
      <Notice
        tone="danger"
        message={`We couldn't load your favourites. ${messageFor(favourites.error)}`}
        action={{ label: "Try again", loading: favourites.isFetching, onPress: () => void favourites.refetch() }}
      />
    );
  } else if (favourites.data.length === 0) {
    body = (
      <View className="gap-3" testID="favourites-empty">
        <Text variant="body" tone="muted">
          Pick the things you do most, to log them in one tap.
        </Text>
        <Button variant="secondary" label="Choose favourites" onPress={() => { router.push("/favourites"); }} />
      </View>
    );
  } else {
    body = (
      <View>
        {favourites.data.map((activity) => (
          <ActivityRow key={activity.id} testID="favourite" activity={activity} onPress={() => { open(activity); }} />
        ))}
        <Button variant="quiet" inline label="Change favourites" onPress={() => { router.push("/favourites"); }} />
      </View>
    );
  }
  return (
    <Card testID="favourites">
      <Text variant="heading">Your favourites</Text>
      {body}
    </Card>
  );
}

function Catalogue() {
  const catalogue = useCatalogue();
  const filter = useCatalogueFilter(catalogue.data?.items ?? []);
  let body;
  if (catalogue.isPending) {
    body = <RowsSkeleton label="Loading what you can log" />;
  } else if (catalogue.isError && !catalogue.data) {
    body = (
      <Notice
        tone="danger"
        message={`We couldn't load what you can log. ${messageFor(catalogue.error)}`}
        action={{ label: "Try again", loading: catalogue.isFetching, onPress: () => void catalogue.refetch() }}
      />
    );
  } else if (catalogue.data.items.length === 0) {
    body = (
      <Text variant="body" tone="muted" testID="catalogue-empty">
        There's nothing to log yet. Activities appear here as soon as they're added.
      </Text>
    );
  } else {
    body = (
      <>
        {catalogue.data.total > catalogue.data.items.length ? (
          <Text variant="small" tone="muted" testID="catalogue-capped" numeric>
            Showing the first {formatCount(catalogue.data.items.length)} of {formatCount(catalogue.data.total)}. Search finds only these.
          </Text>
        ) : null}
        {filter.controls}
        {filter.noMatch}
        <View>
          {filter.filtered.map((activity) => (
            <ActivityRow key={activity.id} testID="catalogue-activity" activity={activity} onPress={() => { open(activity); }} />
          ))}
        </View>
      </>
    );
  }
  return (
    <Card testID="catalogue">
      <Text variant="heading">Everything you can log</Text>
      {body}
    </Card>
  );
}

export default function Log() {
  const queryClient = useQueryClient();
  const { colors } = useTheme();
  const [refreshing, setRefreshing] = useState(false);
  const wide = useWindowDimensions().width >= sizes.wide;

  async function refresh() {
    setRefreshing(true);
    try {
      await Promise.all([
        queryClient.refetchQueries({ queryKey: queryKeys.catalogue }),
        queryClient.refetchQueries({ queryKey: queryKeys.favourites }),
      ]);
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <Screen
      testID="log"
      edges={["top", "left", "right"]}
      width="page"
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} tintColor={colors.accent} colors={[colors.accent]} />
      }
    >
      <View className="gap-2">
        <Text variant="title">Log</Text>
        <Text variant="body" tone="muted">
          What did you do? Every log joins everyone's count.
        </Text>
      </View>
      <OfflineNotice />
      <PanelBoundary what="your logs waiting to send">
        <WaitingToSend />
      </PanelBoundary>
      {/* Wide screens: favourites beside everything else, so both are in view. */}
      <View className={wide ? "flex-row items-start gap-8" : "gap-6"}>
        <View className={wide ? "min-w-0 flex-1" : ""}>
          <PanelBoundary what="your favourites">
            <Favourites />
          </PanelBoundary>
        </View>
        <View className={wide ? "min-w-0 flex-[2]" : ""}>
          <PanelBoundary what="what you can log">
            <Catalogue />
          </PanelBoundary>
        </View>
      </View>
    </Screen>
  );
}
