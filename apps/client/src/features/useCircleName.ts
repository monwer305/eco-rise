// The name people in a circle see: mine from Me, or one added in place by someone who has none
// yet. For joining and starting a circle.
import type { MyProfile } from "@ecorise/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { fromThrown, messageFor, unwrap } from "../api/errors";
import { queryKeys, useProfile } from "../api/queries";
import { useApi } from "../session/SessionProvider";
import { checkName } from "./validation";

const ADD = "Add your name: members of a circle see each other's names.";

export function useCircleName() {
  const api = useApi();
  const client = useQueryClient();
  const profile = useProfile().data;
  const [name, setName] = useState("");
  const [refused, setRefused] = useState(false);
  const [problem, setProblem] = useState<string | undefined>();
  const savedName = profile?.display_name ?? null;
  const needed = refused || (profile !== undefined && !savedName);

  const reset = useCallback(() => {
    setName("");
    setRefused(false);
    setProblem(undefined);
  }, []);

  /** Saves it where it's missing. False when it needs another look. */
  async function save(): Promise<boolean> {
    setProblem(undefined);
    if (!needed) return true;
    const wrong = name.trim() ? checkName(name) : ADD;
    if (wrong) {
      setProblem(wrong);
      return false;
    }
    try {
      await unwrap(api.PATCH("/v1/users/me", { body: { display_name: name.trim() } }));
    } catch (thrown) {
      const error = fromThrown(thrown);
      if (error.kind !== "validation") throw error;
      setProblem(error.fields.display_name ?? messageFor(error));
      return false;
    }
    client.setQueryData<MyProfile>(queryKeys.me, (me) => me && { ...me, display_name: name.trim() });
    setRefused(false);
    return true;
  }

  return {
    name,
    change: (next: string) => {
      setName(next);
      setProblem(undefined);
    },
    needed,
    savedName,
    isPublic: profile?.visibility === "public",
    problem,
    save,
    /** The server says I have none. */
    refuse: () => {
      setRefused(true);
      setProblem(ADD);
    },
    reset,
  };
}
