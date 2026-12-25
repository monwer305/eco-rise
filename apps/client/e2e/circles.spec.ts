// Circles (ADR 0013) are switched off by default, in CI's stack too: on the real stack, nothing
// about them may show. On a stack with circles on, this test skips itself.
import AxeBuilder from "@axe-core/playwright";
import { expect, request as apiRequest, test, type Page } from "@playwright/test";

const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8080";

/** No tab, link, heading or label names circles. */
async function expectNoTrace(page: Page) {
  await expect(page.getByTestId("tab-log")).toBeVisible();
  await expect(page.getByTestId("tab-circles")).toHaveCount(0);
  expect(await page.locator("body").innerText()).not.toMatch(/circle/i);
  await expect(page.locator('[aria-label*="circle" i]')).toHaveCount(0);
  await expect(page.locator('[href*="circle" i]')).toHaveCount(0);
}

test("circles off: no trace in the tabs or settings, and a link says they aren't available", async ({ page }) => {
  const api = await apiRequest.newContext({ baseURL: API_URL });
  const email = `e2e-circles-${String(Date.now())}-${test.info().project.name}@example.org`;
  const password = "A long & happy password 5";
  expect((await api.post("/v1/auth/register", { data: { email, password } })).ok(), "register").toBe(true);
  const { access_token: token } = (await (await api.post("/v1/auth/login", { data: { email, password } })).json()) as { access_token: string };
  const headers = { Authorization: `Bearer ${token}` };
  try {
    test.skip((await api.get("/v1/circles", { headers })).ok(), "circles are switched on on this stack");
    await page.goto("/");
    await page.getByRole("button", { name: "I already have an account" }).click();
    await page.getByLabel("Email", { exact: true }).fill(email);
    await page.getByLabel("Password", { exact: true }).fill(password);
    const answered = page.waitForResponse((response) => response.request().method() === "GET" && new URL(response.url()).pathname === "/v1/circles");
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page.getByTestId("together")).toBeVisible();
    await expectNoTrace(page);
    expect((await answered).status(), "circles are off").toBe(404);
    for (const path of ["/together", "/log", "/me", "/settings"]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      if (path === "/settings") expect(await page.locator("body").innerText()).not.toMatch(/circle/i);
      else await expectNoTrace(page);
    }
    await page.goto("/circles");
    await expect(page.getByRole("heading", { name: "Circles aren't available yet." })).toBeVisible();
    await expect(page.getByTestId("tab-circles")).toHaveCount(0);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(results.violations.map((violation) => violation.id)).toEqual([]);
    await page.getByRole("button", { name: "Go to Together" }).click();
    await expect(page.getByTestId("together")).toBeVisible();
  } finally {
    await api.delete("/v1/users/me", { headers, data: { password } });
    await api.dispose();
  }
});
