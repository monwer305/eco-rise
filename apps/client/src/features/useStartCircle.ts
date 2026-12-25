// Starting a circle: its name, what I agree to, my own name if it's missing, and then it's there.
import { randomUUID } from "expo-crypto";
import { useFocusEffect } from "expo-router";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";
import { circleKeys, useCircles, useConsentVersion, type Circle } from "../api/circles";
import { type AppError, unwrap } from "../api/errors";
import { useApi, useSession } from "../session/SessionProvider";
import { AGREEMENT_VERSION } from "./CircleAgreement";
import { deviceTimeZone } from "./SettingsSections";
import { settleStartKey, startKeyFor } from "./startKey";
import { useAction } from "./useAction";
import { useCircleName } from "./useCircleName";
import { NEWER_TEXT } from "./useJoinCircle";
import { checkCircleName } from "./validation";

const OWNS = 3;
const IN = 10;
const OWNS_MOST = `You look after ${String(OWNS)} circles, the most one person can. Hand one over or close one to start another.`;
const IN_MOST = `You're in ${String(IN)} circles, the most one person can be. Leave one to start another.`;

function limitOf(circles: Circle[] | null | undefined): string | null {
  if (!circles) return null;
  if (circles.filter((circle) => circle.my_role === "owner").length >= OWNS) return OWNS_MOST;
  return circles.length >= IN ? IN_MOST : null;
}

function explain(error: AppError): string | undefined {
  if (error.code === "consent_outdated") return "What you agree to has just changed. Please read it again.";
  if (error.code === "too_many_owned_circles") return OWNS_MOST;
  if (error.code === "too_many_circles") return IN_MOST;
  if (error.code === "names_unavailable") return "We can't look up names just now. Please try again in a few minutes.";
  // An earlier try, whose answer was lost, got through; the name has changed since.
  if (error.code === "idempotency_key_reused") return "Your circle already started. You'll find it in My circles.";
  if (error.transient && error.kind !== "offline") return "No answer came, so your circle may have started. Try again: you won't get a second one.";
  return error.fields.time_zone ? "We couldn't use this device's time zone. Check its date and time settings, then try again." : undefined;
}

export function useStartCircle() {
  const api = useApi();
  const session = useSession();
  const client = useQueryClient();
  const me = useCircleName();
  const consent = useConsentVersion();
  const action = useAction();
  const limit = limitOf(useCircles().data);
  const [zone] = useState(() => deviceTimeZone() ?? "UTC");
  const [name, setName] = useState("");
  const [wrongName, setWrongName] = useState<string | undefined>();
  const [agreed, setAgreed] = useState(false);
  const [started, setStarted] = useState<Circle | null>(null);
  /** The person went elsewhere: another tab, or back. */
  const away = useRef(false);
  useFocusEffect(
    useCallback(() => {
      away.current = false;
      return () => {
        away.current = true;
      };
    }, []),
  );

  async function create(version: number) {
    const wrong = checkCircleName(name);
    setWrongName(wrong);
    if (wrong) return;
    let named = false;
    await action.run(
      async () => {
        named = await me.save();
        // Someone who left while their name was being saved has changed their mind.
        if (!named || away.current) return;
        const key = startKeyFor(session.person, randomUUID);
        const params = { header: { "Idempotency-Key": key } };
        try {
          setStarted(await unwrap(api.POST("/v1/circles", { params, body: { name: name.trim(), time_zone: zone, consent_version: version } })));
          settleStartKey(key);
        } catch (thrown) {
          if ((thrown as AppError).code === "idempotency_key_reused") settleStartKey(key);
          throw thrown;
        }
      },
      (error) => {
        if (!named) return undefined;
        if (error.code === "display_name_required") {
          me.refuse();
          return "";
        }
        if (error.code === "consent_outdated") {
          setAgreed(false);
          void client.invalidateQueries({ queryKey: circleKeys.consent });
        }
        if (error.fields.name) setWrongName(error.fields.name);
        return explain(error) ?? (error.fields.name ? "" : undefined);
      },
    );
    void client.invalidateQueries({ queryKey: circleKeys.list });
  }

  return {
    name,
    changeName: (next: string) => {
      setName(next);
      setWrongName(undefined);
    },
    wrongName,
    me,
    zone,
    limit,
    consent,
    newerText: consent.data !== undefined && consent.data !== AGREEMENT_VERSION ? NEWER_TEXT : null,
    agreed,
    setAgreed,
    /** Empty when the problem is said at its field. */
    problem: action.problem,
    busy: action.busy,
    started,
    start: () => {
      if (agreed && consent.data === AGREEMENT_VERSION) void create(consent.data);
    },
  };
}
