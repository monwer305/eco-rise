// People in a circle, with the API served in place (fakeApi.ts).
import { expect, test } from "@playwright/test";
import { check } from "./check";
import { circle, ok, page as pageOf, serveApi } from "./fakeApi";

const mine = circle("The Okafor family", 5);
const base = `/v1/circles/${mine.id}`;
const member = (id: string, name: string | null, more: object = {}) => ({ id, name, role: "member", is_me: false, ...more });
const members = [member("m1", "Ada", { is_me: true }), member("m2", "Grace Okafor", { role: "owner" }), member("m3", "Tom"), member("m4", "W".repeat(80)), member("m5", null)];

test("people, by keyboard: names and nothing else", async ({ page }) => {
  await serveApi(page, { "GET /v1/circles": ok(pageOf([mine])), [`GET ${base}`]: ok(mine), [`GET ${base}/members`]: ok(pageOf(members)) });
  await page.goto(`/circles/${mine.id}`);
  await page.getByRole("button", { name: "See who's here" }).press("Enter");
  await expect(page).toHaveURL(`/circles/${mine.id}/people`);
  await expect(page.getByTestId("tab-circles")).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText("Tom")).toBeVisible();
  await check(page, "people");
});
