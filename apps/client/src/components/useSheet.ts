// Which sheet of a screen is open. Going elsewhere (the browser's Back) closes it: a sheet covers
// every screen, not only its own.
import { useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";

export function useSheet<T>() {
  const [open, setOpen] = useState<T | null>(null);
  const show = useCallback((which: T) => {
    setOpen(() => which);
  }, []);
  const close = useCallback(() => {
    setOpen(null);
  }, []);
  useFocusEffect(useCallback(() => close, [close]));
  return { open, show, close };
}
