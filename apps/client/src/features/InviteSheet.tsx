// The owner's invite: make a code, hand it over, replace it or turn it off (ADR 0013). A code is
// shown this once. It lives in this component's state only, so mount the sheet when it opens and
// unmount it when it closes: closing forgets the code. Plain calls, not mutations: the query
// client keeps what a mutation answered.
import { Button, Notice, Sheet, Text } from "@ecorise/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import type { Circle } from "../api/circles";
import { fromThrown, messageFor, unwrap } from "../api/errors";
import { moveFocus, type FocusTarget } from "../components/focus";
import { useApi } from "../session/SessionProvider";
import { canCopy, canShare, copyCode, shareCode } from "./shareCode";

const until = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" });

type Step = "new" | "off";

export function InviteSheet({ circle, onClose }: { circle: Circle; onClose: () => void }) {
  const api = useApi();
  const client = useQueryClient();
  const [code, setCode] = useState<string | null>(null);
  const [expiresAt, setExpiresAt] = useState(circle.invite_expires_at);
  const [asking, setAsking] = useState<Step | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const running = useRef(false);
  const content = useRef<FocusTarget>(null);
  const started = useRef(false);
  // The button just pressed is gone: on to what replaced it (opening is the sheet's own job).
  useEffect(() => {
    if (started.current) moveFocus(content.current);
    started.current = true;
  }, [asking, code]);
  const path = { params: { path: { circle_id: circle.id } } };

  async function run(step: Step) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setProblem(null);
    setDone(null);
    try {
      if (step === "new") {
        const invite = await unwrap(api.PUT("/v1/circles/{circle_id}/invite", path));
        // In fours, easier to read out; joining ignores the hyphens.
        setCode(invite.code.match(/.{1,4}/g)?.join("-") ?? invite.code);
        setExpiresAt(invite.expires_at);
      } else {
        await unwrap(api.DELETE("/v1/circles/{circle_id}/invite", path));
        setCode(null);
        setExpiresAt(null);
        setDone("Invites are off. No code opens this circle now.");
      }
      setAsking(null);
    } catch (thrown) {
      const error = fromThrown(thrown);
      // Without an answer the change may still have been made.
      const unsure = error.transient && error.kind !== "offline" && step === "new" && expiresAt;
      setProblem(unsure ? `${messageFor(error)} The code you had may have stopped working.` : messageFor(error));
    } finally {
      running.current = false;
      setBusy(false);
      // When the code ends, and whether I still own the circle.
      void client.invalidateQueries({ queryKey: ["circles"] });
    }
  }

  async function hand(action: (code: string) => Promise<void>, said: string | null) {
    if (!code) return;
    setProblem(null);
    setDone(null);
    try {
      await action(code);
      setDone(said);
    } catch {
      setProblem("That didn't work here. Select the code and copy it yourself.");
    }
  }

  const ask = (step: Step) => () => {
    setDone(null);
    setProblem(null);
    setAsking(step);
  };

  let body;
  if (asking) {
    body = (
      <>
        <Text variant="body" accessibilityLiveRegion="polite">
          {asking === "new"
            ? "Make a new code? The one you have stops working, also for people you've already sent it to."
            : "Turn off invites? The code stops working. Everyone who's in the circle stays."}
        </Text>
        <Button block label={asking === "new" ? "Make a new code" : "Turn off invites"} loading={busy} onPress={() => void run(asking)} />
        <Button
          variant="quiet"
          label="Keep the code"
          disabled={busy}
          onPress={() => {
            setAsking(null);
          }}
        />
      </>
    );
  } else if (expiresAt) {
    const ends = until.format(new Date(expiresAt));
    body = (
      <>
        {code ? (
          <>
            <View testID="invite-code" accessibilityLiveRegion="polite" className="items-center rounded-lg bg-accent-soft p-4">
              <Text variant="subheading" numeric selectable className="text-center">
                {code}
              </Text>
            </View>
            <Text variant="body">{`Works until ${ends}. Copy or share it now: once you close this, we can't show it again.`}</Text>
            {canCopy() ? <Button block label="Copy" onPress={() => void hand(copyCode, "Copied.")} /> : null}
            {canShare() ? <Button block variant={canCopy() ? "secondary" : "primary"} label="Share" onPress={() => void hand(shareCode, null)} /> : null}
          </>
        ) : (
          <Text variant="body">{`The code you made works until ${ends}. We only show a code once, so if you don't have it any more, make a new one.`}</Text>
        )}
        <View>
          <Button variant="quiet" label="Make a new code" onPress={ask("new")} />
          <Button variant="quiet" label="Turn off invites" onPress={ask("off")} />
        </View>
      </>
    );
  } else {
    body = (
      <>
        <Text variant="body">Make a code and send it to people you know. Whoever has it can join, until it ends or you turn it off.</Text>
        <Button block label="Make a code" loading={busy} onPress={() => void run("new")} />
      </>
    );
  }

  return (
    <Sheet visible title="Invite people" onClose={onClose} testID="invite-sheet">
      <View ref={content} tabIndex={-1} className="gap-4 web:outline-none">
        {body}
      </View>
      {problem ? <Notice tone="danger" message={problem} /> : null}
      <Text variant="small" tone="success" accessibilityLiveRegion="polite" className={done ? "" : "hidden"}>
        {done}
      </Text>
    </Sheet>
  );
}
