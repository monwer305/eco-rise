// Makes the one Session available to screens and hooks, and restores it on launch.
import type { ApiClient } from "@ecorise/api-client";
import { createContext, useContext, useEffect, useSyncExternalStore, type ReactNode } from "react";
import { Platform } from "react-native";
import { withTimeout } from "../api/http";
import { API_URL } from "../config";
import { createCrossTab } from "./crossTab";
import { createRefreshTokenStore } from "./refreshStore";
import { Session, type SessionSnapshot } from "./session";

export function createAppSession(): Session {
  return new Session({
    baseUrl: API_URL,
    mode: Platform.OS === "web" ? "cookie" : "token",
    store: createRefreshTokenStore(),
    crossTab: createCrossTab(),
    fetch: withTimeout((input, init) => fetch(input, init)),
  });
}

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ session, children }: { session: Session; children: ReactNode }) {
  useEffect(() => {
    void session.restore();
  }, [session]);
  return <SessionContext.Provider value={session}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs a <SessionProvider>");
  return session;
}

export function useSessionState(): SessionSnapshot {
  const session = useSession();
  return useSyncExternalStore(session.subscribe, session.getSnapshot, session.getSnapshot);
}

/** The API client for app calls (token added, refreshed once on a 401). */
export function useApi(): ApiClient {
  return useSession().api;
}
