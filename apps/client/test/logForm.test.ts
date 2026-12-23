import { buildAttributes, checkAll, checkField, estimateImpact, formFromSchema, initialValues, parseNumber } from "../src/features/logForm";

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
  const spec = formFromSchema(schema);
  const field = (key: string) => {
    const found = spec.fields.find((candidate) => candidate.key === key);
    if (!found) throw new Error(`no field ${key}`);
    return found;
  };

  it("makes one field per supported type, with labels, units, ranges and defaults", () => {
    expect(spec.fields.map((item) => [item.key, item.kind, item.required])).toEqual([
      ["distance_km", "number", true],
      ["passengers", "integer", false],
      ["mode", "choice", true],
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
    expect(formFromSchema(null)).toEqual({ fields: [], requiredObjects: [], unsupported: [] });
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
    expect(Object.keys(checkAll(spec, initialValues(spec)))).toEqual(["distance_km", "mode", "trip.from"]);
  });

  it("sends typed values and leaves out empty optional ones", () => {
    const values = { ...initialValues(spec), distance_km: "3,5", mode: "bike", passengers: "", "trip.from": "Home", rained: true };
    expect(buildAttributes(spec, values)).toEqual({ distance_km: 3.5, mode: "bike", rained: true, trip: { from: "Home" } });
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
});
