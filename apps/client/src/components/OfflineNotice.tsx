import { Notice } from "@ecorise/ui";
import { useOnline } from "../api/queryClient";

/** Shown while the device is offline: what's on screen is what we had. */
export function OfflineNotice() {
  const online = useOnline();
  if (online) return null;
  return <Notice tone="warning" title="You're offline" message="Showing what we had. Things will update when you're back online." />;
}
