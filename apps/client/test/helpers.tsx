// Test helpers: a mock gateway (no network), an in-memory refresh-token store, and rendering
// inside the app's providers.
import { ThemeProvider } from "@ecorise/ui";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react-native";
import type { ReactElement } from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { OnboardingProvider } from "../src/features/onboarding";
import { SessionProvider } from "../src/session/SessionProvider";
import { Session, type CrossTab, type CrossTabEvent, type RefreshTokenStore } from "../src/session/session";

export const BASE_URL = "http://api.test";

export function json(status: number, body?: unknown, headers: Record<string, string> = {}): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

export function apiError(status: number, code: string, message: string, extra: Record<string, unknown> = {}): Response {
  return json(status, { error: { code, message, ...extra } });
}

export type Handler = (request: Request) => Response | Promise<Response>;

/** A fake gateway: routes like "POST /v1/auth/login" to a handler or a 200 JSON body. No community goal or recent groups unless a test sets them. */
export function mockGateway(given: Record<string, Handler | object>) {
  const routes: Record<string, Handler | object> = {
    "GET /v1/community/goal": { goal: null },
    "GET /v1/community/recent": { items: [], total: 0, limit: 5, offset: 0 },
    ...given,
  };
  const calls: Request[] = [];
  const fetch = jest.fn(async (request: Request) => {
    calls.push(request.clone());
    const key = `${request.method} ${new URL(request.url).pathname}`;
    const route = routes[key];
    if (route === undefined) return apiError(404, "not_found", `No mock for ${key}`);
    if (route instanceof Response) return route.clone();
    return typeof route === "function" ? (route as Handler)(request) : json(200, route);
  });
  const callsTo = (key: string) => calls.filter((request) => `${request.method} ${new URL(request.url).pathname}` === key);
  return { fetch, calls, callsTo, routes };
}

export function memoryStore(initial: string | null = null): RefreshTokenStore & { value: string | null } {
  const store = {
    value: initial,
    get: () => Promise.resolve(store.value),
    set: (token: string) => {
      store.value = token;
      return Promise.resolve();
    },
    clear: () => {
      store.value = null;
      return Promise.resolve();
    },
  };
  return store;
}

/** `waited`: pretend another tab held the refresh lock first. */
export function fakeCrossTab({ waited = false } = {}): CrossTab & {
  published: CrossTabEvent[];
  emit: (event: CrossTabEvent) => void;
  exclusive: number;
  lastOptions: { maxWaitMs?: number } | undefined;
} {
  const listeners = new Set<(event: CrossTabEvent) => void>();
  const tab = {
    published: [] as CrossTabEvent[],
    exclusive: 0,
    lastOptions: undefined as { maxWaitMs?: number } | undefined,
    runExclusive: <T,>(task: (waited: boolean) => Promise<T>, options?: { maxWaitMs?: number }) => {
      tab.exclusive += 1;
      tab.lastOptions = options;
      return task(waited);
    },
    publish: (event: CrossTabEvent) => {
      tab.published.push(event);
    },
    subscribe: (listener: (event: CrossTabEvent) => void) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    emit: (event: CrossTabEvent) => {
      for (const listener of listeners) listener(event);
    },
  };
  return tab;
}

export function makeSession(
  gateway: ReturnType<typeof mockGateway>,
  options: { mode?: "token" | "cookie"; store?: RefreshTokenStore; crossTab?: CrossTab } = {},
) {
  return new Session({
    baseUrl: BASE_URL,
    mode: options.mode ?? "token",
    store: options.store ?? memoryStore(),
    crossTab: options.crossTab ?? fakeCrossTab(),
    fetch: gateway.fetch,
  });
}

export const tokens = { access_token: "access-1", refresh_token: "refresh-2", token_type: "bearer" };

export const profile = {
  id: "8c0c1d55-7d7b-4c2c-8bde-2a8f2c1f3c11",
  email: "ada@example.org",
  display_name: "Ada",
  visibility: "anonymous",
  email_verified: true,
  roles: ["user"],
  avatar_url: null,
  is_active: true,
  created_at: "2026-12-22T10:00:00Z",
  updated_at: "2026-12-22T10:00:00Z",
  settings: {
    units: "metric",
    time_zone: "UTC",
    language: "en",
    notifications: { cheers: true, milestones: true, weekly_story: true, product_email: false },
  },
};

export function together(period: string, people: number, extra: Record<string, unknown> = {}) {
  return { period, since: null, people, amounts_shown: people >= 3, logs: people * 2, impact: { co2_kg: people * 1.5 }, cheers: 0, ...extra };
}

/** Renders inside the app's providers. With `signedIn`, the session is restored first. */
export async function renderWithApp(ui: ReactElement, session: Session) {
  // gcTime Infinity: no garbage-collection timers left running after a test (they kept Jest's
  // workers alive for 5 minutes and Jest force-exited them).
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { retry: false, gcTime: Infinity } },
  });
  const result = await render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <ThemeProvider scheme="light">
        <SessionProvider session={session}>
          <QueryClientProvider client={queryClient}>
            <OnboardingProvider>{ui}</OnboardingProvider>
          </QueryClientProvider>
        </SessionProvider>
      </ThemeProvider>
    </SafeAreaProvider>,
  );
  return { ...result, queryClient };
}
