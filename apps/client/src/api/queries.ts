// Server state, through TanStack Query. Screens use these hooks; they never call the client
// directly. Every hook throws AppError (see errors.ts) for its error state.
import type { MyProfile, Schemas } from "@ecorise/api-client";
import {
  keepPreviousData,
  onlineManager,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type InfiniteData,
  type QueryClient,
} from "@tanstack/react-query";
import { useApi } from "../session/SessionProvider";
import type { Period } from "../format";
import { settleAttempt } from "../features/logAttempt";
import { FALLBACK_PASSWORD_POLICY, type PasswordPolicy } from "../features/validation";
import { logQueue } from "../offline/instance";
import { QueueFullError, queueReason, type QueuedReason } from "../offline/logQueue";
import { AppError, fromThrown, unwrap } from "./errors";

export const queryKeys = {
  passwordPolicy: ["password-policy"] as const,
  catalogue: ["catalogue"] as const,
  favourites: ["me", "favourites"] as const,
  myStats: ["me", "stats"] as const,
  myLogs: ["me", "logs"] as const,
  cheersReceived: ["me", "cheers"] as const,
  impact: (period: Period) => ["community", "impact", period] as const,
  activities: (period: Period) => ["community", "activities", period] as const,
  // Under "community": a new log invalidates it with the shared numbers.
  goal: ["community", "goal"] as const,
  recent: ["community", "recent"] as const,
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

/** The community goal on show (null: none). The gateway keeps it for 30 s, so fresh for 30 s. */
export function useCommunityGoal() {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.goal,
    queryFn: async () => (await unwrap(api.GET("/v1/community/goal"))).goal,
    staleTime: 30 * 1000,
  });
}

/** How long recent groups stay fresh: the gateway keeps them for 30 s. */
export const RECENT_FRESH_MS = 30 * 1000;

/**
 * Groups who did one activity lately (a count, never who): as many as the API gives, because
 * the card leaves out unlisted ones (LatelyTogether).
 */
export function useCommunityRecent() {
  const api = useApi();
  return useQuery({
    queryKey: queryKeys.recent,
    queryFn: () => unwrap(api.GET("/v1/community/recent", { params: { query: { limit: 20 } } })),
    staleTime: RECENT_FRESH_MS,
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

export type Settings = Schemas["UserSettings"];
/** A change to one or more settings (never `null`: the app doesn't reset to defaults). */
export interface SettingsChange {
  units?: Settings["units"];
  time_zone?: string;
  notifications?: Partial<Settings["notifications"]>;
}

/** `settings` with `change` applied (nested notifications too). */
export function applySettings(settings: Settings, change: SettingsChange): Settings {
  return {
    ...settings,
    ...(change.units !== undefined ? { units: change.units } : {}),
    ...(change.time_zone !== undefined ? { time_zone: change.time_zone } : {}),
    notifications: { ...settings.notifications, ...change.notifications },
  };
}

/** Takes only what `change` touched from `before` (other fields may have changed since). */
export function revertSettings(settings: Settings, change: SettingsChange, before: Settings): Settings {
  const notifications = { ...settings.notifications };
  for (const key of Object.keys(change.notifications ?? {}) as (keyof Settings["notifications"])[]) notifications[key] = before.notifications[key];
  return {
    ...settings,
    ...(change.units !== undefined ? { units: before.units } : {}),
    ...(change.time_zone !== undefined ? { time_zone: before.time_zone } : {}),
    notifications,
  };
}

/** Per client: the settings the server is known to hold (rollbacks go back to these). */
const confirmedSettings = new WeakMap<QueryClient, Settings>();
const SETTINGS_MUTATION = ["me", "settings"] as const;

/**
 * Saves settings optimistically: the profile's settings change at once. Saves run one after
 * another (one scope), so the server sees them in the order they were made. If one is refused,
 * only the fields it touched go back, to the last value the server confirmed (never to another
 * pending save's value). Each control has its own mutation, so its error shows next to it.
 */
export function useUpdateSettings() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationKey: SETTINGS_MUTATION,
    scope: { id: "settings" },
    mutationFn: (change: SettingsChange) => unwrap(api.PATCH("/v1/users/me/settings", { body: change })),
    networkMode: "always",
    onMutate: async (change) => {
      await client.cancelQueries({ queryKey: queryKeys.me, exact: true });
      const previous = client.getQueryData<MyProfile>(queryKeys.me);
      if (!previous) return;
      // No other save on its way: what's shown is what the server holds.
      if (client.isMutating({ mutationKey: SETTINGS_MUTATION }) <= 1) confirmedSettings.set(client, previous.settings);
      client.setQueryData<MyProfile>(queryKeys.me, { ...previous, settings: applySettings(previous.settings, change) });
    },
    onError: (_error, change) => {
      const confirmed = confirmedSettings.get(client);
      if (!confirmed) return;
      client.setQueryData<MyProfile>(queryKeys.me, (current) =>
        current ? { ...current, settings: revertSettings(current.settings, change, confirmed) } : current,
      );
    },
    onSuccess: (settings, change) => {
      confirmedSettings.set(client, settings);
      // The server's values for what this change touched (another save may be on its way).
      client.setQueryData<MyProfile>(queryKeys.me, (current) =>
        current ? { ...current, settings: revertSettings(current.settings, change, settings) } : current,
      );
    },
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

/** What became of a log: counted now, or saved in the offline queue to send later. */
export type LogOutcome =
  | { kind: "logged"; logged: Schemas["LoggedSubmission"] }
  | { kind: "queued"; reason: QueuedReason };

/** The form says this instead of the usual offline words when the queue couldn't take the log. */
export const QUEUE_FULL_CODE = "queue_full";
export const QUEUE_UNSAVED_CODE = "queue_unsaved";

/**
 * Logs an activity. Never retried automatically: the person retries, with the same key.
 *
 * On iOS and Android, a log that can't reach EcoRise (offline, unreachable, timed out) goes
 * into the offline queue with its key, here in the mutation itself, so it's saved even if the
 * screen is gone by then: the result says "queued". Already known to be offline, it isn't sent
 * at all. If the queue can't take it (full, or the device write failed), the error says so.
 */
export function useLogActivity() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ activity, attributes, notes, idempotencyKey }: LogInput): Promise<LogOutcome> => {
      const queue = logQueue.available && logQueue.getSnapshot().ready;
      let failure: AppError;
      if (queue && !onlineManager.isOnline()) {
        failure = new AppError({ kind: "offline" });
      } else {
        try {
          const logged = await unwrap(
            api.POST("/v1/activities/log", {
              body: {
                activity_id: activity.id,
                attributes: Object.keys(attributes).length > 0 ? attributes : null,
                notes,
                done_seconds_ago: 0,
              },
              params: { header: { "Idempotency-Key": idempotencyKey } },
            }),
          );
          return { kind: "logged", logged };
        } catch (thrown) {
          failure = fromThrown(thrown);
        }
      }
      const reason = queueReason(failure);
      if (!queue || !reason) throw failure;
      try {
        await logQueue.enqueue(idempotencyKey, { activityId: activity.id, title: activity.title, attributes, notes });
      } catch (thrown) {
        throw new AppError({
          kind: failure.kind,
          status: failure.status,
          code: thrown instanceof QueueFullError ? QUEUE_FULL_CODE : QUEUE_UNSAVED_CODE,
          userMessage: failure.userMessage,
        });
      }
      return { kind: "queued", reason };
    },
    retry: false,
    // Offline, fail (or queue) at once: TanStack's default would pause the mutation with the
    // button spinning.
    networkMode: "always",
    // Settled and queued here, never in mutate()'s own callbacks: those don't run once the
    // screen is gone, and an unsettled key would wrongly be reused for the next, different log.
    onError: (error, { activity, idempotencyKey }) => {
      // A key the server has seen with other content can't be retried: the next tap is new.
      if (error instanceof AppError && error.code === "idempotency_key_reused") settleAttempt(activity.id, idempotencyKey);
      // Retired while the form was open: the lists shouldn't offer it any more.
      if (error instanceof AppError && (error.kind === "not_found" || error.code?.endsWith("_not_found") === true)) {
        void client.invalidateQueries({ queryKey: queryKeys.catalogue });
        void client.invalidateQueries({ queryKey: queryKeys.favourites });
      }
    },
    onSuccess: (outcome, { activity, idempotencyKey }) => {
      // Counted, or the queue owns the key now: either way the next log is a new one.
      settleAttempt(activity.id, idempotencyKey);
      if (outcome.kind === "queued") return;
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

type ActivitiesPages = InfiniteData<Schemas["ActivityTogetherPage"], number>;

function patchTodayItem(client: QueryClient, activityId: string, change: (item: Schemas["CommunityActivity"]) => Partial<Schemas["CommunityActivity"]>) {
  client.setQueryData<ActivitiesPages>(queryKeys.activities("today"), (data) =>
    data
      ? {
          ...data,
          pages: data.pages.map((page) => ({
            ...page,
            items: page.items.map((item) => (item.activity_id === activityId ? { ...item, ...change(item) } : item)),
          })),
        }
      : data,
  );
}

export interface CheerChange {
  activityId: string;
  /** true: cheer everyone who did it today; false: take the cheer back. */
  cheer: boolean;
}

/**
 * Cheers everyone who did an activity today (or takes it back), optimistically: the row
 * changes at once and goes back if the server refuses. Only that row's fields are touched, so
 * two rows cheered at once don't undo each other.
 */
export function useCheer() {
  const api = useApi();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ activityId, cheer }: CheerChange) =>
      unwrap(
        cheer
          ? api.POST("/v1/community/activities/{activity_id}/cheers", { params: { path: { activity_id: activityId } } })
          : api.DELETE("/v1/community/activities/{activity_id}/cheers", { params: { path: { activity_id: activityId } } }),
      ),
    networkMode: "always",
    onMutate: async ({ activityId, cheer }) => {
      await client.cancelQueries({ queryKey: queryKeys.activities("today") });
      const before = client
        .getQueryData<ActivitiesPages>(queryKeys.activities("today"))
        ?.pages.flatMap((page) => page.items)
        .find((item) => item.activity_id === activityId);
      patchTodayItem(client, activityId, (item) => ({
        cheered: cheer,
        cheers: Math.max(item.cheers + (cheer === (item.cheered === true) ? 0 : cheer ? 1 : -1), 0),
      }));
      return { before };
    },
    onError: (_error, { activityId }, context) => {
      const before = context?.before;
      if (before) patchTodayItem(client, activityId, () => ({ cheered: before.cheered, cheers: before.cheers }));
    },
    onSuccess: (counters, { activityId }) => {
      patchTodayItem(client, activityId, () => ({ cheered: counters.cheered, cheers: counters.cheers }));
    },
  });
}

/** Cheers my logs received over the last `days` days, newest first; paged. */
export function useCheersReceived(days = 30) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: [...queryKeys.cheersReceived, days],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => unwrap(api.GET("/v1/me/cheers", { params: { query: { days, limit: PAGE_SIZE, offset: pageParam } } })),
    getNextPageParam: (last: Schemas["CheersReceivedPage"]) => {
      const next = last.offset + last.items.length;
      return next < last.total && last.items.length > 0 ? next : undefined;
    },
  });
}
