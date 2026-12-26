// EcoRise's own small icon set, drawn here (no icon font or runtime fetch): one per activity
// category and impact metric, plus the sprout mark used for the default picture and the shared
// field. 24 x 24, rounded 1.75 px strokes. Icons are always decorative: the label next to them
// says what they mean, so colour and shape never carry meaning alone.
import { View } from "react-native";
import Svg, { Circle, Path } from "react-native-svg";
import { useTheme } from "../theme";
import { tintRoles, type Tint } from "../tokens";
import { decorative } from "./SoftField";

export type IconName = "transport" | "water" | "energy" | "nature" | "waste" | "food" | "sprout" | "air" | "people" | "chevron" | ActivityPicture;

/** What a tile shows for one kind of activity, when its category's icon would say less. */
type ActivityPicture = "bus" | "bottle" | "shirt" | "bag" | "compost" | "shower" | "washer";

const strokes: Record<IconName, readonly string[]> = {
  // A bicycle.
  transport: ["M5.5 18.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z", "M18.5 18.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z", "M5.5 15l4-7h5.5l3.5 7", "M9.5 8l3.5 7H5.5", "M8 5h3"],
  // A drop.
  water: ["M12 3.5c3.2 4.3 6 7.4 6 10.9a6 6 0 0 1-12 0c0-3.5 2.8-6.6 6-10.9Z", "M9.2 14.6a2.9 2.9 0 0 0 2.4 2.7"],
  // The sun.
  energy: ["M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z", "M12 2.5v2", "M12 19.5v2", "M2.5 12h2", "M19.5 12h2", "M5.3 5.3l1.4 1.4", "M17.3 17.3l1.4 1.4", "M5.3 18.7l1.4-1.4", "M17.3 6.7l1.4-1.4"],
  // A tree.
  nature: ["M12 21v-6", "M12 3c-3.7 0-6 3-6 6 0 3.2 2.6 5.5 6 5.5s6-2.3 6-5.5c0-3-2.3-6-6-6Z", "M12 15l-2.5-2.5", "M12 12.5l2-2"],
  // Recycling, as a bin with a returning arrow.
  waste: ["M4.5 7h15", "M9.5 7V4.5h5V7", "M6.5 7l1 13h9l1-13", "M10 15.5a2.5 2.5 0 1 0 1-3.6", "M10 10.6v1.5h1.5"],
  // An apple.
  food: ["M12 8c-2-1.8-7-1.4-7 3.8 0 4 2.8 8.7 4.8 8.7 1 0 1.4-.5 2.2-.5s1.2.5 2.2.5c2 0 4.8-4.7 4.8-8.7C19 6.6 14 6.2 12 8Z", "M12 8c0-2 .9-3.6 3-4.5"],
  // A sprout: the "anything else" category.
  sprout: ["M12 21v-8.5", "M12 12.5C12 8.6 9.2 6 5 6c0 4 2.8 6.5 7 6.5Z", "M12 10.5c0-3.5 2.4-6 6.5-6 0 3.6-2.5 6-6.5 6Z"],
  // Air (CO₂): a cloud with a breeze.
  air: ["M7 17.5h9.5a3.5 3.5 0 0 0 .4-7A5.5 5.5 0 0 0 6.5 9.6 4 4 0 0 0 7 17.5Z", "M4 21h9"],
  // A chevron pointing on: the row opens something.
  chevron: ["M9.5 6l6 6-6 6"],
  // The activity tiles' own pictures.
  bus: ["M5 17V7a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v10H5Z", "M5 12h14", "M7.5 17v2.5", "M16.5 17v2.5", "M8.3 14.6h.4", "M15.3 14.6h.4"],
  bottle: ["M9.5 3h5v3L16 8.5V19a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2V8.5L9.5 6V3Z", "M8 12h8", "M8 16.5h8"],
  shirt: ["M8.5 4 4 6.5l1.8 4 1.7-.7V20h9V9.8l1.7.7 1.8-4L15.5 4c-.6 1.5-1.9 2.3-3.5 2.3S9.1 5.5 8.5 4Z"],
  bag: ["M8 8c-2 2-3 4.6-3 7.5C5 19 7.5 20.5 12 20.5s7-1.5 7-5c0-2.9-1-5.5-3-7.5", "M8 8h8", "M9.5 8 8.5 4.5l3.5 1.2 3.5-1.2-1 3.5", "M9.6 14.2l1.7 1.7 3.2-3.4"],
  compost: ["M4.5 13h15c0 4-3 7-7.5 7s-7.5-3-7.5-7Z", "M12 13V9", "M12 9c0-2.5-1.8-4.3-4.6-4.3C7.4 7.3 9.2 9 12 9Z", "M12 8c0-2 1.6-3.5 4-3.5C16 6.7 14.4 8 12 8Z"],
  shower: ["M5 21V7.5a3.5 3.5 0 0 1 7 0", "M8.5 11c0-2 1.6-3.5 3.5-3.5s3.5 1.5 3.5 3.5h-7Z", "M9.5 14v1.5", "M12 14v3", "M14.5 14v1.5", "M12 19.6v.6"],
  washer: ["M7 3.5h10a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2Z", "M12 17.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z", "M8 6.5h.4", "M14 6.5h2", "M8.4 13.4c1.2-.9 2.4.9 3.6 0s2.4-.9 3.6 0"],
  // People.
  people: ["M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z", "M2.5 20c.6-3.4 3.2-5.5 6.5-5.5s5.9 2.1 6.5 5.5", "M16 4.3a3.5 3.5 0 0 1 0 6.4", "M18 14.8c1.9.7 3.1 2.5 3.5 5.2"],
};

export interface IconProps {
  name: IconName;
  /** Default: the tab bar's icon size. */
  size?: number;
  color: string;
  /** Line width on the 24 px grid; big pictures use a finer one. */
  stroke?: number;
}

export function Icon({ name, size = 22, color, stroke = 1.75 }: IconProps) {
  return (
    <View {...decorative} style={{ width: size, height: size }}>
      <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
        {strokes[name].map((d) => (
          <Path key={d} d={d} stroke={color} strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" />
        ))}
      </Svg>
    </View>
  );
}

/** The sprout, filled: two leaves on a stem. The default picture and the shared field's mark. */
export function SproutMark({ size, leaf, stem }: { size: number; leaf: string; stem?: string }) {
  return (
    <View {...decorative} style={{ width: size, height: size }}>
      <Svg width={size} height={size} viewBox="0 0 24 24">
        <Path d="M12 21.5v-9" stroke={stem ?? leaf} strokeWidth={2} strokeLinecap="round" />
        <Path d="M12 13C12 8.8 9 6 4.5 6c0 4.3 3 7 7.5 7Z" fill={leaf} />
        <Path d="M12 11c0-3.8 2.6-6.5 7-6.5 0 3.9-2.7 6.5-7 6.5Z" fill={leaf} opacity={0.8} />
      </Svg>
    </View>
  );
}

/** A seed, for the part of the field that hasn't grown into a whole sprout yet. */
export function SeedMark({ size, color }: { size: number; color: string }) {
  return (
    <View {...decorative} style={{ width: size, height: size }}>
      <Svg width={size} height={size} viewBox="0 0 24 24">
        <Path d="M12 21.5v-4" stroke={color} strokeWidth={2} strokeLinecap="round" />
        <Circle cx="12" cy="15.5" r="2.6" fill={color} opacity={0.8} />
      </Svg>
    </View>
  );
}

/** A tuft of grass: three blades and no leaves, so it's never taken for a sprout. */
export function TuftMark({ size, color }: { size: number; color: string }) {
  return (
    <View {...decorative} style={{ width: size, height: size }}>
      <Svg width={size} height={size} viewBox="0 0 24 24">
        <Path d="M12 23V6M10.5 23C10.5 17 8.5 13 4 10.5M13.5 23c0-5.5 2-9 6.5-11" stroke={color} strokeWidth={2.6} strokeLinecap="round" fill="none" />
      </Svg>
    </View>
  );
}

export type CategoryKind = "transport" | "water" | "energy" | "nature" | "waste" | "food" | "other";

const kindWords: readonly [CategoryKind, RegExp][] = [
  // Waste first: "recycling" also contains "cycl".
  ["waste", /waste|recycl|litter|compost|plastic|reuse|repair/i],
  ["transport", /transport|travel|commut|bike|bicycl|cycl|walk|train/i],
  ["water", /water|rain/i],
  ["energy", /energy|power|electric|solar|heat/i],
  ["food", /food|diet|meal|eat|veg/i],
  ["nature", /nature|tree|plant|garden|green|wild|biodivers/i],
];

/** The icon family of a catalogue category ("TRANSPORT", "home_energy", "Community garden"). */
export function categoryKind(category: string): CategoryKind {
  for (const [kind, words] of kindWords) if (words.test(category)) return kind;
  return "other";
}

/** Each kind's icon and tint. Tints repeat (there are only three): the icon tells them apart. */
export const categoryLook: Record<CategoryKind, { icon: IconName; tint: Tint }> = {
  transport: { icon: "transport", tint: "sky" },
  water: { icon: "water", tint: "sky" },
  energy: { icon: "energy", tint: "sun" },
  food: { icon: "food", tint: "sun" },
  nature: { icon: "nature", tint: "leaf" },
  waste: { icon: "waste", tint: "leaf" },
  other: { icon: "sprout", tint: "green" },
};

const pictureWords: readonly [ActivityPicture, RegExp][] = [
  ["bus", /\b(bus(es)?|trains?)\b/i],
  ["bottle", /\b(bottle|refill)/i],
  // Before washing: "Line-dry the washing" is about the drying. "Dry" alone isn't enough ("Dry January").
  ["shirt", /\blaundry\b|\b(line|air|hang|rack)\b.*\b(dry|dried|drying)\b/i],
  ["bag", /\blitter/i],
  ["compost", /\bcompost/i],
  ["shower", /\bshower/i],
  ["washer", /\bwash(es|ed|ing)?\b/i],
];

/** An activity's picture: by the words of its title, otherwise its category's icon. The tint is the category's. */
export function activityLook(title: string, category: string): { icon: IconName; tint: Tint } {
  const look = categoryLook[categoryKind(category)];
  return { icon: pictureWords.find(([, words]) => words.test(title))?.[0] ?? look.icon, tint: look.tint };
}

/** An icon on its soft tint, in a rounded square: a category or a metric. Decorative. */
export function IconBadge({ icon, tint, size = 44, testID }: { icon: IconName; tint: Tint; size?: number; testID?: string }) {
  const { colors } = useTheme();
  const roles = tintRoles[tint];
  return (
    <View
      testID={testID}
      {...decorative}
      style={{ width: size, height: size, backgroundColor: colors[roles.background] }}
      className="items-center justify-center rounded-md"
    >
      <Icon name={icon} size={Math.round(size * 0.5)} color={colors[roles.icon]} />
    </View>
  );
}

/** A catalogue category's badge. */
export function CategoryBadge({ category, size, testID }: { category: string; size?: number; testID?: string }) {
  const look = categoryLook[categoryKind(category)];
  return <IconBadge icon={look.icon} tint={look.tint} size={size ?? 44} testID={testID} />;
}
