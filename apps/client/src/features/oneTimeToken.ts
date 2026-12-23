// Emailed links carry a one-time token in the query (/reset-password?token=...). The screen
// takes it once into state and removes it from the route and, on web, from the address bar and
// history, so it isn't left in history, bookmarks, screenshots or a Referer header.
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { stripQueryFromAddressBar } from "./addressBar";

export function useOneTimeToken(): string | undefined {
  const { token } = useLocalSearchParams<{ token?: string }>();
  const fromUrl = typeof token === "string" && token !== "" ? token : undefined;
  const [kept, setKept] = useState(fromUrl);
  // A second link opened on the same screen replaces the first (state adjusted during render).
  if (fromUrl !== undefined && fromUrl !== kept) setKept(fromUrl);

  useEffect(() => {
    if (token === undefined) return;
    router.setParams({ token: undefined });
    stripQueryFromAddressBar();
  }, [token]);

  return kept;
}
