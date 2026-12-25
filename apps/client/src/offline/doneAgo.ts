// How long ago a log was done, sent as `done_seconds_ago` (ADR 0013). An age, not a time, so a
// phone's wrong clock doesn't matter and `queuedAt` itself never leaves the phone.

/** The most the server takes: 35 days (the longest challenge plus 48 h). */
export const MAX_DONE_SECONDS_AGO = 3_024_000;

/**
 * Whole seconds from `queuedAt` to `now`, as the body field; call it again for every send. Left
 * out (never null or clamped) when the age can't be right (the phone's clock was moved, a
 * damaged date) or is over the limit: the server would refuse the whole log with a 422.
 */
export function doneSecondsAgo(queuedAt: string, now: Date): { done_seconds_ago?: number } {
  const elapsedMs = now.getTime() - Date.parse(queuedAt);
  const seconds = Math.floor(elapsedMs / 1000);
  // Written so that NaN (an unparsable date) fails it too.
  if (!(seconds >= 0 && seconds <= MAX_DONE_SECONDS_AGO)) return {};
  return { done_seconds_ago: seconds };
}
