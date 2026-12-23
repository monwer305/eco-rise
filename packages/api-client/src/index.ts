// @ecorise/api-client: a typed client for the EcoRise gateway's /v1 API.
// The types come from schema.ts, generated from services/api-gateway/openapi.json.
export {
  createApiClient,
  SESSION_ROUTES,
  type AccessTokenGetter,
  type ApiClient,
  type ApiClientOptions,
  type SessionMode,
} from "./client.js";
export {
  errorCode,
  fieldErrors,
  isApiError,
  MAX_RETRY_AFTER_SECONDS,
  retryAfterSeconds,
  type ApiError,
} from "./errors.js";
export { newIdempotencyKey, type IdempotencyKeyGenerator } from "./idempotency.js";
export type * from "./types.js";
