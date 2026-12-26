// How the app answers a pointer, a press and "reduce motion", with the API served in place
// (fakeApi.ts). The hover tests need a mouse, so they run on the desktop project.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { check } from "./check";
import { ok, page as pageOf, profile, refused, serveApi } from "./fakeApi";

const cycling = { activity_id: "a1", title: "Cycle instead of driving", category: "TRANSPORT", people: 12, window: "last_hour" };
const routes = { "GET /v1/community/recent": ok(pageOf([cycling])), "GET /v1/activities/": ok(pageOf([])) };

const impact = ok({ period: "today", since: null, people: 209, amounts_shown: true, logs: 464, impact: { co2_kg: 359 }, cheers: 49 });

/** How many plants lean or sway: their second and third turns (the first is how they stand). */
const turned = (page: Page) =>
  page.getByTestId("scene-box").evaluate((box) => {
    const plants = Array.from(box.querySelectorAll<HTMLElement>("*")).filter((node) => (node.style.transform.match(/rotate/g) ?? []).length === 3);
    return plants.filter((node) => Array.from(node.style.transform.matchAll(/rotate\(([^)]+)deg\)/g)).slice(1).some((turn) => Math.abs(Number(turn[1])) > 0.05)).length;
  });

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

  test("plants lean away from the pointer, and stand up again", async ({ page }) => {
    await serveApi(page, { ...routes, "GET /v1/community/impact": impact });
    await page.goto("/together");
    await expect(page.getByTestId("scene-sprout").first()).toBeVisible();
    // Past the growing in and the breeze: nothing moves by itself.
    await expect.poll(() => turned(page), { timeout: 15_000 }).toBe(0);
    const box = await page.getByTestId("scene-box").boundingBox();
    if (!box) throw new Error("no scene");
    await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.75, { steps: 4 });
    await expect.poll(() => turned(page)).toBeGreaterThan(2);
    expect(await turned(page), "only the ones near it").toBeLessThan(30);
    // Up into the numbers: the scene lets go.
    await page.mouse.move(box.x + 60, box.y - 120);
    await expect.poll(() => turned(page), { timeout: 10_000 }).toBe(0);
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
    return ok({ period, since: null, people: people[period] ?? 0, amounts_shown: true, logs: 464, impact: { co2_kg: 359 }, cheers: 49 });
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

const ride = {
  id: "a1",
  title: "Cycle instead of driving",
  description: "Any trip you'd otherwise drive.",
  category: "TRANSPORT",
  points: 5,
  image_url: null,
  metadata_schema: { type: "object", properties: { distance_km: { type: "number", minimum: 0.1, maximum: 500 } }, required: ["distance_km"] },
  impact: { co2_kg: { per: "distance_km", amount: 0.17 } },
  scoring_rule: "fixed",
  daily_limit: null,
  cooldown_seconds: null,
  is_active: true,
};
const counted = {
  id: "s1",
  activity_id: "a1",
  earned_points: 5,
  impact: { co2_kg: 0.85 },
  today: { day: "2026-12-25", logs: 1, impact: { co2_kg: 0.85 } },
  together: { activity_id: "a1", people: 48, amounts_shown: true, others: 47, logs: 61, impact: { co2_kg: 141 }, others_logs: 60, others_impact: { co2_kg: 140 }, includes_this_log: true, cheers: 3 },
};

test("logging with the keyboard: the form on its meadow, then the moment with your sprout", async ({ page }) => {
  await serveApi(page, { ...routes, "GET /v1/activities/a1": ok(ride), "POST /v1/activities/log": { status: 201, body: counted } });
  await page.goto("/log/a1");
  await check(page, "log-form");
  await page.getByLabel("Distance (km)").fill("5");
  await page.getByRole("button", { name: "Log it" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("moment-heading")).toBeFocused();
  await expect(page.getByTestId("moment-heading")).toHaveText(/You and 47 others/);
  await expect(page.getByTestId("ground-mine-sprout")).toBeVisible();
  await check(page, "log-moment");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "See everyone together" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/together");
});

test("logging on a wide window: the side navigation stays, and an item goes to its tab without piling up history", async ({ page, isMobile }) => {
  test.skip(isMobile, "phones have the back arrow only");
  await serveApi(page, { ...routes, "GET /v1/activities/": ok(pageOf([ride])), "GET /v1/activities/a1": ok(ride), "POST /v1/activities/log": { status: 201, body: counted } });
  const nav = page.getByRole("navigation", { name: "Main" });
  const open = async () => {
    await page.getByRole("button", { name: /^Cycle instead of driving/ }).click();
    await expect(page).toHaveURL("/log/a1");
  };
  await page.goto("/log");
  const tab = await page.getByTestId("tab-log").boundingBox();
  await open();
  await expect(nav.getByRole("link")).toHaveText([/Together$/, /Log something good$/, /Me$/]); // an icon first
  await expect(nav.getByRole("link", { name: "Log something good" })).toHaveAttribute("aria-current", "true");
  expect(await page.getByTestId("nav-log").boundingBox(), "nothing jumps").toEqual(tab);
  // The form is in the middle of what's left, and keeps its values at every width.
  const form = await page.getByTestId("log-form").boundingBox();
  expect(form && form.x + form.width / 2).toBeCloseTo(256 + (1280 - 256) / 2, 0);
  await page.getByLabel("Distance (km)").fill("5");
  await page.setViewportSize({ width: 390, height: 800 });
  await expect(nav).toHaveCount(0);
  await expect(page.getByLabel("Distance (km)")).toHaveValue("5");
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect(page.getByLabel("Distance (km)")).toHaveValue("5");
  await check(page, "log-wide");
  // By keyboard: the navigation, then Back.
  await page.getByTestId("nav-me").focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Back" })).toBeFocused();
  // Log goes to the grid, and the next form is a clean one.
  await nav.getByRole("link", { name: "Log something good" }).click();
  await expect(page).toHaveURL("/log");
  await expect(page.getByTestId("tab-log")).toHaveAttribute("aria-selected", "true");
  const before = await page.evaluate(() => history.length);
  for (let round = 0; round < 3; round += 1) {
    await open();
    await expect(page.getByLabel("Distance (km)")).toHaveValue("");
    await nav.getByRole("link", { name: "Log something good" }).click();
    await expect(page).toHaveURL("/log");
  }
  expect(await page.evaluate(() => history.length), "history doesn't grow").toBeLessThanOrEqual(before + 1);
  // From the moment, by keyboard; and from an address opened directly, with no tabs behind it.
  await open();
  await page.getByLabel("Distance (km)").fill("5");
  await page.getByRole("button", { name: "Log it" }).click();
  await expect(page.getByTestId("moment-heading")).toBeFocused();
  await page.getByTestId("nav-me").focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/me");
  await expect(page.getByTestId("tab-me")).toHaveAttribute("aria-selected", "true");
  await page.goto("/log/a1");
  await nav.getByRole("link", { name: "Together" }).click();
  await expect(page).toHaveURL("/together");
  await expect(page.getByTestId("tab-together")).toHaveAttribute("aria-selected", "true");
});

test("the seed drop: words and focus first, and right however it's cut short", async ({ page }) => {
  let logs = 0;
  await serveApi(page, {
    ...routes,
    "GET /v1/activities/": ok(pageOf([ride])),
    "GET /v1/activities/a1": ok(ride),
    "POST /v1/activities/log": async () => {
      logs += 1;
      await page.waitForTimeout(200); // time for a second tap
      return { status: 201, body: counted };
    },
  });
  await page.goto("/log/a1");
  // What's there in the first frame of the moment.
  await page.evaluate(() => {
    const look = () => {
      const heading = document.querySelector('[data-testid="moment-heading"]');
      const mine = document.querySelector<HTMLElement>('[data-testid="ground-mine-sprout"]');
      if (!heading || !mine) return requestAnimationFrame(look);
      Object.assign(window, { first: { words: heading.textContent, focused: document.activeElement === heading, scale: Number(/scale\(([^)]+)\)/.exec(mine.style.transform)?.[1]) } });
      return undefined;
    };
    look();
  });
  const grown = () => page.getByTestId("ground-mine-sprout").evaluate((node) => Number(/scale\(([^)]+)\)/.exec((node as HTMLElement).style.transform)?.[1] ?? 1));
  await page.getByLabel("Distance (km)").fill("5");
  await page.getByRole("button", { name: "Log it" }).dblclick();
  await expect(page.getByTestId("moment-heading")).toBeFocused();
  const first = await page.evaluate(() => (window as unknown as { first: { words: string; focused: boolean; scale: number } }).first);
  expect(first.words).toContain("You and 47 others");
  expect(first.focused).toBe(true);
  expect(first.scale, "yours is still to grow").toBeLessThan(0.1);
  // Mid-fall: another one, which plants its own.
  await page.getByRole("button", { name: "Log another" }).click();
  await page.getByLabel("Distance (km)").fill("7");
  await page.getByRole("button", { name: "Log it" }).click();
  await expect(page.getByTestId("together-moment")).toBeVisible();
  // Mid-fall again: away, and back to a clean form.
  await page.getByText("Back", { exact: true }).click();
  await expect(page).toHaveURL("/log");
  await page.getByRole("button", { name: /^Cycle instead of driving/ }).click();
  await expect(page).toHaveURL("/log/a1");
  await expect(page.getByLabel("Distance (km)")).toHaveValue("");
  await page.getByLabel("Distance (km)").fill("2");
  await page.getByRole("button", { name: "Log it" }).click();
  await expect.poll(grown, { timeout: 15_000 }).toBe(1);
  await expect(page.getByTestId("ground-falling")).toHaveCSS("opacity", "0");
  expect(logs, "one for each, never two for a double tap").toBe(3);
});

test("Me: your profile on a meadow that grows in once and isn't read out", async ({ page }) => {
  await serveApi(page, { ...routes, "GET /v1/users/me": ok({ ...profile, display_name: "Maximiliana Wolfeschlegelsteinhausenbergerdorff de la Vega y Montenegro-Bartholomew" }) });
  await page.goto("/me");
  const header = page.getByTestId("profile-header");
  await expect(header).toBeVisible();
  // The narrow phone has no moon at all.
  const sky = page.getByTestId("me-band-sky");
  const [name, moon] = [await header.boundingBox(), (await sky.count()) > 0 ? await sky.boundingBox() : null];
  if (name && moon) expect(name.x + name.width <= moon.x || name.y >= moon.y + moon.height, "a long name stays clear of the moon").toBe(true);
  const smallest = () =>
    page.getByTestId("ground-neighbour").evaluateAll((all) => Math.min(...all.map((node) => Number(/scale\(([^)]+)\)/.exec((node as HTMLElement).style.transform)?.[1] ?? 1))));
  await expect.poll(smallest, { timeout: 15_000 }).toBe(1);
  await expect(page.getByTestId("me-meadow")).toHaveAttribute("aria-hidden", "true");
  // Away and back: still grown.
  await page.getByTestId("tab-together").click();
  await expect(page.getByTestId("scene-sprout").first()).toBeVisible();
  await page.getByTestId("tab-me").click();
  expect(await smallest()).toBe(1);
  await check(page, "me-meadow");
});

test("impact tiles: under the band or in it, side by side, filling their rows at every width", async ({ page }) => {
  const three = { co2_kg: 359, water_l: 1520, waste_kg: 52.7 };
  const day = (from: number) => new Date(Date.now() + from * 86_400_000).toISOString().slice(0, 10);
  const goal = { id: "g", title: "10,000 kg of CO₂ saved together", metric: "co2_kg", target: 10000, progress: 6840, progress_shown: true, starts_on: day(-20), ends_on: day(7), state: "in_progress" };
  await serveApi(page, { ...routes, "GET /v1/community/impact": ok({ ...impact.body, impact: three }), "GET /v1/community/goal": ok({ goal }) });
  await page.goto("/together");
  const place = async (id: string) => {
    const box = await page.getByTestId(id).boundingBox();
    if (!box) throw new Error(`no ${id}`);
    return { ...box, right: box.x + box.width, bottom: box.y + box.height };
  };
  for (const width of [320, 900, 1100]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(page.getByTestId("metric-waste_kg")).toBeVisible();
    const [band, tiles, co2, water, waste, bar] = await Promise.all(["together-band", "impact-tiles", "metric-co2_kg", "metric-water_l", "metric-waste_kg", "goal-bar"].map(place));
    if (!band || !tiles || !co2 || !water || !waste || !bar) throw new Error("missing");
    expect(co2.y).toBeGreaterThan(band.bottom);
    expect(water).toMatchObject({ y: co2.y, height: co2.height });
    expect(waste.bottom, "the goal comes after").toBeLessThan(bar.y);
    expect(Math.abs(waste.right - tiles.right), "the last tile ends where the content does").toBeLessThan(1);
    if (width !== 1100) expect(Math.abs(water.right - tiles.right)).toBeLessThan(1);
    if (width === 1100) expect(waste.y).toBe(co2.y);
    else expect(waste).toMatchObject({ x: co2.x });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
  // The bar slid in to 68%.
  const filled = async () => {
    const [well, fill] = [await place("goal-bar"), await place("goal-bar-fill")];
    return Math.round((100 * (fill.right - well.x)) / well.width);
  };
  await expect.poll(filled, { timeout: 15_000 }).toBe(68);
  await page.setViewportSize({ width: 390, height: 900 });
  await check(page, "impact-tiles");
  // The smallest phone still shows the top of the first tiles.
  await page.setViewportSize({ width: 320, height: 640 });
  expect((await place("metric-co2_kg")).y + 16).toBeLessThanOrEqual((await place("tab-together")).y);
  // On the widest, in the band: beside the number, the odd one across.
  await page.setViewportSize({ width: 1280, height: 900 });
  // They leave the page and come back inside the band: measured only once they're there.
  await expect(page.getByTestId("together-band").getByTestId("metric-waste_kg")).toBeVisible();
  await expect.poll(async () => (await place("metric-co2_kg")).height).toBe(138);
  const [band, co2, water, waste] = [await place("together-band"), await place("metric-co2_kg"), await place("metric-water_l"), await place("metric-waste_kg")];
  expect(co2.y - band.y).toBe(32);
  expect(band.right - water.right).toBe(32);
  expect(waste).toMatchObject({ x: co2.x, width: 404 });
  await check(page, "band-tiles");
});

test("the widest band: nothing touches the moon, and the page under it never moves", async ({ page, isMobile }) => {
  test.skip(isMobile, "tiles stand in the band from 1220 px");
  const four = { co2_kg: 98765, water_l: 1234567, waste_kg: 9876, trees: 1234567 };
  const periods: Record<string, object> = {
    today: { people: 9_999, amounts_shown: true, logs: 1_234_567, cheers: 1_234_567, impact: four },
    week: { people: 123_456_789, amounts_shown: true, logs: 123_456_789, cheers: 123_456_789, impact: { co2_kg: 1 } },
    month: { people: 0, amounts_shown: true, logs: 0, cheers: 0, impact: {} },
    all: { people: 3, amounts_shown: true, logs: 3, cheers: 0, impact: { co2_kg: 3, trees: 2 } },
  };
  let open: (() => void) | undefined;
  const held = new Promise<void>((resolve) => (open = resolve));
  await serveApi(page, {
    ...routes,
    "GET /v1/users/me": ok({ ...profile, settings: { ...profile.settings, units: "imperial" } }),
    "GET /v1/community/impact": async (query) => {
      const period = query.get("period") ?? "today";
      if (period === "today") await held;
      return ok({ period, since: null, ...periods[period] });
    },
  });
  await page.setViewportSize({ width: 1220, height: 900 });
  await page.goto("/together");
  const box = async (id: string) => {
    const found = await page.getByTestId(id).first().boundingBox();
    if (!found) throw new Error(`no ${id}`);
    return found;
  };
  await expect(page.getByLabel("Loading what it adds up to")).toBeVisible();
  const loading = { moon: await box("together-band-sky"), band: await box("together-band") };
  open?.();
  await expect(page.getByTestId("impact")).toBeVisible();
  expect({ moon: await box("together-band-sky"), band: await box("together-band") }, "loading takes the same room").toEqual(loading);
  for (const width of [1220, 1280, 1440, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    for (const [name, words] of [["Today", "today"], ["This week", "this week"], ["This month", null], ["All time", "so far"]] as const) {
      await page.getByRole("radio", { name }).click();
      await expect(words ? page.getByText(`people took part ${words}`, { exact: true }) : page.getByTestId("impact-empty")).toBeVisible();
      expect((await box("together-band")).height, `${name} at ${String(width)}`).toBe(loading.band.height);
      if (!words) continue;
      const moon = await box("together-band-sky");
      // Every word, digit and tile in the band, by the room its letters take.
      const touching = await page.getByTestId("together-band").evaluate((band, { x, y, width: wide, height }) => {
        const range = document.createRange();
        const words = document.createTreeWalker(band, NodeFilter.SHOW_TEXT);
        const rects: DOMRect[] = Array.from(band.querySelectorAll('[data-testid^="metric-"], [role="radiogroup"]')).map((node) => node.getBoundingClientRect());
        while (words.nextNode()) {
          range.selectNodeContents(words.currentNode);
          rects.push(...Array.from(range.getClientRects()));
        }
        return rects.filter((rect) => rect.left < x + wide && rect.right > x && rect.top < y + height && rect.bottom > y).length;
      }, moon);
      expect(touching, `${name} at ${String(width)}`).toBe(0);
    }
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(1920);
});

const long = "Cycle to the farmers' market by the river with the children and their grandparents instead of driving";
for (const [name, title, together] of [
  ["first today", ride.title, { ...counted.together, people: 1, amounts_shown: false, others: 0, others_logs: null, others_impact: null }],
  ["counts missing", ride.title, null],
  ["a long name", long, counted.together],
  ["a long name, counts missing", long, null],
] as const) {
  test(`the fading button never covers words: ${name}`, async ({ page }) => {
    await serveApi(page, { ...routes, "GET /v1/activities/a1": ok({ ...ride, title }), "POST /v1/activities/log": { status: 201, body: { ...counted, together } } });
    await page.goto("/log/a1");
    await page.getByLabel("Distance (km)").fill("5");
    await page.getByRole("button", { name: "Log it" }).click();
    const moment = page.getByTestId("together-moment");
    await expect(moment.getByText(/^Your part/)).toBeVisible();
    // It fades where it stands, so its place says it all.
    const button = await page.getByTestId("ground-button").boundingBox();
    const words = await moment.evaluate((card) => Math.max(...Array.from(card.querySelectorAll("*")).filter((node) => node.children.length === 0 && node.textContent).map((node) => node.getBoundingClientRect().bottom)));
    expect(button?.y).toBeGreaterThanOrEqual(words);
  });
}

test("scrolling: a finger on the meadow scrolls the page, and the hills behind sink a little", async ({ page, isMobile }) => {
  await serveApi(page, { ...routes, "GET /v1/community/impact": impact });
  await page.setViewportSize({ width: isMobile ? 320 : 1000, height: 560 });
  await page.goto("/together");
  await expect(page.getByTestId("scene-sprout").first()).toBeVisible();
  const box = await page.getByTestId("scene-box").boundingBox();
  if (!box) throw new Error("no scene");
  const sunk = () => page.getByTestId("scene-box").evaluate((node) => Array.from(node.children).map((layer) => Number(/translateY\(([\d.]+)px\)/.exec((layer as HTMLElement).style.transform)?.[1] ?? 0)));
  expect(await sunk()).toEqual([0, 0, 0, 0, 0]);
  const at = { x: Math.round(box.x + box.width / 2), y: Math.round(Math.min(500, box.y + box.height / 2)) };
  if (isMobile) {
    const session = await page.context().newCDPSession(page);
    await session.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [at] });
    for (let up = 20; up <= 300; up += 20) await session.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ ...at, y: at.y - up }] });
    await session.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  } else {
    await page.mouse.move(at.x, at.y);
    await page.mouse.wheel(0, 260);
  }
  // The far hill 12 px, the middle one and what stands on it 6, the near ones not at all.
  await expect.poll(sunk).toEqual([12, 6, 0, 6, 0]);
});

const titles = ["Cycle instead of driving", "Take the bus or train", "Eat a meat-free meal", "Refill a water bottle", "Line-dry the laundry", "Pick up litter", "Compost food scraps", "Take a shorter shower", "Wash clothes cold", "Plant a tree"];
const catalogue = Array.from({ length: 30 }, (_, index) => ({ ...ride, id: `c${String(index)}`, title: index === 3 ? long : `${titles[index % 10] ?? ""} ${String(index)}`, category: ["TRANSPORT", "FOOD", "WASTE", "ENERGY", "WATER"][index % 5] }));

test("Log: tiles in columns at every width, and the rest by keyboard", async ({ page }) => {
  await serveApi(page, { ...routes, "GET /v1/activities/": ok(pageOf(catalogue)), "GET /v1/me/favourites": ok({ items: catalogue.slice(0, 12) }) });
  await page.goto("/log");
  const tiles = page.getByTestId("catalogue-activity");
  const favourites = page.getByTestId("favourite");
  await expect(tiles).toHaveCount(24);
  const inFirstRow = (all: Locator) => all.evaluateAll((nodes) => nodes.filter((node) => node.getBoundingClientRect().y === nodes[0]?.getBoundingClientRect().y).length);
  for (const [width, columns, small, shown] of [[320, 1, 1, 4], [390, 2, 2, 4], [900, 3, 4, 8], [1280, 3, 4, 8]] as const) {
    await page.setViewportSize({ width, height: 900 });
    await expect(favourites).toHaveCount(shown);
    await expect.poll(async () => [await inFirstRow(tiles), await inFirstRow(favourites)], { message: `columns at ${String(width)}` }).toEqual([columns, small]);
    // Nothing cut off: the longest title is inside its tile, below the picture, and above its category.
    const [tile, title, category] = await tiles.nth(3).evaluate((node) => [node, ...Array.from(node.querySelectorAll('[dir="auto"]'))].map((part) => part.getBoundingClientRect()).map(({ top, bottom }) => ({ top, bottom })));
    if (!tile || !title || !category) throw new Error("no tile");
    expect(title.top).toBeGreaterThan(tile.top + 60);
    expect(title.bottom).toBeLessThanOrEqual(category.top);
    expect(category.bottom).toBeLessThan(tile.bottom);
    await check(page, `log-tiles-${String(width)}`);
  }
  await page.getByRole("button", { name: "Show all 12 favourites" }).focus();
  await page.keyboard.press("Enter");
  await expect(favourites).toHaveCount(12);
  await expect(favourites.nth(8)).toBeFocused();
  await page.getByRole("button", { name: "Show all 30 activities" }).focus();
  await page.keyboard.press("Enter");
  await expect(tiles).toHaveCount(30);
  await expect(tiles.nth(24)).toBeFocused();
  await check(page, "log-tiles-all");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/log/c24");
});

test("Log: a tile rises for the keyboard as for a mouse, and stays put with reduce motion", async ({ page, isMobile }) => {
  await serveApi(page, { ...routes, "GET /v1/activities/": ok(pageOf(catalogue.slice(0, 3))) });
  await page.goto("/log");
  const tile = page.getByTestId("catalogue-activity").first();
  // Its own movement, whatever the page scrolls to show it.
  const risen = () => tile.evaluate((node) => -new DOMMatrix(getComputedStyle(node.parentElement ?? node).transform).f);
  await page.getByRole("button", { name: "Choose favourites" }).focus();
  await page.keyboard.press("Tab");
  await expect(tile).toBeFocused();
  await expect.poll(risen).toBe(3);
  await page.keyboard.press("Tab");
  await expect.poll(risen).toBeCloseTo(0, 5);
  if (!isMobile) {
    await tile.hover();
    await expect.poll(risen).toBe(3);
    await page.mouse.move(2, 2);
    await expect.poll(risen).toBeCloseTo(0, 5);
  }
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.keyboard.press("Shift+Tab");
  await expect(tile).toBeFocused();
  await page.waitForTimeout(250);
  expect(await risen()).toBeCloseTo(0, 5);
});
