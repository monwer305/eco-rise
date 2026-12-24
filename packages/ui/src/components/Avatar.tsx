// How a person is pictured (docs/frontend-guidelines.md section 3, ADR 0006):
// - public with a picture: the picture (only the API decides it can be shown);
// - everyone else (anonymous people, public people without a picture, a picture that fails to
//   load): the same neutral sprout on a soft green. Never initials and never a colour of their
//   own: both would set an anonymous person apart, and nobody needs a picture to belong.
import { useState } from "react";
import { Image, View } from "react-native";
import { useTheme } from "../theme";
import { sizes } from "../tokens";
import { SproutMark } from "./Icons";

export type AvatarPerson =
  | { anonymous: true }
  | { anonymous: false; displayName: string | null; avatarUrl: string | null };

export type AvatarSize = "small" | "medium" | "large";

const dimension: Record<AvatarSize, number> = {
  small: sizes.avatarSmall,
  medium: sizes.avatarMedium,
  large: sizes.avatarLarge,
};

export interface AvatarProps {
  person: AvatarPerson;
  size?: AvatarSize;
  /** Next to the person's name already: hide it from screen readers. */
  decorative?: boolean;
  testID?: string;
}

export function Avatar({ person, size = "medium", decorative = false, testID }: AvatarProps) {
  const { colors } = useTheme();
  const [failed, setFailed] = useState(false);
  const side = dimension[size];
  const box = { width: side, height: side };
  const hidden = decorative
    ? { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" as const }
    : {};

  const trimmed = person.anonymous ? undefined : person.displayName?.trim();
  const name = trimmed === undefined || trimmed === "" ? null : trimmed;

  if (!person.anonymous && person.avatarUrl && !failed) {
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

  return (
    <View
      testID={testID ?? "avatar-placeholder"}
      accessible={!decorative}
      accessibilityRole="image"
      accessibilityLabel={decorative ? undefined : person.anonymous ? "Someone" : (name ?? "Someone")}
      {...hidden}
      style={box}
      className="items-center justify-center rounded-full bg-accent-soft"
    >
      <SproutMark size={Math.round(side * 0.6)} leaf={colors.accent} />
    </View>
  );
}
