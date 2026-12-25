// Choosing: a segmented switch (e.g. today / week / month / all), equal-weight choice cards
// (e.g. anonymous / public), and a checkbox. All are real radios and checkboxes for screen
// readers, and 44 pt or larger. Radio groups follow the ARIA radio pattern on the keyboard: one
// Tab stop per group (the checked radio), arrow keys move and select, Space selects, Home/End
// jump to the ends.
import { useImperativeHandle, useRef, type ComponentRef, type Ref } from "react";
import { Platform, Pressable, useWindowDimensions, View, type KeyDownEvent, type ViewProps } from "react-native";
import { sizes } from "../tokens";
import { useFocusRing } from "./FocusRing";
import { Text } from "./Text";

type RadioNode = ComponentRef<typeof Pressable>;

/** What each radio of a group needs for the keyboard: its Tab stop, key handling and a ref. */
export interface RadioKeyboardProps {
  ref: Ref<RadioNode>;
  tabIndex: 0 | -1;
  onKeyDown: (event: KeyDownEvent) => void;
}

/** The ARIA radio pattern (roving tabindex) for a group of `values`. */
export function useRadioGroupKeyboard<T>(values: readonly T[], value: T | undefined, onChange: (value: T) => void): (index: number) => RadioKeyboardProps {
  const nodes = useRef<(RadioNode | null)[]>([]);
  const checked = value === undefined ? -1 : values.indexOf(value);
  const tabStop = checked >= 0 ? checked : 0;
  return (index) => ({
    ref: (node: RadioNode | null) => {
      nodes.current[index] = node;
    },
    tabIndex: index === tabStop ? 0 : -1,
    onKeyDown: (event) => {
      const key = event.nativeEvent.key;
      const last = values.length - 1;
      let next: number | undefined;
      if (key === "ArrowRight" || key === "ArrowDown") next = index === last ? 0 : index + 1;
      else if (key === "ArrowLeft" || key === "ArrowUp") next = index === 0 ? last : index - 1;
      else if (key === "Home") next = 0;
      else if (key === "End") next = last;
      else if (key === " " || key === "Spacebar") next = index;
      if (next === undefined) return;
      event.preventDefault();
      const target = values[next];
      if (target === undefined) return;
      onChange(target);
      if (next !== index) nodes.current[next]?.focus();
    },
  });
}

export interface SegmentOption<T extends string> {
  value: T;
  /** What's shown: short enough for a quarter of a 320 px track ("Week"). */
  label: string;
  /** The full name for screen readers ("This week"); it must contain `label` (WCAG 2.5.3). */
  accessibilityLabel?: string;
}

export interface SegmentedControlProps<T extends string> {
  options: readonly SegmentOption<T>[];
  value: T;
  onChange: (value: T) => void;
  /** What the group chooses, for screen readers ("Period"). */
  accessibilityLabel: string;
  /** `band`: on the hero band, a lighter track of its own. */
  tone?: "default" | "band";
}

function Segment<T extends string>({
  option,
  selected,
  onChange,
  keyboard,
}: {
  option: SegmentOption<T>;
  selected: boolean;
  onChange: (value: T) => void;
  keyboard: RadioKeyboardProps;
}) {
  const ring = useFocusRing();
  return (
    <View className="relative min-w-0 flex-1">
      <View aria-hidden className={`rounded-full ${ring.overlayClass}`} />
      <Pressable
        {...keyboard}
        accessibilityRole="radio"
        aria-checked={selected}
        accessibilityLabel={option.accessibilityLabel ?? option.label}
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={() => {
          onChange(option.value);
        }}
        className={`min-h-touch items-center justify-center rounded-full px-2 ${selected ? "bg-selected" : "bg-transparent"}`}
      >
        {/* Equal shares of the track, one line each: labels are short so nothing clips at 320 px.
            No colour transition: the fill and the label swap in the same frame, because a fading
            fill under an already-white label is white on the light track for 150 ms (CI's axe
            caught it). */}
        <Text variant="small" tone={selected ? "onSelected" : "default"} numberOfLines={1} className="text-center font-semibold">
          {option.label}
        </Text>
      </Pressable>
    </View>
  );
}

/**
 * A full-width pill track with equal segments. The selected one is a flat `selected` fill (3:1
 * against either track, so no border is needed) with `onSelected` text.
 */
export function SegmentedControl<T extends string>({ options, value, onChange, accessibilityLabel, tone = "default" }: SegmentedControlProps<T>) {
  const keyboardFor = useRadioGroupKeyboard(
    options.map((option) => option.value),
    value,
    onChange,
  );
  // Phones: the full width. Wide screens: up to sizes.switch, from the start of the line.
  const wide = useWindowDimensions().width >= sizes.wide;
  return (
    <View
      accessibilityRole="radiogroup"
      accessibilityLabel={accessibilityLabel}
      className={`w-full flex-row rounded-full p-1 ${wide ? "max-w-switch self-start" : "self-stretch"} ${tone === "band" ? "bg-band-track" : "bg-surface-sunken"}`}
    >
      {options.map((option, index) => (
        <Segment key={option.value} option={option} selected={option.value === value} onChange={onChange} keyboard={keyboardFor(index)} />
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
  /** From the group (ChoiceGroup); a card alone is a plain Tab stop. */
  keyboard?: RadioKeyboardProps;
}

/** One of a set of equal-weight options: same size, same type, only the selection differs. */
export function ChoiceCard({ title, description, selected, onSelect, testID, keyboard }: ChoiceCardProps) {
  const ring = useFocusRing();
  return (
    <View className={`rounded-lg ${ring.ringClass}`}>
      <Pressable
        {...keyboard}
        testID={testID}
        accessibilityRole="radio"
        aria-checked={selected}
        accessibilityLabel={`${title}. ${description}`}
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={onSelect}
        className={`min-h-touch flex-row items-start gap-3 rounded-lg border-2 p-4 web:transition-colors web:duration-200 ${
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

export interface ChoiceOption<T extends string> {
  value: T;
  title: string;
  description: string;
  testID?: string;
}

export interface ChoiceGroupProps<T extends string> {
  options: readonly ChoiceOption<T>[];
  value: T | undefined;
  onChange: (value: T) => void;
  /** What the group chooses, for screen readers ("How others see you"). */
  accessibilityLabel: string;
}

/** Equal-weight choice cards as one radio group (one Tab stop, arrows move). */
export function ChoiceGroup<T extends string>({ options, value, onChange, accessibilityLabel }: ChoiceGroupProps<T>) {
  const keyboardFor = useRadioGroupKeyboard(
    options.map((option) => option.value),
    value,
    onChange,
  );
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={accessibilityLabel} className="gap-3">
      {options.map((option, index) => (
        <ChoiceCard
          key={option.value}
          testID={option.testID}
          title={option.title}
          description={option.description}
          selected={option.value === value}
          onSelect={() => {
            onChange(option.value);
          }}
          keyboard={keyboardFor(index)}
        />
      ))}
    </View>
  );
}

export interface ChipGroupProps<T extends string> {
  options: readonly SegmentOption<T>[];
  value: T | undefined;
  onChange: (value: T) => void;
  accessibilityLabel: string;
  testID?: string;
  /** `.focus()` moves to the checked chip (or the first): forms send focus to an error. */
  focusRef?: Ref<{ focus: () => void }>;
  /** Marks the group required / invalid for assistive tech (web: aria-required, aria-invalid). */
  required?: boolean;
  invalid?: boolean;
  /** nativeID of the text that describes the group (its error or hint). */
  describedBy?: string | undefined;
}

function Chip<T extends string>({
  option,
  selected,
  onChange,
  keyboard,
}: {
  option: SegmentOption<T>;
  selected: boolean;
  onChange: (value: T) => void;
  keyboard: RadioKeyboardProps;
}) {
  const ring = useFocusRing();
  return (
    <View className="relative max-w-full">
      <View aria-hidden className={`rounded-full ${ring.overlayClass}`} />
      <Pressable
        {...keyboard}
        accessibilityRole="radio"
        aria-checked={selected}
        accessibilityLabel={option.accessibilityLabel ?? option.label}
        onFocus={ring.onFocus}
        onBlur={ring.onBlur}
        onPress={() => {
          onChange(option.value);
        }}
        className={`min-h-touch min-w-touch items-center justify-center rounded-full border px-4 py-2 ${
          selected ? "border-accent bg-primary" : "border-border-strong bg-surface-elevated active:bg-surface-sunken"
        }`}
      >
        <Text variant="label" tone={selected ? "onPrimary" : "default"}>
          {option.label}
        </Text>
      </Pressable>
    </View>
  );
}

/** A wrapping row of pill-shaped radios (filters, short choices): any number of options. */
export function ChipGroup<T extends string>({
  options,
  value,
  onChange,
  accessibilityLabel,
  testID,
  focusRef,
  required = false,
  invalid = false,
  describedBy,
}: ChipGroupProps<T>) {
  const values = options.map((option) => option.value);
  const keyboardFor = useRadioGroupKeyboard(values, value, onChange);
  const chips = useRef<(RadioNode | null)[]>([]);
  useImperativeHandle(focusRef, () => ({
    focus: () => {
      const checked = value === undefined ? -1 : values.indexOf(value);
      chips.current[Math.max(checked, 0)]?.focus();
    },
  }));
  // react-native-web renders these as aria attributes; the native types don't list them.
  const webAria = (Platform.OS === "web"
    ? { "aria-required": required || undefined, "aria-invalid": invalid || undefined, "aria-describedby": describedBy }
    : {}) as unknown as Partial<ViewProps>;
  return (
    <View testID={testID} accessibilityRole="radiogroup" accessibilityLabel={accessibilityLabel} className="flex-row flex-wrap gap-2" {...webAria}>
      {options.map((option, index) => {
        const keyboard = keyboardFor(index);
        const ref = (node: RadioNode | null) => {
          chips.current[index] = node;
          if (typeof keyboard.ref === "function") keyboard.ref(node);
        };
        return <Chip key={option.value} option={option} selected={option.value === value} onChange={onChange} keyboard={{ ...keyboard, ref }} />;
      })}
    </View>
  );
}

export interface CheckboxProps {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  hint?: string | undefined;
  testID?: string;
}

export function Checkbox({ label, checked, onChange, hint, testID }: CheckboxProps) {
  const ring = useFocusRing();
  return (
    <View className={`rounded-md ${ring.ringClass}`}>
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
        // Web: Pressable only answers Enter here, and a checkbox is toggled with Space.
        onKeyDown={(event) => {
          if (event.nativeEvent.key !== " ") return;
          event.preventDefault();
          onChange(!checked);
        }}
        className="min-h-touch flex-row items-center gap-3 py-2"
      >
        <View
          className={`h-6 w-6 items-center justify-center rounded-sm border-2 ${checked ? "border-accent bg-primary" : "border-border-strong bg-surface-elevated"}`}
        >
          {checked ? (
            <Text variant="caption" tone="onPrimary" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
              ✓
            </Text>
          ) : null}
        </View>
        <View className="min-w-0 flex-1">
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
