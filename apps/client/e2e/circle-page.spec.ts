// A circle's page in its main states, with the API served in place (fakeApi.ts).
import { expect, test } from "@playwright/test";
import { check } from "./check";
import { circle, ok, page as pageOf, refused, serveApi } from "./fakeApi";

const week = (logs: number, counted_from: string | null = null) => ({ starts_on: "2026-12-21", ends_on: "2026-12-27", counted_from, logs });
const none = { first_shown_on: null, updated_on: null, this_week: null, last_week: null };
const shown = { ...none, state: "shown", updated_on: "2026-12-25", this_week: week(14), last_week: week(31) };
const rides = {
  ...{ id: "ch1", activity_id: "a1", activity_title: "Cycle instead of driving", activity_noun: { one: "bike ride", many: "bike rides" }, target: 100 },
  ...{ starts_on: "2026-12-14", ends_on: "2027-01-03", state: "running", counted_from: null, logs: 38, impact: {}, reached: false },
};
const mine = circle("The Okafor family", 6, { my_role: "owner", time_zone: "UTC" });
const cycling = { id: "a1", title: "Cycle instead of driving", category: "TRANSPORT", description: null, is_active: true, noun: rides.activity_noun };
const base = `/v1/circles/${mine.id}`;

test("a circle, by keyboard: what we did, its challenge, log one more, and who is here", async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-12-25T10:00:00Z"));
  const routes = await serveApi(page, {
    "GET /v1/circles": ok(pageOf([mine])),
    [`GET ${base}`]: ok({ ...mine, numbers: shown, challenge: rides }),
    "GET /v1/activities/": ok(pageOf([cycling])),
    [`GET ${base}/members`]: ok(pageOf([])),
  });
  await page.goto(`/circles/${mine.id}`);
  const screen = page.getByTestId("circle");
  await expect(screen.getByRole("img", { name: "38 bike rides together" })).toBeVisible();
  await expect(screen.getByRole("img", { name: "38 bike rides so far, shown as a meadow. Each sprout is 5 bike rides." })).toBeVisible();
  await expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuetext", "38 of 100 bike rides");
  await check(page, "circle");
  await screen.getByRole("button", { name: "Back" }).focus();
  for (const name of ["Log it", "6 people", "Invite"]) {
    await page.keyboard.press("Tab");
    await expect(screen.getByRole("button", { name })).toBeFocused();
  }
  await screen.getByRole("button", { name: "Log it" }).press("Enter");
  await expect(page).toHaveURL("/log/a1");
  await page.goBack();
  await screen.getByRole("button", { name: "6 people" }).press("Enter");
  await expect(page).toHaveURL(`/circles/${mine.id}/people`);
  await page.goBack();
  routes[`GET ${base}`] = refused(503, "unavailable");
  await page.reload();
  await expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled({ timeout: 15_000 });
  await check(page, "circle-error");
});

const states: [string, object][] = [
  ["starting", { numbers: { ...none, state: "starting", first_shown_on: "2026-12-27" }, challenge: { ...rides, state: "upcoming", starts_on: "2026-12-26", logs: null, reached: null } }],
  ["joined-late", { my_role: "member", numbers: { ...shown, this_week: week(11, "2026-12-22"), last_week: null }, challenge: { ...rides, counted_from: "2026-12-22", logs: 6, reached: null } }],
  ["long", { name: "W".repeat(40), member_count: 50, numbers: shown, challenge: { ...rides, activity_title: "W".repeat(60), activity_noun: { one: "w".repeat(40), many: "w".repeat(40) }, target: 100_000, logs: 99_999 } }],
  ["hidden-alone", { member_count: 1, numbers: { ...none, state: "too_few_members" }, challenge: null }],
];
for (const [name, change] of states) {
  test(`a circle, ${name}`, async ({ page }) => {
    await page.clock.setFixedTime(new Date("2026-12-25T10:00:00Z"));
    await serveApi(page, { "GET /v1/circles": ok(pageOf([mine])), [`GET ${base}`]: ok({ ...mine, ...change }), "GET /v1/activities/": ok(pageOf([cycling])) });
    await page.goto(`/circles/${mine.id}`);
    await expect(page.getByTestId(/^circle-(number|words)$/)).toBeVisible();
    await check(page, `circle-${name}`);
  });
}
