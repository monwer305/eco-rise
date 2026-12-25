// A circle's challenge in words: what is counted, and when it runs. Without numbers of what was
// done: those are the circle screen's.
import type { Schemas } from "@ecorise/api-client";

export type Challenge = Schemas["CircleChallenge"];
type Noun = Schemas["ActivityNoun"] | null | undefined;

const DAY_MS = 86_400_000;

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

/** On a circle's page, seen on `today`: its words stay on one line, and half a year either way needs no year. */
export const nearDay = (day: string, today: string) => dayWords(day, Math.abs(Date.parse(day) - Date.parse(today)) > 183 * DAY_MS).replace(/ /g, "\u00A0");

export const isOver = (challenge: Challenge) => challenge.state === "closing" || challenge.state === "finished";

export function whenWords(challenge: Challenge): string {
  const last = dayWords(challenge.ends_on);
  if (isOver(challenge)) return `It ended on ${last}.`;
  if (challenge.state === "running") return `It runs until ${last}.`;
  // "Tomorrow" is the reader's: the circle's day may be a different one where they are.
  const tomorrow = challenge.starts_on === daysAfter(dayIn(), 1);
  return `It starts ${tomorrow ? "tomorrow" : `on ${dayWords(challenge.starts_on)}`} and runs until ${last}.`;
}
