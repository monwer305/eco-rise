// Choosing favourite activities (up to 12) from the real catalogue: in onboarding and from the
// Log tab. Saved with PUT /v1/me/favourites, in the order picked; the Log tab lists them first.
import { Button, Checkbox, LoadingRegion, Notice, Skeleton, Text, typeScale } from "@ecorise/ui";
import { useState } from "react";
import { View } from "react-native";
import { AppError, messageFor } from "../api/errors";
import { useCatalogue, useFavourites, useSaveFavourites, type Activity } from "../api/queries";
import { categoryLabel } from "./catalogueFilter";
import { useCatalogueFilter } from "./CatalogueSearch";

export const MAX_FAVOURITES = 12;

/** Toggles `id` in the ordered selection; refuses a 13th. */
export function toggleFavourite(selected: readonly string[], id: string): { selected: string[]; full: boolean } {
  if (selected.includes(id)) return { selected: selected.filter((item) => item !== id), full: false };
  if (selected.length >= MAX_FAVOURITES) return { selected: [...selected], full: true };
  return { selected: [...selected, id], full: false };
}

export function FavouritesPicker({
  onDone,
  saveLabel = "Save favourites",
  skipLabel,
}: {
  /** After saving, or skipping. */
  onDone: () => void;
  saveLabel?: string;
  /** Shown as a quiet "skip" (onboarding); left out, there's no skip. */
  skipLabel?: string;
}) {
  const catalogue = useCatalogue();
  const favourites = useFavourites();
  const save = useSaveFavourites();
  const [picked, setPicked] = useState<string[] | null>(null);
  const [full, setFull] = useState(false);
  const filter = useCatalogueFilter(catalogue.data?.items ?? []);
  const selected = picked ?? favourites.data?.map((activity) => activity.id) ?? [];

  const skip = skipLabel ? <Button block variant="quiet" label={skipLabel} disabled={save.isPending} onPress={onDone} /> : null;

  if (catalogue.isPending || favourites.isPending) {
    return (
      <View className="gap-4">
        <LoadingRegion label="Loading activities">
          {[0, 1, 2, 3].map((key) => (
            <Skeleton key={key} height={typeScale.body.lineHeight + 16} />
          ))}
        </LoadingRegion>
        {skip}
      </View>
    );
  }
  const loadError = catalogue.isError && !catalogue.data ? catalogue.error : favourites.isError && !favourites.data ? favourites.error : null;
  if (loadError) {
    return (
      <View className="gap-4">
        <Notice
          tone="danger"
          message={`We couldn't load the activities. ${messageFor(loadError)}`}
          action={{
            label: "Try again",
            loading: catalogue.isFetching || favourites.isFetching,
            onPress: () => {
              void catalogue.refetch();
              void favourites.refetch();
            },
          }}
        />
        {skip}
      </View>
    );
  }
  const activities = catalogue.data?.items ?? [];
  if (activities.length === 0) {
    return (
      <View className="gap-4" testID="favourites-none">
        <Text variant="body" tone="muted">
          There's nothing to pick from yet. You can choose favourites in Log once activities are added.
        </Text>
        <Button block label="Continue" onPress={onDone} />
      </View>
    );
  }

  function toggle(activity: Activity) {
    const next = toggleFavourite(selected, activity.id);
    setPicked(next.selected);
    setFull(next.full);
    if (save.isError) save.reset();
  }

  function submit() {
    if (save.isPending) return;
    const byId = new Map(activities.map((activity) => [activity.id, activity]));
    // Favourites no longer in the catalogue are kept by the server but can't be sent back.
    const chosen = selected.map((id) => byId.get(id)).filter((activity): activity is Activity => activity !== undefined);
    save.mutate(chosen, {
      onSuccess: onDone,
      onError: (error) => {
        if (error instanceof AppError && error.code === "unknown_activity") void catalogue.refetch();
      },
    });
  }

  const saveError =
    save.error instanceof AppError && save.error.code === "unknown_activity"
      ? "One of those is no longer listed. We've refreshed the list: check your picks and save again."
      : save.isError
        ? `We couldn't save your favourites. ${messageFor(save.error)}`
        : null;

  return (
    <View className="gap-4">
      <Text variant="small" tone="muted" accessibilityLiveRegion="polite" numeric>
        {selected.length === 0 ? `Pick up to ${String(MAX_FAVOURITES)}.` : `${String(selected.length)} of ${String(MAX_FAVOURITES)} picked.`}
      </Text>
      {filter.controls}
      {filter.noMatch}
      <View className="gap-2">
        {filter.filtered.map((activity) => (
          <Checkbox
            key={activity.id}
            testID="favourite-choice"
            label={activity.title}
            hint={categoryLabel(activity.category)}
            checked={selected.includes(activity.id)}
            onChange={() => {
              toggle(activity);
            }}
          />
        ))}
      </View>
      {full ? <Notice tone="info" message={`That's ${String(MAX_FAVOURITES)}, the most you can pick. Untick one to choose another.`} /> : null}
      {saveError ? <Notice tone="danger" message={saveError} /> : null}
      <View className="gap-3">
        <Button block label={saveLabel} loading={save.isPending} onPress={submit} />
        {skip}
      </View>
    </View>
  );
}
