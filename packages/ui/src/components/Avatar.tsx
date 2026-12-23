// How a person is pictured (docs/frontend-guidelines.md section 3, ADR 0006):
// - anonymous: a neutral placeholder. Never initials, never a colour from their name: both
//   would identify them;
// - public with a picture: the picture (only the API decides it can be shown);
// - public without one (or the picture fails to load): initials on a colour from the palette,
//   derived from the display name so it's stable.
import { useState } from "react";
import { Image, View } from "react-native";
import { useTheme } from "../theme";
import { avatarPalette, sizes } from "../tokens";
import { Text } from "./Text";

export type AvatarPerson =
  | { anonymous: true }
  | { anonymous: false; displayName: string | null; avatarUrl: string | null };

export type AvatarSize = "small" | "medium" | "large";

const dimension: Record<AvatarSize, number> = {
  small: sizes.avatarSmall,
  medium: sizes.avatarMedium,
  large: sizes.avatarLarge,
};

/** Up to two letters from a display name: "Ada Lovelace" -> "AL", "ada" -> "A". */
export function initialsOf(name: string): string {
  const words = name.trim().split(/\s+/u).filter(Boolean);
  const letters = words.length > 1 ? [words[0], words[words.length - 1]] : [words[0]];
  return letters
    .map((word) => (word ? (Array.from(word)[0] ?? "") : ""))
    .join("")
    .toLocaleUpperCase();
}

/** A stable palette index for a name (FNV-1a), so a person keeps their colour. */
export function paletteIndex(name: string, size: number): number {
  let hash = 0x811c9dc5;
  for (const char of name) {
    hash ^= char.codePointAt(0) ?? 0;
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash % size;
}

export interface AvatarProps {
  person: AvatarPerson;
  size?: AvatarSize;
  /** Next to the person's name already: hide it from screen readers. */
  decorative?: boolean;
  testID?: string;
}

export function Avatar({ person, size = "medium", decorative = false, testID }: AvatarProps) {
  const { scheme } = useTheme();
  const [failed, setFailed] = useState(false);
  const side = dimension[size];
  const box = { width: side, height: side };
  const hidden = decorative
    ? { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" as const }
    : {};

  const trimmed = person.anonymous ? undefined : person.displayName?.trim();
  const name = trimmed === undefined || trimmed === "" ? null : trimmed;

  if (person.anonymous || (!name && (!person.avatarUrl || failed))) {
    return (
      <View
        testID={testID ?? "avatar-placeholder"}
        accessible={!decorative}
        accessibilityRole="image"
        accessibilityLabel={decorative ? undefined : "Someone"}
        {...hidden}
        style={box}
        className="items-center justify-center rounded-full border border-border-subtle bg-surface-sunken"
      >
        <View style={{ width: side / 3, height: side / 3 }} className="rounded-full bg-border-strong" />
      </View>
    );
  }

  if (person.avatarUrl && !failed) {
    return (
      <Image
        testID={testID ?? "avatar-picture"}
        source={{ uri: person.avatarUrl }}
        accessible={!decorative}
        accessibilityLabel={decorative ? undefined : `Picture of ${name ?? "this person"}`}
        alt={decorative ? "" : `Picture of ${name ?? "this person"}`}
        {...hidden}
        onError={() => {
          setFailed(true);
        }}
        style={box}
        className="rounded-full bg-surface-sunken"
      />
    );
  }

  const palette = avatarPalette[scheme];
  const colour = palette[paletteIndex(name ?? "", palette.length)] ?? palette[0];
  return (
    <View
      testID={testID ?? "avatar-initials"}
      accessible={!decorative}
      accessibilityRole="image"
      accessibilityLabel={decorative ? undefined : (name ?? undefined)}
      {...hidden}
      style={[box, { backgroundColor: colour?.background }]}
      className="items-center justify-center rounded-full"
    >
      <Text variant={size === "small" ? "caption" : "label"} style={{ color: colour?.foreground }}>
        {initialsOf(name ?? "")}
      </Text>
    </View>
  );
}
