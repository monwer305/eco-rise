// Onboarding, right after sign-up: what EcoRise is for, and how you appear to others.
// Anonymous is preselected; both choices look the same; skipping keeps anonymous (the server's
// default). A second screen (favourite activities) waits for an API that can store them.
import { Button, ChoiceCard, Notice, Screen, Text, TextField } from "@ecorise/ui";
import { useState } from "react";
import { View } from "react-native";
import { messageFor } from "../src/api/errors";
import { useProfile, useUpdateProfile } from "../src/api/queries";
import { useOnboarding } from "../src/features/onboarding";
import { checkName } from "../src/features/validation";

type Visibility = "anonymous" | "public";

export default function Onboarding() {
  const onboarding = useOnboarding();
  const profile = useProfile();
  const update = useUpdateProfile();
  const [choice, setChoice] = useState<Visibility>("anonymous");
  const [name, setName] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | undefined>();
  const shownName = name ?? profile.data?.display_name ?? "";

  function save() {
    if (update.isPending) return;
    if (choice === "anonymous") {
      if (profile.data?.visibility === "public") {
        update.mutate({ visibility: "anonymous" }, { onSuccess: onboarding.finish });
      } else {
        onboarding.finish();
      }
      return;
    }
    const trimmed = shownName.trim();
    const problem = trimmed ? checkName(trimmed) : "Add the name people will see, or stay anonymous.";
    setNameError(problem);
    if (problem) return;
    update.mutate({ visibility: "public", display_name: trimmed }, { onSuccess: onboarding.finish });
  }

  return (
    <Screen testID="onboarding">
      <View className="gap-3">
        <Text variant="label" tone="accent">
          Welcome to EcoRise
        </Text>
        <Text variant="title">You're counted, not named.</Text>
        <Text variant="body">
          Everything you log joins what everyone does together: "you and 214 others biked today". Your name stays hidden unless you
          choose to show it.
        </Text>
      </View>
      <View accessibilityRole="radiogroup" accessibilityLabel="How others see you" className="gap-3">
        <ChoiceCard
          testID="choice-anonymous"
          title="Stay anonymous"
          description="You're part of the count. Nobody sees your name or picture."
          selected={choice === "anonymous"}
          onSelect={() => {
            setChoice("anonymous");
          }}
        />
        <ChoiceCard
          testID="choice-public"
          title="Show my name"
          description="People can see your name and picture next to what you do."
          selected={choice === "public"}
          onSelect={() => {
            setChoice("public");
          }}
        />
      </View>
      {choice === "public" ? (
        <TextField
          label="The name people will see"
          value={shownName}
          onChangeText={(value) => {
            setName(value);
            if (nameError) setNameError(undefined);
          }}
          onBlur={() => {
            setNameError(shownName.trim() ? checkName(shownName) : undefined);
          }}
          error={nameError}
          autoComplete="name"
          maxLength={120}
        />
      ) : null}
      <Text variant="small" tone="muted">
        You can change this any time in Me.
      </Text>
      {update.isError ? <Notice tone="danger" message={`We couldn't save your choice. ${messageFor(update.error)}`} /> : null}
      <View className="gap-3">
        <Button block label="Continue" loading={update.isPending} onPress={save} />
        <Button block variant="quiet" label="Skip for now" disabled={update.isPending} onPress={onboarding.finish} />
      </View>
    </Screen>
  );
}
