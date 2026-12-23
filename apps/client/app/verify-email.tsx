// Confirm an email address from the emailed link (/verify-email?token=...). Sent once when the
// screen opens; nothing in the app waits for it.
import { Button, LoadingRegion, Notice, Screen, Skeleton, Text, typeScale } from "@ecorise/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useEffect, useRef } from "react";
import { fromThrown, messageFor, unwrap } from "../src/api/errors";
import { queryKeys } from "../src/api/queries";
import { useOneTimeToken } from "../src/features/oneTimeToken";
import { useSession, useSessionState } from "../src/session/SessionProvider";

export default function VerifyEmail() {
  const token = useOneTimeToken();
  const session = useSession();
  const { status } = useSessionState();
  const queryClient = useQueryClient();
  const sent = useRef(false);
  const verify = useMutation({
    mutationFn: (value: string) => unwrap(session.api.POST("/v1/auth/verify-email", { body: { token: value } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.me }),
  });
  const { mutate } = verify;

  useEffect(() => {
    if (!token || sent.current) return;
    sent.current = true;
    mutate(token);
  }, [token, mutate]);

  const next = status === "signed-in" ? ("/together" as const) : ("/" as const);
  const nextLabel = status === "signed-in" ? "Go to Together" : "Go to EcoRise";

  let body;
  if (!token) {
    body = (
      <>
        <Text variant="title">This link isn't complete</Text>
        <Text variant="body" tone="muted">
          Open the link from the email again. You can ask for a new one from Me.
        </Text>
      </>
    );
  } else if (verify.isPending || verify.isIdle) {
    body = (
      <LoadingRegion label="Confirming your email">
        <Skeleton height={typeScale.title.lineHeight} width="70%" />
        <Skeleton height={typeScale.body.lineHeight} />
      </LoadingRegion>
    );
  } else if (verify.isSuccess) {
    body = (
      <>
        <Text variant="title">Your email is confirmed</Text>
        <Text variant="body" tone="muted">
          Thank you. That's all we needed.
        </Text>
      </>
    );
  } else {
    const error = fromThrown(verify.error);
    const expired = error.kind === "bad_request";
    body = (
      <>
        <Text variant="title">{expired ? "This link has expired" : "We couldn't confirm your email"}</Text>
        <Notice
          tone={expired ? "info" : "danger"}
          message={
            expired
              ? "It may have been used already, or it's too old. You can ask for a new one from Me."
              : messageFor(error)
          }
          action={
            expired
              ? undefined
              : {
                  label: "Try again",
                  onPress: () => {
                    mutate(token);
                  },
                }
          }
        />
      </>
    );
  }

  return (
    <Screen testID="verify-email">
      {body}
      <Button
        variant="secondary"
        label={nextLabel}
        onPress={() => {
          router.replace(next);
        }}
      />
    </Screen>
  );
}
