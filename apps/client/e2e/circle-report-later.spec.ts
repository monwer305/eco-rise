// Circles someone is no longer in, with the API served in place (fakeApi.ts).
import { expect, test } from "@playwright/test";
import { check } from "./check";
import { circle, ok, page as pageOf, refused, serveApi } from "./fakeApi";

const gone = (id: string, name: string) => ({ circle_id: id, name, report_until: "2027-01-22T12:00:00Z" });
const all = [gone("c1", "Maple Street neighbours"), gone("c2", "عائلة الحي الأخضر"), gone("c3", "W".repeat(40))];

test("reporting a circle I'm no longer in, by keyboard", async ({ page }) => {
  const routes = await serveApi(page, {
    "GET /v1/circles": ok(pageOf([circle("The Okafor family", 6)])),
    "GET /v1/circles/reportable": refused(503, "unavailable"),
    "POST /v1/circles/c1/reports": { status: 204 },
    "POST /v1/circles/c2/reports": refused(404, "not_found"),
  });
  await page.goto("/circles");
  await expect(page.getByRole("button", { name: "The Okafor family, 6 people" })).toBeVisible();
  const again = page.getByTestId("reportable-failed").getByRole("button", { name: "Try again" });
  await expect(again).toBeEnabled({ timeout: 15_000 });
  await check(page, "reportable-failed");
  routes["GET /v1/circles/reportable"] = ok(pageOf(all));
  await again.press("Enter");
  await expect(page.getByRole("heading", { name: "Circles you're no longer in" })).toBeVisible();
  await check(page, "reportable");

  const first = page.getByRole("button", { name: "Report: Maple Street neighbours" });
  await first.press("Enter");
  const sheet = page.getByTestId("report-sheet");
  await expect(sheet.getByRole("heading", { name: "Report this circle" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(sheet.getByRole("radio", { name: "Harassment" })).toBeFocused();
  await page.keyboard.press("Space");
  await check(page, "reportable-report");
  await sheet.getByRole("button", { name: "Report to EcoRise" }).press("Enter");
  await expect(sheet.getByText("Thanks. EcoRise will look at it.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(first).toBeFocused();

  // The 30 days ended while the page was open.
  await page.getByRole("button", { name: /^Report: عائلة/ }).press("Enter");
  await expect(sheet.getByRole("heading", { name: "Report this circle" })).toBeFocused();
  await sheet.getByRole("radio", { name: "Spam" }).press("Space");
  routes["GET /v1/circles/reportable"] = ok(pageOf([]));
  await sheet.getByRole("button", { name: "Report to EcoRise" }).press("Enter");
  await expect(sheet.getByText(/^It's too late to report this circle/)).toBeVisible();
  await check(page, "reportable-too-late");
  await page.keyboard.press("Escape");
  await expect(sheet).toHaveCount(0);
  await expect(page.getByTestId("reportable")).toHaveCount(0);
  // The button that opened the sheet is gone: the keyboard stays where it was on the page.
  await expect(page.getByTestId("reportable-section")).toBeFocused();

  routes["GET /v1/circles"] = ok(pageOf([]));
  routes["GET /v1/circles/reportable"] = ok(pageOf(all.slice(0, 1)));
  await page.reload();
  await expect(page.getByTestId("circles-empty")).toBeVisible();
  await expect(page.getByTestId("reportable-row")).toHaveCount(1);
  await check(page, "reportable-empty");
});
