// Log: everything you can log as tiles, your favourites one tap away at the top. Tapping one opens its
// form (log/[id]); logging joins everyone's count. Logs made offline wait at the top (mobile).
import { ActivityTile, ActivityTiles, Button, LoadingRegion, Notice, Screen, sizes, Skeleton, Text, useActivityTileSize, useTheme } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { RefreshControl, useWindowDimensions, View } from "react-native";
import { messageFor } from "../../src/api/errors";
import { queryKeys, useCatalogue, useFavourites, type Activity } from "../../src/api/queries";
import { moveFocus, type FocusTarget } from "../../src/components/focus";
import { OfflineNotice } from "../../src/components/OfflineNotice";
import { formatCount } from "../../src/format";
import { PanelBoundary } from "../../src/components/PanelBoundary";
import { categoryLabel } from "../../src/features/catalogueFilter";
import { useCatalogueFilter } from "../../src/features/CatalogueSearch";
import { WaitingToSend } from "../../src/features/WaitingToSend";

function open(activity: Activity) {
  router.push({ pathname: "/log/[id]", params: { id: activity.id } });
}

/** How many tiles show before "Show all": two rows of favourites, and a good look at everything. */
const FIRST = { favourites: { wide: 8, phone: 4 }, everything: 24 };

/** A section's name, and what you can do to it on the right (below it where they don't both fit). */
function Head({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <View className="min-h-touch flex-row flex-wrap content-center items-center justify-between gap-x-3">
      <Text variant="heading">{title}</Text>
      {children}
    </View>
  );
}

function TilesSkeleton({ label, count, small = false }: { label: string; count: number; small?: boolean }) {
  const { minHeight } = useActivityTileSize(small);
  return (
    <LoadingRegion label={label}>
      <ActivityTiles small={small}>
        {Array.from({ length: count }, (_, key) => (
          <Skeleton key={key} height={minHeight} rounded="lg" />
        ))}
      </ActivityTiles>
    </LoadingRegion>
  );
}

/** The first tiles, and the rest once asked for: the first new one takes focus, as the button is gone. */
function Tiles({ activities, first, what, testID, small = false }: { activities: readonly Activity[]; first: number; what: string; testID: string; small?: boolean }) {
  const [all, setAll] = useState(false);
  const firstNew = useRef<FocusTarget>(null);
  useEffect(() => {
    if (all) moveFocus(firstNew.current);
  }, [all]);
  const count = formatCount(activities.length);
  return (
    <>
      <ActivityTiles small={small}>
        {(all ? activities : activities.slice(0, first)).map((activity, index) => (
          <ActivityTile
            key={activity.id}
            ref={index === first ? firstNew : null}
            testID={testID}
            small={small}
            title={activity.title}
            category={activity.category}
            categoryName={categoryLabel(activity.category)}
            accessibilityHint="Opens the form to log it"
            onPress={() => { open(activity); }}
          />
        ))}
      </ActivityTiles>
      {all || activities.length <= first ? null : (
        <Button variant="secondary" className="-ml-1" label={`Show all ${count}`} accessibilityLabel={`Show all ${count} ${what}`} onPress={() => { setAll(true); }} />
      )}
    </>
  );
}

function Favourites() {
  const favourites = useFavourites();
  const wide = useWindowDimensions().width >= sizes.wide;
  const first = FIRST.favourites[wide ? "wide" : "phone"];
  let body;
  if (favourites.isPending) {
    body = <TilesSkeleton small count={4} label="Loading your favourites" />;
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
        <Button variant="secondary" className="-ml-1" label="Choose favourites" onPress={() => { router.push("/favourites"); }} />
      </View>
    );
  } else {
    body = <Tiles small testID="favourite" what="favourites" activities={favourites.data} first={first} />;
  }
  return (
    <View testID="favourites" className="gap-3">
      <Head title="Your favourites">
        {favourites.data?.length ? <Button variant="quiet" inline label="Change favourites" onPress={() => { router.push("/favourites"); }} /> : null}
      </Head>
      {body}
    </View>
  );
}

function Catalogue() {
  const catalogue = useCatalogue();
  const filter = useCatalogueFilter(catalogue.data?.items ?? []);
  let body;
  if (catalogue.isPending) {
    body = <TilesSkeleton count={6} label="Loading what you can log" />;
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
        <View className="gap-3 pt-1">
          <Tiles testID="catalogue-activity" what="activities" activities={filter.filtered} first={FIRST.everything} />
        </View>
      </>
    );
  }
  return (
    <View testID="catalogue" className="gap-3">
      <Head title="Everything you can log" />
      {body}
    </View>
  );
}

export default function Log() {
  const queryClient = useQueryClient();
  const { colors } = useTheme();
  const [refreshing, setRefreshing] = useState(false);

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
      <PanelBoundary what="your favourites">
        <Favourites />
      </PanelBoundary>
      <PanelBoundary what="what you can log">
        <Catalogue />
      </PanelBoundary>
    </Screen>
  );
}
