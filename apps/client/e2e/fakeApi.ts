// A gateway served inside the page, for what the stack can't show (CI runs with circles off):
// someone is signed in, and tests say what circles answer. No stack needed. Nothing here talks
// to a real server.
import type { Page, Route } from "@playwright/test";
import type { Schemas } from "@ecorise/api-client";

export type Circle = Schemas["Circle"];
export interface Answer {
  status: number;
  body?: object;
}
/** What a route answers; a function when it depends on the query. */
type Routes = Record<string, Answer | ((query: URLSearchParams) => Answer | Promise<Answer>)>;

export const page = (items: object[]) => ({ items, total: items.length, limit: 200, offset: 0 });
export const ok = (body: object): Answer => ({ status: 200, body });
export const refused = (status: number, code: string): Answer => ({ status, body: { error: { code, message: "Refused" } } });
export const CIRCLES_OFF = refused(404, "not_found");

/** A circle's page while it has no numbers; the list ignores these. */
const quiet = { numbers: { state: "too_few_members", first_shown_on: null, updated_on: null, this_week: null, last_week: null }, challenge: null, previous_challenge: null };

export function circle(name: string, people: number, change: Partial<Circle> = {}): Circle {
  const id = `11111111-1111-4111-8111-${String(name.length * 1000 + people).padStart(12, "0")}`;
  return {
    id,
    name,
    time_zone: "Europe/Berlin",
    created_at: "2026-12-20T10:00:00Z",
    member_count: people,
    my_role: "member",
    my_member_id: "22222222-2222-4222-8222-222222222222",
    show_pair_totals: false,
    invite_expires_at: null,
    ...quiet,
    ...change,
  };
}

const AT = "2026-12-22T10:00:00Z";
const notifications = { cheers: true, milestones: true, weekly_story: true, product_email: false };
export const profile = {
  ...{ id: "8c0c1d55-7d7b-4c2c-8bde-2a8f2c1f3c11", email: "ada@example.org", display_name: "Ada", visibility: "anonymous" },
  ...{ email_verified: true, roles: ["user"], avatar_url: null, is_active: true, created_at: AT, updated_at: AT },
  settings: { units: "metric", time_zone: "UTC", language: "en", notifications },
};
const empty = ok(page([]));
const tokens = ok({ access_token: "access", refresh_token: null, token_type: "bearer" });

/** Serves the API to `target`; change `routes` ("GET /v1/circles") at any time. */
export async function serveApi(target: Page, given: Routes): Promise<Routes> {
  const routes: Routes = {
    "POST /v1/auth/refresh": tokens,
    "POST /v1/auth/login": tokens,
    "GET /v1/users/me": ok(profile),
    "GET /v1/community/impact": ok({ period: "today", since: null, people: 209, amounts_shown: true, logs: 464, impact: { co2_kg: 359 }, cheers: 49 }),
    "GET /v1/community/goal": ok({ goal: null }),
    ...Object.fromEntries(["community/recent", "community/activities", "activities/", "me/favourites", "circles/reportable"].map((path) => [`GET /v1/${path}`, empty])),
    ...given,
  };
  await target.route(/\/v1\//, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const found = routes[`${request.method()} ${url.pathname}`] ?? refused(503, "unavailable");
    const answer = typeof found === "function" ? await found(url.searchParams) : found;
    const headers = { "Access-Control-Allow-Origin": new URL(target.url()).origin, "Access-Control-Allow-Credentials": "true" };
    if (answer.body) await route.fulfill({ status: answer.status, headers, json: answer.body });
    else await route.fulfill({ status: answer.status, headers });
  });
  return routes;
}
