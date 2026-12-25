// The age sent with a queued log (ADR 0013): whole seconds, or left out when the server would
// refuse it.
import { doneSecondsAgo, MAX_DONE_SECONDS_AGO } from "../src/offline/doneAgo";

const queuedAt = "2026-12-01T10:00:00.000Z";
const after = (ms: number) => new Date(Date.parse(queuedAt) + ms);

describe("doneSecondsAgo", () => {
  it.each([
    ["the same moment", 0, 0],
    ["under a second", 999, 0],
    ["a fraction, floored", 90_999, 90],
    ["exactly 35 days", 35 * 24 * 60 * 60 * 1000, MAX_DONE_SECONDS_AGO],
  ])("%s", (_name, ms, expected) => {
    expect(doneSecondsAgo(queuedAt, after(ms))).toStrictEqual({ done_seconds_ago: expected });
  });

  it.each([
    ["one second over 35 days", queuedAt, after((MAX_DONE_SECONDS_AGO + 1) * 1000)],
    ["a clock moved back", queuedAt, after(-60_000)],
    ["a clock moved back by a millisecond", queuedAt, after(-1)],
    ["a date that doesn't parse", "yesterday", after(0)],
    ["an empty date", "", after(0)],
  ])("is left out for %s", (_name, from, now) => {
    expect(doneSecondsAgo(from, now)).toStrictEqual({});
  });
});
