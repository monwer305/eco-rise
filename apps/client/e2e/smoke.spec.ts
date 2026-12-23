// The way in and out, on the real stack: sign up, onboarding, Together, Me, delete the account;
// an emailed reset link; the gateway unreachable on load. Served with the production security
// headers (e2e/serve.mjs). Checks every screen with axe (WCAG 2 AA), keeps a screenshot of each.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { people as peopleLabel } from "../src/format";

const SHOTS = process.env.E2E_SCREENSHOTS;
const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8080";

async function check(page: Page, name: string) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations.map(
      (violation) => `${name}: ${violation.id}: ${violation.help}: ${violation.nodes.map((node) => node.html).join(" | ")}`,
    )).toEqual([]);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${test.info().project.name}-${name}.png`, fullPage: true });
}

test("sign up, onboarding, Together, Me, delete account", async ({ page }) => {
  const email = `e2e-${String(Date.now())}-${test.info().project.name}@example.org`;
  const password = "A long & happy password 1";

  await page.goto("/");
  await expect(page.getByText("Small things, done together.")).toBeVisible();
  await expect(page.getByTestId("shared-count")).toBeVisible();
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

  await expect(page.getByTestId("together")).toBeVisible();
  await expect(page.getByRole("radio", { name: "Today" })).toBeChecked();
  await expect(page.getByTestId("impact").or(page.getByTestId("impact-empty"))).toBeVisible();
  await page.getByRole("radio", { name: "All time" }).click();
  // The screen must agree with the gateway, whatever the stack holds: a fresh stack (CI) has
  // nobody yet and shows the empty state; a used one shows the shared number.
  const allTime = await page.request.get(`${API_URL}/v1/community/impact?period=all`);
  expect(allTime.ok()).toBe(true);
  const { people } = (await allTime.json()) as { people: number };
  if (people === 0) {
    await expect(page.getByTestId("impact-empty")).toBeVisible();
    await expect(page.getByText("Nothing's been logged yet. Whatever anyone does next starts the count.")).toBeVisible();
    await expect(page.getByText("Nothing logged yet. Be the first.")).toBeVisible();
  } else {
    await expect(page.getByTestId("impact")).toBeVisible();
    await expect(page.getByTestId("impact").getByRole("img", { name: `${peopleLabel(people)} took part so far` })).toBeVisible();
  }
  await check(page, "together");

  // The session survives a reload: the refresh cookie brings it back.
  await page.reload();
  await expect(page.getByTestId("together")).toBeVisible();

  await page.getByRole("tab", { name: "Me" }).click();
  await expect(page.getByText(email, { exact: true })).toBeVisible();
  await expect(page.getByTestId("avatar-placeholder")).toBeVisible();
  await expect(page.getByRole("radio", { name: /^Anonymous/ })).toBeChecked();
  await check(page, "me");
  // A reload keeps the page you were on (no redirect while the session is restored).
  await page.reload();
  await expect(page).toHaveURL(/\/me$/);
  await expect(page.getByText(email, { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Delete my account" }).click();
  await expect(page.getByTestId("delete-account")).toBeVisible();
  await page.getByLabel("Your password", { exact: true }).fill(password);
  await check(page, "delete-account");
  await page.getByRole("button", { name: "Delete my account" }).click();

  await expect(page.getByText("Your account is deleted. Thank you for everything you did with EcoRise.")).toBeVisible();
  // The cookie is gone with the account: a reload stays signed out.
  await page.reload();
  await expect(page.getByTestId("welcome")).toBeVisible();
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
