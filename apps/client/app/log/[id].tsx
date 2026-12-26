// Log one activity (/log/<id>), opened from the Log tab or a favourite: the form, then the
// moment with everyone who did the same today. The activity comes from the catalogue already
// loaded, or is fetched; one that's no longer listed says so kindly. Wide windows keep the side
// navigation beside it; phones have the back arrow only.
import type { Schemas } from "@ecorise/api-client";
import { Button, CategoryBadge, LoadingRegion, Notice, Screen, Skeleton, sizes, Text, typeScale } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { useWindowDimensions, View } from "react-native";
import { messageFor } from "../../src/api/errors";
import { queryKeys, useActivity, useProfile, type Catalogue } from "../../src/api/queries";
import { BackButton } from "../../src/components/BackButton";
import { OfflineNotice } from "../../src/components/OfflineNotice";
import { PanelBoundary } from "../../src/components/PanelBoundary";
import { AppSideNav } from "../../src/components/SideNav";
import { LogActivity } from "../../src/features/LogActivity";
import { categoryLabel } from "../../src/features/catalogueFilter";

export default function LogOne() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const queryClient = useQueryClient();
  const known = queryClient.getQueryData<Catalogue>(queryKeys.catalogue)?.items.find((activity) => activity.id === id);
  const fetched = useActivity(known ? null : (id ?? null));
  const profile = useProfile();
  const units = profile.data?.settings.units ?? "metric";
  const [logged, setLogged] = useState<Schemas["LoggedSubmission"] | null>(null);
  // A new form (fresh values and key) after "Log another".
  const [round, setRound] = useState(0);
  const activity = known ?? fetched.data ?? null;
  const wide = useWindowDimensions().width >= sizes.wide;

  let body;
  if (activity) {
    const header = (
      <View className="gap-2">
        <View className="flex-row items-center gap-3">
          <CategoryBadge category={activity.category} size={32} />
          <Text variant="caption" tone="muted">
            {categoryLabel(activity.category)}
          </Text>
        </View>
        <Text variant="title" numberOfLines={3}>
          {activity.title}
        </Text>
        {activity.description ? (
          <Text variant="body" tone="muted">
            {activity.description}
          </Text>
        ) : null}
      </View>
    );
    body = (
      <PanelBoundary what="this form">
        <LogActivity
          key={round}
          activity={activity}
          header={header}
          units={units}
          logged={logged}
          onLogged={setLogged}
          onAnother={() => {
            setLogged(null);
            setRound((value) => value + 1);
          }}
        />
      </PanelBoundary>
    );
  } else if (fetched.isPending && id) {
    body = (
      <LoadingRegion label="Loading the activity">
        <Skeleton height={typeScale.title.lineHeight} width="70%" />
        <Skeleton height={typeScale.body.lineHeight * 2} />
        <Skeleton height={48} />
      </LoadingRegion>
    );
  } else if (fetched.isError) {
    body = (
      <Notice
        tone="danger"
        message={`We couldn't load this activity. ${messageFor(fetched.error)}`}
        action={{ label: "Try again", loading: fetched.isFetching, onPress: () => void fetched.refetch() }}
      />
    );
  } else {
    body = (
      <View className="gap-4" testID="activity-gone">
        <Text variant="title">This one's no longer listed</Text>
        <Text variant="body" tone="muted">
          It may have been retired. Everything you logged before still counts.
        </Text>
        <Button label="See what you can log" onPress={() => { router.dismissTo("/log"); }} />
      </View>
    );
  }

  // The screen keeps its place in the tree at every width: resizing never loses what was entered.
  return (
    <View className="flex-1 flex-row bg-surface">
      {wide ? <AppSideNav current="log" /> : null}
      <View className="flex-1">
        <Screen testID="log-activity" edges={wide ? ["top", "right", "bottom"] : undefined}>
          <BackButton fallback="/log" arrow />
          <OfflineNotice />
          {body}
        </Screen>
      </View>
    </View>
  );
}
