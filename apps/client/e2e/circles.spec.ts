// Circles (ADR 0013) are switched off by default, in CI's stack too: on the real stack, nothing
// about them may show. On a stack with circles on, that test skips itself. The other tests serve
// the API in place (fakeApi.ts) with circles on. With E2E_SCREENSHOTS set, their screens are kept.
import { expect, request as apiRequest, test, type Page } from "@playwright/test";
import { check } from "./check";
import { circle, CIRCLES_OFF, ok, page as pageOf, refused, serveApi } from "./fakeApi";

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
  const email = `e2e-off-${String(Date.now())}-${test.info().project.name}@example.org`;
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
    for (const path of ["/circles", "/circles/join", "/circles/11111111-1111-4111-8111-111111111111"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { name: "Circles aren't available yet." })).toBeVisible();
      await expect(page.getByTestId("tab-circles")).toHaveCount(0);
    }
    await check(page, "off");
    await page.getByRole("button", { name: "Go to Together" }).click();
    await expect(page.getByTestId("together")).toBeVisible();
  } finally {
    await api.delete("/v1/users/me", { headers, data: { password } });
    await api.dispose();
  }
});

const family = circle("The Okafor family", 6);
const longName = circle("W".repeat(40), 50);

test("my circles: the tab, the list and one circle, by keyboard", async ({ page }) => {
  const routes = await serveApi(page, {
    "GET /v1/circles": ok(pageOf([family, longName, circle("Maple Street neighbours", 1)])),
    [`GET /v1/circles/${family.id}`]: ok(family),
    [`GET /v1/circles/${longName.id}`]: ok(longName),
  });
  await page.goto("/");
  await page.getByTestId("tab-circles").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "My circles" })).toBeVisible();
  await expect(page.getByTestId("tab-circles")).toHaveAttribute("aria-selected", "true");
  await check(page, "list");
  await page.getByRole("button", { name: "The Okafor family, 6 people" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "The Okafor family" })).toBeVisible();
  await expect(page).toHaveURL(`/circles/${family.id}`);
  await expect(page.getByTestId("tab-circles")).toHaveAttribute("aria-selected", "true");
  await check(page, "circle");
  await page.getByTestId("circle").getByRole("button", { name: "Back" }).click();
  await page.getByRole("button", { name: /^W+, 50 people$/ }).click();
  await expect(page.getByRole("heading", { name: longName.name })).toBeVisible();
  await check(page, "circle-long-name");
  // Pressing the tab again goes back to the list.
  await page.getByTestId("tab-circles").click();
  await expect(page.getByRole("heading", { name: "My circles" })).toBeVisible();
  routes["GET /v1/circles"] = ok(pageOf([]));
  await page.goto("/circles");
  await expect(page.getByTestId("circles-empty")).toBeVisible();
  await check(page, "empty");
});

test("join with a code, by keyboard: the circle, the agreement, a name, and the code kept nowhere", async ({ page }) => {
  const code = "7K3M-Q9TX-2BVC-8HNR";
  const seen: string[] = [];
  page.on("request", (request) => seen.push(request.url()));
  page.on("framenavigated", (frame) => seen.push(frame.url()));
  page.on("console", (message) => seen.push(message.text()));
  const preview = { name: family.name, member_count: 6, owner_name: "Grace Okafor", consent_version: 1, already_member: false };
  const routes = await serveApi(page, {
    "GET /v1/circles": ok(pageOf([])),
    "POST /v1/circles/invites/preview": refused(404, "invite_not_found"),
    "POST /v1/circles/join": refused(409, "display_name_required"),
    [`GET /v1/circles/${family.id}`]: ok(family),
  });
  await page.goto("/circles");
  await page.getByRole("button", { name: "I have a code" }).focus();
  await page.keyboard.press("Enter");
  const join = page.getByTestId("circle-join");
  await join.getByLabel("Invite code").fill(code);
  await page.keyboard.press("Enter");
  await expect(join.getByText(/^This invite doesn't work/)).toBeVisible();
  await expect(join.getByLabel("Invite code")).toBeFocused();
  await check(page, "join-refused");
  routes["POST /v1/circles/invites/preview"] = ok(preview);
  await page.keyboard.press("Enter");
  await expect(join.getByText("Grace Okafor's circle · 6 people")).toBeVisible();
  await check(page, "join-preview");
  await join.getByRole("checkbox").focus();
  await page.keyboard.press("Space");
  await join.getByRole("button", { name: "Join this circle" }).click();
  await expect(join.getByLabel("Your name")).toBeFocused();
  await check(page, "join-name");
  routes["PATCH /v1/users/me"] = ok({ message: "Saved" });
  routes["POST /v1/circles/join"] = { status: 201, body: family };
  await join.getByLabel("Your name").fill("Ada");
  await join.getByRole("button", { name: "Join this circle" }).click();
  await expect(page.getByRole("heading", { name: "You're in" })).toBeVisible();
  await check(page, "joined");
  await page.getByRole("button", { name: "Open the circle" }).click();
  await expect(page).toHaveURL(`/circles/${family.id}`);
  const kept = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage, history.state, document.cookie]));
  expect([...seen, kept].join(" ")).not.toContain(code);
});

test("start a circle, by keyboard: its name, the agreement, then the invite", async ({ page }) => {
  const mine = circle("Maple Street neighbours", 1, { my_role: "owner" });
  const routes = await serveApi(page, {
    "GET /v1/circles": ok({ ...pageOf([]), consent_version: 1 }),
    "POST /v1/circles": refused(503, "names_unavailable"),
    [`GET /v1/circles/${mine.id}`]: ok(mine),
  });
  await page.goto("/circles");
  await page.getByRole("button", { name: "Start a circle" }).press("Enter");
  await expect(page).toHaveURL("/circles/new");
  const form = page.getByTestId("circle-new");
  await expect(form.getByText("Draft wording, not final")).toBeVisible();
  await check(page, "start");
  await form.getByRole("checkbox").press("Space");
  await form.getByRole("button", { name: "Start the circle" }).press("Enter");
  await expect(form.getByLabel("Circle name")).toBeFocused();
  await page.keyboard.type(mine.name);
  await form.getByRole("button", { name: "Start the circle" }).press("Enter");
  await expect(form.getByText(/^We can't look up names just now/)).toBeVisible();
  await check(page, "start-names-down");
  routes["POST /v1/circles"] = refused(409, "display_name_required");
  await form.getByRole("button", { name: "Start the circle" }).press("Enter");
  await expect(form.getByLabel("Your name")).toBeFocused();
  await check(page, "start-name");
  routes["PATCH /v1/users/me"] = ok({ message: "Saved" });
  routes["POST /v1/circles"] = { status: 201, body: mine };
  await page.keyboard.type("Ada");
  await form.getByRole("button", { name: "Start the circle" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Your circle is here" })).toBeVisible();
  await check(page, "started");
  await page.getByRole("button", { name: "Invite people" }).press("Enter");
  await expect(page.getByTestId("invite-sheet").getByRole("heading", { name: "Invite people" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page).toHaveURL(`/circles/${mine.id}`);
  routes["GET /v1/circles"] = ok({ ...pageOf([1, 2, 3].map((people) => ({ ...mine, id: String(people) }))), consent_version: 2 });
  await page.goto("/circles/new");
  await expect(page.getByText(/doesn't have the new words/)).toBeVisible();
  await check(page, "start-limit-and-new-words");
});

test("no answer when starting a circle: trying again, by keyboard, sends the same key", async ({ page }) => {
  const mine = circle("Maple Street neighbours", 1, { my_role: "owner" });
  const keys: (string | undefined)[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/v1/circles")) keys.push(request.headers()["idempotency-key"]);
  });
  // No answer to the first try: fakeApi's 503.
  const routes = await serveApi(page, { "GET /v1/circles": ok({ ...pageOf([]), consent_version: 1 }) });
  await page.goto("/circles/new");
  const form = page.getByTestId("circle-new");
  await form.getByRole("checkbox").press("Space");
  await form.getByLabel("Circle name").fill(mine.name);
  const start = form.getByRole("button", { name: "Start the circle" });
  await start.press("Enter");
  await expect(form.getByText(/^No answer came/)).toBeVisible();
  await check(page, "start-no-answer");
  routes["POST /v1/circles"] = refused(409, "idempotency_key_reused");
  await expect(start).toBeEnabled();
  await start.press("Enter");
  await expect(form.getByText("Your circle already started. You'll find it in My circles.")).toBeVisible();
  await check(page, "start-already");
  routes["POST /v1/circles"] = { status: 201, body: mine };
  await expect(start).toBeEnabled();
  await start.press("Enter");
  await expect(page.getByRole("heading", { name: "Your circle is here" })).toBeVisible();
  expect(keys).toHaveLength(3);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).not.toBe(keys[0]);
});

test("the owner's invite, by keyboard: a code to copy, gone once the sheet closes", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const mine = circle(family.name, 1, { my_role: "owner" });
  const invite = `/v1/circles/${mine.id}/invite`;
  await serveApi(page, {
    "GET /v1/circles": ok(pageOf([mine])),
    [`GET /v1/circles/${mine.id}`]: ok(mine),
    [`PUT ${invite}`]: ok({ code: "7K3MQ9TX2BVC8HNR", expires_at: "2027-01-01T10:00:00Z" }),
    [`DELETE ${invite}`]: { status: 204 },
  });
  await page.goto(`/circles/${mine.id}`);
  const opener = page.getByRole("button", { name: "Invite", exact: true });
  await opener.focus();
  await check(page, "circle-owner");
  await page.keyboard.press("Enter");
  const sheet = page.getByTestId("invite-sheet");
  await expect(sheet.getByRole("heading", { name: "Invite people" })).toBeFocused();
  await expect(sheet, "the theme's colours reach the sheet").not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await check(page, "invite");
  await sheet.getByRole("button", { name: "Make a code" }).press("Enter");
  await expect(sheet.getByText("7K3M-Q9TX-2BVC-8HNR")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(sheet.getByRole("button", { name: "Copy" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(sheet.getByText("Copied.")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("7K3M-Q9TX-2BVC-8HNR");
  await check(page, "invite-code");
  await sheet.getByRole("button", { name: "Make a new code" }).press("Enter");
  await check(page, "invite-replace");
  await sheet.getByRole("button", { name: "Keep the code" }).press("Enter");
  // More than fits a very small screen scrolls, down to Close.
  const size = page.viewportSize() ?? { width: 320, height: 640 };
  await page.setViewportSize({ width: 320, height: 320 });
  await sheet.getByRole("button", { name: "Close" }).scrollIntoViewIfNeeded();
  await expect(sheet.getByRole("button", { name: "Close" })).toBeInViewport({ ratio: 1 });
  await page.setViewportSize(size);
  await page.keyboard.press("Escape");
  await expect(sheet).toHaveCount(0);
  await expect(opener).toBeFocused();
  await expect(page.locator("body")).not.toContainText("7K3M");
  await opener.press("Enter");
  await expect(sheet).toBeVisible();
  await page.goBack();
  await expect(sheet).toHaveCount(0);
});

test("a link to a circle: it opens with the list behind it, or isn't available to me", async ({ page }) => {
  await serveApi(page, { "GET /v1/circles": ok(pageOf([family])), [`GET /v1/circles/${family.id}`]: ok(family), "GET /v1/circles/gone": CIRCLES_OFF });
  await page.goto(`/circles/${family.id}`);
  await expect(page.getByTestId("circle").getByText("6 people")).toBeVisible();
  await page.getByTestId("circle").getByRole("button", { name: "Back" }).click();
  await expect(page.getByRole("heading", { name: "My circles" })).toBeVisible();
  await page.goto("/circles/gone");
  await expect(page.getByRole("heading", { name: "This circle isn't available to you" })).toBeVisible();
  await check(page, "not-available");
  await page.getByRole("button", { name: "See my circles" }).click();
  await expect(page.getByRole("heading", { name: "My circles" })).toBeVisible();
});

test("not known to be on: no flash of a tab while loading, none after an error", async ({ page }) => {
  await serveApi(page, { "GET /v1/circles": refused(503, "unavailable") });
  await page.goto("/circles");
  await expect(page.getByLabel("Loading", { exact: true })).toBeVisible();
  await expectNoTrace(page);
  await expect(page.getByText("We couldn't load this page")).toBeVisible({ timeout: 20_000 });
  await expectNoTrace(page);
  await check(page, "error");
});

test("signing out drops my circles: the next person sees none of them", async ({ page }) => {
  const routes = await serveApi(page, { "GET /v1/circles": ok(pageOf([family])), "POST /v1/auth/logout": { status: 204 } });
  await page.goto("/circles");
  await expect(page.getByText(family.name)).toBeVisible();
  await page.getByTestId("tab-me").click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  // The next person's list fails: nothing left over may stand in for it.
  routes["GET /v1/circles"] = refused(503, "unavailable");
  await page.getByRole("button", { name: "I already have an account" }).click();
  await page.getByLabel("Email", { exact: true }).fill("grace@example.org");
  await page.getByLabel("Password", { exact: true }).fill("A long & happy password 6");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByTestId("together")).toBeVisible();
  await expectNoTrace(page);
  await expect(page.getByText(family.name)).toHaveCount(0);
});
