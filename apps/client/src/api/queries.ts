// Server state, through TanStack Query. Screens use these hooks; they never call the client
// directly. Every hook throws AppError (see errors.ts) for its error state.
import type { MyProfile, Schemas } from "@ecorise/api-client";
import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../session/SessionProvider";
import type { Period } from "../format";
import { settleAttempt } from "../features/logAttempt";
import { FALLBACK_PASSWORD_POLICY, type PasswordPolicy } from "../features/validation";
import { AppError, unwrap } from "./errors";

export const queryKeys = {
  passwordPolicy: ["password-policy"] as const,
  catalogue: ["catalogue"] as const,
  favourites: ["me", "favourites"] as const,
  myStats: ["me", "stats"] as const,
  myLogs: ["me", "logs"] as const,
  impact: (period: Period) => ["community", "impact", period] as const,
  activities: (period: Period) => ["community", "activities", period] as const,
  activity: (id: string) => ["activity", id] as const,
  me: ["me"] as const,
};

const PAGE_SIZE = 20;

/** Everyone together over a period (no token needed). */
export function useCommunityImpact(period: Period, options: { enabled?: boolean } = {}) {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.impact(period),
    queryFn: () => unwrap(api.GET("/v1/community/impact", { params: { query: { period } } })),
    placeholderData: keepPreviousData,
    enabled: options.enabled ?? true,
  });
}

/** What people did over a period, per activity, most people first; paged. */
export function useCommunityActivities(period: Period) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: queryKeys.activities(period),
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET("/v1/community/activities", { params: { query: { period, limit: PAGE_SIZE, offset: pageParam } } })),
    getNextPageParam: (last: Schemas["ActivityTogetherPage"]) => {
      const next = last.offset + last.items.length;
      return next < last.total && last.items.length > 0 ? next : undefined;
    },
    placeholderData: keepPreviousData,
  });
}

/** One activity (null when it's missing or no longer listed); `null` id: not needed, not fetched. */
export function useActivity(id: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.activity(id ?? ""),
    enabled: id !== null,
    queryFn: async () => {
      try {
        return await unwrap(api.GET("/v1/activities/{activity_id}", { params: { path: { activity_id: id ?? "" } } }));
      } catch (error) {
        if (error instanceof AppError && error.kind === "not_found") return null;
        throw error;
      }
    },
    staleTime: 60 * 60 * 1000,
  });
}

export function useProfile() {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: () => unwrap(api.GET("/v1/users/me")),
  });
}

export type ProfileChange = Schemas["ProfileUpdate"];

/**
 * Changes the profile, optimistically: the new values show at once and roll back if the server
 * refuses (the caller shows why).
 */
export function useUpdateProfile() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (change: ProfileChange) => unwrap(api.PATCH("/v1/users/me", { body: change })),
    onMutate: async (change) => {
      await client.cancelQueries({ queryKey: queryKeys.me });
      const previous = client.getQueryData<MyProfile>(queryKeys.me);
      if (previous) {
        client.setQueryData<MyProfile>(queryKeys.me, {
          ...previous,
          ...(change.display_name !== undefined ? { display_name: change.display_name } : {}),
          ...(change.visibility ? { visibility: change.visibility } : {}),
        });
      }
      return { previous };
    },
    onError: (_error, _change, context) => {
      if (context?.previous) client.setQueryData(queryKeys.me, context.previous);
    },
    onSettled: () => client.invalidateQueries({ queryKey: queryKeys.me }),
  });
}

export function useUpdateSettings() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (change: Schemas["UserSettingsPatch"]) => unwrap(api.PATCH("/v1/users/me/settings", { body: change })),
    onSettled: () => client.invalidateQueries({ queryKey: queryKeys.me }),
  });
}

export function useResendVerification() {
  const api = useApi();
  return useMutation({
    mutationFn: (email: string) => unwrap(api.POST("/v1/auth/verify-email/resend", { body: { email } })),
  });
}

/**
 * The password rules (public, rarely change: cached for an hour). Until they load, or if they
 * can't, the fallback rules apply; the server has the last word either way.
 */
export function usePasswordPolicy(): PasswordPolicy {
  const api = useApi();
  const query = useQuery({
    queryKey: queryKeys.passwordPolicy,
    queryFn: () => unwrap(api.GET("/v1/auth/password-policy")),
    staleTime: 60 * 60 * 1000,
  });
  return query.data ?? FALLBACK_PASSWORD_POLICY;
}

export type Activity = Schemas["Activity"];

/** The catalogue fetched whole (pages of 200, up to 1,000): small enough to search on the device. */
const CATALOGUE_PAGE = 200;
export const CATALOGUE_MAX = 1000;

export interface Catalogue {
  items: Activity[];
  /** How many there are; more than `items.length` when the catalogue is over CATALOGUE_MAX. */
  total: number;
}

/** Every active activity (up to CATALOGUE_MAX), by title. Changes rarely: fresh for 10 minutes. */
export function useCatalogue() {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.catalogue,
    queryFn: async (): Promise<Catalogue> => {
      const items: Activity[] = [];
      let total: number;
      do {
        const page = await unwrap(api.GET("/v1/activities/", { params: { query: { limit: CATALOGUE_PAGE, offset: items.length } } }));
        items.push(...page.items);
        total = page.total;
        if (page.items.length === 0) break;
      } while (items.length < total && items.length < CATALOGUE_MAX);
      return { items, total: Math.max(total, items.length) };
    },
    staleTime: 10 * 60 * 1000,
  });
}

export function useFavourites() {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.favourites,
    queryFn: async () => (await unwrap(api.GET("/v1/me/favourites"))).items,
  });
}

/** Replaces the favourites, optimistically (rolls back if the server refuses). */
export function useSaveFavourites() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (activities: Activity[]) =>
      (await unwrap(api.PUT("/v1/me/favourites", { body: { activity_ids: activities.map((activity) => activity.id) } }))).items,
    networkMode: "always",
    onMutate: async (activities) => {
      await client.cancelQueries({ queryKey: queryKeys.favourites });
      const previous = client.getQueryData<Activity[]>(queryKeys.favourites);
      client.setQueryData<Activity[]>(queryKeys.favourites, activities);
      return { previous };
    },
    onError: (_error, _activities, context) => {
      client.setQueryData(queryKeys.favourites, context?.previous);
    },
    onSuccess: (items) => {
      client.setQueryData(queryKeys.favourites, items);
    },
  });
}

export interface LogInput {
  activity: Activity;
  attributes: Record<string, unknown>;
  notes: string | null;
  /** The attempt's Idempotency-Key (LogAttempt): the same on every retry of this log. */
  idempotencyKey: string;
}

/** Logs an activity. Never retried automatically: the person retries, with the same key. */
export function useLogActivity() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ activity, attributes, notes, idempotencyKey }: LogInput) =>
      unwrap(
        api.POST("/v1/activities/log", {
          body: { activity_id: activity.id, attributes: Object.keys(attributes).length > 0 ? attributes : null, notes },
          params: { header: { "Idempotency-Key": idempotencyKey } },
        }),
      ),
    retry: false,
    // Offline, fail at once with a kind message (no silent queue until PR 3's offline queue):
    // TanStack's default would pause the mutation with the button spinning.
    networkMode: "always",
    // Settled here, not in mutate()'s own callbacks: those don't run once the screen is gone,
    // and an unsettled key would wrongly be reused for the next, different log.
    onError: (error, { activity, idempotencyKey }) => {
      // A key the server has seen with other content can't be retried: the next tap is new.
      if (error instanceof AppError && error.code === "idempotency_key_reused") settleAttempt(activity.id, idempotencyKey);
      // Retired while the form was open: the lists shouldn't offer it any more.
      if (error instanceof AppError && (error.kind === "not_found" || error.code?.endsWith("_not_found") === true)) {
        void client.invalidateQueries({ queryKey: queryKeys.catalogue });
        void client.invalidateQueries({ queryKey: queryKeys.favourites });
      }
    },
    onSuccess: (_logged, { activity, idempotencyKey }) => {
      settleAttempt(activity.id, idempotencyKey);
      // My numbers and everyone's have moved.
      void client.invalidateQueries({ queryKey: queryKeys.myStats });
      void client.invalidateQueries({ queryKey: queryKeys.myLogs });
      void client.invalidateQueries({ queryKey: ["community"] });
    },
  });
}

export function useMyStats() {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.myStats,
    queryFn: () => unwrap(api.GET("/v1/activities/my/stats")),
  });
}

/** My latest logs, newest first. */
export function useMyLogs(limit = 5) {
  const api = useApi();
  return useQuery({
    queryKey: [...queryKeys.myLogs, limit],
    queryFn: () => unwrap(api.GET("/v1/activities/my", { params: { query: { limit } } })),
  });
}
