// What every screen in every state is checked for. With E2E_SCREENSHOTS set, a picture is kept.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SHOTS = process.env.E2E_SCREENSHOTS;

/** Makes the window as tall as the page, so a screenshot shows all of it. */
async function showAll(page: Page) {
  const size = page.viewportSize() ?? { width: 320, height: 640 };
  const hidden = await page.evaluate(() => {
    let node = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
    while (node && getComputedStyle(node).overflowY !== "auto") node = node.parentElement;
    return node ? node.scrollHeight - node.clientHeight : 0;
  });
  await page.setViewportSize({ ...size, height: size.height + hidden });
  return () => page.setViewportSize(size);
}

/** Nothing wider than the screen, axe (WCAG 2 AA), and a screenshot in light and dark. */
export async function check(page: Page, name: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), "overflow in px").toBeLessThanOrEqual(0);
  const restore = SHOTS ? await showAll(page) : null;
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(results.violations.map((violation) => `${name}: ${violation.id}: ${violation.nodes.map((node) => node.html).join(" | ")}`)).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/${test.info().project.name}-${scheme}-${name}.png` });
  }
  await page.emulateMedia({ colorScheme: null });
  await restore?.();
}
