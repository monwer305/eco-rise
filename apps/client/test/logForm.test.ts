import { readFileSync } from "fs";
import { join } from "path";
import {
  buildAttributes,
  checkAll,
  checkField,
  estimateImpact,
  formFromSchema,
  initialValues,
  isRequired,
  MAX_IMPACT_PER_LOG,
  parseNumber,
  sentObjects,
} from "../src/features/logForm";
import { labelOf } from "../src/features/LogFields";

const schema = {
  type: "object",
  properties: {
    distance_km: { type: "number", minimum: 0.1, maximum: 500, description: "One way is fine." },
    passengers: { type: "integer", minimum: 0, maximum: 8, default: 1 },
    mode: { type: "string", enum: ["bike", "e_bike", "walk"], title: "How you went" },
    where: { type: "string" },
    rained: { type: "boolean" },
    trip: { type: "object", properties: { from: { type: "string" } }, required: ["from"] },
    photos: { type: "array" },
  },
  required: ["distance_km", "mode"],
};

describe("forms from an activity's schema", () => {
  it("names a field's unit once, even when the catalogue's title already has it", () => {
    const titled = formFromSchema({ type: "object", properties: { distance_km: { type: "number", title: "Distance (km)" } }, required: ["distance_km"] });
    const plain = formFromSchema({ type: "object", properties: { distance_km: { type: "number" } } });
    const [first] = titled.fields;
    const [second] = plain.fields;
    if (!first || !second) throw new Error("expected a field");
    expect(labelOf(first, true)).toBe("Distance (km)");
    expect(labelOf(second, false)).toBe("Distance (km) (optional)");
  });

  const spec = formFromSchema(schema);
  const field = (key: string) => {
    const found = spec.fields.find((candidate) => candidate.key === key);
    if (!found) throw new Error(`no field ${key}`);
    return found;
  };

  it("makes one field per supported type, with labels, units, ranges and defaults", () => {
    // Required first (JSONB doesn't keep the schema's key order), then the rest as received.
    // trip.from is required by its object, but trip itself is optional.
    expect(spec.fields.map((item) => [item.key, item.kind, item.required])).toEqual([
      ["distance_km", "number", true],
      ["mode", "choice", true],
      ["passengers", "integer", false],
      ["where", "text", false],
      ["rained", "boolean", false],
      ["trip.from", "text", true],
    ]);
    expect(field("distance_km")).toMatchObject({ label: "Distance", unit: "km", minimum: 0.1, maximum: 500, hint: "One way is fine." });
    expect(field("mode")).toMatchObject({ label: "How you went", options: ["bike", "e_bike", "walk"] });
    expect(field("trip.from").label).toBe("Trip: From");
    expect(initialValues(spec)).toMatchObject({ passengers: "1", rained: false, distance_km: "" });
    // An optional array is left out; nothing blocks logging.
    expect(spec.unsupported).toEqual([]);
  });

  it("can't log a required field the app can't fill in, nor a non-object schema", () => {
    expect(formFromSchema({ type: "object", properties: { tags: { type: "array" } }, required: ["tags"] }).unsupported).toEqual(["Tags"]);
    expect(formFromSchema({ type: "string" }).unsupported).toEqual(["details"]);
    expect(formFromSchema(null)).toEqual({ fields: [], objects: [], unsupported: [] });
  });

  it("checks values as activity-service does", () => {
    expect(checkField(field("distance_km"), "")).toBe("Fill this in.");
    expect(checkField(field("distance_km"), "abc")).toBe("Enter a number, like 3.5.");
    expect(checkField(field("distance_km"), "0")).toBe("At least 0.1 km.");
    expect(checkField(field("distance_km"), "501")).toBe("At most 500 km.");
    expect(checkField(field("distance_km"), "3,5")).toBeUndefined();
    expect(checkField(field("passengers"), "1.5")).toBe("Enter a whole number, like 3.");
    expect(checkField(field("passengers"), "")).toBeUndefined();
    expect(checkField(field("mode"), "")).toBe("Choose one.");
    expect(checkField(field("mode"), "car")).toBe("Choose one of the options.");
    expect(checkField(field("rained"), false)).toBeUndefined();
    // trip is optional and empty: its required field isn't asked for.
    expect(Object.keys(checkAll(spec, initialValues(spec)))).toEqual(["distance_km", "mode"]);
  });

  it("sends typed values and leaves out empty optional ones", () => {
    const values = { ...initialValues(spec), distance_km: "3,5", mode: "bike", passengers: "", "trip.from": "Home", rained: true };
    expect(buildAttributes(spec, values)).toEqual({ distance_km: 3.5, mode: "bike", rained: true, trip: { from: "Home" } });
  });

  it("follows x-order when the activity sets one", () => {
    const ordered = formFromSchema({
      type: "object",
      "x-order": ["b", "a"],
      properties: { a: { type: "string" }, c: { type: "string" }, b: { type: "string" } },
      required: ["c"],
    });
    expect(ordered.fields.map((item) => item.key)).toEqual(["b", "a", "c"]);
  });

  it("a required field of an optional object is required only once the object is filled in", () => {
    const nested = formFromSchema({
      type: "object",
      properties: {
        trip: { type: "object", properties: { from: { type: "string" }, to: { type: "string" }, shared: { type: "boolean" } }, required: ["from"] },
      },
    });
    const from = nested.fields.find((item) => item.key === "trip.from");
    if (!from) throw new Error("no trip.from");
    const empty = initialValues(nested);
    expect(isRequired(from, sentObjects(nested, empty))).toBe(false);
    expect(checkAll(nested, empty)).toEqual({});
    // Nothing filled in: the optional object isn't sent at all (an unticked box doesn't count).
    expect(buildAttributes(nested, empty)).toEqual({});
    const started = { ...empty, "trip.to": "Work" };
    expect(isRequired(from, sentObjects(nested, started))).toBe(true);
    expect(checkAll(nested, started)).toEqual({ "trip.from": "Fill this in." });
    expect(buildAttributes(nested, { ...started, "trip.from": "Home" })).toEqual({ trip: { from: "Home", to: "Work", shared: false } });
  });

  it("reads decimal commas and refuses anything else", () => {
    expect(parseNumber("3,5")).toBe(3.5);
    expect(parseNumber(" 1 200,5 ")).toBe(1200.5);
    expect(parseNumber("1,200.5")).toBe(1200.5);
    expect(parseNumber("1e3")).toBeNaN();
    expect(parseNumber("")).toBeNaN();
  });

  it("estimates impact like the server: fixed, per attribute, clamped and rounded", () => {
    expect(estimateImpact({ co2_kg: { per: "distance_km", amount: 0.21 }, trees: 1 }, { distance_km: 10 })).toEqual({ co2_kg: 2.1, trees: 1 });
    expect(estimateImpact({ co2_kg: { per: "distance_km", amount: 0.21 } }, {})).toEqual({});
    expect(estimateImpact({ water_l: 1e9, waste_kg: -2 }, {})).toEqual({ water_l: 10000 });
    expect(estimateImpact(null, {})).toEqual({});
  });

  it("caps a log's impact like activity-service (the same number as impact.py)", () => {
    // Copied, not shared (docs/known-issues.md): this fails if the server's cap changes.
    const impactPy = readFileSync(join(__dirname, "../../../services/activity-service/app/services/impact.py"), "utf8");
    const match = /^MAX_IMPACT_PER_LOG = ([\d_.]+)/m.exec(impactPy);
    expect(Number(match?.[1]?.replace(/_/g, ""))).toBe(MAX_IMPACT_PER_LOG);
  });
});
