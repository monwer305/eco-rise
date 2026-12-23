// Whether the person has just signed up and should see onboarding. Memory only: it applies to
// this sign-up, and skipping it is always fine.
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

interface Onboarding {
  needed: boolean;
  start: () => void;
  finish: () => void;
}

const OnboardingContext = createContext<Onboarding>({ needed: false, start: () => undefined, finish: () => undefined });

export function OnboardingProvider({ children }: { children: ReactNode }) {
  const [needed, setNeeded] = useState(false);
  // Stable functions: effects can depend on them without re-running when `needed` changes.
  const start = useCallback(() => {
    setNeeded(true);
  }, []);
  const finish = useCallback(() => {
    setNeeded(false);
  }, []);
  const value = useMemo(() => ({ needed, start, finish }), [needed, start, finish]);
  return <OnboardingContext.Provider value={value}>{children}</OnboardingContext.Provider>;
}

export function useOnboarding(): Onboarding {
  return useContext(OnboardingContext);
}
