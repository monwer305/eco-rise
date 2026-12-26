// A visible way back on screens without a header (the system back gesture works too). `arrow`: a
// chevron before the word, on the log form and the moment after it.
import { Button } from "@ecorise/ui";
import { router, type Href } from "expo-router";

interface BackButtonProps {
  fallback?: Href;
  label?: string;
  disabled?: boolean;
  onBand?: boolean;
  arrow?: boolean;
}

export function BackButton({ fallback = "/", label = "Back", disabled = false, onBand = false, arrow = false }: BackButtonProps) {
  return (
    <Button
      variant="quiet"
      inline
      onBand={onBand}
      backArrow={arrow}
      label={label}
      disabled={disabled}
      onPress={() => {
        if (router.canGoBack()) router.back();
        else router.replace(fallback);
      }}
    />
  );
}
