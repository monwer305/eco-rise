// What a circle's page says in every state of the numbers and the challenge.
import { dayIn, daysAfter } from "../src/features/challengeWords";
import { atMidnight, type CircleDetail, heroWords, sinceDay, weekday, weekRows } from "../src/features/circleWords";
import { circle, none, shown, TODAY, week } from "./circleSample";

it.each([
  ["one ride", { logs: 1 }, 1, "bike ride together"],
  ["no noun", { activity_noun: null }, 38, "times together"],
  ["joined late", { counted_from: "2026-12-22" }, 38, "bike rides since you joined, from\u00A0Tuesday"],
  ["joined long ago", { counted_from: "2026-12-01" }, 38, "bike rides since you joined, from\u00A0Tuesday\u00A01\u00A0December"],
  ["over", { state: "finished" as const, logs: 100_004 }, 100_004, "bike rides together"],
  ["nothing yet", { logs: 0 }, null, "No bike rides counted yet"],
  ["nothing since joining", { logs: 0, counted_from: "2026-12-22" }, null, "No bike rides counted since you joined"],
  ["over without any", { state: "closing" as const, logs: 0 }, 14, "logs this week so far"],
  ["not started", { state: "upcoming" as const, logs: null }, 14, "logs this week so far"],
])("with a challenge: %s", (_name, change, count, lead) => {
  expect(heroWords(circle({}, change))).toMatchObject({ count, lead });
});

it("shows this week without a challenge, and never makes a number up", () => {
  const at = (this_week: CircleDetail["numbers"]["this_week"]) => heroWords(circle({ numbers: { ...shown, this_week } }, null));
  expect(at(week(1, "2026-12-22"))).toEqual({ count: 1, lead: "log this week, from\u00A0Tuesday" });
  expect(at(week(0))).toEqual({ count: null, lead: "No logs counted yet this week", detail: `Today's logs join ${atMidnight("UTC")}.`, saysWhen: true });
  expect(at(null)).toBeNull();
});

describe("on a first day, when today's logs aren't counted yet", () => {
  const joins = `Today's logs join ${atMidnight("UTC")}.`;
  it("never says of a challenge that nobody did it", () => {
    const first = { starts_on: TODAY, logs: 0 };
    expect(heroWords(circle({}, first))).toEqual({ count: null, lead: "No bike rides counted yet", detail: joins, saysWhen: true, meadow: null });
    expect(heroWords(circle({}, { ...first, activity_noun: null }))?.lead).toBe("No logs counted yet");
    expect(heroWords(circle({}, { logs: 0, counted_from: TODAY }))?.detail).toBe(`You see them from Friday. ${joins}`);
    // Today's don't join one that is over.
    expect(heroWords(circle({}, { logs: 0, counted_from: TODAY, state: "closing" }))).toMatchObject({ detail: "You see them from Friday.", saysWhen: false });
  });
  it("nor of a week, this one or the last", () => {
    const monday = { ...shown, updated_on: "2026-12-21", this_week: week(0), last_week: { ...week(0), starts_on: "2026-12-14", ends_on: "2026-12-20" } };
    expect(weekRows(circle({ numbers: monday }))).toEqual([
      { label: "This week so far", logs: "None counted yet" },
      { label: "Last week", logs: "None counted" },
    ]);
    expect(heroWords(circle({ numbers: { ...shown, this_week: week(0, "2026-12-25") } }, null))?.lead).toBe("No logs counted yet this week, from\u00A0Friday");
  });
});

describe("while counting starts", () => {
  const today = dayIn("UTC");
  const starting = (first: string, change: Partial<CircleDetail> = {}) => heroWords(circle({ numbers: { ...none, state: "starting", first_shown_on: first }, ...change }));
  it("says when, for an owner, someone new to it, and once it has begun", () => {
    const first = daysAfter(today, 2);
    const at = atMidnight("UTC");
    expect(starting(first)).toEqual({ count: null, lead: `Your circle starts counting ${at}`, detail: `First numbers on ${weekday(first)}`, meadow: null });
    expect(starting(first, { my_role: "member" })?.lead).toBe(`Your numbers start ${at}`);
    expect(starting(first, { my_role: "member", created_at: new Date().toISOString() })?.lead).toBe(`Your circle starts counting ${at}`);
    expect(starting(daysAfter(today, 1))?.lead).toBe("Your circle has started counting");
  });
  it("names the circle's midnight when it isn't mine", () => {
    const mine = Intl.DateTimeFormat().resolvedOptions().timeZone;
    expect(atMidnight(mine)).toBe("at midnight");
    expect(atMidnight(new Date().getTimezoneOffset() === -840 ? "UTC" : "Pacific/Kiritimati")).toBe("at the circle's midnight");
  });
});

it("names a day by its weekday only while that can't be another", () => {
  expect(sinceDay("2026-12-19", TODAY)).toBe("Saturday");
  expect(sinceDay("2026-12-18", TODAY)).toBe("Friday\u00A018\u00A0December");
});
