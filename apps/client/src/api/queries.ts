// Server state, through TanStack Query. Screens use these hooks; they never call the client
// directly. Every hook throws AppError (see errors.ts) for its error state.
import type { MyProfile, Schemas } from "@ecorise/api-client";
import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../session/SessionProvider";
import type { Period } from "../format";
import { FALLBACK_PASSWORD_POLICY, type PasswordPolicy } from "../features/validation";
import { AppError, unwrap } from "./errors";

export const queryKeys = {
  passwordPolicy: ["password-policy"] as const,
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

/** One catalogue activity (for its title). Null when it's no longer listed. */
export function useActivity(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.activity(id),
    queryFn: async () => {
      try {
        return await unwrap(api.GET("/v1/activities/{activity_id}", { params: { path: { activity_id: id } } }));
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
