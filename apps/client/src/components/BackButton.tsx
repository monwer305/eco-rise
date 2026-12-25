// A visible way back on screens without a header (the system back gesture works too).
import { Button } from "@ecorise/ui";
import { router, type Href } from "expo-router";

export function BackButton({ fallback = "/", label = "Back", disabled = false }: { fallback?: Href; label?: string; disabled?: boolean }) {
  return (
    <Button
      variant="quiet"
      inline
      label={label}
      disabled={disabled}
      onPress={() => {
        if (router.canGoBack()) router.back();
        else router.replace(fallback);
      }}
    />
  );
}
