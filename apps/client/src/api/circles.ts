// Circles (ADR 0013), through TanStack Query. They can be switched off on the server: the list is
// then a 404, kept here as `null`, and the app shows no trace of them. Every key starts with
// "circles", so signing out drops them with everything else personal (app/_layout.tsx); nothing
// here is ever written to the device.
import type { Schemas } from "@ecorise/api-client";
import { useQuery } from "@tanstack/react-query";
import { useApi } from "../session/SessionProvider";
import { AppError, unwrap } from "./errors";

export type Circle = Schemas["Circle"];

export const circleKeys = {
  list: ["circles", "list"] as const,
};

/** The most the API gives at once; a person is in about 10 at most. */
const MAX_CIRCLES = 200;

/** My circles by name; `null` while circles are switched off. */
export function useCircles() {
  const api = useApi();
  return useQuery({
    queryKey: circleKeys.list,
    queryFn: async (): Promise<Circle[] | null> => {
      try {
        const page = await unwrap(api.GET("/v1/circles", { params: { query: { limit: MAX_CIRCLES } } }));
        return page.items.sort((a, b) => a.name.localeCompare(b.name));
      } catch (error) {
        // The list is a 404 only when circles are off: an answer, not a failure.
        if (error instanceof AppError && error.kind === "not_found") return null;
        throw error;
      }
    },
  });
}

/**
 * Whether to show that circles exist (the tab, links to them): only after the list has answered.
 * Loading, failing and offline aren't "on", unless an earlier answer said so.
 */
export function useCirclesOn(): boolean {
  return Array.isArray(useCircles().data);
}
