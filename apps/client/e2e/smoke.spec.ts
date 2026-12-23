// The way in and out, on the real stack: sign up, onboarding, Together, Me, delete the account.
// Checks every screen on the way with axe (WCAG 2 AA) and keeps a screenshot of each.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SHOTS = process.env.E2E_SCREENSHOTS;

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
  await expect(page.getByRole("radio", { name: /^Stay anonymous/ })).toBeChecked();
  await check(page, "onboarding");
  await page.getByRole("button", { name: "Continue" }).click();

  await expect(page.getByTestId("together")).toBeVisible();
  await expect(page.getByRole("radio", { name: "Today" })).toBeChecked();
  await expect(page.getByTestId("impact").or(page.getByTestId("impact-empty"))).toBeVisible();
  await page.getByRole("radio", { name: "All time" }).click();
  await expect(page.getByTestId("impact")).toBeVisible();
  await check(page, "together");

  // The session survives a reload: the refresh cookie brings it back.
  await page.reload();
  await expect(page.getByTestId("together")).toBeVisible();

  await page.getByRole("tab", { name: "Me" }).click();
  await expect(page.getByText(email, { exact: true })).toBeVisible();
  await expect(page.getByTestId("avatar-placeholder")).toBeVisible();
  await expect(page.getByRole("radio", { name: /^Anonymous/ })).toBeChecked();
  await check(page, "me");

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
