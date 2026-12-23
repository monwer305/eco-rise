// The parts of Me, each with its own loading, error and success states.
import type { MyProfile } from "@ecorise/api-client";
import { Avatar, Button, Card, ChoiceGroup, Notice, Text, TextField } from "@ecorise/ui";
import { router } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import { messageFor } from "../api/errors";
import { useResendVerification, useUpdateProfile } from "../api/queries";
import { useUnsavedChangesWarning } from "../components/useUnsavedChangesWarning";
import { useLogQueue } from "../offline/OfflineQueue";
import { useSession } from "../session/SessionProvider";
import { useDownloadMyData } from "./useExport";
import { checkName, NAME_MAX } from "./validation";

/** Who you are here, for the hero band at the top of Me. */
export function ProfileHeader({ profile }: { profile: MyProfile }) {
  const anonymous = profile.visibility === "anonymous";
  return (
    <View testID="profile-header" className="flex-row items-center gap-4">
      <Avatar
        size="large"
        person={anonymous ? { anonymous: true } : { anonymous: false, displayName: profile.display_name, avatarUrl: profile.avatar_url }}
      />
      <View className="min-w-0 flex-1 gap-1">
        <Text variant="heading" tone="onBand">
          {profile.display_name ?? "You"}
        </Text>
        <Text variant="small" tone="onBand" selectable>
          {profile.email}
        </Text>
        <Text variant="small" tone="onBand">
          {anonymous ? "Others see you as part of the count, never by name." : "Others can see your name and picture."}
        </Text>
      </View>
    </View>
  );
}

export function VerifyEmailNotice({ profile }: { profile: MyProfile }) {
  const resend = useResendVerification();
  if (profile.email_verified) return null;
  return (
    <Notice
      testID="verify-email-notice"
      tone="info"
      title="Confirm your email when you have a moment"
      message={
        resend.isSuccess
          ? "Sent. Check your inbox (and the spam folder) for the newest link."
          : resend.isError
            ? messageFor(resend.error)
            : `We sent a link to ${profile.email}. You can keep using EcoRise meanwhile.`
      }
      action={{
        label: "Send it again",
        loading: resend.isPending,
        onPress: () => {
          resend.mutate(profile.email);
        },
      }}
    />
  );
}

export function VisibilitySection({ profile }: { profile: MyProfile }) {
  const update = useUpdateProfile();
  const current = profile.visibility;
  function choose(visibility: "anonymous" | "public") {
    if (visibility === current || update.isPending) return;
    update.mutate({ visibility });
  }
  return (
    <Card>
      <Text variant="heading">How others see you</Text>
      <Text variant="small" tone="muted">
        You're counted, not named: your name stays hidden unless you choose to show it. Either way, everything you do counts in the shared numbers. A change reaches others within 30 seconds.
      </Text>
      <ChoiceGroup
        accessibilityLabel="How others see you"
        value={current}
        onChange={choose}
        options={[
          { value: "anonymous", testID: "me-anonymous", title: "Stay anonymous", description: "You're part of the count. Nobody sees your name or picture." },
          { value: "public", testID: "me-public", title: "Show my name", description: "People can see your name and picture next to what you do." },
        ]}
      />
      {update.isError ? (
        <Notice
          tone="danger"
          message={`We couldn't save that, so nothing changed. ${messageFor(update.error)}`}
        />
      ) : null}
      {current === "public" && !profile.display_name ? (
        <Text variant="small" tone="warning">
          Add your name below so people know it's you.
        </Text>
      ) : null}
    </Card>
  );
}

export function NameSection({ profile }: { profile: MyProfile }) {
  const update = useUpdateProfile();
  const saved = profile.display_name ?? "";
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState<string | undefined>();
  const [justSaved, setJustSaved] = useState(false);
  const value = draft ?? saved;
  const dirty = draft !== null && draft.trim() !== saved;
  useUnsavedChangesWarning(dirty && !update.isPending);

  function save() {
    if (!dirty || update.isPending) return;
    const problem = checkName(value);
    setError(problem);
    if (problem) return;
    const trimmed = value.trim();
    update.mutate(
      { display_name: trimmed ? trimmed : null },
      {
        onSuccess: () => {
          setDraft(null);
          setJustSaved(true);
        },
      },
    );
  }

  return (
    <Card>
      <Text variant="heading">Your name</Text>
      <TextField
        label="Name"
        hint={`Shown only if you choose to show your name. Up to ${String(NAME_MAX)} characters.`}
        value={value}
        onChangeText={(next) => {
          setDraft(next);
          setJustSaved(false);
          if (error) setError(checkName(next));
        }}
        onBlur={() => {
          setError(checkName(value));
        }}
        error={error}
        autoComplete="name"
        maxLength={120}
        returnKeyType="done"
        onSubmitEditing={save}
      />
      {update.isError ? <Notice tone="danger" message={`We couldn't save your name. ${messageFor(update.error)}`} /> : null}
      {justSaved ? (
        <Text variant="small" tone="success" accessibilityLiveRegion="polite">
          Saved.
        </Text>
      ) : null}
      <Button label="Save name" disabled={!dirty} loading={update.isPending} onPress={save} />
    </Card>
  );
}

export function DataSection() {
  const download = useDownloadMyData();
  return (
    <Card>
      <Text variant="heading">Your data</Text>
      <Text variant="small" tone="muted">
        Everything EcoRise keeps about you, in one file you can keep.
      </Text>
      {download.isError ? <Notice tone="danger" message={messageFor(download.error)} /> : null}
      {download.isSuccess ? (
        <Text variant="small" tone="success" accessibilityLiveRegion="polite">
          Your file is ready: ecorise-export.json.
        </Text>
      ) : null}
      <Button
        variant="secondary"
        label="Download my data"
        loading={download.isPending}
        onPress={() => {
          download.mutate();
        }}
      />
      <Button
        variant="quiet"
        label="Delete my account"
        onPress={() => {
          router.push("/delete-account");
        }}
      />
    </Card>
  );
}

export function SessionSection() {
  const session = useSession();
  const waiting = useLogQueue().items.length;
  const [signingOut, setSigningOut] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [everywhere, setEverywhere] = useState<{ pending: boolean; error: unknown }>({ pending: false, error: null });

  return (
    <Card>
      <Text variant="heading">Signing out</Text>
      {waiting > 0 ? (
        <Notice
          tone="warning"
          testID="sign-out-waiting"
          message={`${waiting === 1 ? "1 log is" : `${String(waiting)} logs are`} still waiting to send from this phone. Signing out removes ${waiting === 1 ? "it" : "them"} without counting ${waiting === 1 ? "it" : "them"}.`}
        />
      ) : null}
      <Button
        variant="secondary"
        label="Sign out"
        loading={signingOut}
        onPress={() => {
          setSigningOut(true);
          void session.signOut();
        }}
      />
      {confirming ? (
        <View testID="confirm-everywhere" className="gap-3 rounded-md border border-border-subtle bg-surface-sunken p-4">
          <Text variant="label">Sign out on every device?</Text>
          <Text variant="small" tone="muted">
            Every phone and browser you use EcoRise on, this one too, will need to log in again.
          </Text>
          {everywhere.error ? <Notice tone="danger" message={messageFor(everywhere.error)} /> : null}
          <View className="flex-row flex-wrap gap-3">
            <Button
              variant="danger"
              label="Yes, sign out everywhere"
              loading={everywhere.pending}
              onPress={() => {
                setEverywhere({ pending: true, error: null });
                session.signOutEverywhere().catch((error: unknown) => {
                  setEverywhere({ pending: false, error });
                });
              }}
            />
            <Button
              variant="quiet"
              label="Cancel"
              disabled={everywhere.pending}
              onPress={() => {
                setConfirming(false);
                setEverywhere({ pending: false, error: null });
              }}
            />
          </View>
        </View>
      ) : (
        <Button
          variant="quiet"
          label="Sign out on every device"
          onPress={() => {
            setConfirming(true);
          }}
        />
      )}
    </Card>
  );
}
