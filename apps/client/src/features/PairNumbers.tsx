// Two people in a circle: its numbers would show each what the other did, so both have to agree
// first (ADR 0013). My tick is mine alone; whether they agreed shows only in what comes of it.
// I agree with one person: who that is gets checked again just before.
import type { Schemas } from "@ecorise/api-client";
import { Card, Checkbox, LoadingRegion, Notice, Skeleton, Text, typeScale } from "@ecorise/ui";
import { onlineManager, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { circleKeys, useCircle, useMembers, type Member } from "../api/circles";
import { AppError, fromThrown, messageFor, unwrap } from "../api/errors";
import { useApi } from "../session/SessionProvider";

type Circle = Schemas["CircleDetail"];

const CHANGED = "This circle has changed, so your agreement wasn't saved. See who's here, then decide again.";
const UNCHECKED = "We couldn't check whether that was saved.";

const otherOf = (members: Member[] | null | undefined) => {
  const others = members?.filter((member) => !member.is_me);
  return others?.length === 1 ? others[0] : undefined;
};

function outcome(circle: Circle): string | null {
  if (!circle.show_pair_totals) return null;
  return circle.numbers.state === "pair_not_agreed" ? "You've agreed. Numbers show once you both have." : "You've both agreed. Untick this to hide the numbers from both of you.";
}

export function PairNumbers({ circle }: { circle: Circle }) {
  const api = useApi();
  const client = useQueryClient();
  const pair = circle.member_count === 2;
  const one = useCircle(circle.id);
  const members = useMembers(circle.id, pair);
  const other = otherOf(members.data);
  const running = useRef(false);
  const [busy, setBusy] = useState(false);
  /** What I asked for, shown while it's on its way or nobody knows if it got through. */
  const [asked, setAsked] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  /** The circle's last answer when a try got none: until a newer one comes, we don't know. */
  const [unsureSince, setUnsureSince] = useState<number | null>(null);
  const unsure = unsureSince !== null && one.dataUpdatedAt === unsureSince;

  /** Null when the other person is still the one on screen; else what to say. */
  async function whoChanged(shown: string | undefined): Promise<string | null> {
    // Offline, the check would wait, and I'd agree later without looking.
    if (!onlineManager.isOnline()) return messageFor(new AppError({ kind: "offline" }));
    const [now, people] = await Promise.all([one.refetch(), members.refetch()]);
    if (now.isError || people.isError) return "We couldn't check who's in the circle, so your agreement wasn't saved. Try again.";
    const fresh = otherOf(people.data);
    return shown !== undefined && fresh?.id === shown && now.data?.member_count === 2 ? null : CHANGED;
  }

  /** Whether my agreement stands now. It names the person on screen, so the server checks too. */
  async function send(show: boolean): Promise<boolean> {
    const body = show && other ? { show, other_member_id: other.id } : { show };
    try {
      return (await unwrap(api.PUT("/v1/circles/{circle_id}/pair-totals", { params: { path: { circle_id: circle.id } }, body }))).show_pair_totals;
    } catch (thrown) {
      // Not two people any more: that ended my agreement already.
      if (!show && fromThrown(thrown).code === "not_a_pair") return false;
      throw thrown;
    }
  }

  async function agree(show: boolean) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setAsked(show);
    setProblem(null);
    setUnsureSince(null);
    try {
      // Taking it back is always right, whoever is there.
      const changed = show ? await whoChanged(other?.id) : null;
      if (changed) {
        setProblem(changed);
        return;
      }
      const saved = await send(show);
      client.setQueryData<Circle | null>(circleKeys.one(circle.id), (now) => now && { ...now, show_pair_totals: saved });
    } catch (thrown) {
      const error = fromThrown(thrown);
      // No answer: the server may have saved it all the same.
      if (error.transient) setUnsureSince(client.getQueryState(circleKeys.one(circle.id))?.dataUpdatedAt ?? 0);
      else setProblem(error.code === "not_a_pair" || error.code === "pair_changed" ? CHANGED : `Nothing changed. ${messageFor(error)}`);
    } finally {
      running.current = false;
      setBusy(false);
      void client.invalidateQueries({ queryKey: ["circles"] });
    }
  }

  if (!pair) return problem ? <Notice tone="warning" message={problem} /> : null;
  const said = busy || unsure ? null : outcome(circle);
  let choice;
  if (other || circle.show_pair_totals || busy) {
    choice = (
      <Checkbox
        label="Show our numbers"
        hint="This ends when someone joins or leaves."
        checked={busy || unsure ? asked : circle.show_pair_totals}
        onChange={(show) => void agree(show)}
      />
    );
  } else if (members.isFetching) {
    choice = (
      <LoadingRegion label="Loading who's here">
        <Skeleton height={typeScale.body.lineHeight} width="60%" />
      </LoadingRegion>
    );
  } else {
    choice = <Notice message="We couldn't load who's here, so you can't agree just now." action={{ label: "Try again", onPress: () => void members.refetch() }} />;
  }
  return (
    <Card testID="pair-numbers">
      <Text variant="heading">{other?.name ? `Just you and ${other.name}` : "Just the two of you"}</Text>
      <Text variant="body">With two of you, a total shows each what the other did. Numbers show only if you both agree.</Text>
      {choice}
      <Text variant="small" tone="muted" accessibilityLiveRegion="polite" className={said ? "" : "hidden"}>
        {said}
      </Text>
      {unsure ? <Notice tone="warning" message={UNCHECKED} action={{ label: "Check again", loading: one.isFetching, onPress: () => void one.refetch() }} /> : null}
      {problem ? <Notice tone="danger" message={problem} /> : null}
    </Card>
  );
}
