// Joining a circle with a code: look it up, read what it means, join.
//
// The code opens the circle to whoever has it, so it lives in this hook's state and in request
// bodies only: not in a route, a log or the query cache (queries and mutations both keep what they
// were called with, hence the plain calls here).
import type { MyProfile, Schemas } from "@ecorise/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useFocusEffect } from "expo-router";
import { useCallback, useRef, useState } from "react";
import { circleKeys, type Circle } from "../api/circles";
import { type AppError, fromThrown, messageFor, unwrap } from "../api/errors";
import { queryKeys, useProfile } from "../api/queries";
import { useApi } from "../session/SessionProvider";
import { AGREEMENT_VERSION } from "./CircleAgreement";
import { checkName } from "./validation";

/** One message for every code that doesn't open a circle: we aren't told why, and don't hint at it. */
const REFUSED = "This invite doesn't work. Check the code, or ask for a new one.";
const NEWER_TEXT = "What you agree to has changed, and this version of EcoRise doesn't have the new words. Update or reload the app, then try again.";

interface Problem {
  at: "code" | "name" | "form";
  message: string;
}

const refusal = (error: AppError) => error.kind === "not_found" || error.kind === "validation";

export function useJoinCircle() {
  const api = useApi();
  const client = useQueryClient();
  const profile = useProfile().data;
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState<Schemas["InvitePreview"] | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [name, setName] = useState("");
  const [nameRefused, setNameRefused] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const [joined, setJoined] = useState<Circle | null>(null);
  const running = useRef(false);
  /** The person went elsewhere: another tab, or back. */
  const away = useRef(false);
  const joining = useRef(false);
  const savedName = profile?.display_name ?? null;
  const needsName = nameRefused || (profile !== undefined && !savedName);

  const reset = useCallback(() => {
    setCode("");
    setPreview(null);
    setAgreed(false);
    setName("");
    setNameRefused(false);
    setProblem(null);
  }, []);
  // Nothing typed waits in memory behind another screen. A join on its way keeps its result.
  useFocusEffect(
    useCallback(() => {
      away.current = false;
      return () => {
        away.current = true;
        if (!running.current) reset();
      };
    }, [reset]),
  );

  /** One at a time, however fast someone taps. */
  async function run(task: () => Promise<void>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setProblem(null);
    try {
      await task();
    } catch (thrown) {
      const error = fromThrown(thrown);
      if (refusal(error)) {
        setPreview(null);
        setProblem({ at: "code", message: REFUSED });
        // Also what circles being switched off looks like: the list knows which.
        if (error.code !== "invite_not_found") void client.invalidateQueries({ queryKey: circleKeys.list });
      } else {
        setProblem({ at: "form", message: messageFor(error) });
      }
    } finally {
      running.current = false;
      setBusy(false);
      if (away.current && !joining.current) reset();
      joining.current = false;
    }
  }

  async function look() {
    const found = await unwrap(api.POST("/v1/circles/invites/preview", { body: { code } }));
    setAgreed(false);
    setPreview(found);
    if (!found.already_member && found.consent_version !== AGREEMENT_VERSION) setProblem({ at: "form", message: NEWER_TEXT });
  }

  /** False when the name needs another look. */
  async function saveName(): Promise<boolean> {
    const wrong = name.trim() ? checkName(name) : "Add your name: members of a circle see each other's names.";
    if (wrong) {
      setProblem({ at: "name", message: wrong });
      return false;
    }
    try {
      await unwrap(api.PATCH("/v1/users/me", { body: { display_name: name.trim() } }));
    } catch (thrown) {
      const error = fromThrown(thrown);
      if (error.kind !== "validation") throw error;
      setProblem({ at: "name", message: error.fields.display_name ?? messageFor(error) });
      return false;
    }
    client.setQueryData<MyProfile>(queryKeys.me, (me) => me && { ...me, display_name: name.trim() });
    setNameRefused(false);
    return true;
  }

  async function enter(consentVersion: number) {
    if (needsName && !(await saveName())) return;
    // Someone who left while their name was being saved has changed their mind.
    if (away.current) return;
    joining.current = true;
    try {
      // Safe to send again after a timeout: someone who's in already just gets the circle back.
      const circle = await unwrap(api.POST("/v1/circles/join", { body: { code, consent_version: consentVersion } }));
      setCode("");
      setJoined(circle);
    } catch (thrown) {
      const error = fromThrown(thrown);
      if (error.code === "consent_outdated") {
        await look();
        setProblem((current) => current ?? { at: "form", message: "What you agree to has just changed. Please read it again." });
      } else if (error.code === "display_name_required") {
        setNameRefused(true);
        setProblem({ at: "name", message: "Add your name: members of a circle see each other's names." });
      } else if (error.code === "circle_full") {
        setProblem({ at: "form", message: "This circle is full. If someone leaves, you can try again." });
      } else if (error.code === "too_many_circles") {
        setProblem({ at: "form", message: "You're in as many circles as one person can be. Leave one to join this one." });
      } else throw error;
    } finally {
      void client.invalidateQueries({ queryKey: circleKeys.list });
    }
  }

  return {
    code,
    /** Another code is another circle: what the last one showed goes. */
    changeCode: (next: string) => {
      setCode(next);
      setPreview(null);
      setProblem(null);
    },
    preview,
    /** The words on screen are the ones the API asks people to agree to. */
    canAgree: preview?.consent_version === AGREEMENT_VERSION,
    agreed,
    setAgreed,
    needsName,
    savedName,
    isPublic: profile?.visibility === "public",
    name,
    changeName: (next: string) => {
      setName(next);
      setProblem((current) => (current?.at === "name" ? null : current));
    },
    problem: (at: Problem["at"]) => (problem?.at === at ? problem.message : undefined),
    busy,
    joined,
    lookUp: () => {
      if (!code.trim()) setProblem({ at: "code", message: "Enter the code you were sent." });
      else void run(look);
    },
    join: () => {
      if (preview && agreed) void run(() => enter(preview.consent_version));
    },
  };
}
