// Sign up: an optional name, email and password, and an unchecked product-news opt-in. After
// the account is made the person is logged in and sees onboarding. The email confirmation
// link is sent, but nothing waits for it.
import { Button, Checkbox, Notice, Screen, Text, TextField, type TextFieldRef } from "@ecorise/ui";
import { router } from "expo-router";
import { useMemo, useRef, useState } from "react";
import { View } from "react-native";
import { fromThrown, messageFor, unwrap } from "../src/api/errors";
import { BackButton } from "../src/components/BackButton";
import { useUnsavedChangesWarning } from "../src/components/useUnsavedChangesWarning";
import { useOnboarding } from "../src/features/onboarding";
import { useForm } from "../src/features/useForm";
import { usePasswordPolicy } from "../src/api/queries";
import { checkEmail, checkName, checkNewPassword, passwordHint } from "../src/features/validation";
import { useSession } from "../src/session/SessionProvider";

export default function SignUp() {
  const session = useSession();
  const onboarding = useOnboarding();
  const policy = usePasswordPolicy();
  const validators = useMemo(
    () => ({ name: checkName, email: checkEmail, password: (value: string) => checkNewPassword(value, policy) }),
    [policy],
  );
  const form = useForm({ name: "", email: "", password: "" }, validators);
  const [news, setNews] = useState(false);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const emailRef = useRef<TextFieldRef>(null);
  const passwordRef = useRef<TextFieldRef>(null);
  useUnsavedChangesWarning(form.dirty && !sending);

  async function submit() {
    if (sending) return;
    setProblem(null);
    if (!form.validateAll()) return;
    setSending(true);
    const email = form.values.email.trim();
    const name = form.values.name.trim();
    try {
      await unwrap(
        session.api.POST("/v1/auth/register", {
          body: { email, password: form.values.password, display_name: name ? name : null },
        }),
      );
    } catch (thrown) {
      const error = fromThrown(thrown);
      setSending(false);
      if (error.kind === "validation" && Object.keys(error.fields).length > 0) {
        form.setServerErrors(error.fields, { display_name: "name" });
      } else if (error.kind === "conflict") {
        form.setError("email", "That email can't be used for a new account. If it's yours, try logging in.");
      } else if (error.code === "weak_password") {
        // The server's message lists exactly what's missing (it may have stricter rules than
        // the ones we checked, if the policy couldn't be loaded).
        form.setError("password", error.userMessage);
      } else if (error.kind === "bad_request") {
        form.setError("password", `That password can't be used. ${passwordHint(policy)}`);
      } else {
        setProblem(messageFor(error));
      }
      return;
    }
    // The account exists: log in. If that fails, the account is fine; send them to log in.
    try {
      onboarding.start();
      await session.logIn(email, form.values.password);
    } catch (thrown) {
      onboarding.finish();
      setSending(false);
      setProblem(`Your account is ready, but we couldn't log you in just now. ${messageFor(thrown)}`);
      return;
    }
    if (news) {
      // Best effort: they can change it in Me later.
      session.api
        .PATCH("/v1/users/me/settings", { body: { notifications: { product_email: true } } })
        .catch(() => undefined);
    }
  }

  return (
    <Screen testID="sign-up">
      <BackButton />
      <View className="gap-2">
        <Text variant="title">Join EcoRise</Text>
        <Text variant="body" tone="muted">
          You'll be counted with everyone else from your first activity. Your name stays hidden unless you choose to show it.
        </Text>
      </View>
      {problem ? <Notice tone="danger" message={problem} /> : null}
      <View className="gap-4">
        <TextField
          label="Your name (optional)"
          hint="Only shown if you choose to be visible."
          value={form.values.name}
          onChangeText={(value) => {
            form.setValue("name", value);
          }}
          onBlur={() => {
            form.blur("name");
          }}
          error={form.errors.name}
          autoComplete="name"
          textContentType="name"
          returnKeyType="next"
          maxLength={120}
          onSubmitEditing={() => emailRef.current?.focus()}
        />
        <TextField
          ref={emailRef}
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
          returnKeyType="go"
          onSubmitEditing={() => {
            void submit();
          }}
        />
        <Checkbox
          testID="product-news"
          label="Send me occasional EcoRise news by email"
          hint="Off unless you turn it on. You can change it any time."
          checked={news}
          onChange={setNews}
        />
      </View>
      <Button
        block
        label="Create my account"
        loading={sending}
        onPress={() => {
          void submit();
        }}
      />
      <Button
        variant="quiet"
        label="Already joined? Log in"
        onPress={() => {
          router.replace("/log-in");
        }}
      />
    </Screen>
  );
}
