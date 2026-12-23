// The fields of a log form, one control per field kind (logForm.ts): numbers and text as text
// fields with the right keyboard, choices as chips, yes/no as a checkbox.
import { Checkbox, ChipGroup, Text, TextField } from "@ecorise/ui";
import { View } from "react-native";
import type { FieldValue, FormField, FormValues } from "./logForm";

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

function labelOf(field: FormField): string {
  const unit = field.unit && (field.kind === "number" || field.kind === "integer") ? ` (${field.unit})` : "";
  return `${field.label}${unit}${field.required ? "" : " (optional)"}`;
}

export function LogFields({
  fields,
  values,
  errors,
  onChange,
  onBlur,
}: {
  fields: FormField[];
  values: FormValues;
  errors: Record<string, string | undefined>;
  onChange: (key: string, value: FieldValue) => void;
  onBlur: (key: string) => void;
}) {
  return (
    <View className="gap-4">
      {fields.map((field) => {
        const value = values[field.key];
        const error = errors[field.key];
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
            <View key={field.key} className="gap-2" testID={`field-${field.key}`}>
              <Text variant="label">{labelOf(field)}</Text>
              {field.hint ? (
                <Text variant="small" tone="muted">
                  {field.hint}
                </Text>
              ) : null}
              <ChipGroup
                accessibilityLabel={field.label}
                value={typeof value === "string" && value ? value : undefined}
                onChange={(next) => {
                  onChange(field.key, next);
                }}
                options={field.options.map((option) => ({ value: option, label: optionLabel(option) }))}
              />
              {error ? (
                <Text variant="small" tone="danger" accessibilityRole="alert">
                  {error}
                </Text>
              ) : null}
            </View>
          );
        }
        const numeric = field.kind === "number" || field.kind === "integer";
        const hints = [field.hint, numeric ? rangeHint(field) : undefined].filter(Boolean).join(" ");
        return (
          <TextField
            key={field.key}
            testID={`field-${field.key}`}
            label={labelOf(field)}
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
