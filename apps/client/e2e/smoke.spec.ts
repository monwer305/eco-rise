// The way in and out, on the real stack: sign up, onboarding (privacy, then favourites),
// Together, log an activity and see the moment, my impact in Me, delete the account; a cheer
// from one person seen in another's cheers, and a setting that stays saved; an emailed reset
// link; the gateway unreachable on load. Served with the production security headers
// (e2e/serve.mjs). Checks every screen with axe (WCAG 2 AA), keeps a screenshot of each.
//
// The catalogue may be empty (CI's fresh stack) or full (a used one, e.g. after `make seed`):
// each run adds its own activity with the admin login (BBT_ADMIN_EMAIL / BBT_ADMIN_PASSWORD, as
// the black-box suites do) and removes it afterwards, also when a test failed: deleted, or,
// once it has been logged, renamed to sort last and retired. People made by a test are deleted
// in a `finally`. With E2E_SCREENSHOTS set, every checked screen is kept in light and dark.
import AxeBuilder from "@axe-core/playwright";
import { expect, request as apiRequest, test, type APIRequestContext, type Page } from "@playwright/test";
import { colors, hexToRgbChannels } from "../../../packages/ui/src/tokens";
import { people as peopleLabel } from "../src/format";

const SHOTS = process.env.E2E_SCREENSHOTS;
const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8080";
const ADMIN_EMAIL = process.env.BBT_ADMIN_EMAIL;
const ADMIN_PASSWORD = process.env.BBT_ADMIN_PASSWORD;

/** A real 80-letter word (no spaces): every row must wrap it on a 320 px phone. */
const LONG_WORD = "Donaudampfschifffahrtsgesellschaftskapitaenswitwenrentenversicherungsanstalten";
/** How a retired test activity is renamed: obviously test data, sorted after everything else. */
const RETIRED_PREFIX = "zz Test activity, retired";

let admin: APIRequestContext | undefined;
let activity: { id: string; title: string } | undefined;

test.beforeAll(async () => {
  if (!ADMIN_EMAIL || !ADMIN_PASSWORD) throw new Error("Set BBT_ADMIN_EMAIL and BBT_ADMIN_PASSWORD (make app-e2e does).");
  const anonymous = await apiRequest.newContext({ baseURL: API_URL });
  const login = await anonymous.post("/v1/auth/login", { data: { email: ADMIN_EMAIL, password: ADMIN_PASSWORD } });
  expect(login.ok(), "admin login").toBe(true);
  const { access_token: token } = (await login.json()) as { access_token: string };
  await anonymous.dispose();
  admin = await apiRequest.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${token}` } });
  expect(LONG_WORD.length).toBeGreaterThanOrEqual(78);
  // Unique per run and project (found by search), readable in screenshots.
  const tag = `${test.info().project.name} ${Date.now().toString(36)}`;
  const title = `Test ride to the ${LONG_WORD} · ${tag}`;
  const created = await admin.post("/v1/activities/", {
    data: {
      title,
      category: "TRANSPORT",
      points: 5,
      description: "A test activity from the app's end-to-end run; it's removed when the run ends.",
      metadata_schema: {
        type: "object",
        properties: { distance_km: { type: "number", minimum: 0.1, maximum: 500 } },
        required: ["distance_km"],
      },
      impact: { co2_kg: { per: "distance_km", amount: 0.21 } },
    },
  });
  expect(created.status(), "create the test activity").toBe(201);
  activity = { id: ((await created.json()) as { id: string }).id, title };
});

// Runs after the tests whether they passed or not.
test.afterAll(async () => {
  if (!admin) return;
  try {
    if (!activity) return;
    const removed = await admin.delete(`/v1/activities/${activity.id}`);
    if (removed.status() === 409) {
      // Someone logged it: it can't be deleted, only renamed out of the way and retired.
      const renamed = await admin.put(`/v1/activities/${activity.id}`, { data: { title: `${RETIRED_PREFIX} ${activity.id}` } });
      const retired = await admin.patch(`/v1/activities/${activity.id}/activate?is_active=false`);
      expect(renamed.ok(), "rename the test activity").toBe(true);
      expect(retired.ok(), "retire the test activity").toBe(true);
    } else {
      expect([200, 204, 404]).toContain(removed.status());
    }
  } finally {
    await admin.dispose();
  }
});

/** Deletes a test person through the API if they still exist (a test failed before it did). */
async function removePerson(email: string, password: string) {
  const api = await apiRequest.newContext({ baseURL: API_URL });
  try {
    const login = await api.post("/v1/auth/login", { data: { email, password } });
    if (!login.ok()) return; // already deleted (or never made)
    const { access_token: token } = (await login.json()) as { access_token: string };
    await api.delete("/v1/users/me", { headers: { Authorization: `Bearer ${token}` }, data: { password } });
  } finally {
    await api.dispose();
  }
}

function testActivity() {
  if (!activity) throw new Error("The test activity wasn't created.");
  return activity;
}

/** Finds the test's activity in a list that may be long (then it has a search field). */
async function search(page: Page, title: string) {
  const field = page.getByLabel("Search", { exact: true });
  if (await field.isVisible()) await field.fill(title);
}

/** Nothing wider than the screen (a long word that doesn't wrap pushes the page sideways). */
async function fitsWidth(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "horizontal overflow in px").toBeLessThanOrEqual(0);
}

/** The `selected` token as the browser reports it, e.g. "rgb(26, 115, 64)". */
function selectedFill(scheme: "light" | "dark"): string {
  return `rgb(${hexToRgbChannels(colors[scheme].selected).split(" ").join(", ")})`;
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Waits until every finite CSS transition and animation has finished (spinners loop forever and
 * are left alone): axe measures colours as they are at that moment, so a fill still fading in
 * under its final text colour reads as a contrast failure.
 */
async function settled(page: Page) {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((animation) => animation.effect?.getComputedTiming().iterations !== Infinity)
        .map((animation) => animation.finished.catch(() => undefined)),
    ),
  );
}

async function check(page: Page, name: string) {
  await settled(page);
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations.map(
      (violation) => `${name}: ${violation.id}: ${violation.help}: ${violation.nodes.map((node) => node.html).join(" | ")}`,
    )).toEqual([]);
  if (!SHOTS) return;
  // The app follows the system's scheme live: one screenshot in each, then back to the project's.
  const project = test.info().project.name;
  const own = test.info().project.use.colorScheme ?? "light";
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${SHOTS}/${project}-${scheme}-${name}.png`, fullPage: true });
  }
  await page.emulateMedia({ colorScheme: own === "dark" ? "dark" : "light" });
}

/**
 * The row of `title` in Together's "What people did", most people first and paged: on a used
 * stack a new activity with a couple of people is often past the first page, so this pages
 * with Show more, as a person would, until it's there.
 */
async function feedRow(page: Page, title: string) {
  const rows = page.getByTestId("activities").getByTestId("community-activity").filter({ hasText: title });
  const more = page.getByTestId("activities").getByRole("button", { name: "Show more" });
  await expect(page.getByTestId("activities").getByTestId("community-activity").first()).toBeVisible();
  for (let pages = 0; pages < 50 && (await rows.count()) === 0; pages += 1) {
    if (!(await more.isVisible())) break;
    const answered = page.waitForResponse((response) => response.url().includes("/v1/community/activities"));
    await more.click();
    await answered;
    await expect(more.or(rows).first()).toBeVisible();
  }
  await expect(rows).toHaveCount(1);
  return rows;
}

/**
 * Words have space: an earlier app font drew its space at 0.17 em and words ran together
 * ("Alltime"). Measures "All time" against "Alltime" in the app's label face (Figtree, 0.24 em)
 * and checks the gap is at least 0.2 em, so a font change can't bring it back unnoticed.
 */
async function wordsHaveRoom(page: Page) {
  const gapEm = await page.evaluate(() => {
    const host = document.querySelector("#root div[dir], #root div") ?? document.body;
    const probe = (text: string) => {
      const span = document.createElement("span");
      span.textContent = text;
      span.style.cssText = "position:absolute;visibility:hidden;white-space:pre;font-family:Figtree_600SemiBold;font-size:20px";
      host.appendChild(span);
      const width = span.getBoundingClientRect().width;
      span.remove();
      return width;
    };
    return (probe("All time") - probe("Alltime")) / 20;
  });
  expect(gapEm, "the space between two words, in em").toBeGreaterThanOrEqual(0.2);
}

/**
 * On a phone the band leaves room: the whole meadow and the top of the first card under it
 * (the impact tiles, else the goal if there is one, else "Lately, together") show above the
 * tab bar. Keeps a screenshot of just the screen (not the full page) at 320 px.
 */
async function bandLeavesRoom(page: Page) {
  const viewport = page.viewportSize();
  const bar = await page.getByTestId("tab-together").boundingBox();
  const band = await page.getByTestId("together-band").boundingBox();
  // Whatever the stack holds: tiles only if a log saved something, a community goal only if one is
  // up (the goal e2e may have one); "Lately, together" always shows (its header at least).
  const tiles = page.getByTestId("impact-tiles");
  const goal = page.locator('[data-testid="goal-in-progress"], [data-testid="goal-reached"], [data-testid="goal-ended"]').first();
  const lately = page.getByTestId("together").getByTestId("recent");
  const first = await ((await tiles.count()) > 0 ? tiles : (await goal.count()) > 0 ? goal : lately).boundingBox();
  expect(viewport && bar && band && first, "phone viewport, tab bar, band and the first card").toBeTruthy();
  if (!viewport || !bar || !band || !first) return;
  expect(band.y + band.height, "the band's foot (the meadow) above the tab bar").toBeLessThanOrEqual(bar.y);
  expect(first.y + 16, "the first card's top above the tab bar").toBeLessThanOrEqual(bar.y);
  const share = `${String(Math.round(band.height))} of ${String(viewport.height)} px (${String(Math.round((100 * band.height) / viewport.height))}%)`;
  test.info().annotations.push({ type: "band", description: share });
  process.stdout.write(`phone band: ${share}\n`);
  if (SHOTS) {
    await page.emulateMedia({ colorScheme: "light" });
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${SHOTS}/phone-light-together-${String(viewport.width)}.png` });
  }
}

/**
 * "How we work this out", opened by keyboard: focus moves to the sheet's heading (not the scrim),
 * axe passes with it open, and Escape gives focus back to the button that opened it.
 */
async function sheetByKeyboard(page: Page) {
  const trigger = page.getByTestId("together").getByRole("button", { name: "How we work this out", exact: true });
  if (!(await trigger.isVisible())) return; // no CO₂ yet, so no comparison to explain
  await trigger.focus();
  await page.keyboard.press("Space");
  const sheet = page.getByRole("dialog", { name: "How we work this out" });
  await expect(sheet).toBeVisible();
  await expect(page.getByTestId("comparison-sheet-heading")).toBeFocused();
  await check(page, "comparison-sheet");
  await page.keyboard.press("Escape");
  await expect(sheet).toBeHidden();
  await expect(trigger).toBeFocused();
}

/**
 * "Today" is a UTC day: a test that logs and then looks at today must not straddle midnight.
 * Close to it, wait until just after (the test gets the time on top of its own).
 */
async function clearOfMidnight() {
  const now = Date.now();
  const nextMidnight = Math.ceil(now / 86_400_000) * 86_400_000;
  const left = nextMidnight - now;
  if (left > 3 * 60_000) return;
  test.setTimeout(test.info().timeout + left + 10_000);
  await new Promise((resolve) => setTimeout(resolve, left + 5_000));
}

test("sign up, onboarding, Together, log, my impact, delete account", async ({ page }) => {
  await clearOfMidnight();
  const target = await logTarget();
  const email = `e2e-${String(Date.now())}-${test.info().project.name}@example.org`;
  const password = "A long & happy password 1";
  try {
    await signUpToDeletion(page, target, email, password);
  } finally {
    await removePerson(email, password);
  }
});

/**
 * What the main test favourites and logs: on a seeded stack (`make seed`) a real activity, so the
 * screenshots look like the app people use; on a fresh one (CI) the test's own. The long-word
 * test activity is still checked at 320 px in Log's tiles and in the cheer test.
 */
async function logTarget(): Promise<{ title: string; kgPerKm: number }> {
  const seeded = "Cycle instead of driving";
  const catalogue = await admin?.get(`/v1/activities/?limit=100`);
  const items = catalogue?.ok() ? ((await catalogue.json()) as { items: { title: string; impact?: Record<string, { per?: string; amount?: number }> }[] }).items : [];
  const found = items.find((item) => item.title === seeded && item.impact?.co2_kg?.per === "distance_km");
  if (found?.impact?.co2_kg?.amount !== undefined) return { title: seeded, kgPerKm: found.impact.co2_kg.amount };
  return { title: testActivity().title, kgPerKm: 0.21 };
}

/** "2.1 kg CO₂ saved" for 10 km at `kgPerKm`. */
function tenKm(kgPerKm: number): string {
  return `${new Intl.NumberFormat("en", { maximumFractionDigits: 1 }).format(10 * kgPerKm)} kg CO₂ saved`;
}

/** Everyone who took part so far, as the gateway counts them now. */
async function allTimePeople(page: Page): Promise<number> {
  const response = await page.request.get(`${API_URL}/v1/community/impact?period=all`);
  expect(response.ok()).toBe(true);
  return ((await response.json()) as { people: number }).people;
}

/**
 * The labels ("214 people") a shared count may show when the gateway said `a` once and `b` a
 * moment later: other tests add to it (or delete people) in between, so any value in the range.
 */
function peopleBetween(a: number, b: number): string[] {
  const low = Math.min(a, b);
  const high = Math.min(Math.max(a, b), low + 500);
  return Array.from({ length: high - low + 1 }, (_, index) => peopleLabel(low + index));
}

async function signUpToDeletion(page: Page, target: { title: string; kgPerKm: number }, email: string, password: string) {
  const { title } = target;
  await page.goto("/");
  await expect(page.getByText("Small things, done together.")).toBeVisible();
  await expect(page.getByTestId("shared-count")).toBeVisible();
  await wordsHaveRoom(page);
  await check(page, "welcome");

  await page.getByRole("button", { name: "Join EcoRise" }).click();
  await expect(page.getByTestId("sign-up")).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Send me occasional EcoRise news by email" })).not.toBeChecked();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await check(page, "sign-up");
  await page.getByRole("button", { name: "Create my account" }).click();

  await expect(page.getByText("You're counted, not named.")).toBeVisible();
  const anonymous = page.getByRole("radio", { name: /^Stay anonymous/ });
  const shown = page.getByRole("radio", { name: /^Show my name/ });
  await expect(anonymous).toBeChecked();
  await check(page, "onboarding");
  // The ARIA radio pattern: one Tab stop (the checked radio), arrows move and select.
  await expect(anonymous).toHaveAttribute("tabindex", "0");
  await expect(shown).toHaveAttribute("tabindex", "-1");
  await anonymous.focus();
  await page.keyboard.press("ArrowDown");
  await expect(shown).toBeChecked();
  await expect(shown).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(anonymous).toBeChecked();
  await page.getByRole("button", { name: "Continue" }).click();

  // Step 2: a favourite from the real catalogue.
  await expect(page.getByText("What do you do most?")).toBeVisible();
  await search(page, title);
  await page.getByRole("checkbox", { name: new RegExp(`^${escapeRegExp(title)}`) }).click();
  await expect(page.getByText("1 of 12 picked.")).toBeVisible();
  await check(page, "onboarding-favourites");
  // The goal's card moves what's under the band: nothing is measured before it has answered.
  const goalAnswered = page.waitForResponse((response) => response.url().endsWith("/v1/community/goal"));
  await page.getByRole("button", { name: "Save and start" }).click();

  await expect(page.getByTestId("together")).toBeVisible();
  await goalAnswered;
  await expect(page.getByRole("radio", { name: "Today" })).toBeChecked();
  await expect(page.getByTestId("impact").or(page.getByTestId("impact-empty"))).toBeVisible();
  const before = await allTimePeople(page);
  await page.getByRole("radio", { name: "All time" }).click();
  // The screen must agree with the gateway, whatever the stack holds: a fresh stack (CI) has
  // nobody yet and shows the empty state; a used one shows the shared number. Other tests (the
  // other project, the goal test) sign people up and log meanwhile, so the number shown may be
  // any value the gateway gave from just before the screen to just after it.
  const count = page.getByTestId("impact").getByRole("img", { name: / took part so far$/ });
  // (Waits for all time's own words: today's numbers stay on screen while they load.)
  const nobody = page.getByText("Nothing's been logged yet. Whatever anyone does next starts the count.");
  await expect(count.or(nobody)).toBeVisible();
  const empty = await nobody.isVisible();
  if (empty) {
    await expect(page.getByTestId("impact-empty")).toBeVisible();
    await expect(page.getByText("Nothing logged yet. Be the first.")).toBeVisible();
  } else {
    const label = ((await count.getAttribute("aria-label")) ?? "").replace(/ took part so far$/, "");
    expect(peopleBetween(before, await allTimePeople(page)), "the number shown, against the gateway's before and after").toContain(label);
    // The meadow says the same number in words.
    await expect(page.getByTestId("meadow")).toHaveAccessibleName(new RegExp(`^${escapeRegExp(label)} took part so far, shown as a meadow`));
    if (test.info().project.name === "phone") await bandLeavesRoom(page);
  }
  // "Lately, together": a fresh stack has no group of 3 yet (empty); a used one may have rows.
  const recent = page.getByTestId("together").getByTestId("recent");
  await expect(recent.getByRole("heading", { name: "Lately, together", exact: true })).toBeVisible();
  await expect(recent.getByTestId("recent-empty").or(recent.getByTestId("recent-row").first())).toBeVisible();
  await check(page, "together");
  if (!empty) await sheetByKeyboard(page);

  // The session survives a reload: the refresh cookie brings it back.
  await page.reload();
  await expect(page.getByTestId("together")).toBeVisible();

  // Log it from the favourites, at the top of Log.
  await page.getByRole("tab", { name: /^Log/ }).click();
  await expect(page.getByTestId("log")).toBeVisible();
  await fitsWidth(page);
  await check(page, "log");
  // On a used stack the long word is past the first tiles: search finds it all the same.
  const everything = page.getByTestId("catalogue");
  // (The search field comes with the activities, and `search` doesn't wait for it.)
  await expect(everything.getByTestId("catalogue-activity").first()).toBeVisible();
  await search(page, testActivity().title);
  await expect(everything.getByRole("button", { name: `${testActivity().title}. Transport`, exact: true })).toBeVisible();
  await fitsWidth(page);
  await page.getByTestId("favourites").getByRole("button", { name: new RegExp(`^${escapeRegExp(title)}`) }).click();
  await expect(page.getByTestId("log-activity")).toBeVisible();
  const distance = page.getByLabel("Distance (km)", { exact: true });
  await expect(distance).toHaveAttribute("aria-required", "true");
  await page.getByRole("button", { name: "Log it" }).click();
  await expect(page.getByText("Fill this in.")).toBeVisible();
  // Focus goes to the first problem, marked invalid.
  await expect(distance).toBeFocused();
  await expect(distance).toHaveAttribute("aria-invalid", "true");
  await distance.fill("10");
  await expect(page.getByText(`That's about ${tenKm(target.kgPerKm)}.`)).toBeVisible();
  await check(page, "log-form");
  const logged = page.waitForRequest((sent) => sent.url().endsWith("/v1/activities/log"));
  await page.getByRole("button", { name: "Log it" }).click();
  expect((await logged).headers()["idempotency-key"]).toMatch(/^[0-9a-f-]{36}$/);
  // Others may have done it today (seeded), or nobody yet, or the counters timed out: always warm.
  const moment = page.getByTestId("together-moment");
  await expect(moment).toBeVisible();
  await expect(page.getByTestId("moment-heading")).toBeFocused();
  await expect(
    moment
      .getByText(/^You and \S+ others?$/)
      .or(moment.getByText("You're the first", { exact: true }))
      .or(moment.getByText("It's counted.", { exact: true })),
  ).toBeVisible();
  await expect(
    moment
      .getByText(`did "${title}" today.`, { exact: true })
      .or(moment.getByText(`to do "${title}" today. Others will join you.`))
      .or(moment.getByText(`Thank you for "${title}": it's part of everything people are doing today.`)),
  ).toBeVisible();
  await expect(moment.getByText(`Your part: ${tenKm(target.kgPerKm)}`)).toBeVisible();
  await fitsWidth(page);
  await check(page, "logged");
  await page.getByRole("button", { name: "See everyone together" }).click();
  await expect(page.getByTestId("together")).toBeVisible();

  await page.getByRole("tab", { name: "Me", exact: true }).click();
  await expect(page.getByText(email, { exact: true })).toBeVisible();
  const mine = page.getByTestId("my-impact");
  await expect(mine.getByRole("img", { name: "You've logged once" })).toBeVisible();
  await expect(mine.getByTestId("my-impact-totals").getByText(tenKm(target.kgPerKm), { exact: true })).toBeVisible();
  await expect(mine.getByTestId("my-logs").getByText(title)).toBeVisible();
  await expect(page.getByTestId("avatar-placeholder")).toBeVisible();
  // A seeded activity may already have today's cheers, and they reach everyone who did it today.
  await expect(page.getByTestId("cheers-empty").or(page.getByTestId("cheers-list"))).toBeVisible();
  await fitsWidth(page);
  await check(page, "me");
  // A reload keeps the page you were on (no redirect while the session is restored).
  await page.reload();
  await expect(page).toHaveURL(/\/me$/);
  await expect(page.getByText(email, { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Open privacy and settings" }).click();
  await expect(page.getByTestId("settings")).toBeVisible();
  await expect(page.getByRole("radio", { name: /^Stay anonymous/ })).toBeChecked();
  await page.getByRole("button", { name: "Delete my account" }).click();
  await expect(page.getByTestId("delete-account")).toBeVisible();
  await page.getByLabel("Your password", { exact: true }).fill(password);
  await check(page, "delete-account");
  await page.getByRole("button", { name: "Delete my account" }).click();

  await expect(page.getByText("Your account is deleted. Thank you for everything you did with EcoRise.")).toBeVisible();
  // The cookie is gone with the account: a reload stays signed out.
  await page.reload();
  await expect(page.getByTestId("welcome")).toBeVisible();
}

/** A person made through the API, who has logged the test activity today. */
async function personWhoLogged(name: string) {
  const { id } = testActivity();
  const email = `e2e-${name}-${String(Date.now())}-${test.info().project.name}@example.org`;
  const password = "A long & happy password 2";
  const api = await apiRequest.newContext({ baseURL: API_URL });
  expect((await api.post("/v1/auth/register", { data: { email, password } })).ok(), "register").toBe(true);
  const login = await api.post("/v1/auth/login", { data: { email, password } });
  expect(login.ok(), "log in").toBe(true);
  const { access_token: token } = (await login.json()) as { access_token: string };
  const headers = { Authorization: `Bearer ${token}` };
  const logged = await api.post("/v1/activities/log", {
    headers: { ...headers, "Idempotency-Key": crypto.randomUUID() },
    data: { activity_id: id, attributes: { distance_km: 4 } },
  });
  expect(logged.status(), "log the test activity").toBe(201);
  return {
    email,
    password,
    remove: async () => {
      await api.delete("/v1/users/me", { headers, data: { password } });
      await api.dispose();
    },
  };
}

async function logIn(page: Page, email: string, password: string) {
  await page.goto("/");
  await page.getByRole("button", { name: "I already have an account" }).click();
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
}

test("a cheer reaches everyone who did it, as a count; a setting stays saved", async ({ page }) => {
  await clearOfMidnight();
  const { title } = testActivity();
  const logger = await personWhoLogged("logger");
  const cheerer = await personWhoLogged("cheerer");
  try {
    // The cheerer did it too: the cheer goes to everyone (else) who did it today, as a group.
    await logIn(page, cheerer.email, cheerer.password);
    await expect(page.getByTestId("together")).toBeVisible();
    const rows = await feedRow(page, title);
    // Both people did it, so the cheerer cheers the others: a number, never "you" among them.
    const cheer = rows.getByRole("button", { name: /^Cheer the \S+ other (person|people) who did/ });
    await expect(cheer).toHaveAttribute("aria-pressed", "false");
    const sent = page.waitForResponse((response) => response.url().endsWith("/cheers") && response.request().method() === "POST");
    await cheer.click();
    await expect(cheer).toHaveAttribute("aria-pressed", "true");
    expect((await sent).ok()).toBe(true);
    await expect(rows.getByText(/They'll see how many people cheered, never who/)).toBeVisible();
    await fitsWidth(page);
    await check(page, "together-cheered");
    // Saved, not just shown: still cheered after a reload.
    await page.reload();
    await expect((await feedRow(page, title)).getByRole("button", { name: /^Cheer the \S+ other (person|people) who did/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // A setting, saved and still there after a reload.
    await page.getByRole("tab", { name: "Me", exact: true }).click();
    await page.getByRole("button", { name: "Open privacy and settings" }).click();
    await expect(page.getByTestId("settings")).toBeVisible();
    const imperial = page.getByRole("radio", { name: "Imperial (lb, gal)" });
    const saved = page.waitForResponse((response) => response.url().endsWith("/v1/users/me/settings") && response.request().method() === "PATCH");
    await imperial.click();
    expect((await saved).ok()).toBe(true);
    // The selected segment shows its final fill (the `selected` token) before axe measures it.
    await expect(imperial).toBeChecked();
    await expect(imperial).toHaveCSS("background-color", selectedFill(test.info().project.use.colorScheme === "dark" ? "dark" : "light"));
    await expect(page.getByText("EcoRise doesn't send notifications yet: they come in a later version. Choose now what you'd like then.")).toBeVisible();
    await expect(page.getByRole("checkbox", { name: "Send me occasional EcoRise news by email" })).not.toBeChecked();
    await fitsWidth(page);
    await check(page, "settings");
    await page.reload();
    await expect(page.getByRole("radio", { name: "Imperial (lb, gal)" })).toBeChecked();

    await page.getByRole("button", { name: "Back" }).click();
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await expect(page.getByTestId("welcome")).toBeVisible();

    // The other person sees that one person cheered, never who.
    await logIn(page, logger.email, logger.password);
    await expect(page.getByTestId("together")).toBeVisible();
    await page.getByRole("tab", { name: "Me", exact: true }).click();
    const received = page.getByTestId("cheers-received");
    // Today, or yesterday if midnight passed since the cheer.
    await expect(received.getByText(new RegExp(`^1 person cheered your "${escapeRegExp(title)}" (today|yesterday)\\.$`))).toBeVisible();
    await expect(received.getByText("In the last 30 days, 1 cheer from 1 person.")).toBeVisible();
    await expect(received.getByText(cheerer.email)).toHaveCount(0);
    await fitsWidth(page);
    await check(page, "me-cheered");
  } finally {
    await logger.remove();
    await cheerer.remove();
  }
});

test("an emailed reset link: the token leaves the address bar at once, and is still used", async ({ page }) => {
  await page.goto("/reset-password?token=not-a-real-token");
  await expect(page.getByTestId("reset-password")).toBeVisible();
  await expect(page).toHaveURL(/\/reset-password$/);
  expect(await page.evaluate(() => window.location.search)).toBe("");
  expect(await page.locator('meta[name="referrer"]').getAttribute("content")).toBe("no-referrer");
  await page.getByLabel("New password", { exact: true }).fill("A brand new one 1!");
  await page.getByLabel("New password again", { exact: true }).fill("A brand new one 1!");
  const reset = page.waitForRequest((request) => request.url().endsWith("/v1/auth/reset-password"));
  await page.getByRole("button", { name: "Save my new password" }).click();
  expect((await reset).postDataJSON()).toMatchObject({ token: "not-a-real-token" });
  await expect(page.getByText(/already been used or has expired/)).toBeVisible();
  await expect(page).toHaveURL(/\/reset-password$/);
  await check(page, "reset-password");
});

test("EcoRise unreachable on load: one clear message, one Try again, nothing behind it", async ({ page }) => {
  await page.route("**/v1/auth/refresh", (route) => route.abort("connectionrefused"));
  await page.goto("/");
  await expect(page.getByText("We can't reach EcoRise right now")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Join EcoRise" })).toHaveCount(0);
  await check(page, "unreachable");
  await page.unroute("**/v1/auth/refresh");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByTestId("welcome")).toBeVisible();
});
