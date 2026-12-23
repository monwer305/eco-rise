// Mobile: the refresh token in the Keychain (iOS) / Keystore (Android), never AsyncStorage.
import * as SecureStore from "expo-secure-store";
import type { RefreshTokenStore } from "./session";

const KEY = "ecorise.refresh_token";

export function createRefreshTokenStore(): RefreshTokenStore {
  return {
    get: () => SecureStore.getItemAsync(KEY),
    set: (token) => SecureStore.setItemAsync(KEY, token, { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY }),
    clear: () => SecureStore.deleteItemAsync(KEY),
  };
}
