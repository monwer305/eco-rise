// The typed client: openapi-fetch over the generated paths, plus two middlewares (the bearer
// token, and the web session cookie of ADR 0008). It keeps no state of its own: storing and
// refreshing tokens is the app's job.
import createClient, { type Client, type Middleware } from "openapi-fetch";
import type { paths } from "./schema.js";

/** A client for every `/v1` route: `client.GET("/v1/activities/", ...)`, `client.POST(...)`. */
export type ApiClient = Client<paths>;

/** Returns the current access token, or nothing when signed out. May be async. */
export type AccessTokenGetter = () =>
  | string
  | null
  | undefined
  | Promise<string | null | undefined>;

/**
 * How the refresh token travels (ADR 0008):
 * - `"token"` (default; mobile and other non-browser clients): in JSON bodies. Keep it in
 *   secure storage (`expo-secure-store`) and send it as `{refresh_token}`.
 * - `"cookie"` (web): in the gateway's httpOnly cookie, never visible to JavaScript.
 */
export type SessionMode = "cookie" | "token";

export interface ApiClientOptions {
  /**
   * The gateway's origin, plus any prefix a proxy adds, without `/v1`: e.g.
   * `http://localhost:8080`, or `https://ecorise.example/api` behind the nginx front door.
   */
  baseUrl: string;
  /** Custom fetch (tests, instrumentation). Defaults to `globalThis.fetch`. */
  fetch?: (input: Request) => Promise<Response>;
  /** Called before every request; a returned token is sent as `Authorization: Bearer <token>`. */
  getAccessToken?: AccessTokenGetter;
  /** Defaults to `"token"`. */
  sessionMode?: SessionMode;
}

/** The routes that read or set the refresh cookie in cookie mode, by their spec path. */
export const SESSION_ROUTES: readonly string[] = ["/v1/auth/login", "/v1/auth/refresh", "/v1/auth/logout"];

/** `logout-all` clears the cookie too (`Set-Cookie`), so it needs credentials but not the header. */
const CREDENTIAL_ROUTES: readonly string[] = [...SESSION_ROUTES, "/v1/auth/logout-all"];

function normaliseBaseUrl(baseUrl: string): string {
  const trimmed = baseUrl.trim().replace(/\/+$/, "");
  if (trimmed === "") throw new Error("createApiClient: baseUrl is required");
  if (trimmed.endsWith("/v1")) {
    throw new Error("createApiClient: baseUrl must not end with /v1 (every path already starts with /v1)");
  }
  return trimmed;
}

function bearerMiddleware(getAccessToken: AccessTokenGetter): Middleware {
  return {
    async onRequest({ request }) {
      if (request.headers.has("Authorization")) return undefined;
      const token = await getAccessToken();
      if (token) request.headers.set("Authorization", `Bearer ${token}`);
      return undefined;
    },
  };
}

const cookieSessionMiddleware: Middleware = {
  onRequest({ request, schemaPath }) {
    if (!CREDENTIAL_ROUTES.includes(schemaPath)) return undefined;
    if (SESSION_ROUTES.includes(schemaPath)) request.headers.set("X-Session-Mode", "cookie");
    return new Request(request, { credentials: "include" });
  },
};

/**
 * Creates a typed client for the gateway. Paths, parameters, bodies and answers are typed from
 * the spec; each call resolves to `{data, error, response}` (`error` is the `ErrorResponse`
 * body of a non-2xx answer). A network failure rejects, as `fetch` does.
 */
export function createApiClient(options: ApiClientOptions): ApiClient {
  const client = createClient<paths>({
    baseUrl: normaliseBaseUrl(options.baseUrl),
    ...(options.fetch ? { fetch: options.fetch } : {}),
  });
  if (options.getAccessToken) client.use(bearerMiddleware(options.getAccessToken));
  if (options.sessionMode === "cookie") client.use(cookieSessionMiddleware);
  return client;
}
