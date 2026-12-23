// The log form, generated from an activity's `metadata_schema` (JSON Schema for a log's
// `attributes`), checked the way activity-service checks it (submissions.py
// `_validate_schema_fragment`): types string, number, integer, boolean and object (nested),
// `minimum` / `maximum` for numbers, `enum` for strings, `required` per object. Other types
// (arrays...) can't be entered here: optional ones are left out, a required one means the
// activity can't be logged from the app. The server still decides.
import { IMPACT_METRICS, type ImpactMetric } from "../format";

export type FieldKind = "number" | "integer" | "text" | "choice" | "boolean";

export interface FormField {
  /** Dotted path into `attributes` ("distance_km", "trip.mode"); unique per form. */
  key: string;
  path: string[];
  label: string;
  hint: string | undefined;
  kind: FieldKind;
  required: boolean;
  minimum: number | undefined;
  maximum: number | undefined;
  /** Allowed values of a choice. */
  options: string[];
  /** Short unit for numbers ("km"), from the field name or the schema. */
  unit: string | undefined;
  /** Initial value from the schema's `default`. */
  initial: FieldValue;
  /** The object it sits in ("" at the top level). */
  parent: string;
}

/** A nested object of the schema. An optional one is sent (and its own rules apply) only once
 * one of its fields is filled in, as the server checks it only when it's there. */
export interface FormObject {
  key: string;
  path: string[];
  required: boolean;
  parent: string;
}

export type FieldValue = string | boolean;
export type FormValues = Record<string, FieldValue>;

export interface LogFormSpec {
  /** In schema order (the API keeps the schema's key order). */
  fields: FormField[];
  /** Nested objects, parents before children. */
  objects: FormObject[];
  /** Labels of required fields this app can't ask for (then the activity can't be logged here). */
  unsupported: string[];
}

type Schema = Record<string, unknown>;

function isSchema(value: unknown): value is Schema {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function numberOrUndefined(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

/** Units recognised at the end of a field name: "distance_km" → "Distance" in "km". */
const UNIT_SUFFIXES: Record<string, string> = {
  km: "km",
  m: "m",
  mi: "mi",
  kg: "kg",
  g: "g",
  lb: "lb",
  l: "L",
  litres: "L",
  liters: "L",
  kwh: "kWh",
  min: "min",
  minutes: "min",
  h: "h",
  hours: "h",
};

function humanize(key: string): { label: string; unit: string | undefined } {
  const words = key.split(/[_\s-]+/).filter(Boolean);
  const last = words.at(-1)?.toLowerCase();
  const unit = words.length > 1 && last !== undefined ? UNIT_SUFFIXES[last] : undefined;
  const nameWords = unit ? words.slice(0, -1) : words;
  const text = nameWords.join(" ").toLowerCase();
  return { label: text.charAt(0).toUpperCase() + text.slice(1), unit };
}

function fieldKind(schema: Schema): FieldKind | "object" | null {
  const type = schema.type;
  const hasEnum = Array.isArray(schema.enum);
  if (type === "number") return "number";
  if (type === "integer") return "integer";
  if (type === "boolean") return "boolean";
  if (type === "object") return "object";
  if (type === "string") return hasEnum ? "choice" : "text";
  if (type === undefined) return hasEnum ? "choice" : "text";
  return null;
}

/**
 * The order to ask in. The API stores schemas as JSONB, which doesn't keep key order, so an
 * activity can set `x-order` (property names); otherwise required fields come first, then the
 * rest in the order received (docs/known-issues.md).
 */
function orderedEntries(properties: Schema, schema: Schema, required: Set<string>): [string, unknown][] {
  const entries = Object.entries(properties);
  const order = Array.isArray(schema["x-order"]) ? schema["x-order"].filter((key): key is string => typeof key === "string") : [];
  const rank = (key: string) => {
    const index = order.indexOf(key);
    if (index >= 0) return index;
    return order.length + (required.has(key) ? 0 : 1);
  };
  return entries
    .map((entry, index) => ({ entry, index }))
    .sort((a, b) => rank(a.entry[0]) - rank(b.entry[0]) || a.index - b.index)
    .map(({ entry }) => entry);
}

function collect(schema: Schema, prefix: string[], parentLabel: string | undefined, spec: LogFormSpec): void {
  const properties = isSchema(schema.properties) ? schema.properties : {};
  const required = new Set(Array.isArray(schema.required) ? schema.required.filter((key): key is string => typeof key === "string") : []);
  for (const [key, raw] of orderedEntries(properties, schema, required)) {
    const child = isSchema(raw) ? raw : {};
    const path = [...prefix, key];
    const named = humanize(key);
    const ownLabel = typeof child.title === "string" && child.title.trim() ? child.title.trim() : named.label;
    const label = parentLabel ? `${parentLabel}: ${ownLabel}` : ownLabel;
    const kind = fieldKind(child);
    const isRequired = required.has(key);
    if (kind === "object") {
      spec.objects.push({ key: path.join("."), path, required: isRequired, parent: prefix.join(".") });
      collect(child, path, label, spec);
      continue;
    }
    if (kind === null) {
      if (isRequired) spec.unsupported.push(label);
      continue;
    }
    const options = kind === "choice" && Array.isArray(child.enum) ? child.enum.filter((value): value is string => typeof value === "string") : [];
    const unit = typeof child.unit === "string" ? child.unit : named.unit;
    let initial: FieldValue = kind === "boolean" ? false : "";
    if (kind === "boolean" && typeof child.default === "boolean") initial = child.default;
    else if ((kind === "number" || kind === "integer") && typeof child.default === "number") initial = String(child.default);
    else if (typeof child.default === "string" && (kind === "text" || options.includes(child.default))) initial = child.default;
    spec.fields.push({
      key: path.join("."),
      path,
      label,
      hint: typeof child.description === "string" && child.description.trim() ? child.description.trim() : undefined,
      kind,
      required: isRequired,
      minimum: numberOrUndefined(child.minimum),
      maximum: numberOrUndefined(child.maximum),
      options,
      unit,
      initial,
      parent: prefix.join("."),
    });
  }
}

/** The fields an activity asks for. No schema, or one without properties: no fields. */
export function formFromSchema(schema: Record<string, unknown> | null | undefined): LogFormSpec {
  const spec: LogFormSpec = { fields: [], objects: [], unsupported: [] };
  if (!schema) return spec;
  if (schema.type !== undefined && schema.type !== "object") {
    // The server checks `attributes` (an object) against it: nothing the app can send fits.
    spec.unsupported.push("details");
    return spec;
  }
  collect(schema, [], undefined, spec);
  return spec;
}

export function initialValues(spec: LogFormSpec): FormValues {
  return Object.fromEntries(spec.fields.map((field) => [field.key, field.initial]));
}

/** "3,5" and "3.5" are both 3.5; anything else that isn't a plain number is NaN. */
export function parseNumber(text: string): number {
  const trimmed = text.trim().replace(/\s/g, "");
  if (!trimmed) return Number.NaN;
  const normalised = trimmed.includes(".") ? trimmed.replace(/,/g, "") : trimmed.replace(",", ".");
  if (!/^[-+]?(\d+\.?\d*|\.\d+)$/.test(normalised)) return Number.NaN;
  return Number(normalised);
}

function withUnit(value: number, unit: string | undefined): string {
  return unit ? `${String(value)} ${unit}` : String(value);
}

function filled(field: FormField, value: FieldValue | undefined): boolean {
  return field.kind === "boolean" ? value === true : typeof value === "string" && value.trim() !== "";
}

/**
 * The objects that will be sent: the required ones (inside sent objects) and every object
 * around a filled-in field. "" (the top level) is always sent.
 */
export function sentObjects(spec: LogFormSpec, values: FormValues): Set<string> {
  const sent = new Set<string>([""]);
  const parentOf = new Map(spec.objects.map((object) => [object.key, object.parent]));
  for (const field of spec.fields) {
    if (!filled(field, values[field.key])) continue;
    let key: string | undefined = field.parent;
    while (key !== undefined && !sent.has(key)) {
      sent.add(key);
      key = parentOf.get(key);
    }
  }
  // Parents come before children: one pass adds required objects inside sent ones.
  for (const object of spec.objects) {
    if (object.required && sent.has(object.parent)) sent.add(object.key);
  }
  return sent;
}

/** Required here: required by the schema, in an object that will be sent. */
export function isRequired(field: FormField, sent: Set<string>): boolean {
  return field.required && sent.has(field.parent);
}

/** What's wrong with one field's value, or undefined. `required` defaults to the schema's. */
export function checkField(field: FormField, value: FieldValue | undefined, required: boolean = field.required): string | undefined {
  if (field.kind === "boolean") return undefined;
  const text = typeof value === "string" ? value : "";
  if (!text.trim()) {
    if (!required) return undefined;
    return field.kind === "choice" ? "Choose one." : "Fill this in.";
  }
  if (field.kind === "number" || field.kind === "integer") {
    const number = parseNumber(text);
    if (Number.isNaN(number)) return field.kind === "integer" ? "Enter a whole number, like 3." : "Enter a number, like 3.5.";
    if (field.kind === "integer" && !Number.isInteger(number)) return "Enter a whole number, like 3.";
    if (field.minimum !== undefined && number < field.minimum) return `At least ${withUnit(field.minimum, field.unit)}.`;
    if (field.maximum !== undefined && number > field.maximum) return `At most ${withUnit(field.maximum, field.unit)}.`;
  }
  if (field.kind === "choice" && !field.options.includes(text)) return "Choose one of the options.";
  return undefined;
}

export function checkAll(spec: LogFormSpec, values: FormValues): Record<string, string> {
  const errors: Record<string, string> = {};
  const sent = sentObjects(spec, values);
  for (const field of spec.fields) {
    const problem = checkField(field, values[field.key], isRequired(field, sent));
    if (problem) errors[field.key] = problem;
  }
  return errors;
}

function setPath(target: Record<string, unknown>, path: string[], value: unknown): void {
  let node = target;
  for (const segment of path.slice(0, -1)) {
    const next = node[segment];
    if (isSchema(next)) {
      node = next;
    } else {
      const created: Record<string, unknown> = {};
      node[segment] = created;
      node = created;
    }
  }
  const last = path.at(-1);
  if (last !== undefined) node[last] = value;
}

/** The `attributes` to send: typed values, empty optional fields left out. */
export function buildAttributes(spec: LogFormSpec, values: FormValues): Record<string, unknown> {
  const attributes: Record<string, unknown> = {};
  const sent = sentObjects(spec, values);
  for (const object of spec.objects) if (sent.has(object.key)) setPath(attributes, object.path, {});
  for (const field of spec.fields) {
    if (!sent.has(field.parent)) continue;
    const value = values[field.key];
    if (field.kind === "boolean") {
      setPath(attributes, field.path, value === true);
      continue;
    }
    const text = typeof value === "string" ? value.trim() : "";
    if (!text) continue;
    setPath(attributes, field.path, field.kind === "number" || field.kind === "integer" ? parseNumber(text) : text);
  }
  return attributes;
}

/**
 * activity-service caps one log's impact per metric (impact.py MAX_IMPACT_PER_LOG). Copied, not
 * shared: a unit test pins it, and docs/known-issues.md notes the drift risk.
 */
export const MAX_IMPACT_PER_LOG = 10_000;

/**
 * What one log adds, per metric, as activity-service computes it (impact.py compute_impact):
 * a fixed number, or `{per: <attribute>, amount}` times that attribute.
 */
export function estimateImpact(spec: Record<string, unknown> | null | undefined, attributes: Record<string, unknown>): Partial<Record<ImpactMetric, number>> {
  const impact: Partial<Record<ImpactMetric, number>> = {};
  if (!spec) return impact;
  for (const metric of IMPACT_METRICS) {
    const rule = spec[metric];
    let value = 0;
    if (typeof rule === "number") {
      value = rule;
    } else if (isSchema(rule) && typeof rule.per === "string") {
      const units = attributes[rule.per];
      const amount = typeof rule.amount === "number" ? rule.amount : 0;
      value = typeof units === "number" ? units * amount : 0;
    }
    value = Math.round(Math.min(Math.max(value, 0), MAX_IMPACT_PER_LOG) * 1000) / 1000;
    if (value > 0) impact[metric] = value;
  }
  return impact;
}
