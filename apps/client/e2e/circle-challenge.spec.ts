// A circle's challenge, with the API served in place (fakeApi.ts).
import { expect, type Locator, type Page, test } from "@playwright/test";
import { check } from "./check";
import { circle, ok, page as pageOf, refused, serveApi } from "./fakeApi";

const mine = circle("The Okafor family", 6, { my_role: "owner" });
const base = `/v1/circles/${mine.id}`;
const noun = { one: "meat-free meal", many: "meat-free meals" };
const activity = (id: string, title: string, category: string, more: object = {}) => ({ id, title, category, description: null, is_active: true, noun: null, ...more });
const activities = [
  activity("a1", "Eat a meat-free meal", "FOOD", { noun, description: "Any meal without meat or fish." }),
  activity("a2", "Cycle instead of driving", "TRANSPORT", { noun: { one: "bike ride", many: "bike rides" } }),
  activity("a3", "W".repeat(60), "RECYCLING", { noun: { one: "w".repeat(40), many: "w".repeat(40) } }),
];
const detail = (state: string, challenge: object | null = null) => ok({ ...mine, numbers: { state }, challenge, previous_challenge: null });
const set = { id: "ch1", activity_id: "a1", activity_title: "Eat a meat-free meal", activity_noun: noun, target: 100, starts_on: "2026-12-26", ends_on: "2027-01-22" };
const as = (state: string) => ({ ...set, state, counted_from: null, logs: null, impact: null, reached: null });

/** Presses Tab until the control has the focus, as someone without a mouse gets there. */
async function tabTo(page: Page, target: Locator): Promise<void> {
  const focused = () => target.evaluate((node) => node === document.activeElement);
  for (let press = 0; press < 12 && !(await focused()); press += 1) await page.keyboard.press("Tab");
  await expect(target).toBeFocused();
}

test("the owner sets a challenge and calls it off, by keyboard", async ({ page }) => {
  test.setTimeout(120_000); // 11 screens checked in both themes: 30 s alone, over 60 s on a busy machine
  await page.clock.setFixedTime(new Date("2026-12-25T10:00:00Z"));
  const routes = await serveApi(page, {
    "GET /v1/circles": ok(pageOf([mine])),
    [`GET ${base}`]: detail("too_few_members"),
    [`GET ${base}/members`]: ok(pageOf([{ id: "m1", name: "Ada", role: "owner", is_me: true }])),
    "GET /v1/activities/": ok(pageOf(activities)),
    [`POST ${base}/challenges`]: refused(503, "activities_unavailable"),
    [`DELETE ${base}/challenges/ch1`]: { status: 204 },
  });
  await page.goto(`/circles/${mine.id}`);
  const opener = page.getByRole("button", { name: "New challenge" });
  await expect(opener).toBeVisible();
  await check(page, "circle-no-challenge");
  await opener.press("Enter");
  await expect(page).toHaveURL(`/circles/${mine.id}/challenge`);
  const form = page.getByTestId("challenge-new");
  await expect(form.getByRole("button", { name: /^Eat a meat-free meal/ })).toBeVisible();
  await expect(form.getByText(/^Numbers are resting\./)).toBeVisible();
  await check(page, "challenge-choose-resting");
  routes[`GET ${base}`] = detail("shown");
  await page.reload();
  await expect(form.getByText(/^Numbers are resting\./)).toHaveCount(0);
  await form.getByRole("button", { name: /^W+/ }).press("Enter");
  await form.getByLabel(/^How many/).fill("100000");
  await check(page, "challenge-long-words");
  await form.getByRole("button", { name: "Choose something else" }).press("Enter");
  await form.getByRole("button", { name: /^Eat a meat-free meal/ }).press("Enter");
  await form.getByRole("button", { name: "Set the challenge" }).press("Enter");
  await expect(form.getByLabel("For how many days?")).toBeFocused();
  await form.getByLabel("How many meat-free meals?").fill("");
  await form.getByRole("button", { name: "Set the challenge" }).press("Enter");
  await expect(form.getByLabel("How many meat-free meals?")).toBeFocused();
  await check(page, "challenge-wrong");
  await page.keyboard.type("100");
  await page.keyboard.press("Tab");
  await page.keyboard.type("28");
  await expect(form.getByText("Our goal: 100 meat-free meals")).toBeVisible();
  await expect(form.getByText("Starts at the circle's midnight and runs until Friday 22 January 2027.")).toBeVisible();
  await check(page, "challenge-ready");
  await form.getByRole("button", { name: "Set the challenge" }).press("Enter");
  await expect(form.getByText(/^We couldn't check the activity just now/)).toBeVisible();
  await check(page, "challenge-refused");
  routes[`POST ${base}/challenges`] = { status: 201, body: set };
  routes[`GET ${base}`] = detail("shown", as("upcoming"));
  await form.getByRole("button", { name: "Set the challenge" }).press("Enter");
  await expect(page).toHaveURL(`/circles/${mine.id}`);
  const card = page.getByTestId("challenge");
  await expect(card.getByText("Our goal: 100 meat-free meals")).toBeVisible();
  await expect(card.getByText(/^Starts at the circle's midnight, until\sFriday\s22\sJanuary$/)).toBeVisible();
  await check(page, "circle-challenge");
  await page.goto(`/circles/${mine.id}/challenge`);
  await expect(page.getByText("There's a challenge already")).toBeVisible();
  await check(page, "challenge-already");
  await page.getByRole("button", { name: "See the circle" }).press("Enter");
  await expect(page).toHaveURL(`/circles/${mine.id}`);
  await page.getByTestId("circle").getByRole("button", { name: "Back" }).focus();
  await tabTo(page, page.getByRole("button", { name: "6 people" }));
  await page.keyboard.press("Enter");
  const people = page.getByTestId("circle-people");
  await expect(people.getByRole("heading", { name: "Our challenge" })).toBeVisible();
  await expect(people.getByTestId("owner-challenge").getByText("Eat a meat-free meal")).toBeVisible();
  await check(page, "people-challenge");
  await people.getByRole("button", { name: "Back" }).focus();
  await tabTo(page, people.getByRole("button", { name: "Cancel the challenge" }));
  await page.keyboard.press("Enter");
  const sheet = page.getByTestId("cancel-challenge");
  await expect(sheet.getByRole("heading", { name: "Cancel this challenge?" })).toBeFocused();
  await check(page, "challenge-cancel");
  routes[`GET ${base}`] = detail("shown");
  await sheet.getByRole("button", { name: "Cancel the challenge" }).press("Enter");
  await expect(page.getByRole("button", { name: "Cancel the challenge" })).toHaveCount(0);
  await page.goBack();
  await expect(page.getByTestId("challenge-none")).toBeVisible();
  routes[`GET ${base}`] = detail("shown", as("finished"));
  await page.reload();
  await expect(card.getByText(/It ended on Friday\s22\sJanuary\.$/)).toBeVisible();
  await check(page, "circle-challenge-over");
});
