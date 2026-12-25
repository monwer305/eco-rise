// "Start a circle": name it, read what everyone in one agrees to, then invite someone.
import { Button, Card, Checkbox, LoadingRegion, Notice, Screen, Skeleton, Text, TextField, typeScale, type TextFieldRef } from "@ecorise/ui";
import { router } from "expo-router";
import { useEffect, useRef } from "react";
import { View } from "react-native";
import type { Circle } from "../../../src/api/circles";
import { messageFor } from "../../../src/api/errors";
import { BackButton } from "../../../src/components/BackButton";
import { moveFocus, type FocusTarget } from "../../../src/components/focus";
import { OfflineNotice } from "../../../src/components/OfflineNotice";
import { useSheet } from "../../../src/components/useSheet";
import { CircleAgreement } from "../../../src/features/CircleAgreement";
import { CircleNameField } from "../../../src/features/CircleNameField";
import { InviteSheet } from "../../../src/features/InviteSheet";
import { useStartCircle } from "../../../src/features/useStartCircle";
import { CIRCLE_NAME_MAX } from "../../../src/features/validation";

export default function StartCircle() {
  const form = useStartCircle();
  const { started, consent } = form;
  const invite = useSheet<true>();
  const open = (circle: Circle) => {
    router.replace({ pathname: "/circles/[id]", params: { id: circle.id } });
  };
  const result = useRef<FocusTarget>(null);
  const nameField = useRef<TextFieldRef>(null);
  useEffect(() => {
    if (started) moveFocus(result.current);
  }, [started]);
  useEffect(() => {
    if (form.wrongName && !form.busy) nameField.current?.focus();
  }, [form.wrongName, form.busy]);

  if (started) {
    return (
      <Screen testID="circle-started" edges={["top", "left", "right"]}>
        <Card tone="field">
          <View ref={result} tabIndex={-1} accessibilityLiveRegion="polite" className="gap-2 web:outline-none">
            <Text variant="title">Your circle is here</Text>
            <Text variant="subheading">{started.name}</Text>
            <Text variant="body">Good things are better together. Invite someone.</Text>
          </View>
          <Button
            block
            label="Invite people"
            onPress={() => {
              invite.show(true);
            }}
          />
          <Button
            block
            variant="quiet"
            label="Open the circle"
            onPress={() => {
              open(started);
            }}
          />
        </Card>
        {/* On to the circle afterwards: it knows whether there's a code now. */}
        {invite.open ? (
          <InviteSheet
            circle={started}
            onClose={() => {
              invite.close();
              open(started);
            }}
          />
        ) : null}
      </Screen>
    );
  }

  let agreement;
  if (form.newerText) {
    agreement = <Notice tone="danger" message={form.newerText} />;
  } else if (consent.data !== undefined) {
    agreement = (
      <>
        <CircleAgreement />
        <CircleNameField me={form.me} busy={form.busy} owner />
        <Checkbox label="I understand and want to start a circle" checked={form.agreed} onChange={form.setAgreed} />
        {form.problem ? <Notice tone="danger" message={form.problem} /> : null}
        <Button block label="Start the circle" disabled={!form.agreed} loading={form.busy} onPress={form.start} />
      </>
    );
  } else if (consent.isError) {
    agreement = (
      <Notice
        tone="danger"
        message={`We couldn't load what you agree to. ${messageFor(consent.error)}`}
        action={{ label: "Try again", loading: consent.isFetching, onPress: () => void consent.refetch() }}
      />
    );
  } else {
    agreement = (
      <LoadingRegion label="Loading what you agree to">
        <Skeleton height={typeScale.body.lineHeight * 6} rounded="md" />
      </LoadingRegion>
    );
  }
  return (
    <Screen testID="circle-new" edges={["top", "left", "right"]}>
      <BackButton fallback="/circles" disabled={form.busy} />
      <Text variant="title">Start a circle</Text>
      <OfflineNotice />
      {form.limit ? <Notice message={form.limit} /> : null}
      <TextField
        ref={nameField}
        label="Circle name"
        hint={`Everyone in the circle sees it, and so does anyone with an invite code. Up to ${String(CIRCLE_NAME_MAX)} characters.`}
        value={form.name}
        onChangeText={form.changeName}
        error={form.wrongName}
        editable={!form.busy}
        required
        maxLength={120}
        returnKeyType="done"
      />
      <Text variant="body">{`The circle's day starts at midnight in this device's time zone, ${form.zone.replace(/_/g, " ")}, for everyone in it. That can't be changed later.`}</Text>
      {agreement}
      <Button
        variant="quiet"
        label="Not now"
        disabled={form.busy}
        onPress={() => {
          router.dismissTo("/circles");
        }}
      />
    </Screen>
  );
}
