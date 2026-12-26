// Numbers and impact in words people read: locale grouping, compact for big numbers, real
// units (kg / t CO₂, litres, trees), metric or imperial from the person's settings.
import type { Schemas } from "@ecorise/api-client";

export type Period = Schemas["Period"];
export type Units = Schemas["UserSettings"]["units"];

const LOCALE = "en";

/** 1,204 below ten thousand; 12.3k, 4.5M above. */
export function formatCount(value: number): string {
  if (!Number.isFinite(value)) return "0";
  if (Math.abs(value) < 10_000) return new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 }).format(Math.round(value));
  return new Intl.NumberFormat(LOCALE, { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

function formatAmount(value: number): string {
  if (Math.abs(value) >= 10_000) return new Intl.NumberFormat(LOCALE, { notation: "compact", maximumFractionDigits: 1 }).format(value);
  const digits = Math.abs(value) >= 100 ? 0 : 1;
  return new Intl.NumberFormat(LOCALE, { maximumFractionDigits: digits }).format(value);
}

/** The impact metrics the API sums (eco_common.enums.ImpactMetric), in display order. */
export const IMPACT_METRICS = ["co2_kg", "water_l", "waste_kg", "trees"] as const;
export type ImpactMetric = (typeof IMPACT_METRICS)[number];

const KG_PER_LB = 0.45359237;
const L_PER_GAL = 3.785411784;

/**
 * The amount a metric shows: trees are whole things, so 2.7 trees show as 2 (a hair under a
 * whole one, from adding up fractions, still counts as it); anything not finite shows as 0.
 */
export function shownAmount(metric: ImpactMetric, value: number): number {
  if (!Number.isFinite(value)) return 0;
  return metric === "trees" ? Math.floor(value + 1e-9) : value;
}

/** Whether a metric has anything to show: more than 0, and for trees at least one whole tree. */
export function hasImpact(metric: ImpactMetric, value: number | undefined): boolean {
  return shownAmount(metric, value ?? 0) > 0;
}

/** One metric's total, e.g. "139.8 kg CO₂ saved", "1.2 t CO₂ saved", "15 trees planted". */
export function formatImpact(metric: ImpactMetric, value: number, units: Units = "metric"): string {
  switch (metric) {
    case "co2_kg": {
      if (units === "imperial") return `${formatAmount(value / KG_PER_LB)} lb CO₂ saved`;
      if (Math.abs(value) >= 1000) return `${formatAmount(value / 1000)} t CO₂ saved`;
      return `${formatAmount(value)} kg CO₂ saved`;
    }
    case "water_l":
      if (units === "imperial") return `${formatAmount(value / L_PER_GAL)} gal of water saved`;
      return `${formatAmount(value)} L of water saved`;
    case "waste_kg":
      if (units === "imperial") return `${formatAmount(value / KG_PER_LB)} lb of waste kept out`;
      return `${formatAmount(value)} kg of waste kept out`;
    case "trees": {
      const whole = shownAmount("trees", value);
      return `${formatAmount(whole)} ${whole === 1 ? "tree" : "trees"} planted`;
    }
  }
}

/**
 * An amount for the community goal: the number, its unit ("t CO₂", "trees"), the unit alone
 * ("t", "tree": "our 10 t goal") and what was done ("saved", "planted"). The scale follows
 * formatImpact's rules for `reference` (the target, so "0.3 t" sits with "1,000 t"), unless the
 * amount would round to 0 there: then its own ("42 kg"). Something is never "0": "less than 0.1".
 */
export function goalAmount(metric: ImpactMetric, value: number, units: Units = "metric", reference = value): { amount: string; unit: string; short: string; done: string } {
  const something = Number.isFinite(value) && value > 0;
  const at = (divisor: number, unit: string, short: string, done = "saved") => {
    const amount = formatAmount(shownAmount(metric, value) / divisor);
    return { amount: something && amount === "0" ? `less than ${metric === "trees" ? "1" : "0.1"}` : amount, unit, short, done };
  };
  switch (metric) {
    case "co2_kg":
      if (units === "imperial") return at(KG_PER_LB, "lb CO₂", "lb");
      return Math.abs(reference) >= 1000 && !(something && formatAmount(value / 1000) === "0") ? at(1000, "t CO₂", "t") : at(1, "kg CO₂", "kg");
    case "water_l":
      return units === "imperial" ? at(L_PER_GAL, "gal of water", "gal") : at(1, "L of water", "L");
    case "waste_kg":
      return units === "imperial" ? at(KG_PER_LB, "lb of waste", "lb", "kept out") : at(1, "kg of waste", "kg", "kept out");
    case "trees":
      return at(1, shownAmount("trees", reference) === 1 || (something && value < 1 && shownAmount("trees", value) === 0) ? "tree" : "trees", "tree", "planted");
  }
}

/** The known metrics with something to show (hasImpact), in order. */
export function impactLines(impact: Partial<Record<string, number>>, units: Units = "metric"): string[] {
  return IMPACT_METRICS.filter((metric) => hasImpact(metric, impact[metric])).map((metric) => formatImpact(metric, impact[metric] ?? 0, units));
}

/** Amounts (logs, impact, the goal's progress) are shown once this many people are behind them; the server decides (ADR 0016). */
export const MIN_PEOPLE = 3;

/**
 * A shared impact, or null when the server says its amounts aren't shown: `logs` and `impact` are
 * then stand-ins, never to be shown, added up or compared. No flag (an older answer) means hidden.
 */
export function shownImpact(counters: { amounts_shown?: boolean; impact: Record<string, number> } | null | undefined): Record<string, number> | null {
  return counters?.amounts_shown === true ? counters.impact : null;
}

export function people(count: number): string {
  return count === 1 ? "1 person" : `${formatCount(count)} people`;
}

export function times(count: number): string {
  return count === 1 ? "once" : `${formatCount(count)} times`;
}

export const PERIOD_PHRASE: Record<Period, string> = {
  today: "today",
  week: "this week",
  month: "this month",
  all: "so far",
};

/** "Nothing logged today yet" / "Nothing logged yet" (all time has no phrase to add). */
export function nothingYet(start: string, period: Period): string {
  return period === "all" ? `${start} yet` : `${start} ${PERIOD_PHRASE[period]} yet`;
}

/** On the period switch: a quarter of a 320 px track each (the full name is PERIOD_LABEL). */
export const PERIOD_SHORT: Record<Period, string> = {
  today: "Today",
  week: "Week",
  month: "Month",
  all: "All time",
};

export const PERIOD_LABEL: Record<Period, string> = {
  today: "Today",
  week: "This week",
  month: "This month",
  all: "All time",
};

/**
 * A metric as a tile: how to show a number on its way to `total` (the scale is fixed by the
 * total, so a count-up from 0 to 1.2 t doesn't switch units half way) and the words under it.
 */
export function metricDisplay(metric: ImpactMetric, total: number, units: Units = "metric"): { format: (value: number) => string; unit: string } {
  const amount = (divisor: number) => (value: number) => formatAmount(value / divisor);
  switch (metric) {
    case "co2_kg":
      if (units === "imperial") return { format: amount(KG_PER_LB), unit: "lb of CO₂ saved" };
      if (Math.abs(total) >= 1000) return { format: amount(1000), unit: "tonnes of CO₂ saved" };
      return { format: amount(1), unit: "kg of CO₂ saved" };
    case "water_l":
      if (units === "imperial") return { format: amount(L_PER_GAL), unit: "gallons of water saved" };
      return { format: amount(1), unit: "litres of water saved" };
    case "waste_kg":
      if (units === "imperial") return { format: amount(KG_PER_LB), unit: "lb of waste kept out" };
      return { format: amount(1), unit: "kg of waste kept out" };
    case "trees":
      return { format: (value) => formatAmount(shownAmount("trees", value)), unit: shownAmount("trees", total) === 1 ? "tree planted" : "trees planted" };
  }
}

/**
 * The one comparison we make: CO₂ saved as distance not driven by an average car, at
 * 0.17 kg CO₂e per km (UK Government greenhouse gas conversion factors, DESNZ/Defra: "average
 * car", unknown fuel). An estimate for a sense of size; always worded "about".
 */
export const CAR_KG_CO2_PER_KM = 0.17;
const KM_PER_MILE = 1.609344;

/** "about 3,550 km not driven by car", or null when it would round to nothing. */
export function distanceNotDriven(co2Kg: number, units: Units = "metric"): string | null {
  const km = co2Kg / CAR_KG_CO2_PER_KM;
  const distance = units === "imperial" ? km / KM_PER_MILE : km;
  if (!Number.isFinite(distance) || distance < 1) return null;
  // Round to two significant figures: the factor is an average, not a measurement.
  const rounded = distance < 10 ? Math.round(distance) : Number(distance.toPrecision(2));
  const unit = units === "imperial" ? (rounded === 1 ? "mile" : "miles") : "km";
  // Whole digits ("20,000"), not compact ("20K"): two significant figures already keep it short.
  return `about ${new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 }).format(rounded)} ${unit} not driven by car`;
}
