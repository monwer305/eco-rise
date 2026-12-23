// The QueryClient: retries only what's worth retrying (network trouble and 5xx, twice), never a
// 4xx; follows the network and app focus on mobile (the browser does it on web).
import NetInfo from "@react-native-community/netinfo";
import { focusManager, onlineManager, QueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { AppState, Platform } from "react-native";
import { AppError } from "./errors";

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        retry: (failures, error) => error instanceof AppError && error.transient && failures < 2,
      },
      mutations: { retry: false },
    },
  });
}

let connected = false;

/** Wires TanStack Query to NetInfo and AppState on iOS and Android (once). */
export function connectQueryToPlatform(): void {
  if (connected || Platform.OS === "web") return;
  connected = true;
  onlineManager.setEventListener((setOnline) =>
    NetInfo.addEventListener((state) => {
      setOnline(state.isConnected !== false);
    }),
  );
  AppState.addEventListener("change", (status) => {
    focusManager.setFocused(status === "active");
  });
}

/** True while the device has a network connection. */
export function useOnline(): boolean {
  return useSyncExternalStore(
    (listener) => onlineManager.subscribe(listener),
    () => onlineManager.isOnline(),
    () => true,
  );
}
