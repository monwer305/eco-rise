// Circles (ADR 0013), through TanStack Query. They can be switched off on the server: the list is
// then a 404, kept here as `null`, and the app shows no trace of them. Every key starts with
// "circles", so signing out drops them with everything else personal (app/_layout.tsx); nothing
// here is ever written to the device.
import type { Schemas } from "@ecorise/api-client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useApi } from "../session/SessionProvider";
import { AppError, unwrap } from "./errors";

export type Circle = Schemas["Circle"];

export const circleKeys = {
  list: ["circles", "list"] as const,
  reportable: ["circles", "reportable"] as const,
  /** Its own key: a yes needs the version of today, not the one the list came with. */
  consent: ["circles", "consent"] as const,
  one: (id: string) => ["circles", "one", id] as const,
  members: (id: string) => ["circles", "members", id] as const,
  removals: (id: string) => ["circles", "removals", id] as const,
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

export type ReportableCircle = Schemas["ReportableCircle"];

/**
 * Circles I'm no longer in and can still report, the latest first. Asked only once the list has
 * said that circles are on, and again each time the list has a newer answer.
 */
export function useReportableCircles() {
  const api = useApi();
  const client = useQueryClient();
  const circles = useCircles();
  const on = Array.isArray(circles.data);
  const listAt = circles.dataUpdatedAt;
  const query = useQuery({
    queryKey: circleKeys.reportable,
    enabled: on,
    // The effect below says when: following the list and also the clock would ask twice.
    staleTime: Infinity,
    queryFn: async (): Promise<ReportableCircle[]> => {
      const found = new Map<string, ReportableCircle>();
      try {
        for (let offset = 0; ; ) {
          const page = await unwrap(api.GET("/v1/circles/reportable", { params: { query: { limit: MAX_CIRCLES, offset } } }));
          // By id: the pages can shift between two requests.
          for (const circle of page.items) found.set(circle.circle_id, circle);
          offset += page.items.length;
          if (page.items.length === 0 || offset >= page.total) return [...found.values()];
        }
      } catch (error) {
        if (!(error instanceof AppError) || error.kind !== "not_found") throw error;
        // Circles have just been switched off: the list will say so.
        void client.invalidateQueries({ queryKey: circleKeys.list });
        return [];
      }
    },
  });
  useEffect(() => {
    const at = client.getQueryState(circleKeys.reportable)?.dataUpdatedAt ?? 0;
    if (on && at <= listAt) void client.refetchQueries({ queryKey: circleKeys.reportable }, { cancelRefetch: false });
  }, [client, on, listAt]);
  return query;
}

/** The version of the agreement that starting a circle needs now. */
export function useConsentVersion() {
  const api = useApi();
  return useQuery({
    queryKey: circleKeys.consent,
    queryFn: async () => {
      const { consent_version: version } = await unwrap(api.GET("/v1/circles", { params: { query: { limit: 1 } } }));
      if (typeof version !== "number") throw new AppError({ kind: "server" });
      return version;
    },
  });
}

/**
 * One circle; `null` when it isn't available to me: closed, never mine or not mine any more (the
 * API doesn't say which, so neither do we), or an id that can't be one.
 */
export function useCircle(id: string) {
  const api = useApi();
  const client = useQueryClient();
  return useQuery({
    queryKey: circleKeys.one(id),
    queryFn: async () => {
      try {
        return await unwrap(api.GET("/v1/circles/{circle_id}", { params: { path: { circle_id: id } } }));
      } catch (error) {
        if (!(error instanceof AppError) || (error.kind !== "not_found" && error.kind !== "validation")) throw error;
        // The list may still have it, or circles may have been switched off: ask again.
        void client.invalidateQueries({ queryKey: circleKeys.list });
        return null;
      }
    },
  });
}

export type Member = Schemas["CircleMember"];

/** Who is in a circle, by name, those without one last; `null` when the circle isn't available to me. */
export function useMembers(id: string, enabled = true) {
  const api = useApi();
  const client = useQueryClient();
  return useQuery({
    queryKey: circleKeys.members(id),
    enabled,
    queryFn: async (): Promise<Member[] | null> => {
      try {
        const params = { path: { circle_id: id }, query: { limit: 200 } }; // a circle has at most 50
        const page = await unwrap(api.GET("/v1/circles/{circle_id}/members", { params }));
        return page.items.sort((a, b) => Number(a.name === null) - Number(b.name === null) || (a.name ?? "").localeCompare(b.name ?? ""));
      } catch (error) {
        if (!(error instanceof AppError) || (error.kind !== "not_found" && error.kind !== "validation")) throw error;
        void client.invalidateQueries({ queryKey: circleKeys.list });
        return null;
      }
    },
  });
}

/** People the owner took out who can't join again yet, newest first. */
export function useRemovals(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: circleKeys.removals(id),
    queryFn: async () => (await unwrap(api.GET("/v1/circles/{circle_id}/removals", { params: { path: { circle_id: id }, query: { limit: 200 } } }))).items,
  });
}

export const blocksKey = ["blocks"] as const;

/** People I blocked, newest first. */
export function useBlocks() {
  const api = useApi();
  return useQuery({
    queryKey: blocksKey,
    queryFn: async () => (await unwrap(api.GET("/v1/blocks", { params: { query: { limit: 200 } } }))).items,
  });
}
