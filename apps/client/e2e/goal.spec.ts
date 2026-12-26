// The community goal on the real stack: an admin sets a goal for today and tomorrow (so a run
// crossing 00:00 UTC still finds it in progress); Together shows it; a log says it added to it;
// once reached, Together celebrates. Goals can't be deleted, so the goal is then parked on a
// random day in 1000-1999, as the black-box suite does (62_community_goal.yaml), and the run
// checks today is free again. A goal is public: the test runs only against a local stack. If the
// run is killed before its `finally`, a "Test goal: …" covers today and tomorrow, and a "Test
// walk for the goal …" activity and an e2e-goal-… person are left: park the goal with
// PATCH /v1/admin/community/goals/{id} (a day in the past) before anything else runs.
// One goal at a time, so one test (in the desktop project) drives a phone page and a desktop one.
// The screenshots of each state use a realistic goal (10 t, about 64%) served in place of the
// real one, and the error state a 503.
import AxeBuilder from "@axe-core/playwright";
import { devices, expect, request as apiRequest, test, type APIRequestContext, type Browser, type Page } from "@playwright/test";

const SHOTS = process.env.E2E_SCREENSHOTS;
const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8080";
const LOCAL_STACK = ["localhost", "127.0.0.1"].includes(new URL(API_URL).hostname);
const DAY_MS = 86_400_000;

async function api(token?: string): Promise<APIRequestContext> {
  return apiRequest.newContext({ baseURL: API_URL, extraHTTPHeaders: token ? { Authorization: `Bearer ${token}` } : {} });
}

async function logInApi(email: string, password: string): Promise<string> {
  const anonymous = await api();
  const login = await anonymous.post("/v1/auth/login", { data: { email, password } });
  expect(login.ok(), "log in").toBe(true);
  const { access_token: token } = (await login.json()) as { access_token: string };
  await anonymous.dispose();
  return token;
}

/** The goal on show, as anyone sees it. */
async function currentGoal(anonymous: APIRequestContext): Promise<{ id: string; state: string } | null> {
  const response = await anonymous.get("/v1/community/goal");
  expect(response.ok(), "read the goal").toBe(true);
  return ((await response.json()) as { goal: { id: string; state: string } | null }).goal;
}

/** A random day in 1000-1999, where later runs won't meet it. */
function pastDay(): string {
  return new Date(Date.UTC(1000, 0, 1) + Math.floor(Math.random() * 365_000) * 86_400_000).toISOString().slice(0, 10);
}

/** A UTC day `days` from now, as `YYYY-MM-DD`. */
function utcDay(days: number): string {
  return new Date(Date.now() + days * DAY_MS).toISOString().slice(0, 10);
}

/** Axe (WCAG 2 AA) once transitions settle, and (`shot`) a screenshot in light and dark. */
async function check(page: Page, device: string, name: string, shot = true) {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((animation) => animation.effect?.getComputedTiming().iterations !== Infinity)
        .map((animation) => animation.finished.catch(() => undefined)),
    ),
  );
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations.map((violation) => `${name}: ${violation.id}: ${violation.nodes.map((node) => node.html).join(" | ")}`)).toEqual([]);
  if (!SHOTS || !shot) return;
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${SHOTS}/${device}-${scheme}-${name}.png`, fullPage: true });
  }
  await page.emulateMedia({ colorScheme: null });
}

const FIXTURE = { id: "00000000-0000-4000-8000-000000000001", title: "Ten tonnes of CO₂ together", metric: "co2_kg", target: 10_000, progress_shown: true };

/** Together with the goal served as `goal` (the real response's headers, a fixture body), checked and kept. */
async function shotOf(page: Page, device: string, name: string, testId: string, goal: object | "error") {
  await page.route("**/v1/community/goal", async (route) => {
    const response = await route.fetch();
    if (goal === "error") await route.fulfill({ response, status: 503, json: { error: { code: "unavailable", message: "Service unavailable" } } });
    else await route.fulfill({ response, json: { goal: { ...FIXTURE, ...goal } } });
  });
  await page.goto("/");
  const card = page.getByTestId(testId);
  await expect(card).toBeVisible({ timeout: 30_000 });
  // The app scrolls inside its own view (a full-page shot doesn't): bring the card in.
  await card.scrollIntoViewIfNeeded();
  await check(page, device, name);
  await page.unroute("**/v1/community/goal");
}

async function openApp(browser: Browser, device: "phone" | "desktop", email: string, password: string): Promise<Page> {
  const baseURL = test.info().project.use.baseURL;
  const options = device === "phone" ? { ...devices["Pixel 7"], viewport: { width: 320, height: 640 } } : { ...devices["Desktop Chrome"] };
  const page = await (await browser.newContext({ ...options, baseURL })).newPage();
  await page.goto("/");
  await page.getByRole("button", { name: "I already have an account" }).click();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByTestId("together")).toBeVisible();
  return page;
}

test("a community goal: in progress on Together, what a log added, then reached", async ({ browser }) => {
  test.skip(test.info().project.name !== "desktop", "one goal at a time: the desktop project drives both pages");
  test.skip(!LOCAL_STACK, `A goal is public: this test only runs against a local stack, not ${API_URL}.`);
  test.setTimeout(180_000);
  const { BBT_ADMIN_EMAIL: adminEmail, BBT_ADMIN_PASSWORD: adminPassword } = process.env;
  if (!adminEmail || !adminPassword) throw new Error("Set BBT_ADMIN_EMAIL and BBT_ADMIN_PASSWORD (make app-e2e does).");
  const admin = await api(await logInApi(adminEmail, adminPassword));
  const anonymous = await api();
  const tag = Date.now().toString(36);
  const email = `e2e-goal-${tag}@example.org`;
  const password = "A long & happy password 3";
  let activityId: string | undefined;
  let goalId: string | undefined;
  let person: APIRequestContext | undefined;
  try {
    const walk = await admin.post("/v1/activities/", { data: { title: `Test walk for the goal ${tag}`, category: "TRANSPORT", points: 1, impact: { co2_kg: 2.1 } } });
    expect(walk.status(), "create the test activity").toBe(201);
    activityId = ((await walk.json()) as { id: string }).id;
    const today = ((await (await admin.get("/v1/community/impact?period=today")).json()) as { since: string }).since.slice(0, 10);
    const tomorrow = new Date(Date.parse(`${today}T00:00:00Z`) + DAY_MS).toISOString().slice(0, 10);
    const created = await admin.post("/v1/admin/community/goals", {
      data: { title: `Test goal: a tonne together ${tag}`, metric: "co2_kg", target: 1_000_000, starts_on: today, ends_on: tomorrow },
    });
    expect(created.status(), "set a goal for today (another goal may already cover it)").toBe(201);
    goalId = ((await created.json()) as { id: string }).id;
    expect((await anonymous.post("/v1/auth/register", { data: { email, password } })).ok(), "register").toBe(true);
    person = await api(await logInApi(email, password));

    const pages = { phone: await openApp(browser, "phone", email, password), desktop: await openApp(browser, "desktop", email, password) };
    for (const [device, page] of Object.entries(pages)) {
      const card = page.getByTestId("goal-in-progress");
      await expect(card.getByRole("heading", { name: `Test goal: a tonne together ${tag}` })).toBeVisible();
      // The bar needs three people (ADR 0016): there on a used stack, not yet on a fresh one.
      const bar = card.getByRole("progressbar", { name: `Progress towards Test goal: a tonne together ${tag}` });
      const words = card.getByText("The total shows once three people have added to it.");
      await expect(bar.or(words)).toBeVisible();
      if (await bar.isVisible()) await expect(bar).toHaveAttribute("aria-valuetext", / of 1,000 t CO₂$/);
      // Tomorrow is its last day (or today, once the run crosses midnight UTC).
      await expect(card.getByText(/^(of our 1,000 t goal|The total shows once three people have added to it\.) · (Ends tomorrow|Last day)$/)).toBeVisible();
      await check(page, device, "together-goal-live", false);

      // The same person logs on each page: the second time, "Your part today (2 times)".
      await page.goto(`/log/${activityId}`);
      await page.getByRole("button", { name: "Log it" }).click();
      await expect(page.getByTestId("together-moment").getByText(/^Your part( today \(2 times\))?: [\d.]+ kg CO₂ saved, added to our goal$/)).toBeVisible();
      await check(page, device, "logged-with-goal");
    }

    // Reached: a target everyone's day of CO₂ already passes (both logs at least).
    expect((await admin.patch(`/v1/admin/community/goals/${goalId}`, { data: { target: 1 } })).ok(), "lower the target").toBe(true);
    await expect.poll(async () => (await currentGoal(anonymous))?.state, { timeout: 45_000 }).toBe("reached");
    for (const [device, page] of Object.entries(pages)) {
      await page.goto("/");
      await expect(page.getByTestId("goal-reached").getByText(/^We did it: [\d.,]+ (kg|t) CO₂ together$/)).toBeVisible();
      await check(page, device, "together-goal-reached-live", false);
      // Each state as people will see it, from a realistic goal.
      await shotOf(page, device, "together-goal-in-progress", "goal-in-progress", { progress: 6_400, starts_on: utcDay(-19), ends_on: utcDay(11), state: "in_progress" });
      await shotOf(page, device, "together-goal-reached", "goal-reached", { progress: 10_400, starts_on: utcDay(-30), ends_on: utcDay(0), state: "reached" });
      await shotOf(page, device, "together-goal-ended", "goal-ended", { progress: 8_200, starts_on: utcDay(-32), ends_on: utcDay(-2), state: "ended" });
      await shotOf(page, device, "together-goal-error", "goal-error", "error");
    }
  } finally {
    if (goalId) {
      // Parked far in the past, three tries (a day an earlier run took is a 409), then checked.
      for (let tries = 0; tries < 3; tries += 1) {
        const day = pastDay();
        if ((await admin.patch(`/v1/admin/community/goals/${goalId}`, { data: { starts_on: day, ends_on: day } })).ok()) break;
      }
      expect((await currentGoal(anonymous))?.id, "the test goal no longer covers today").not.toBe(goalId);
    }
    if (person) await person.delete("/v1/users/me", { data: { password } });
    if (activityId) {
      // Logged, so it can't be deleted: renamed to sort last and retired, as the smoke test does.
      await admin.put(`/v1/activities/${activityId}`, { data: { title: `zz Test activity, retired ${activityId}` } });
      await admin.patch(`/v1/activities/${activityId}/activate?is_active=false`);
    }
    await admin.dispose();
    await anonymous.dispose();
  }
});
