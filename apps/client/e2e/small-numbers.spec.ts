// One, two and three people (ADR 0016): people always, amounts from three on. The hidden answers
// carry the API's stand-ins (`logs` = people, no impact, progress 0). Served by fakeApi.ts.
import { expect, test } from "@playwright/test";
import { check } from "./check";
import { ok, page as pageOf, serveApi } from "./fakeApi";

const ride = {
  ...{ id: "a1", title: "Cycle instead of driving", description: null, category: "TRANSPORT", points: 5, image_url: null, is_active: true },
  ...{ metadata_schema: null, impact: { co2_kg: 0.85 }, scoring_rule: "fixed", daily_limit: null, cooldown_seconds: null },
};
const day = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10);

for (const people of [1, 2, 3]) {
  test(`${String(people)} taking part: Together, then a log`, async ({ page }) => {
    const shown = people >= 3;
    const counters = { period: "today", since: null, people, amounts_shown: shown, logs: shown ? 5 : people, impact: shown ? { co2_kg: 4.2 } : {}, cheers: people - 1 };
    const goal = { id: "g", title: "10,000 kg of CO₂ saved together", metric: "co2_kg", target: 10_000, progress: shown ? 42 : 0, progress_shown: shown, starts_on: day(-20), ends_on: day(7), state: "in_progress" };
    const activity = { ...counters, activity_id: "a1", others: people - 1, cheered: false, includes_this_log: true, others_logs: shown ? 4 : null, others_impact: shown ? { co2_kg: 3.35 } : null };
    await serveApi(page, {
      "GET /v1/community/impact": ok(counters),
      "GET /v1/community/goal": ok({ goal }),
      "GET /v1/community/activities": ok(pageOf([{ ...activity, title: ride.title, category: ride.category }])),
      "GET /v1/activities/a1": ok(ride),
      "POST /v1/activities/log": { status: 201, body: { id: "s1", activity_id: "a1", earned_points: 5, impact: { co2_kg: 0.85 }, today: { day: day(0), logs: 1, impact: { co2_kg: 0.85 } }, together: activity } },
    });
    await page.goto("/together");
    const band = page.getByTestId("impact");
    await expect(band.getByText(people === 1 ? "person took part today" : "people took part today")).toBeVisible();
    await expect(band.getByText("Totals show once three people have joined in.")).toHaveCount(shown ? 0 : 1);
    await expect(band.getByText(/good.things/)).toHaveCount(shown ? 1 : 0);
    await expect(page.getByTestId("impact-tiles")).toHaveCount(shown ? 1 : 0);
    await expect(page.getByTestId("comparison")).toHaveCount(shown ? 1 : 0);
    await expect(page.getByTestId("goal-in-progress").getByRole("progressbar")).toHaveCount(shown ? 1 : 0);
    const row = page.getByTestId("community-activity");
    await expect(row.getByText(["1 person", "2 people, 1 cheer", "3 people, 5 times, 2 cheers"][people - 1] ?? "", { exact: true })).toBeVisible();
    await check(page, `together-${String(people)}-people`);
    await page.goto("/log/a1");
    await page.getByRole("button", { name: "Log it" }).click();
    const moment = page.getByTestId("together-moment");
    await expect(page.getByTestId("moment-heading")).toHaveText([/^You're the first/, /^You and 1 other/, /^You and 2 others/][people - 1] ?? "");
    await expect(moment.getByText("We'll add it up once three of us have joined in.")).toHaveCount(people === 2 ? 1 : 0);
    await expect(moment.getByText(/^Together that's/)).toHaveCount(shown ? 1 : 0);
    await expect(moment.getByText("Your part: 0.9 kg CO₂ saved")).toBeVisible();
    await check(page, `moment-${String(people)}-people`);
  });
}
