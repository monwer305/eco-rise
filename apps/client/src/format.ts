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
      const rounded = Math.round(value * 10) / 10;
      return `${formatAmount(rounded)} ${rounded === 1 ? "tree" : "trees"} planted`;
    }
  }
}

/** The known metrics with a positive total, in order. */
export function impactLines(impact: Partial<Record<string, number>>, units: Units = "metric"): string[] {
  return IMPACT_METRICS.filter((metric) => (impact[metric] ?? 0) > 0).map((metric) => formatImpact(metric, impact[metric] ?? 0, units));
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

export const PERIOD_LABEL: Record<Period, string> = {
  today: "Today",
  week: "This week",
  month: "This month",
  all: "All time",
};
