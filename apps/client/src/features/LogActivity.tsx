// Logging one activity: its form (generated from the activity's schema), then the moment.
// One Idempotency-Key per log, made at the tap and reused on every retry (LogAttempt), so a
// retry never counts twice. Offline or a lost answer keeps everything entered on screen.
import { Button, Card, Notice, Text, TextField } from "@ecorise/ui";
import { randomUUID } from "expo-crypto";
import { router } from "expo-router";
import { useMemo, useState } from "react";
import { View } from "react-native";
import { AppError, fromThrown, messageFor } from "../api/errors";
import { useLogActivity, type Activity } from "../api/queries";
import { useUnsavedChangesWarning } from "../components/useUnsavedChangesWarning";
import { impactLines, type Units } from "../format";
import { celebrateHaptic } from "./haptics";
import { LogAttempt } from "./logAttempt";
import { LogFields } from "./LogFields";
import { TogetherMoment } from "./TogetherMoment";
import { buildAttributes, checkAll, checkField, estimateImpact, formFromSchema, initialValues, type FieldValue, type FormValues } from "./logForm";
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

/** The kind message for a failed log, and whether what was entered is safe to send again. */
export function logProblem(error: AppError): string {
  switch (error.kind) {
    case "offline":
      return "You're offline. What you entered is still here: log it again when you're back online.";
    case "unreachable":
    case "timeout":
    case "unavailable":
    case "server":
      return `${messageFor(error)} What you entered is still here, and trying again won't count it twice.`;
    default:
      return messageFor(error);
  }
}

export function LogActivity({
  activity,
  units,
  onLogged,
  logged,
  onAnother,
}: {
  activity: Activity;
  units: Units;
  logged: Schemas["LoggedSubmission"] | null;
  onLogged: (logged: Schemas["LoggedSubmission"]) => void;
  onAnother: () => void;
}) {
  const spec = useMemo(() => formFromSchema(activity.metadata_schema), [activity.metadata_schema]);
  const [values, setValues] = useState<FormValues>(() => initialValues(spec));
  const [errors, setErrors] = useState<Record<string, string | undefined>>({});
  const [notes, setNotes] = useState("");
  const [attempt] = useState(() => new LogAttempt(randomUUID));
  const log = useLogActivity();
  const dirty = notes.trim() !== "" || spec.fields.some((field) => values[field.key] !== field.initial);
  useUnsavedChangesWarning(dirty && logged === null && !log.isPending);

  const preview = useMemo(() => {
    const attributes = buildAttributes(spec, values);
    const safe = Object.fromEntries(Object.entries(attributes).filter(([, value]) => typeof value !== "number" || Number.isFinite(value)));
    return impactLines(estimateImpact(activity.impact, safe), units);
  }, [spec, values, activity.impact, units]);

  function change(key: string, value: FieldValue) {
    setValues((current) => ({ ...current, [key]: value }));
    const field = spec.fields.find((candidate) => candidate.key === key);
    // Fix as you type once there's an error; choices and checkboxes check at once.
    if (field && (errors[key] !== undefined || field.kind === "choice")) {
      setErrors((current) => ({ ...current, [key]: checkField(field, value) }));
    }
  }

  function blur(key: string) {
    const field = spec.fields.find((candidate) => candidate.key === key);
    if (field) setErrors((current) => ({ ...current, [key]: checkField(field, values[key]) }));
  }

  function submit() {
    if (log.isPending) return; // no double logs from a double tap
    const problems = checkAll(spec, values);
    setErrors(problems);
    if (Object.keys(problems).length > 0) return;
    const attributes = buildAttributes(spec, values);
    const trimmedNotes = notes.trim() ? notes.trim() : null;
    const idempotencyKey = attempt.keyFor({ activity_id: activity.id, attributes, notes: trimmedNotes });
    log.mutate(
      { activity, attributes, notes: trimmedNotes, idempotencyKey },
      {
        onSuccess: (result) => {
          attempt.settle();
          celebrateHaptic();
          onLogged(result);
        },
        onError: (error) => {
          // A key the server has seen with other content can't be retried: the next tap is new.
          if (error instanceof AppError && error.code === "idempotency_key_reused") attempt.settle();
        },
      },
    );
  }

  if (logged) {
    return (
      <View className="gap-4">
        <TogetherMoment logged={logged} title={activity.title} units={units} />
        <View className="gap-3">
          <Button block label="Log another" onPress={onAnother} />
          <Button block variant="secondary" label="See everyone together" onPress={() => { router.dismissTo("/together"); }} />
        </View>
      </View>
    );
  }

  if (spec.unsupported.length > 0) {
    return (
      <Notice
        tone="info"
        title="This one can't be logged from the app yet"
        message={`It asks for something the app can't fill in yet (${spec.unsupported.join(", ")}).`}
      />
    );
  }

  const limits = limitsText(activity);
  const error = log.isError ? fromThrown(log.error) : null;
  return (
    <View className="gap-4">
      {limits ? (
        <Text variant="small" tone="muted">
          {limits}
        </Text>
      ) : null}
      {spec.fields.length > 0 ? <LogFields fields={spec.fields} values={values} errors={errors} onChange={change} onBlur={blur} /> : null}
      <TextField
        label="Anything to add? (optional)"
        hint="Only you see this."
        value={notes}
        onChangeText={setNotes}
        multiline
        maxLength={NOTES_MAX}
      />
      {preview.length > 0 ? (
        <Card className="bg-accent-soft" testID="impact-preview">
          <Text variant="small">That's about {preview.join(" · ")}.</Text>
        </Card>
      ) : null}
      {error ? <Notice tone={error.kind === "rate_limited" ? "warning" : "danger"} message={logProblem(error)} testID="log-problem" /> : null}
      <Button block label="Log it" loading={log.isPending} onPress={submit} />
    </View>
  );
}
