// The owner's new challenge: one activity, how many times together, for how many days.
import type { Schemas } from "@ecorise/api-client";
import { Button, Card, CategoryBadge, LoadingRegion, Notice, Skeleton, Text, TextField, type TextFieldRef, typeScale } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { circleKeys } from "../api/circles";
import { type AppError, messageFor, unwrap } from "../api/errors";
import { queryKeys, useCatalogue, type Activity } from "../api/queries";
import { moveFocus, type FocusTarget } from "../components/focus";
import { useApi } from "../session/SessionProvider";
import { ActivityRow } from "./ActivityRow";
import { useCatalogueFilter } from "./CatalogueSearch";
import { counted, dayIn, daysAfter, dayWords } from "./challengeWords";
import { useAction } from "./useAction";

type Circle = Schemas["CircleDetail"];

const TARGET = { min: 1, max: 100_000 };
const DAYS = { min: 3, max: 31 };

/** The whole number someone typed ("1,000" and "1 000" too), or null when it isn't one in range. */
function wholeNumber(text: string, { min, max }: typeof TARGET): number | null {
  const typed = text.trim();
  const digits = /^\d{1,3}([,\s]\d{3})+$/.test(typed) ? typed.replace(/[,\s]/g, "") : typed;
  const value = /^\d{1,9}$/.test(digits) ? Number(digits) : NaN;
  return value >= min && value <= max ? value : null;
}

function ActivityChoice({ onChoose }: { onChoose: (activity: Activity) => void }) {
  const catalogue = useCatalogue();
  const filter = useCatalogueFilter(catalogue.data?.items ?? []);
  if (catalogue.isPending) {
    return (
      <LoadingRegion label="Loading the activities">
        {[0, 1, 2].map((key) => (
          <Skeleton key={key} height={typeScale.subheading.lineHeight * 2} />
        ))}
      </LoadingRegion>
    );
  }
  if (!catalogue.data) {
    return (
      <Notice
        tone="danger"
        message={`We couldn't load the activities. ${messageFor(catalogue.error)}`}
        action={{ label: "Try again", loading: catalogue.isFetching, onPress: () => void catalogue.refetch() }}
      />
    );
  }
  if (catalogue.data.items.length === 0) return <Text variant="body">There's nothing to choose from yet. Activities appear here as soon as they're added.</Text>;
  return (
    <>
      {filter.controls}
      {filter.noMatch}
      <View>
        {filter.filtered.map((activity) => (
          <ActivityRow
            key={activity.id}
            testID="challenge-activity"
            activity={activity}
            hint="Chooses it for the challenge"
            onPress={() => {
              onChoose(activity);
            }}
          />
        ))}
      </View>
    </>
  );
}

function explain(error: AppError): string | undefined {
  if (error.code === "challenge_running") return "This circle already has a challenge. Let it finish or cancel it first.";
  if (error.code === "activities_unavailable") return "We couldn't check the activity just now, so the challenge isn't set. Please try again in a moment.";
  if (error.code === "owner_only") return "Only the circle's owner can set a challenge.";
  if (error.transient && error.kind !== "offline") return "No answer came, so the challenge may be set already. Look at the circle before you try again.";
  return undefined;
}

/** `onDone`: it's set, and the person is still here. */
export function ChallengeForm({ circle, onDone }: { circle: Circle; onDone: () => void }) {
  const api = useApi();
  const client = useQueryClient();
  const action = useAction();
  const [activity, setActivity] = useState<Activity | null>(null);
  const [retired, setRetired] = useState(false);
  const [target, setTarget] = useState("");
  const [days, setDays] = useState("");
  const [wrong, setWrong] = useState<{ target?: string | undefined; days?: string | undefined }>({});
  const [toFix, setToFix] = useState<{ field: "target" | "days" } | null>(null);
  const targetField = useRef<TextFieldRef>(null);
  const daysField = useRef<TextFieldRef>(null);
  const step = useRef<FocusTarget>(null);
  const started = useRef(false);
  const here = useRef(true);
  useFocusEffect(
    useCallback(() => {
      here.current = true;
      return () => {
        here.current = false;
      };
    }, []),
  );
  // The row or button just pressed is gone: on to what replaced it.
  useEffect(() => {
    if (started.current) moveFocus(step.current);
    started.current = true;
  }, [activity]);
  // Once after each try, not when putting the first field right leaves only the second wrong.
  useEffect(() => {
    if (!toFix || action.busy) return;
    (toFix.field === "target" ? targetField : daysField).current?.focus();
  }, [toFix, action.busy]);
  function refuse(ofTarget: string | undefined, ofDays: string | undefined) {
    setWrong({ target: ofTarget, days: ofDays });
    setToFix({ field: ofTarget ? "target" : "days" });
  }

  const goal = wholeNumber(target, TARGET);
  const length = wholeNumber(days, DAYS);

  async function create(chosen: Activity) {
    setToFix(null);
    if (goal === null || length === null) {
      refuse(goal === null ? "Enter a whole number from 1 to 100,000." : undefined, length === null ? "Enter a whole number from 3 to 31." : undefined);
      return;
    }
    const worked = await action.run(
      async () => {
        const body = { activity_id: chosen.id, target: goal, days: length };
        const challenge = await unwrap(api.POST("/v1/circles/{circle_id}/challenges", { params: { path: { circle_id: circle.id } }, body }));
        const unseen = { state: "upcoming", counted_from: null, logs: null, impact: null, reached: null } as const;
        client.setQueryData<Circle | null>(circleKeys.one(circle.id), (now) => now && { ...now, challenge: { ...challenge, ...unseen } });
      },
      (error) => {
        if (error.code === "activity_unavailable") {
          setRetired(true);
          setActivity(null);
          void client.invalidateQueries({ queryKey: queryKeys.catalogue });
          return "";
        }
        const { target: ofTarget, days: ofDays } = error.fields;
        if (ofTarget || ofDays) {
          refuse(ofTarget, ofDays);
          return "";
        }
        return explain(error);
      },
    );
    void client.invalidateQueries({ queryKey: circleKeys.one(circle.id) });
    if (worked && here.current) onDone();
  }

  if (!activity) {
    return (
      <Card>
        <View ref={step} tabIndex={-1} className="web:outline-none">
          <Text variant="heading">What will you do together?</Text>
        </View>
        {retired ? <Notice tone="warning" message="That activity isn't available any more. Choose another one." /> : null}
        <ActivityChoice
          onChoose={(chosen) => {
            setRetired(false);
            setActivity(chosen);
          }}
        />
      </Card>
    );
  }
  const first = daysAfter(dayIn(circle.time_zone), 1);
  return (
    <>
      <Card>
        <View ref={step} tabIndex={-1} className="flex-row items-center gap-3 web:outline-none">
          <CategoryBadge category={activity.category} />
          <Text variant="subheading" className="min-w-0 flex-1">
            {activity.title}
          </Text>
        </View>
        <Button
          variant="quiet"
          inline
          label="Choose something else"
          disabled={action.busy}
          onPress={() => {
            setActivity(null);
          }}
        />
      </Card>
      <TextField
        ref={targetField}
        label={activity.noun ? `How many ${activity.noun.many}?` : "How many times?"}
        hint="All of you together: up to 100,000."
        value={target}
        onChangeText={(next) => {
          setTarget(next);
          setWrong((now) => ({ ...now, target: undefined }));
        }}
        error={wrong.target}
        editable={!action.busy}
        required
        inputMode="numeric"
        maxLength={12}
      />
      <TextField
        ref={daysField}
        label="For how many days?"
        hint="From 3 to 31."
        value={days}
        onChangeText={(next) => {
          setDays(next);
          setWrong((now) => ({ ...now, days: undefined }));
        }}
        error={wrong.days}
        editable={!action.busy}
        required
        inputMode="numeric"
        maxLength={4}
      />
      <View accessibilityLiveRegion="polite" className="gap-1">
        {goal === null ? null : (
          <Text variant="subheading" numeric>
            {`Our goal: ${counted(goal, activity.noun)}`}
          </Text>
        )}
        <Text variant="body">{length === null ? "Starts at the circle's midnight." : `Starts at the circle's midnight and runs until ${dayWords(daysAfter(first, length - 1))}.`}</Text>
      </View>
      {action.problem ? <Notice tone="danger" message={action.problem} /> : null}
      <Button block label="Set the challenge" loading={action.busy} onPress={() => void create(activity)} />
    </>
  );
}
