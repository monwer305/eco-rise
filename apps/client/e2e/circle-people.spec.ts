// People in a circle, with the API served in place (fakeApi.ts).
import { expect, test } from "@playwright/test";
import { check } from "./check";
import { circle, ok, page as pageOf, refused, serveApi } from "./fakeApi";

const mine = circle("The Okafor family", 5);
const base = `/v1/circles/${mine.id}`;
const member = (id: string, name: string | null, more: object = {}) => ({ id, name, role: "member", is_me: false, ...more });
const members = [member("m1", "Ada", { is_me: true }), member("m2", "Grace Okafor", { role: "owner" }), member("m3", "Tom"), member("m4", "W".repeat(80)), member("m5", null)];

test("people, by keyboard: names, and a report", async ({ page }) => {
  await serveApi(page, { "GET /v1/circles": ok(pageOf([mine])), [`GET ${base}`]: ok(mine), [`GET ${base}/members`]: ok(pageOf(members)), [`POST ${base}/reports`]: { status: 204 } });
  await page.goto(`/circles/${mine.id}`);
  await page.getByRole("button", { name: "See who's here" }).press("Enter");
  await expect(page).toHaveURL(`/circles/${mine.id}/people`);
  await expect(page.getByTestId("tab-circles")).toHaveAttribute("aria-selected", "true");
  const tom = page.getByRole("button", { name: "Tom" });
  await expect(tom).toBeVisible();
  await check(page, "people");
  await tom.press("Enter");
  const sheet = page.getByTestId("member-sheet");
  await expect(sheet.getByRole("heading", { name: "Tom" })).toBeFocused();
  await check(page, "person");
  await sheet.getByRole("button", { name: "Report to EcoRise" }).press("Enter");
  await page.keyboard.press("Tab");
  await expect(sheet.getByRole("radio", { name: "Harassment" })).toBeFocused();
  await page.keyboard.press("Space");
  await check(page, "report");
  await sheet.getByRole("button", { name: "Report to EcoRise" }).press("Enter");
  await expect(sheet.getByText("Thanks. EcoRise will look at it.")).toBeVisible();
  await check(page, "report-sent");
  await page.keyboard.press("Escape");
  await expect(tom).toBeFocused();
});

test("an owner leaves, by keyboard: who takes over, or close it", async ({ page }) => {
  const owned = { ...mine, my_role: "owner" };
  const routes = await serveApi(page, {
    "GET /v1/circles": ok(pageOf([owned])),
    [`GET ${base}`]: ok(owned),
    [`GET ${base}/members`]: ok(pageOf([...members, member("m6", null)])),
    [`POST ${base}/members/m3/block`]: { status: 204 },
    [`POST ${base}/leave`]: { status: 204 },
  });
  await page.goto(`/circles/${mine.id}/people`);
  await page.getByRole("button", { name: "Tom" }).press("Enter");
  await page.getByTestId("member-sheet").getByRole("button", { name: "Block" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Block Tom?" })).toBeVisible();
  await check(page, "block");
  await page.keyboard.press("Escape");
  const opener = page.getByRole("button", { name: "Leave this circle" });
  await opener.press("Enter");
  const sheet = page.getByTestId("leave-sheet");
  await expect(sheet.getByRole("heading", { name: "Leave this circle?" })).toBeFocused();
  await expect(sheet.getByRole("radio", { name: "A member (2)" })).toBeVisible();
  await sheet.getByRole("checkbox").press("Space");
  await check(page, "leave-owner");
  await sheet.getByRole("button", { name: "Close it for everyone instead" }).press("Enter");
  await check(page, "close-circle");
  await sheet.getByRole("button", { name: "Cancel" }).press("Enter");
  await expect(opener).toBeFocused();
  await opener.press("Enter");
  await sheet.getByRole("radio", { name: "Tom" }).click();
  routes["GET /v1/circles"] = ok(pageOf([]));
  await sheet.getByRole("button", { name: "Leave", exact: true }).press("Enter");
  await expect(sheet.getByRole("heading", { name: "Hand over to Tom?" })).toBeVisible();
  await check(page, "hand-over");
  await sheet.getByRole("button", { name: "Hand over and leave" }).press("Enter");
  await expect(page).toHaveURL("/circles");
  await expect(sheet).toHaveCount(0);
  await expect(page.getByTestId("circles-empty")).toBeVisible();
});

test("the owner renames, removes and lets rejoin, by keyboard", async ({ page }) => {
  const owned = { ...mine, my_role: "owner" };
  const removed = [{ id: "r1", name_then: "W".repeat(40), removed_at: "2026-12-20T10:00:00Z" }, { id: "r2", name_then: null, removed_at: "2026-12-19T10:00:00Z" }];
  await serveApi(page, {
    "GET /v1/circles": ok(pageOf([owned])),
    [`GET ${base}`]: ok(owned),
    [`GET ${base}/members`]: ok(pageOf(members)),
    [`GET ${base}/removals`]: ok(pageOf(removed)),
  });
  await page.goto(`/circles/${mine.id}/people`);
  await expect(page.getByText("Tom")).toBeVisible();
  await check(page, "people-owner");
  await page.getByRole("button", { name: "Tom" }).press("Enter");
  await page.getByRole("button", { name: "Remove from the circle" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Remove Tom?" })).toBeVisible();
  await check(page, "remove");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Rename the circle" }).press("Enter");
  await expect(page.getByTestId("rename-sheet").getByLabel("Circle name")).toHaveValue(mine.name);
  await check(page, "rename");
  await page.keyboard.press("Escape");
  const opener = page.getByRole("button", { name: "Removed people" });
  await opener.press("Enter");
  await expect(page.getByRole("button", { name: /^Let them rejoin: A member/ })).toBeVisible();
  await check(page, "removed-people");
  await page.getByRole("button", { name: /^Let them rejoin: A member/ }).press("Enter");
  await expect(page.getByText(/^Let A member rejoin\?/)).toBeVisible();
  await check(page, "rejoin");
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
});

test("two people: the warning and my tick, by keyboard", async ({ page }) => {
  const pair = { ...mine, member_count: 2, numbers: { state: "pair_not_agreed" }, challenge: null, previous_challenge: null };
  const agreed = { ...pair, show_pair_totals: true };
  const routes = await serveApi(page, { "GET /v1/circles": ok(pageOf([pair])), [`GET ${base}`]: ok(pair), [`GET ${base}/members`]: ok(pageOf([members[0] ?? {}, members[2] ?? {}])) });
  await page.goto(`/circles/${mine.id}`);
  const box = page.getByRole("checkbox", { name: "Show our numbers" });
  await expect(box).not.toBeChecked();
  await check(page, "pair");
  // No answer to the first try (fakeApi's 503), and none to checking on it.
  const down = (request: { method: () => string }) => {
    if (request.method() === "PUT") routes[`GET ${base}`] = refused(503, "unavailable");
  };
  page.on("request", down);
  await box.press("Space");
  await expect(page.getByText("We couldn't check whether that was saved.")).toBeVisible();
  await check(page, "pair-unsure");
  page.off("request", down);
  // The button is off while the app itself still retries; Enter would then land on the tick, which has the focus.
  const again = page.getByRole("button", { name: "Check again" });
  await expect(again).toBeEnabled({ timeout: 15_000 });
  routes[`GET ${base}`] = ok(pair);
  await again.press("Enter");
  await expect(box).not.toBeChecked();
  routes[`PUT ${base}/pair-totals`] = ok(agreed);
  page.on("request", (request) => {
    if (request.method() === "PUT") routes[`GET ${base}`] = ok(agreed);
  });
  await box.press("Space");
  await expect(box).toBeChecked();
  await expect(page.getByText("You've agreed. Numbers show once you both have.")).toBeVisible();
  await check(page, "pair-agreed");
});

test("blocked people in settings: ask, then unblock, by keyboard", async ({ page }) => {
  const block = (id: string, name: string | null) => ({ id, name_then: name, created_at: "2026-12-20T10:00:00Z" });
  const routes = await serveApi(page, {
    "GET /v1/circles": ok(pageOf([])),
    "GET /v1/blocks": ok(pageOf([block("b1", "Tom"), block("b2", null), block("b3", "W".repeat(80))])),
    "DELETE /v1/blocks/b1": { status: 204 },
  });
  await page.goto("/settings");
  const section = page.getByTestId("blocked-people");
  await expect(section.getByText("Tom")).toBeVisible();
  await section.scrollIntoViewIfNeeded();
  await check(page, "blocked");
  await section.getByRole("button", { name: /^Unblock: Tom/ }).press("Enter");
  await expect(section.getByText(/^Unblock Tom\?/)).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(section.getByRole("button", { name: "Unblock", exact: true })).toBeFocused();
  await check(page, "unblock");
  routes["GET /v1/blocks"] = ok(pageOf([]));
  await page.keyboard.press("Enter");
  await expect(section.getByText("You haven't blocked anyone.")).toBeVisible();
});
