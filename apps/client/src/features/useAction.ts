// One call at a time, with its error in words. Plain calls, not mutations: the query client keeps
// what a mutation was called with, also after signing out, and who someone reported or blocked
// shouldn't stay anywhere.
import { useRef, useState } from "react";
import { type AppError, fromThrown, messageFor } from "../api/errors";

export function useAction() {
  const running = useRef(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  /** True when it worked. `explain` may put an error in better words, by its code. */
  async function run(task: () => Promise<unknown>, explain?: (error: AppError) => string | undefined): Promise<boolean> {
    if (running.current) return false;
    running.current = true;
    setBusy(true);
    setProblem(null);
    try {
      await task();
      return true;
    } catch (thrown) {
      const error = fromThrown(thrown);
      setProblem(explain?.(error) ?? messageFor(error));
      return false;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  return { busy, problem, run };
}
