// Search and category chips over the catalogue (Log tab, favourites picker). Shown only when
// the catalogue is long enough to need them (FILTER_FROM).
import { Button, ChipGroup, Text, TextField } from "@ecorise/ui";
import { useMemo, useState } from "react";
import { View } from "react-native";
import type { Activity } from "../api/queries";
import { ALL_CATEGORIES, categoriesOf, categoryLabel, FILTER_FROM, filterCatalogue } from "./catalogueFilter";

export function useCatalogueFilter(activities: readonly Activity[]) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState(ALL_CATEGORIES);
  const enabled = activities.length >= FILTER_FROM;
  const categories = useMemo(() => categoriesOf(activities), [activities]);
  const filtered = useMemo(
    () => (enabled ? filterCatalogue(activities, query, category) : [...activities]),
    [activities, query, category, enabled],
  );
  const clear = () => {
    setQuery("");
    setCategory(ALL_CATEGORIES);
  };
  const controls = enabled ? (
    <View className="gap-3">
      <TextField label="Search" value={query} onChangeText={setQuery} autoCapitalize="none" autoCorrect={false} returnKeyType="search" />
      {categories.length > 1 ? (
        <ChipGroup
          accessibilityLabel="Category"
          value={category}
          onChange={setCategory}
          options={[{ value: ALL_CATEGORIES, label: "All" }, ...categories.map((value) => ({ value, label: categoryLabel(value) }))]}
        />
      ) : null}
    </View>
  ) : null;
  const noMatch =
    enabled && filtered.length === 0 && activities.length > 0 ? (
      <View className="gap-3" testID="catalogue-no-match">
        <Text variant="body">{query.trim() ? `Nothing matches "${query.trim()}".` : "Nothing in this category yet."}</Text>
        <Button variant="secondary" label="Show everything" onPress={clear} />
      </View>
    ) : null;
  return { filtered, controls, noMatch };
}
