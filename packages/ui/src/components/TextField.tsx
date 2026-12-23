// A labelled text input. The label is always visible (never placeholder-only), the error sits
// right under the field and is announced, and passwords can be shown. At least 44 pt tall.
import { forwardRef, useId, useState, type ComponentRef } from "react";
import { Platform, Pressable, TextInput, View, type TextInputProps } from "react-native";
import { useTheme } from "../theme";
import { useFocusRing } from "./FocusRing";
import { Text } from "./Text";

/** What a TextField ref points at (for `.focus()`). */
export type TextFieldRef = ComponentRef<typeof TextInput>;

export interface TextFieldProps extends Omit<TextInputProps, "style" | "secureTextEntry"> {
  label: string;
  /** A human message about what's wrong; the field is marked invalid while it's set. */
  error?: string | undefined;
  /** A short line of help under the field. */
  hint?: string | undefined;
  /** A password: hidden, with a Show / Hide control. */
  password?: boolean;
  /** Required: announced as such (web: aria-required). */
  required?: boolean;
}

export const TextField = forwardRef<TextFieldRef, TextFieldProps>(function TextField(
  { label, error, hint, password = false, required = false, onFocus, onBlur, editable = true, ...props },
  ref,
) {
  const { colors } = useTheme();
  const ring = useFocusRing();
  const [revealed, setRevealed] = useState(false);
  const id = useId().replace(/:/g, "");
  const inputId = `field-${id}`;
  const describedBy = `${inputId}-description`;
  const description = error ?? hint;
  // react-native-web renders these as aria attributes; the native types don't list them yet.
  const webAria = (Platform.OS === "web"
    ? {
        "aria-describedby": description ? describedBy : undefined,
        "aria-invalid": error ? true : undefined,
        "aria-required": required || undefined,
      }
    : {}) as unknown as Partial<TextInputProps>;
  return (
    <View className="gap-1">
      <Text variant="label" nativeID={`${inputId}-label`}>
        {label}
      </Text>
      <View
        className={`min-h-touch flex-row items-center rounded-md bg-surface-elevated ${
          error ? "border-2 border-danger" : ring.focused ? "border-2 border-accent" : "border border-border-strong"
        } ${editable ? "" : "opacity-60"}`}
      >
        {/* The field's border is its focus ring (2 px accent): no second browser outline inside. */}
        <TextInput
          ref={ref}
          id={inputId}
          accessibilityLabel={label}
          accessibilityHint={description}
          placeholderTextColor={colors.textMuted}
          secureTextEntry={password && !revealed}
          autoCorrect={password ? false : props.autoCorrect}
          editable={editable}
          onFocus={(event) => {
            ring.onFocus(event);
            onFocus?.(event);
          }}
          onBlur={(event) => {
            ring.onBlur();
            onBlur?.(event);
          }}
          className="min-h-touch min-w-0 flex-1 px-3 py-2 font-sans text-body text-ink web:outline-none"
          {...webAria}
          {...props}
        />
        {password ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={revealed ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
            onPress={() => {
              setRevealed((value) => !value);
            }}
            className="min-h-touch min-w-touch items-center justify-center px-3"
          >
            <Text variant="label" tone="accent">
              {revealed ? "Hide" : "Show"}
            </Text>
          </Pressable>
        ) : null}
      </View>
      {description ? (
        <Text
          nativeID={describedBy}
          variant="small"
          tone={error ? "danger" : "muted"}
          accessibilityLiveRegion={error ? "polite" : "none"}
        >
          {description}
        </Text>
      ) : null}
    </View>
  );
});
