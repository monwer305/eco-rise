// Log in. Wrong email or password get one message for both (the API doesn't say which, on
// purpose). A 429 says when to try again.
import { Button, Notice, Screen, Text, TextField, type TextFieldRef } from "@ecorise/ui";
import { router } from "expo-router";
import { useRef, useState } from "react";
import { View } from "react-native";
import { fromThrown, messageFor } from "../src/api/errors";
import { BackButton } from "../src/components/BackButton";
import { useForm } from "../src/features/useForm";
import { checkEmail, checkPassword } from "../src/features/validation";
import { useSession } from "../src/session/SessionProvider";

const validators = { email: checkEmail, password: checkPassword };

export default function LogIn() {
  const session = useSession();
  const form = useForm({ email: "", password: "" }, validators);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const passwordRef = useRef<TextFieldRef>(null);

  async function submit() {
    if (sending) return;
    setProblem(null);
    if (!form.validateAll()) return;
    setSending(true);
    try {
      await session.logIn(form.values.email.trim(), form.values.password);
    } catch (thrown) {
      const error = fromThrown(thrown);
      setSending(false);
      if (error.kind === "unauthorized") {
        setProblem("That email and password don't match. Check them and try again.");
      } else if (error.code === "email_not_verified") {
        setProblem("Please confirm your email first: open the link we sent you. You can ask for a new one below.");
      } else if (error.kind === "validation" && Object.keys(error.fields).length > 0) {
        form.setServerErrors(error.fields);
      } else {
        setProblem(messageFor(error));
      }
    }
  }

  return (
    <Screen testID="log-in">
      <BackButton />
      <View className="gap-2">
        <Text variant="title">Welcome back</Text>
        <Text variant="body" tone="muted">
          Log in to see what everyone's done today.
        </Text>
      </View>
      {problem ? <Notice tone="danger" message={problem} /> : null}
      <View className="gap-4">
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
          returnKeyType="next"
          onSubmitEditing={() => passwordRef.current?.focus()}
        />
        <TextField
          ref={passwordRef}
          label="Password"
          password
          value={form.values.password}
          onChangeText={(value) => {
            form.setValue("password", value);
          }}
          onBlur={() => {
            form.blur("password");
          }}
          error={form.errors.password}
          autoComplete="current-password"
          textContentType="password"
          autoCapitalize="none"
          returnKeyType="go"
          onSubmitEditing={() => {
            void submit();
          }}
        />
      </View>
      <Button
        block
        label="Log in"
        loading={sending}
        onPress={() => {
          void submit();
        }}
      />
      <View className="gap-1">
        <Button
          variant="quiet"
          label="Forgot your password?"
          onPress={() => {
            router.push("/forgot-password");
          }}
        />
        <Button
          variant="quiet"
          label="New here? Join EcoRise"
          onPress={() => {
            router.replace("/sign-up");
          }}
        />
      </View>
    </Screen>
  );
}
