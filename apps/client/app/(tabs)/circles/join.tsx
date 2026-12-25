// "I have a code": type it, see whose circle it is and what joining means, then decide. The code
// is typed, never a link: an address stays in browser history (useJoinCircle.ts).
import { Button, Card, Checkbox, IconBadge, Notice, Screen, Text, TextField, type TextFieldRef } from "@ecorise/ui";
import { router } from "expo-router";
import { useEffect, useRef } from "react";
import { View } from "react-native";
import { BackButton } from "../../../src/components/BackButton";
import { moveFocus, type FocusTarget } from "../../../src/components/focus";
import { OfflineNotice } from "../../../src/components/OfflineNotice";
import { CircleAgreement } from "../../../src/features/CircleAgreement";
import { CircleNameField } from "../../../src/features/CircleNameField";
import { useJoinCircle } from "../../../src/features/useJoinCircle";
import { people } from "../../../src/format";

const toMyCircles = () => {
  router.dismissTo("/circles");
};

export default function JoinCircle() {
  const form = useJoinCircle();
  const { preview, joined } = form;
  const result = useRef<FocusTarget>(null);
  const codeField = useRef<TextFieldRef>(null);
  const codeError = form.problem("code");

  // To what just appeared: the circle, "You're in", or the code to put right.
  useEffect(() => {
    if (preview || joined) moveFocus(result.current);
  }, [preview, joined]);
  useEffect(() => {
    if (codeError && !form.busy) codeField.current?.focus();
  }, [codeError, form.busy]);

  if (joined) {
    return (
      <Screen testID="circle-joined" edges={["top", "left", "right"]}>
        <Card tone="field">
          <View ref={result} tabIndex={-1} accessibilityLiveRegion="polite" className="gap-2 web:outline-none">
            <Text variant="title">You're in</Text>
            <Text variant="subheading">{joined.name}</Text>
            <Text variant="body">What you do from here can add to the circle.</Text>
          </View>
          <Button
            block
            label="Open the circle"
            onPress={() => {
              router.replace({ pathname: "/circles/[id]", params: { id: joined.id } });
            }}
          />
        </Card>
      </Screen>
    );
  }

  const formError = form.problem("form");
  return (
    <Screen testID="circle-join" edges={["top", "left", "right"]}>
      <BackButton fallback="/circles" disabled={form.busy} />
      <Text variant="title">Join a circle</Text>
      <OfflineNotice />
      <TextField
        ref={codeField}
        label="Invite code"
        hint="Capitals, spaces and hyphens don't matter."
        value={form.code}
        onChangeText={form.changeCode}
        error={codeError}
        editable={!form.busy}
        autoCapitalize="characters"
        autoComplete="off"
        autoCorrect={false}
        spellCheck={false}
        maxLength={64}
        returnKeyType="go"
        onSubmitEditing={preview ? undefined : form.lookUp}
      />
      {preview ? (
        <Card testID="circle-preview">
          <View ref={result} tabIndex={-1} accessibilityLiveRegion="polite" className="flex-row items-center gap-3 web:outline-none">
            <IconBadge icon="people" tint="green" />
            <View className="min-w-0 flex-1 gap-1">
              <Text variant="heading">{preview.name}</Text>
              <Text variant="small" tone="muted">
                {preview.owner_name ? `${preview.owner_name}'s circle · ${people(preview.member_count)}` : people(preview.member_count)}
              </Text>
            </View>
          </View>
          {preview.already_member ? <Text variant="body">You're already in this circle.</Text> : null}
        </Card>
      ) : null}
      {preview && !preview.already_member && form.canAgree ? (
        <>
          <CircleAgreement />
          <CircleNameField me={form.me} busy={form.busy} />
          <Checkbox label="I understand and want to join" checked={form.agreed} onChange={form.setAgreed} />
        </>
      ) : null}
      {formError ? <Notice tone="danger" message={formError} /> : null}
      <View className="gap-2">
        {preview?.already_member ? (
          <Button block label="See my circles" onPress={toMyCircles} />
        ) : preview && form.canAgree ? (
          <Button block label="Join this circle" disabled={!form.agreed} loading={form.busy} onPress={form.join} />
        ) : (
          <Button block label="Look up the code" loading={form.busy} onPress={form.lookUp} />
        )}
        {preview?.already_member ? null : <Button variant="quiet" label="Not now" disabled={form.busy} onPress={toMyCircles} />}
      </View>
    </Screen>
  );
}
