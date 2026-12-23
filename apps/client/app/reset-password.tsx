// Choose a new password, from the emailed link (/reset-password?token=...). Links work once and
// expire. A password the policy refuses is a 400 `weak_password` (shown on the field); any bad
// link is the same generic 400, said kindly with a way to get a new link.
import { Button, Notice, Screen, Text, TextField } from "@ecorise/ui";
import { router } from "expo-router";
import { useMemo, useState } from "react";
import { View } from "react-native";
import { fromThrown, messageFor, unwrap } from "../src/api/errors";
import { useForm } from "../src/features/useForm";
import { usePasswordPolicy } from "../src/api/queries";
import { checkNewPassword, passwordHint } from "../src/features/validation";
import { useOneTimeToken } from "../src/features/oneTimeToken";
import { useSession, useSessionState } from "../src/session/SessionProvider";

export default function ResetPassword() {
  const token = useOneTimeToken();
  const session = useSession();
  const { status } = useSessionState();
  const policy = usePasswordPolicy();
  const confirmValidators = useMemo(() => ({ password: (value: string) => checkNewPassword(value, policy) }), [policy]);
  const form = useForm({ password: "", confirm: "" }, confirmValidators);
  const [sending, setSending] = useState(false);
  const [done, setDone] = useState(false);
  const [problem, setProblem] = useState<{ message: string; newLink: boolean } | null>(null);

  async function submit() {
    if (sending || !token) return;
    setProblem(null);
    const ok = form.validateAll();
    if (form.values.confirm !== form.values.password) {
      form.setError("confirm", "The two passwords don't match.");
      return;
    }
    if (!ok) return;
    setSending(true);
    try {
      await unwrap(session.api.POST("/v1/auth/reset-password", { body: { token, new_password: form.values.password } }));
      setDone(true);
      // Every session of the account was just ended by the server: end this one too.
      if (status === "signed-in") await session.endLocally("password-changed");
    } catch (thrown) {
      const error = fromThrown(thrown);
      if (error.code === "weak_password") {
        form.setError("password", error.userMessage);
      } else if (error.kind === "bad_request") {
        setProblem({
          message: "This link has already been used or has expired. Ask for a new one and use the newest email.",
          newLink: true,
        });
      } else if (error.kind === "validation" && Object.keys(error.fields).length > 0) {
        form.setServerErrors(error.fields, { new_password: "password" });
      } else {
        setProblem({ message: messageFor(error), newLink: false });
      }
    } finally {
      setSending(false);
    }
  }

  if (!token) {
    return (
      <Screen testID="reset-password">
        <Text variant="title">This link isn't complete</Text>
        <Text variant="body" tone="muted">
          Open the link from the email again, or ask for a new one.
        </Text>
        <Button
          label="Ask for a new link"
          onPress={() => {
            router.replace("/forgot-password");
          }}
        />
      </Screen>
    );
  }

  if (done) {
    return (
      <Screen testID="reset-password">
        <Text variant="title">Your password is changed</Text>
        <Text variant="body" tone="muted">
          For your safety you're signed out everywhere. Log in with your new password.
        </Text>
        <Button
          label="Log in"
          onPress={() => {
            router.replace("/log-in");
          }}
        />
      </Screen>
    );
  }

  return (
    <Screen testID="reset-password">
      <View className="gap-2">
        <Text variant="title">Choose a new password</Text>
        <Text variant="body" tone="muted">
          {passwordHint(policy)} Changing it signs you out on every device.
        </Text>
      </View>
      {problem ? (
        <Notice
          tone="danger"
          message={problem.message}
          action={
            problem.newLink
              ? {
                  label: "Ask for a new link",
                  onPress: () => {
                    router.replace("/forgot-password");
                  },
                }
              : undefined
          }
        />
      ) : null}
      <TextField
        label="New password"
        password
        hint={passwordHint(policy)}
        value={form.values.password}
        onChangeText={(value) => {
          form.setValue("password", value);
        }}
        onBlur={() => {
          form.blur("password");
        }}
        error={form.errors.password}
        autoComplete="new-password"
        textContentType="newPassword"
        autoCapitalize="none"
      />
      <TextField
        label="New password again"
        password
        value={form.values.confirm}
        onChangeText={(value) => {
          form.setValue("confirm", value);
          if (form.errors.confirm) form.setError("confirm", undefined);
        }}
        error={form.errors.confirm}
        autoComplete="new-password"
        textContentType="newPassword"
        autoCapitalize="none"
        returnKeyType="go"
        onSubmitEditing={() => {
          void submit();
        }}
      />
      <Button
        block
        label="Save my new password"
        loading={sending}
        onPress={() => {
          void submit();
        }}
      />
    </Screen>
  );
}
