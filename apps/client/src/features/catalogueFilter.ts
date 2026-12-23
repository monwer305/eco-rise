// Finding an activity in the catalogue on the device: by words in the title or description,
// and by category. Search and the category filter appear once the catalogue is long enough to
// need them.
import type { Activity } from "../api/queries";

/** From this many activities on, the Log tab offers search and categories. */
export const FILTER_FROM = 8;

export const ALL_CATEGORIES = "__all__";

/** "RECYCLING" → "Recycling", "home_energy" → "Home energy". */
export function categoryLabel(category: string): string {
  const words = category.replace(/[_-]+/g, " ").trim().toLowerCase();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "Other";
}

/** The categories present, in alphabetical order of their labels. */
export function categoriesOf(activities: readonly Activity[]): string[] {
  return [...new Set(activities.map((activity) => activity.category))].sort((a, b) => categoryLabel(a).localeCompare(categoryLabel(b)));
}

function normalise(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** Activities matching every word of `query` (accents and case ignored) and the category. */
export function filterCatalogue(activities: readonly Activity[], query: string, category: string = ALL_CATEGORIES): Activity[] {
  const words = normalise(query).split(/\s+/).filter(Boolean);
  return activities.filter((activity) => {
    if (category !== ALL_CATEGORIES && activity.category !== category) return false;
    if (words.length === 0) return true;
    const haystack = normalise(`${activity.title} ${activity.description ?? ""} ${categoryLabel(activity.category)}`);
    return words.every((word) => haystack.includes(word));
  });
}
