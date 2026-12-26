// A circle's challenge in words: what is counted, when it runs, and how it's going.
import type { Schemas } from "@ecorise/api-client";
import { daysLeftWords } from "./CommunityGoal";

export type Challenge = Schemas["CircleChallenge"];
type Noun = Schemas["ActivityNoun"] | null | undefined;

const DAY_MS = 86_400_000;
/** For an activity without a noun of its own. */
export const TIMES = { one: "time", many: "times" };

/** "100 bike rides", "1 bike ride"; without a noun "100 times", "once". Digits in full: a goal is exact. */
export function counted(count: number, noun: Noun): string {
  if (!noun) return count === 1 ? "once" : `${count.toLocaleString("en")} times`;
  return `${count.toLocaleString("en")} ${count === 1 ? noun.one : noun.many}`;
}

/** The calendar day it is now, as "2026-12-25": in `timeZone`, or on this device. */
export function dayIn(timeZone?: string, at = new Date()): string {
  const parts = new Intl.DateTimeFormat("en", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(at);
  const part = (type: string) => parts.find((one) => one.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}

export function daysAfter(day: string, days: number): string {
  return new Date(Date.parse(day) + days * DAY_MS).toISOString().slice(0, 10);
}

/** "Friday 22 January", with the year when it isn't this one. A date, so no time zone moves it. */
export function dayWords(day: string, withYear = day.slice(0, 4) !== dayIn().slice(0, 4)): string {
  const year = withYear ? "numeric" : undefined;
  // Engines disagree on a comma after the weekday.
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "long", day: "numeric", month: "long", year }).format(Date.parse(day)).replace(",", "");
}

export const isOver = (challenge: Challenge) => challenge.state === "closing" || challenge.state === "finished";

export function whenWords(challenge: Challenge): string {
  const last = dayWords(challenge.ends_on);
  if (isOver(challenge)) return `It ended on ${last}.`;
  if (challenge.state === "running") return `It runs until ${last}.`;
  // "Tomorrow" is the reader's: the circle's day may be a different one where they are.
  const tomorrow = challenge.starts_on === daysAfter(dayIn(), 1);
  return `It starts ${tomorrow ? "tomorrow" : `on ${dayWords(challenge.starts_on)}`} and runs until ${last}.`;
}

/** On a circle's page, seen on `today`: its words stay on one line, and half a year either way needs no year. */
export const nearDay = (day: string, today: string) => dayWords(day, Math.abs(Date.parse(day) - Date.parse(today)) > 183 * DAY_MS).replace(/ /g, "\u00A0");

const THANKS = "Thank you, everyone who joined in.";

export interface ChallengeWords {
  /** The bar, 0 to 1, with its value in words; null: none. */
  bar: { value: number; text: string } | null;
  /** What we did, or our goal. */
  lead: string;
  /** Whether `lead` is what we did: shown larger. */
  done: boolean;
  detail?: string;
}

/**
 * What a challenge's card says on the circle's day `today`; `midnight` as the reader knows it.
 * Someone who joined late sees only their part of the count, so it's never set against the goal.
 */
export function challengeWords({ activity_noun: noun, ...challenge }: Challenge, today: string, midnight: string): ChallengeWords {
  const { target, logs, reached, counted_from: from, state } = challenge;
  // "1 of 1 time", not "1 of once".
  const goal = counted(target, noun ?? TIMES);
  const last = nearDay(challenge.ends_on, today);
  if (state === "upcoming") {
    const starts = challenge.starts_on === daysAfter(today, 1) ? midnight : `on ${nearDay(challenge.starts_on, today)}`;
    return { bar: null, lead: `Our goal: ${goal}`, done: false, detail: `Starts ${starts}, until ${last}` };
  }
  const all = logs !== null && !from ? logs : null;
  const bar = all ? { value: all / target, text: `${all.toLocaleString("en")} of ${goal}` } : null;
  if (state === "running") {
    if (!bar || all === null) return { bar: null, lead: `Our goal is ${goal}, until ${last}`, done: false };
    const left = daysLeftWords(challenge.starts_on, challenge.ends_on, new Date(`${today}T12:00:00Z`));
    return { bar, lead: reached ? `We did it: ${counted(all, noun)}` : bar.text, done: true, detail: `Until ${last}${left ? ` · ${left}` : ""}` };
  }
  const detail = `It ended on ${last}.${state === "closing" ? " Late logs still count for a few days." : ""}`;
  if (reached) return { bar, lead: all ? `We did it: ${counted(all, noun)}` : `We reached our goal of ${goal}`, done: true, detail: `${THANKS} ${detail}` };
  if (!all) return { bar: null, lead: `This challenge has ended. ${THANKS}`, done: false, detail };
  return { bar: null, lead: `Together we did ${noun ? counted(all, noun) : `it ${counted(all, noun)}`}. ${THANKS}`, done: false, detail };
}
