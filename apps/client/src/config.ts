// Build-time configuration. Expo inlines EXPO_PUBLIC_* variables into the bundle, so nothing
// secret ever goes here.

/** The gateway's origin, without /v1 (see .env.example). */
export const API_URL: string = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8080";

/** A request that takes longer than this is abandoned and shown as a timeout. */
export const REQUEST_TIMEOUT_MS = 15_000;
