// How the app answers a pointer, a press and "reduce motion", with the API served in place
// (fakeApi.ts). The hover tests need a mouse, so they run on the desktop project.
import { expect, test, type Locator } from "@playwright/test";
import { check } from "./check";
import { ok, page as pageOf, refused, serveApi } from "./fakeApi";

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

test("the meadow: hills without a count at first, then sprouts, and again for another period", async ({ page }) => {
  const served = await serveApi(page, { ...routes, "GET /v1/community/impact": refused(503, "unavailable") });
  await page.goto("/together");
  await expect(page.getByTestId("meadow")).toBeVisible();
  await expect(page.getByTestId("together-band").getByRole("button", { name: "Try again" })).toBeEnabled({ timeout: 15_000 });
  await expect(page.getByTestId("scene-sprout")).toHaveCount(0);
  await check(page, "together-scene-error");
  const people: Record<string, number> = { today: 209, week: 612 };
  served["GET /v1/community/impact"] = async (query) => {
    const period = query.get("period") ?? "";
    if (period === "week") await page.waitForTimeout(400); // long enough to see what stands in for it
    return ok({ period, since: null, people: people[period] ?? 0, logs: 464, impact: { co2_kg: 359 }, cheers: 49 });
  };
  await page.getByTestId("together-band").getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("img", { name: "209 people took part today, shown as a meadow. Each sprout is 10 people." })).toBeVisible();
  const smallest = () =>
    page.getByTestId("scene-sprout").evaluateAll((all) => Math.min(...all.map((node) => Number(/scale\(([^)]+)\)/.exec((node as HTMLElement).style.transform)?.[1] ?? 1))));
  await expect.poll(smallest).toBe(1);
  // Every frame from here: what the meadow says, and how grown its smallest sprout is.
  await page.evaluate(() => {
    const frames: [string, number][] = [];
    Object.assign(window, { frames });
    const look = () => {
      const all = Array.from(document.querySelectorAll<HTMLElement>('[data-testid="scene-sprout"]'));
      const scales = all.map((node) => Number(/scale\(([^)]+)\)/.exec(node.style.transform)?.[1] ?? 1));
      frames.push([document.querySelector('[data-testid="meadow"]')?.getAttribute("aria-label") ?? "", Math.min(...scales)]);
      requestAnimationFrame(look);
    };
    look();
  });
  await page.getByRole("radio", { name: "This week" }).click();
  await expect(page.getByRole("img", { name: "612 people took part this week, shown as a meadow. Each sprout is 20 people." })).toBeVisible();
  await expect.poll(smallest).toBe(1);
  const frames = await page.evaluate(() => (window as unknown as { frames: [string, number][] }).frames);
  const said = [...new Set(frames.map(([label]) => label.split(",")[0]))];
  expect(said, "never a count with the other period's name").toEqual(["209 people took part today", "612 people took part this week"]);
  const scales = (start: string) => frames.filter(([label]) => label.startsWith(start)).map(([, scale]) => scale);
  expect(Math.min(...scales("209")), "today's sprouts stay grown").toBe(1);
  expect(scales("612")[0], "the week's grow from the ground").toBeLessThan(0.1);
  // Quick taps: off to another period and back before its sprouts have grown.
  for (const name of ["Today", "This week", "Today", "This week"]) {
    await page.getByRole("radio", { name }).click();
    await page.waitForTimeout(150);
  }
  await expect.poll(smallest).toBe(1);
  await check(page, "together-scene");
});
