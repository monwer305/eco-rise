// Joining a circle with a code. For now: look the code up and see whose circle it opens.
//
// The code opens the circle to whoever has it, so it lives in this hook's state and in request
// bodies only: not in a route, a log or the query cache (queries and mutations both keep what they
// were called with, hence the plain calls here).
import type { Schemas } from "@ecorise/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { circleKeys } from "../api/circles";
import { type AppError, fromThrown, messageFor, unwrap } from "../api/errors";
import { useApi } from "../session/SessionProvider";

/** One message for every code that doesn't open a circle: we aren't told why, and don't hint at it. */
const REFUSED = "This invite doesn't work. Check the code, or ask for a new one.";

interface Problem {
  at: "code" | "form";
  message: string;
}

const refusal = (error: AppError) => error.kind === "not_found" || error.kind === "validation";

export function useJoinCircle() {
  const api = useApi();
  const client = useQueryClient();
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState<Schemas["InvitePreview"] | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);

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
    }
  }

  async function look() {
    const found = await unwrap(api.POST("/v1/circles/invites/preview", { body: { code } }));
    setPreview(found);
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
    problem: (at: Problem["at"]) => (problem?.at === at ? problem.message : undefined),
    busy,
    lookUp: () => {
      if (!code.trim()) setProblem({ at: "code", message: "Enter the code you were sent." });
      else void run(look);
    },
  };
}
