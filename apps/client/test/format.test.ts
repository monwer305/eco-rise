import { distanceNotDriven, formatCount, formatImpact, hasImpact, impactLines, metricDisplay, nothingYet, people, times } from "../src/format";

describe("formatting", () => {
  it("groups and compacts counts", () => {
    expect(formatCount(0)).toBe("0");
    expect(formatCount(1204)).toBe("1,204");
    expect(formatCount(12_345)).toBe("12.3K");
    expect(formatCount(4_500_000)).toBe("4.5M");
    expect(formatCount(Number.NaN)).toBe("0");
  });

  it("says people and times in words", () => {
    expect(people(1)).toBe("1 person");
    expect(people(214)).toBe("214 people");
    expect(times(1)).toBe("once");
    expect(times(3)).toBe("3 times");
  });

  it("shows impact in real units, metric or imperial", () => {
    expect(formatImpact("co2_kg", 12.34)).toBe("12.3 kg CO₂ saved");
    expect(formatImpact("co2_kg", 139.8)).toBe("140 kg CO₂ saved");
    expect(formatImpact("co2_kg", 3400)).toBe("3.4 t CO₂ saved");
    expect(formatImpact("co2_kg", 10, "imperial")).toBe("22 lb CO₂ saved");
    expect(formatImpact("water_l", 250)).toBe("250 L of water saved");
    expect(formatImpact("water_l", 378.5, "imperial")).toBe("100 gal of water saved");
    expect(formatImpact("waste_kg", 1.05)).toBe("1.1 kg of waste kept out");
    expect(formatImpact("trees", 1)).toBe("1 tree planted");
    expect(formatImpact("trees", 15)).toBe("15 trees planted");
  });

  it("counts trees as whole things", () => {
    expect(formatImpact("trees", 2.5)).toBe("2 trees planted");
    expect(formatImpact("trees", 1.9)).toBe("1 tree planted");
    // Fractions that add up to a whole one, a hair under it in floating point.
    expect(formatImpact("trees", 0.1 + 0.2 + 0.7)).toBe("1 tree planted");
    expect(formatImpact("trees", 12_600.4)).toBe("12.6K trees planted");
    expect(formatImpact("trees", Number.NaN)).toBe("0 trees planted");
    expect(metricDisplay("trees", 2.5).format(2.5)).toBe("2");
    expect(metricDisplay("trees", 1.4).unit).toBe("tree planted");
    expect(metricDisplay("trees", 2.5).unit).toBe("trees planted");
  });

  it("shows nothing for less than a whole tree, and other metrics from just above 0", () => {
    expect(hasImpact("trees", 0.9)).toBe(false);
    expect(hasImpact("trees", 1)).toBe(true);
    expect(hasImpact("co2_kg", 0.2)).toBe(true);
    for (const value of [0, -2, Number.NaN, Number.POSITIVE_INFINITY, undefined]) expect(hasImpact("trees", value)).toBe(false);
    expect(impactLines({ co2_kg: 2, trees: 0.6 })).toEqual(["2 kg CO₂ saved"]);
    expect(impactLines({ trees: 0.6 })).toEqual([]);
    expect(impactLines({ water_l: 5, trees: 3.7 })).toEqual(["5 L of water saved", "3 trees planted"]);
  });

  it("lists only known metrics with a total", () => {
    expect(impactLines({ co2_kg: 2, trees: 0, mystery: 4 })).toEqual(["2 kg CO₂ saved"]);
  });

  it("says 'nothing yet' without 'so far yet' for all time", () => {
    expect(nothingYet("Nothing logged", "today")).toBe("Nothing logged today yet");
    expect(nothingYet("Nothing logged", "all")).toBe("Nothing logged yet");
  });
});

describe("metric tiles", () => {
  it("fix the unit by the total, so a count-up doesn't switch units half way", () => {
    const tonnes = metricDisplay("co2_kg", 3400);
    expect(tonnes.unit).toBe("tonnes of CO₂ saved");
    expect(tonnes.format(3400)).toBe("3.4");
    expect(tonnes.format(500)).toBe("0.5");
    expect(metricDisplay("co2_kg", 12.5).format(12.5)).toBe("12.5");
    expect(metricDisplay("co2_kg", 10, "imperial").unit).toBe("lb of CO₂ saved");
    expect(metricDisplay("water_l", 144).unit).toBe("litres of water saved");
    expect(metricDisplay("water_l", 37.85, "imperial").format(37.85)).toBe("10");
    expect(metricDisplay("waste_kg", 6.9).unit).toBe("kg of waste kept out");
    expect(metricDisplay("trees", 1).unit).toBe("tree planted");
    expect(metricDisplay("trees", 58.5).unit).toBe("trees planted");
  });
});

describe("the one comparison", () => {
  it("says CO₂ as about a distance not driven, rounded, and nothing when it's under 1", () => {
    expect(distanceNotDriven(3400)).toBe("about 20,000 km not driven by car");
    expect(distanceNotDriven(603)).toBe("about 3,500 km not driven by car");
    expect(distanceNotDriven(1)).toBe("about 6 km not driven by car");
    expect(distanceNotDriven(0.1)).toBeNull();
    expect(distanceNotDriven(0)).toBeNull();
    expect(distanceNotDriven(603, "imperial")).toBe("about 2,200 miles not driven by car");
  });
});
