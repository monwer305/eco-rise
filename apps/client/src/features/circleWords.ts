// What a circle's page says: what we did, from when, and why there's no number yet. A number the
// API leaves out is never shown or worked out here, and weeks are never compared. The API counts
// whole days, so 0 means nothing counted up to yesterday: never that nobody did anything.
import type { Schemas } from "@ecorise/api-client";
import { type Challenge, dayIn, daysAfter, nearDay, TIMES } from "./challengeWords";

export type CircleDetail = Schemas["CircleDetail"];
type Noun = Schemas["ActivityNoun"];

const DAY_MS = 86_400_000;
const LOGS: Noun = { one: "log", many: "logs" };

/** In full: people compare it with a goal that is exact. */
export const exact = (count: number) => Math.round(count).toLocaleString("en");
export const nounFor = (count: number, noun: Noun) => (count === 1 ? noun.one : noun.many);

/** The circle's calendar day. */
export const circleDay = (circle: CircleDetail) => circle.numbers.updated_on ?? dayIn(circle.time_zone);

export const weekday = (day: string) => new Intl.DateTimeFormat("en", { timeZone: "UTC", weekday: "long" }).format(Date.parse(day));

/** "Tuesday" when it can only be this one, else "Tuesday 1 December"; its words stay on one line. */
export function sinceDay(day: string, today: string): string {
  const ago = (Date.parse(today) - Date.parse(day)) / DAY_MS;
  return ago > -7 && ago < 7 ? weekday(day) : nearDay(day, today);
}

/** The circle's midnight, called only "midnight" when it's also the reader's. */
export function atMidnight(timeZone: string | undefined): string {
  const clock = (zone?: string) => new Intl.DateTimeFormat("en", { timeZone: zone, dateStyle: "short", timeStyle: "short" }).format(new Date());
  return clock(timeZone) === clock() ? "at midnight" : "at the circle's midnight";
}

export interface HeroWords {
  /** Null: words instead of a number. */
  count: number | null;
  /** Under the number, or in its place. */
  lead: string;
  detail?: string;
  /** Whether `detail` says when today's logs join: the page needn't say it again. */
  saysWhen?: boolean;
  /** The challenge whose meadow grows; null: only grass. Undefined: no meadow (this week's logs). */
  meadow?: { target: number; noun: Noun } | null;
}

function starting(circle: CircleDetail, first: string | null): HeroWords {
  const today = circleDay(circle);
  const counting = first !== null && first <= daysAfter(today, 1);
  // Someone who has just joined a circle that counts already waits for a first whole day of their own.
  const ours = circle.my_role === "owner" || dayIn(circle.time_zone, new Date(circle.created_at)) === today;
  const when = counting ? null : atMidnight(circle.time_zone);
  const lead = ours ? `Your circle ${when ? `starts counting ${when}` : "has started counting"}` : `Your numbers ${when ? `start ${when}` : "have started"}`;
  return { count: null, lead, detail: first ? `First numbers on ${weekday(first)}` : undefined, meadow: null };
}

function forChallenge({ logs, activity_noun: noun, counted_from: from, target, state }: Challenge, today: string, joins: string): HeroWords | null {
  if (logs === null) return null;
  const said = noun ?? TIMES;
  // "Each sprout is 5 times" says nothing.
  const meadow = { target, noun: noun ?? LOGS };
  const none = noun ? noun.many : "logs";
  if (logs > 0) return { count: logs, lead: `${nounFor(logs, said)} ${from ? `since you joined, from\u00A0${sinceDay(from, today)}` : "together"}`, meadow };
  const running = state === "running";
  if (from) {
    const seen = `You see them from ${sinceDay(from, today)}.`;
    return { count: null, lead: `No ${none} counted since you joined`, detail: running ? `${seen} ${joins}` : seen, saysWhen: running, meadow: null };
  }
  return running ? { count: null, lead: `No ${none} counted yet`, detail: joins, saysWhen: true, meadow: null } : null;
}

export function heroWords(circle: CircleDetail): HeroWords | null {
  const { numbers, challenge } = circle;
  if (numbers.state === "starting") return starting(circle, numbers.first_shown_on);
  if (numbers.state !== "shown") {
    return { count: null, lead: "Numbers are hidden for now", detail: "They need three people, or two who both agree.", meadow: null };
  }
  const today = circleDay(circle);
  const joins = `Today's logs join ${atMidnight(circle.time_zone)}.`;
  const done = challenge && forChallenge(challenge, today, joins);
  if (done) return done;
  const week = numbers.this_week;
  if (!week) return null;
  const from = week.counted_from ? `, from\u00A0${weekday(week.counted_from)}` : "";
  if (week.logs === 0) return { count: null, lead: `No logs counted yet this week${from}`, detail: joins, saysWhen: true };
  return { count: week.logs, lead: `${nounFor(week.logs, LOGS)} this week${from || " so far"}` };
}

/**
 * The weeks I can see, this one first: "This week so far", "Last week". Last week's 0 may be from
 * before the circle counted, and late logs can still join it: it's no number of what was done either.
 */
export function weekRows({ numbers }: CircleDetail): { label: string; logs: string }[] {
  const { this_week: now, last_week: last } = numbers;
  const row = (name: string, week: typeof now, whole: string, zero: string) =>
    week ? [{ label: week.counted_from ? `${name}, from ${weekday(week.counted_from)}` : whole, logs: week.logs === 0 ? zero : `${exact(week.logs)} ${nounFor(week.logs, LOGS)}` }] : [];
  return [...row("This week", now, "This week so far", "None counted yet"), ...row("Last week", last, "Last week", "None counted")];
}
