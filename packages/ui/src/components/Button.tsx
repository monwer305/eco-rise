// The one button: a rounded pill, at least 44 pt tall. Primary is the bright green fill with
// deep ink text; secondary a soft green tone; quiet a green text button. While `loading` it is
// disabled and says so, so a form can't be sent twice. Shrinks slightly when pressed (and eases
// on web) unless the system asks for less motion.
import { ActivityIndicator, Platform, Pressable, View, type PressableProps } from "react-native";
import { useReducedMotion } from "../motion";
import { useTheme } from "../theme";
import { motion } from "../tokens";
import { useFocusRing } from "./FocusRing";
import { Text, type TextTone } from "./Text";

export type ButtonVariant = "primary" | "secondary" | "quiet" | "danger";

const containerClass: Record<ButtonVariant, string> = {
  primary: "bg-primary active:opacity-90",
  secondary: "bg-accent-soft active:opacity-80",
  quiet: "bg-transparent active:bg-accent-soft",
  danger: "bg-danger active:opacity-90",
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
  className?: string;
}

export function Button({
  label,
  variant = "primary",
  loading = false,
  block = false,
  pressed,
  disabled,
  className,
  onFocus,
  onBlur,
  ...props
}: ButtonProps) {
  const reduced = useReducedMotion();
  const { colors } = useTheme();
  const ring = useFocusRing();
  const inactive = disabled === true || loading;
  // aria-pressed isn't in React Native's types; react-native-web renders it.
  const toggle: object = pressed === undefined ? {} : Platform.OS === "web" ? { "aria-pressed": pressed } : { "aria-selected": pressed };
  const spinnerColour = variant === "primary" ? colors.onPrimary : variant === "danger" ? colors.onDanger : colors.accent;
  return (
    <View className={`rounded-full ${ring.ringClass} ${block ? "self-stretch" : "self-start"} ${className ?? ""}`}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={label}
        aria-disabled={inactive}
        aria-busy={loading}
        {...toggle}
        disabled={inactive}
        onFocus={(event) => {
          ring.onFocus(event);
          onFocus?.(event);
        }}
        onBlur={(event) => {
          ring.onBlur();
          onBlur?.(event);
        }}
        style={({ pressed }) => (pressed && !reduced ? { transform: [{ scale: motion.pressScale }] } : undefined)}
        className={`min-h-touch min-w-touch flex-row items-center justify-center gap-2 rounded-full px-5 py-2 ${reduced ? "" : "web:transition-transform web:duration-150"} ${containerClass[variant]} ${inactive ? "opacity-60" : ""}`}
        {...props}
      >
        {/* Hidden from assistive tech everywhere (web too: aria-hidden); the button says busy. */}
        {loading ? (
          <ActivityIndicator size="small" color={spinnerColour} aria-hidden accessibilityElementsHidden importantForAccessibility="no-hide-descendants" />
        ) : null}
        <Text variant="label" tone={labelTone[variant]} className="text-center">
          {label}
        </Text>
      </Pressable>
    </View>
  );
}
