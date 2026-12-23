// Mobile: one app instance, so nothing to coordinate (single-flight inside the process is in
// Session.refresh). Web: crossTab.web.ts.
import type { CrossTab } from "./session";

export function createCrossTab(): CrossTab {
  return {
    runExclusive: (task) => task(false),
    publish: () => undefined,
    subscribe: () => () => undefined,
  };
}
