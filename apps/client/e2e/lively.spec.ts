// How the app answers a pointer, a press and "reduce motion", with the API served in place
// (fakeApi.ts). The hover tests need a mouse, so they run on the desktop project.
import { expect, test, type Locator } from "@playwright/test";
import { check } from "./check";
import { ok, page as pageOf, serveApi } from "./fakeApi";

const cycling = { activity_id: "a1", title: "Cycle instead of driving", category: "TRANSPORT", people: 12, window: "last_hour" };
const routes = { "GET /v1/community/recent": ok(pageOf([cycling])), "GET /v1/activities/": ok(pageOf([])) };

/** Where it's drawn and its own colour. */
const drawn = (target: Locator) => target.evaluate((node) => ({ y: node.getBoundingClientRect().y, width: node.getBoundingClientRect().width, fill: getComputedStyle(node).backgroundColor }));

test.describe("with a mouse", () => {
  test.skip(({ isMobile }) => isMobile, "phones have no pointer to hover");

  test("the main button rises, changes colour at once, and shrinks while pressed", async ({ page }) => {
    await serveApi(page, routes);
    await page.goto("/together");
    const log = page.getByTestId("tab-log");
    await expect(page.getByTestId("impact")).toBeVisible();
    const rest = await drawn(log);
    await log.hover();
    await expect.poll(async () => (await drawn(log)).y).toBe(rest.y - 1);
    expect((await drawn(log)).fill).not.toBe(rest.fill);
    await page.mouse.down();
    await expect.poll(async () => (await drawn(log)).width / rest.width).toBeCloseTo(0.97, 3);
    // Let go somewhere else: nothing opens, and it's back as it was.
    await page.mouse.move(700, 20);
    await page.mouse.up();
    await expect.poll(() => drawn(log)).toEqual(rest);
    await expect(page).toHaveURL("/together");
    await page.getByTestId("recent-row").hover();
    await check(page, "together-hover");
  });

  test("a row lights up under the pointer, and is itself again after opening it and coming back", async ({ page }) => {
    await serveApi(page, routes);
    await page.goto("/together");
    const row = page.getByTestId("recent-row");
    const rest = (await drawn(row)).fill;
    await row.hover();
    await expect.poll(async () => (await drawn(row)).fill).not.toBe(rest);
    await row.click();
    await expect(page).toHaveURL("/log/a1");
    await page.mouse.move(2, 2);
    await page.goBack();
    await expect.poll(async () => (await drawn(row)).fill).toBe(rest);
  });

  test("reduce motion: the colour answers, nothing moves", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await serveApi(page, routes);
    await page.goto("/together");
    const log = page.getByTestId("tab-log");
    await expect(page.getByTestId("impact")).toBeVisible();
    const rest = await drawn(log);
    await log.hover();
    await expect.poll(async () => (await drawn(log)).fill).not.toBe(rest.fill);
    await page.mouse.down();
    await page.waitForTimeout(250);
    expect(await drawn(log)).toMatchObject({ y: rest.y, width: rest.width });
  });
});
