// Logging one activity: its form (generated from the activity's schema), then the moment.
// One Idempotency-Key per log, made at the tap and reused on every retry (logAttempt.ts, kept
// above the screen), so a retry never counts twice, even after leaving and coming back.
// On iOS and Android, a log made offline (or that can't reach EcoRise) is saved in the offline
// queue with its key and sent when the device is back online (src/offline); on web, or when the
// queue is full, everything entered stays on screen instead. A failed submit moves focus to the
// first problem; a logged or saved one, to the moment's heading.
import { Button, Card, MeadowGround, Notice, sizes, Text, TextField, useReducedMotionSetting } from "@ecorise/ui";
import { randomUUID } from "expo-crypto";
import { router } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useWindowDimensions, View } from "react-native";
import { AppError, fromThrown, messageFor } from "../api/errors";
import { useOnline } from "../api/queryClient";
import { QUEUE_FULL_CODE, QUEUE_UNSAVED_CODE, useLogActivity, type Activity } from "../api/queries";
import { moveFocus, type FocusTarget } from "../components/focus";
import { useScreenActive } from "../components/useScreenActive";
import { useUnsavedChangesWarning } from "../components/useUnsavedChangesWarning";
import { impactLines, type Units } from "../format";
import { celebrateHaptic } from "./haptics";
import { MAX_ITEMS, type QueuedReason } from "../offline/logQueue";
import { attemptFor } from "./logAttempt";
import { LogFields, type FieldFocus, type RegisterFocus } from "./LogFields";
import { QueuedMoment, TogetherMoment } from "./TogetherMoment";
import {
  buildAttributes,
  checkAll,
  checkField,
  estimateImpact,
  formFromSchema,
  initialValues,
  isRequired,
  sentObjects,
  type FieldValue,
  type FormField,
  type FormValues,
} from "./logForm";
import type { Schemas } from "@ecorise/api-client";

const NOTES_MAX = 500;

/** "Once every 30 minutes", "up to 3 times a day". */
export function limitsText(activity: Pick<Activity, "daily_limit" | "cooldown_seconds">): string | undefined {
  const parts: string[] = [];
  if (activity.daily_limit) parts.push(activity.daily_limit === 1 ? "once a day" : `up to ${String(activity.daily_limit)} times a day`);
  const seconds = activity.cooldown_seconds ?? 0;
  if (seconds > 0) {
    let gap: string;
    if (seconds % 86_400 === 0) gap = seconds === 86_400 ? "a day" : `${String(seconds / 86_400)} days`;
    else if (seconds % 3600 === 0) gap = seconds === 3600 ? "an hour" : `${String(seconds / 3600)} hours`;
    else if (seconds >= 60) gap = `${String(Math.round(seconds / 60))} minutes`;
    else gap = `${String(seconds)} seconds`;
    parts.push(`with ${gap} between logs`);
  }
  if (parts.length === 0) return undefined;
  const text = parts.join(", ");
  return `You can log this ${text}.`;
}

/** The activity was retired (or removed) while the form was open: never the server's text. */
export function isGone(error: AppError): boolean {
  return error.kind === "not_found" || (error.code?.endsWith("_not_found") ?? false);
}

const SAME_LOG = "Sending it again won't count it twice; changing a value logs a new one.";

/** The kind message for a failed log, and whether what was entered is safe to send again. */
export const QUEUE_FULL = `${String(MAX_ITEMS)} logs are already waiting to send from this phone, so this one couldn't be saved too. Once they're sent, you can log offline again.`;
export const QUEUE_UNSAVED = "This phone couldn't save it to send later. What you entered is still here: log it when you're back online.";

export function logProblem(error: AppError): string {
  if (error.code === QUEUE_FULL_CODE) return `${QUEUE_FULL} What you entered is still here.`;
  if (error.code === QUEUE_UNSAVED_CODE) return QUEUE_UNSAVED;
  if (isGone(error)) return "This one isn't available any more. Everything you logged before still counts.";
  switch (error.kind) {
    case "offline":
      return `You're offline. What you entered is still here: log it when you're back online. ${SAME_LOG}`;
    case "unreachable":
    case "timeout":
    case "unavailable":
    case "server":
      return `${messageFor(error)} What you entered is still here. ${SAME_LOG}`;
    default:
      return messageFor(error);
  }
}


/** The form's card, on its strip of meadow. */
function FormCard({ children }: { children: ReactNode }) {
  const wide = useWindowDimensions().width >= sizes.wide;
  const active = useScreenActive();
  return (
    <Card testID="log-form" padded={false}>
      <View className={`gap-4 ${wide ? "px-6 pt-6" : "px-5 pt-5"}`}>{children}</View>
      <View className="mt-2">
        <MeadowGround wide={wide} active={active} />
      </View>
    </Card>
  );
}

export function LogActivity({
  activity,
  header,
  units,
  onLogged,
  logged,
  onAnother,
}: {
  activity: Activity;
  /** What's being logged, at the top of the form; the moment after says it in its own words. */
  header: ReactNode;
  units: Units;
  logged: Schemas["LoggedSubmission"] | null;
  onLogged: (logged: Schemas["LoggedSubmission"]) => void;
  onAnother: () => void;
}) {
  const spec = useMemo(() => formFromSchema(activity.metadata_schema), [activity.metadata_schema]);
  const [values, setValues] = useState<FormValues>(() => initialValues(spec));
  const [errors, setErrors] = useState<Record<string, string | undefined>>({});
  const [notes, setNotes] = useState("");
  const focus = useRef<FieldFocus>({});
  const register = useCallback<RegisterFocus>((key, handle) => {
    focus.current[key] = handle;
  }, []);
  // Asked for here: known by the time the moment appears, so a still one never starts to move.
  const drop = useReducedMotionSetting() === false;
  const momentHeading = useRef<FocusTarget>(null);
  const log = useLogActivity();
  const [queued, setQueued] = useState<QueuedReason | null>(null);
  const dirty = notes.trim() !== "" || spec.fields.some((field) => values[field.key] !== field.initial);
  useUnsavedChangesWarning(dirty && logged === null && queued === null && !log.isPending);
  const sent = useMemo(() => sentObjects(spec, values), [spec, values]);
  const requiredNow = (field: FormField) => isRequired(field, sent);

  useEffect(() => {
    if (logged || queued) moveFocus(momentHeading.current);
  }, [logged, queued]);

  // Back online: the "you're offline" message has done its job (what was entered is still here).
  const online = useOnline();
  const { reset, error: logError } = log;
  const offlineError = logError instanceof AppError && logError.kind === "offline";
  useEffect(() => {
    if (online && offlineError) reset();
  }, [online, offlineError, reset]);

  const preview = useMemo(() => {
    const attributes = buildAttributes(spec, values);
    const safe = Object.fromEntries(Object.entries(attributes).filter(([, value]) => typeof value !== "number" || Number.isFinite(value)));
    return impactLines(estimateImpact(activity.impact, safe), units);
  }, [spec, values, activity.impact, units]);

  function change(key: string, value: FieldValue) {
    const next = { ...values, [key]: value };
    setValues(next);
    const field = spec.fields.find((candidate) => candidate.key === key);
    // Fix as you type once there's an error; choices and checkboxes check at once.
    if (field && (errors[key] !== undefined || field.kind === "choice")) {
      setErrors((current) => ({ ...current, [key]: checkField(field, value, isRequired(field, sentObjects(spec, next))) }));
    }
  }

  function blur(key: string) {
    const field = spec.fields.find((candidate) => candidate.key === key);
    if (field) setErrors((current) => ({ ...current, [key]: checkField(field, values[key], requiredNow(field)) }));
  }

  function submit() {
    if (log.isPending) return; // no double logs from a double tap
    const problems = checkAll(spec, values);
    setErrors(problems);
    const first = spec.fields.find((field) => problems[field.key] !== undefined);
    if (first) {
      focus.current[first.key]?.focus();
      return;
    }
    const attributes = buildAttributes(spec, values);
    const trimmedNotes = notes.trim() ? notes.trim() : null;
    const idempotencyKey = attemptFor(activity.id, randomUUID).keyFor({ activity_id: activity.id, attributes, notes: trimmedNotes });
    // Queueing (and settling the key) happens in the mutation itself (useLogActivity), which
    // also runs if this screen is gone by the time the answer comes: these callbacks are only
    // for what's on screen.
    log.mutate(
      { activity, attributes, notes: trimmedNotes, idempotencyKey },
      {
        onSuccess: (outcome) => {
          celebrateHaptic();
          if (outcome.kind === "queued") setQueued(outcome.reason);
          else onLogged(outcome.logged);
        },
      },
    );
  }

  if (queued) {
    return (
      <View className="gap-4">
        <QueuedMoment reason={queued} title={activity.title} drop={drop} headingRef={momentHeading} />
        <View className="gap-3">
          <Button block label="Log another" onPress={onAnother} />
          <Button
            block
            variant="secondary"
            label="Back to Log"
            onPress={() => {
              router.dismissTo("/log");
            }}
          />
        </View>
      </View>
    );
  }

  if (logged) {
    return (
      <View className="gap-4">
        <TogetherMoment logged={logged} title={activity.title} units={units} drop={drop} headingRef={momentHeading} />
        <View className="gap-3">
          <Button
            block
            label="See everyone together"
            onPress={() => {
              router.dismissTo("/together");
            }}
          />
          <Button block variant="secondary" label="Log another" onPress={onAnother} />
        </View>
      </View>
    );
  }

  if (spec.unsupported.length > 0) {
    return (
      <FormCard>
        {header}
        <Notice
          tone="info"
          title="This one can't be logged from the app yet"
          message={`It asks for something the app can't fill in yet (${spec.unsupported.join(", ")}).`}
        />
      </FormCard>
    );
  }

  const limits = limitsText(activity);
  const error = log.isError ? fromThrown(log.error) : null;
  const gone = error !== null && isGone(error);
  return (
    <FormCard>
      {header}
      {limits ? (
        <Text variant="small" tone="muted">
          {limits}
        </Text>
      ) : null}
      {spec.fields.length > 0 ? (
        <LogFields fields={spec.fields} values={values} errors={errors} isRequired={requiredNow} onChange={change} onBlur={blur} register={register} />
      ) : null}
      <TextField
        label="Anything to add? (optional)"
        hint={`Only you see this. Up to ${String(NOTES_MAX)} characters.`}
        value={notes}
        onChangeText={setNotes}
        multiline
        maxLength={NOTES_MAX}
      />
      {preview.length > 0 ? (
        <Card tone="soft" testID="impact-preview">
          <Text variant="small">That's about {preview.join(" · ")}.</Text>
        </Card>
      ) : null}
      {error ? (
        <Notice
          tone={error.kind === "rate_limited" || gone ? "warning" : "danger"}
          message={logProblem(error)}
          testID="log-problem"
          action={
            gone
              ? {
                  label: "See what you can log",
                  onPress: () => {
                    router.dismissTo("/log");
                  },
                }
              : undefined
          }
        />
      ) : null}
      {gone ? null : <Button block label="Log it" loading={log.isPending} onPress={submit} />}
    </FormCard>
  );
}
