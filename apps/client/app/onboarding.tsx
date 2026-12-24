// Onboarding, right after sign-up, two skippable steps. (a) What EcoRise is for, and how you
// appear to others: anonymous is preselected, both choices look the same, skipping keeps
// anonymous (the server's default). (b) A few favourite activities from the real catalogue,
// one tap away in Log (changeable there any time).
import { Button, ChoiceGroup, Notice, Screen, SoftField, SproutScene, Text, TextField } from "@ecorise/ui";
import { useState } from "react";
import { View } from "react-native";
import { messageFor } from "../src/api/errors";
import { useProfile, useUpdateProfile } from "../src/api/queries";
import { FavouritesPicker } from "../src/features/FavouritesPicker";
import { useOnboarding } from "../src/features/onboarding";
import { checkName } from "../src/features/validation";

type Visibility = "anonymous" | "public";

function Favourites({ onDone }: { onDone: () => void }) {
  return (
    <Screen testID="onboarding-favourites">
      <View className="gap-3">
        <Text variant="label" tone="accent">
          Step 2 of 2
        </Text>
        <Text variant="title">What do you do most?</Text>
        <Text variant="body">Pick a few favourites to log them in one tap. You can change them any time in Log.</Text>
      </View>
      <FavouritesPicker onDone={onDone} saveLabel="Save and start" skipLabel="Skip for now" />
    </Screen>
  );
}

export default function Onboarding() {
  const [step, setStep] = useState<"privacy" | "favourites">("privacy");
  const onboarding = useOnboarding();
  if (step === "favourites") return <Favourites onDone={onboarding.finish} />;
  return (
    <Privacy
      onDone={() => {
        setStep("favourites");
      }}
    />
  );
}

function Privacy({ onDone }: { onDone: () => void }) {
  const profile = useProfile();
  const update = useUpdateProfile();
  const [choice, setChoice] = useState<Visibility>("anonymous");
  const [name, setName] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | undefined>();
  const shownName = name ?? profile.data?.display_name ?? "";

  function save() {
    if (update.isPending || profile.isPending) return;
    if (choice === "anonymous") {
      if (profile.data?.visibility === "public") {
        update.mutate({ visibility: "anonymous" }, { onSuccess: onDone });
      } else {
        onDone();
      }
      return;
    }
    const trimmed = shownName.trim();
    const problem = trimmed ? checkName(trimmed) : "Add the name people will see, or stay anonymous.";
    setNameError(problem);
    if (problem) return;
    update.mutate({ visibility: "public", display_name: trimmed }, { onSuccess: onDone });
  }

  return (
    <Screen testID="onboarding">
      <SoftField className="gap-3 rounded-xl px-6 pt-6">
        <Text variant="label" tone="accent">
          Welcome to EcoRise · Step 1 of 2
        </Text>
        <Text variant="title">You're counted, not named.</Text>
        <Text variant="body">
          Everything you log joins what everyone does together: "you and 214 others biked today". Your name stays hidden unless you
          choose to show it.
        </Text>
        <SproutScene height={96} className="-mx-6" />
      </SoftField>
      <ChoiceGroup
        accessibilityLabel="How others see you"
        value={choice}
        onChange={setChoice}
        options={[
          { value: "anonymous", testID: "choice-anonymous", title: "Stay anonymous", description: "You're part of the count. Nobody sees your name or picture." },
          { value: "public", testID: "choice-public", title: "Show my name", description: "People can see your name and picture next to what you do." },
        ]}
      />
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
        {/* Waits for the profile: saving needs to know how they're shown now. */}
        <Button block label="Continue" loading={update.isPending || profile.isPending} onPress={save} />
        <Button block variant="quiet" label="Skip for now" disabled={update.isPending} onPress={onDone} />
      </View>
    </Screen>
  );
}
