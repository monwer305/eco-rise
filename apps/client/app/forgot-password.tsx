// Ask for a reset link. The answer is the same whether or not the account exists, and so is
// what we show.
import { Button, Notice, Screen, Text, TextField } from "@ecorise/ui";
import { useState } from "react";
import { View } from "react-native";
import { messageFor, unwrap } from "../src/api/errors";
import { BackButton } from "../src/components/BackButton";
import { useForm } from "../src/features/useForm";
import { checkEmail } from "../src/features/validation";
import { useSession } from "../src/session/SessionProvider";

const validators = { email: checkEmail };

export default function ForgotPassword() {
  const session = useSession();
  const form = useForm({ email: "" }, validators);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit() {
    if (sending) return;
    setProblem(null);
    if (!form.validateAll()) return;
    setSending(true);
    try {
      await unwrap(session.api.POST("/v1/auth/forgot-password", { body: { email: form.values.email.trim() } }));
      setSent(true);
    } catch (error) {
      // Only the problem: an earlier "Check your inbox" would contradict it.
      setSent(false);
      setProblem(messageFor(error));
    } finally {
      setSending(false);
    }
  }

  return (
    <Screen testID="forgot-password">
      <BackButton fallback="/log-in" />
      <View className="gap-2">
        <Text variant="title">Forgot your password?</Text>
        <Text variant="body" tone="muted">
          Tell us your email and we'll send a link to choose a new one.
        </Text>
      </View>
      {sent ? (
        <Notice
          tone="success"
          title="Check your inbox"
          message="If an account uses that address, a link is on its way. It works once, so use the newest email if you get more than one."
        />
      ) : null}
      {problem ? <Notice tone="danger" message={problem} /> : null}
      <TextField
        label="Email"
        value={form.values.email}
        onChangeText={(value) => {
          form.setValue("email", value);
        }}
        onBlur={() => {
          form.blur("email");
        }}
        error={form.errors.email}
        autoComplete="email"
        textContentType="emailAddress"
        keyboardType="email-address"
        autoCapitalize="none"
        returnKeyType="send"
        onSubmitEditing={() => {
          void submit();
        }}
      />
      <Button
        block
        label={sent ? "Send another link" : "Send me a link"}
        loading={sending}
        onPress={() => {
          void submit();
        }}
      />
    </Screen>
  );
}
