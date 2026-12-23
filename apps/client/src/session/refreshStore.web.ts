// Web: the refresh token is the gateway's httpOnly cookie, which JavaScript can't read. There is
// nothing to keep here, on purpose (ADR 0008): no localStorage, no sessionStorage.
import type { RefreshTokenStore } from "./session";

export function createRefreshTokenStore(): RefreshTokenStore {
  return {
    get: () => Promise.resolve(null),
    set: () => Promise.resolve(),
    clear: () => Promise.resolve(),
  };
}
