// The one button: a rounded pill, at least 44 pt tall. Primary is the forest fill with a lime
// label (lime with forest, dark); secondary a soft green tone; quiet a green text button. While `loading` it is
// disabled and says so, so a form can't be sent twice. Shrinks slightly when pressed, and
// answers a pointer (useFeedback), unless the system asks for less motion.
import { ActivityIndicator, Animated, Platform, Pressable, View, type PressableProps } from "react-native";
import { useFeedback } from "../feedback";
import { useTheme } from "../theme";
import { motion, sizes } from "../tokens";
import { useFocusRing } from "./FocusRing";
import { Icon } from "./Icons";
import { Text, type TextTone } from "./Text";

export type ButtonVariant = "primary" | "secondary" | "quiet" | "danger";

const containerClass: Record<ButtonVariant, string> = {
  primary: "bg-primary active:opacity-90",
  secondary: "bg-accent-soft active:opacity-80",
  quiet: "bg-transparent active:bg-accent-soft",
  danger: "bg-danger active:opacity-90",
};

/** With a pointer over it. Danger keeps its look: its red is the message. */
const hoverClass: Partial<Record<ButtonVariant, string>> = {
  primary: "bg-primary-hover active:opacity-90",
  secondary: "bg-soft-hover active:opacity-80",
  quiet: "bg-accent-soft",
};

const labelTone: Record<ButtonVariant, TextTone> = {
  primary: "onPrimary",
  secondary: "default",
  quiet: "accent",
  danger: "onDanger",
};

export interface ButtonProps extends Omit<PressableProps, "children" | "style"> {
  label: string;
  variant?: ButtonVariant;
  /** A request is in flight: disabled, announced as busy, label kept. */
  loading?: boolean;
  /** Stretch to the container's width (forms on phones). */
  block?: boolean;
  /** A toggle button, on or off: `aria-pressed` on web, "selected" on iOS and Android. */
  pressed?: boolean | undefined;
  /**
   * A quiet text link whose words line up with the content edge ("Back"): no side padding, the
   * touch area kept by `hitSlop`, the focus ring drawn around it instead of padding it.
   */
  inline?: boolean;
  /** An `inline` link on the hero band: its words and focus ring in the band's ink. */
  onBand?: boolean;
  /** An arrow pointing back before the words; decorative, the label says it. */
  backArrow?: boolean;
  className?: string;
}

export function Button({
  label,
  variant = "primary",
  loading = false,
  block = false,
  pressed,
  inline = false,
  onBand = false,
  backArrow = false,
  disabled,
  className,
  onFocus,
  onBlur,
  onPressIn,
  onPressOut,
  ...props
}: ButtonProps) {
  const { colors } = useTheme();
  const ring = useFocusRing(onBand ? "band" : "page");
  const inactive = disabled === true || loading;
  const feedback = useFeedback({ lift: variant === "primary" && !inline ? motion.hover.lift : 0, enabled: !inactive });
  // Disabled (not busy): a quiet well with muted text (textMuted, 4.5:1 or more on it), not a
  // faded fill. A busy button keeps its look, dimmed, with the spinner.
  const off = disabled === true && !loading;
  const container = off ? (variant === "quiet" ? "bg-transparent" : "bg-surface-sunken") : onBand ? "bg-transparent active:opacity-80" : ((feedback.hovered && !inline ? hoverClass[variant] : undefined) ?? containerClass[variant]);
  // aria-pressed isn't in React Native's types; react-native-web renders it.
  const toggle: object = pressed === undefined ? {} : Platform.OS === "web" ? { "aria-pressed": pressed } : { "aria-selected": pressed };
  const spinnerColour = variant === "primary" ? colors.onPrimary : variant === "danger" ? colors.onDanger : colors.accent;
  const wrapper = inline ? "relative" : `rounded-full ${ring.ringClass}`;
  // Inline: words start at the edge; a short label still gets a 44 pt target to its right.
  const sides = inline ? "justify-start px-0" : "justify-center px-5";
  return (
    <View {...feedback.hoverProps} className={`${wrapper} ${block ? "self-stretch" : "self-start"} ${className ?? ""}`}>
      {inline ? <View aria-hidden className={`rounded-full ${ring.overlayClass}`} /> : null}
      <Animated.View style={feedback.style}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={label}
          aria-disabled={inactive}
          aria-busy={loading}
          {...toggle}
          disabled={inactive}
          hitSlop={inline ? { left: 12, right: 12 } : undefined}
          onFocus={(event) => {
            ring.onFocus(event);
            onFocus?.(event);
          }}
          onBlur={(event) => {
            ring.onBlur();
            onBlur?.(event);
          }}
          onPressIn={(event) => {
            feedback.pressProps.onPressIn();
            onPressIn?.(event);
          }}
          onPressOut={(event) => {
            feedback.pressProps.onPressOut();
            onPressOut?.(event);
          }}
          className={`min-h-touch min-w-touch flex-row items-center gap-2 rounded-full ${sides} py-2 ${container} ${loading ? "opacity-60" : ""}`}
          {...props}
        >
          {/* Hidden from assistive tech everywhere (web too: aria-hidden); the button says busy. */}
          {loading ? (
            <ActivityIndicator size="small" color={spinnerColour} aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants" />
          ) : null}
          {backArrow ? (
            <View style={{ transform: [{ scaleX: -1 }] }}>
              <Icon name="chevron" size={sizes.icon} color={off ? colors.textMuted : onBand ? colors.onBand : colors.accent} />
            </View>
          ) : null}
          <Text variant="label" tone={off ? "muted" : onBand ? "onBand" : labelTone[variant]} className="text-center">
            {label}
          </Text>
        </Pressable>
      </Animated.View>
    </View>
  );
}
