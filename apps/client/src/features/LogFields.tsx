// The fields of a log form, one control per field kind (logForm.ts): numbers and text as text
// fields with the right keyboard, choices as chips (an optional choice can be cleared), yes/no
// as a checkbox. Required fields are marked for assistive tech; errors are tied to their field;
// each field registers how to focus it, so a failed submit can move focus to the first problem.
import { Button, Checkbox, ChipGroup, Text, TextField } from "@ecorise/ui";
import { useId } from "react";
import { View } from "react-native";
import type { FieldValue, FormField, FormValues } from "./logForm";

export type FieldFocus = Record<string, { focus: () => void } | null>;
/** Records how to focus a field (null when it unmounts). */
export type RegisterFocus = (key: string, handle: { focus: () => void } | null) => void;

function optionLabel(option: string): string {
  const words = option.replace(/[_-]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : option;
}

function rangeHint(field: FormField): string | undefined {
  const unit = field.unit ? ` ${field.unit}` : "";
  if (field.minimum !== undefined && field.maximum !== undefined) return `From ${String(field.minimum)} to ${String(field.maximum)}${unit}.`;
  if (field.minimum !== undefined) return `At least ${String(field.minimum)}${unit}.`;
  if (field.maximum !== undefined) return `Up to ${String(field.maximum)}${unit}.`;
  return undefined;
}

/** "Distance (km)", once: a catalogue title may already name its unit ("Distance (km)"). */
export function labelOf(field: FormField, required: boolean): string {
  const named = field.unit !== undefined && field.label.toLowerCase().endsWith(`(${field.unit.toLowerCase()})`);
  const unit = field.unit && !named && (field.kind === "number" || field.kind === "integer") ? ` (${field.unit})` : "";
  return `${field.label}${unit}${required ? "" : " (optional)"}`;
}

function ChoiceField({
  field,
  value,
  error,
  required,
  onChange,
  register,
}: {
  field: FormField;
  value: FieldValue | undefined;
  error: string | undefined;
  required: boolean;
  onChange: (value: string) => void;
  register: RegisterFocus;
}) {
  const id = `choice-${useId().replace(/:/g, "")}`;
  const selected = typeof value === "string" && value ? value : undefined;
  const description = error ?? field.hint;
  return (
    <View className="gap-2" testID={`field-${field.key}`}>
      <Text variant="label">{labelOf(field, required)}</Text>
      <ChipGroup
        accessibilityLabel={field.label}
        value={selected}
        onChange={onChange}
        required={required}
        invalid={error !== undefined}
        describedBy={description ? id : undefined}
        focusRef={(handle) => {
          register(field.key, handle);
        }}
        options={field.options.map((option) => ({ value: option, label: optionLabel(option) }))}
      />
      {description ? (
        <Text nativeID={id} variant="small" tone={error ? "danger" : "muted"} accessibilityLiveRegion={error ? "polite" : "none"}>
          {description}
        </Text>
      ) : null}
      {!required && selected !== undefined ? (
        <Button
          variant="quiet"
          label={`Clear ${field.label.toLowerCase()}`}
          onPress={() => {
            onChange("");
          }}
        />
      ) : null}
    </View>
  );
}

export function LogFields({
  fields,
  values,
  errors,
  isRequired,
  onChange,
  onBlur,
  register,
}: {
  fields: FormField[];
  values: FormValues;
  errors: Record<string, string | undefined>;
  /** Required right now (a required field of an optional object only once it's filled in). */
  isRequired: (field: FormField) => boolean;
  onChange: (key: string, value: FieldValue) => void;
  onBlur: (key: string) => void;
  register: RegisterFocus;
}) {
  return (
    <View className="gap-4">
      {fields.map((field) => {
        const value = values[field.key];
        const error = errors[field.key];
        const required = isRequired(field);
        if (field.kind === "boolean") {
          return (
            <Checkbox
              key={field.key}
              testID={`field-${field.key}`}
              label={field.label}
              hint={field.hint}
              checked={value === true}
              onChange={(checked) => {
                onChange(field.key, checked);
              }}
            />
          );
        }
        if (field.kind === "choice") {
          return (
            <ChoiceField
              key={field.key}
              field={field}
              value={value}
              error={error}
              required={required}
              register={register}
              onChange={(next) => {
                onChange(field.key, next);
              }}
            />
          );
        }
        const numeric = field.kind === "number" || field.kind === "integer";
        const hints = [field.hint, numeric ? rangeHint(field) : undefined].filter(Boolean).join(" ");
        return (
          <TextField
            key={field.key}
            ref={(node) => {
              register(field.key, node);
            }}
            testID={`field-${field.key}`}
            label={labelOf(field, required)}
            required={required}
            hint={hints || undefined}
            value={typeof value === "string" ? value : ""}
            onChangeText={(text) => {
              onChange(field.key, text);
            }}
            onBlur={() => {
              onBlur(field.key);
            }}
            error={error}
            keyboardType={field.kind === "integer" ? "number-pad" : field.kind === "number" ? "decimal-pad" : "default"}
            inputMode={field.kind === "integer" ? "numeric" : field.kind === "number" ? "decimal" : "text"}
            maxLength={numeric ? 32 : 200}
          />
        );
      })}
    </View>
  );
}
