// Delete the account, with the password again (a stolen session alone can't do it). Offers the
// data download first.
import { Button, Notice, Screen, Text, TextField } from "@ecorise/ui";
import { router } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import { fromThrown, messageFor, unwrap } from "../src/api/errors";
import { BackButton } from "../src/components/BackButton";
import { useDownloadMyData } from "../src/features/useExport";
import { useSession } from "../src/session/SessionProvider";

export default function DeleteAccount() {
  const session = useSession();
  const download = useDownloadMyData();
  const [password, setPassword] = useState("");
  const [passwordError, setPasswordError] = useState<string | undefined>();
  const [problem, setProblem] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit() {
    if (sending) return;
    setProblem(null);
    if (!password) {
      setPasswordError("Enter your password to confirm.");
      return;
    }
    setSending(true);
    try {
      await unwrap(session.api.DELETE("/v1/users/me", { body: { password } }));
    } catch (thrown) {
      const error = fromThrown(thrown);
      setSending(false);
      if (error.kind === "unauthorized") setPasswordError("That password isn't right.");
      else setProblem(messageFor(error));
      return;
    }
    await session.accountDeleted();
  }

  return (
    <Screen testID="delete-account">
      <BackButton fallback="/me" />
      <View className="gap-2">
        <Text variant="title">Delete your account</Text>
        <Text variant="body">
          This can't be undone. Your account goes straight away, and your activities, points and cheers are removed within a few
          minutes.
        </Text>
      </View>
      <View className="gap-2">
        <Text variant="small" tone="muted">
          Want a copy first?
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
      </View>
      {problem ? <Notice tone="danger" message={problem} /> : null}
      <TextField
        label="Your password"
        password
        value={password}
        onChangeText={(value) => {
          setPassword(value);
          if (passwordError) setPasswordError(undefined);
        }}
        error={passwordError}
        autoComplete="current-password"
        textContentType="password"
        autoCapitalize="none"
        returnKeyType="go"
        onSubmitEditing={() => {
          void submit();
        }}
      />
      <Button
        block
        variant="danger"
        label="Delete my account"
        loading={sending}
        onPress={() => {
          void submit();
        }}
      />
      <Button
        variant="quiet"
        label="Keep my account"
        disabled={sending}
        onPress={() => {
          if (router.canGoBack()) router.back();
          else router.replace("/me");
        }}
      />
    </Screen>
  );
}
