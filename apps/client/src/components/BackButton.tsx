// A visible way back on screens without a header (the system back gesture works too).
import { Button } from "@ecorise/ui";
import { router, type Href } from "expo-router";

export function BackButton({ fallback = "/", label = "Back", disabled = false, onBand = false }: { fallback?: Href; label?: string; disabled?: boolean; onBand?: boolean }) {
  return (
    <Button
      variant="quiet"
      inline
      onBand={onBand}
      label={label}
      disabled={disabled}
      onPress={() => {
        if (router.canGoBack()) router.back();
        else router.replace(fallback);
      }}
    />
  );
}
