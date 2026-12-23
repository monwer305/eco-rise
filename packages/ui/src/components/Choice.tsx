// Choosing: a segmented switch (e.g. today / week / month / all), equal-weight choice cards
// (e.g. anonymous / public), and a checkbox. All are real radios and checkboxes for screen
// readers, reachable with Tab and operable with Enter or Space, and 44 pt or larger.
import { Pressable, View } from "react-native";
import { useFocusRing } from "./FocusRing";
import { Text } from "./Text";

export interface SegmentOption<T extends string> {
  value: T;
  label: string;
}

export interface SegmentedControlProps<T extends string> {
  options: readonly SegmentOption<T>[];
  value: T;
  onChange: (value: T) => void;
  /** What the group chooses, for screen readers ("Period"). */
  accessibilityLabel: string;
}

function Segment<T extends string>({
  option,
  selected,
  onChange,
}: {
  option: SegmentOption<T>;
  selected: boolean;
  onChange: (value: T) => void;
}) {
  const ring = useFocusRing();
  return (
    <View className={`flex-1 rounded-sm ${ring.ringClass}`}>
      <Pressable
        accessibilityRole="radio"
        aria-checked={selected}
        accessibilityLabel={option.label}
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={() => {
          onChange(option.value);
        }}
        className={`min-h-touch items-center justify-center rounded-sm px-1 py-1 ${selected ? "bg-accent" : "bg-transparent"}`}
      >
        {/* Wraps rather than truncates: narrow screens and large text sizes get two lines. */}
        <Text variant="label" tone={selected ? "onAccent" : "default"} className="text-center">
          {option.label}
        </Text>
      </Pressable>
    </View>
  );
}

export function SegmentedControl<T extends string>({ options, value, onChange, accessibilityLabel }: SegmentedControlProps<T>) {
  return (
    <View
      accessibilityRole="radiogroup"
      accessibilityLabel={accessibilityLabel}
      className="flex-row gap-1 rounded-md border border-border-subtle bg-surface-sunken p-1"
    >
      {options.map((option) => (
        <Segment key={option.value} option={option} selected={option.value === value} onChange={onChange} />
      ))}
    </View>
  );
}

export interface ChoiceCardProps {
  title: string;
  description: string;
  selected: boolean;
  onSelect: () => void;
  testID?: string;
}

/** One of a set of equal-weight options: same size, same type, only the selection differs. */
export function ChoiceCard({ title, description, selected, onSelect, testID }: ChoiceCardProps) {
  const ring = useFocusRing();
  return (
    <View className={`rounded-md ${ring.ringClass}`}>
      <Pressable
        testID={testID}
        accessibilityRole="radio"
        aria-checked={selected}
        accessibilityLabel={`${title}. ${description}`}
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={onSelect}
        className={`min-h-touch flex-row items-start gap-3 rounded-md border-2 p-4 ${
          selected ? "border-accent bg-accent-soft" : "border-border-subtle bg-surface-elevated"
        }`}
      >
        <View className={`mt-1 h-6 w-6 items-center justify-center rounded-full border-2 ${selected ? "border-accent" : "border-border-strong"}`}>
          {selected ? <View className="h-3 w-3 rounded-full bg-accent" /> : null}
        </View>
        <View className="flex-1 gap-1">
          <Text variant="subheading">{title}</Text>
          <Text variant="small" tone="muted">
            {description}
          </Text>
        </View>
      </Pressable>
    </View>
  );
}

export interface CheckboxProps {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  hint?: string;
  testID?: string;
}

export function Checkbox({ label, checked, onChange, hint, testID }: CheckboxProps) {
  const ring = useFocusRing();
  return (
    <View className={`rounded-sm ${ring.ringClass}`}>
      <Pressable
        testID={testID}
        accessibilityRole="checkbox"
        aria-checked={checked}
        accessibilityLabel={label}
        accessibilityHint={hint}
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={() => {
          onChange(!checked);
        }}
        className="min-h-touch flex-row items-center gap-3 py-2"
      >
        <View
          className={`h-6 w-6 items-center justify-center rounded-sm border-2 ${checked ? "border-accent bg-accent" : "border-border-strong bg-surface-elevated"}`}
        >
          {checked ? (
            <Text variant="caption" tone="onAccent" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
              ✓
            </Text>
          ) : null}
        </View>
        <View className="flex-1">
          <Text variant="body">{label}</Text>
          {hint ? (
            <Text variant="small" tone="muted">
              {hint}
            </Text>
          ) : null}
        </View>
      </Pressable>
    </View>
  );
}
