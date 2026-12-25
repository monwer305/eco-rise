// Handing an invite code to someone: the system's share sheet (it can copy too), and on web a copy
// to the clipboard, since many browsers have no share sheet. Never a link: it would stay in the
// history of whoever opens it.
import { Platform, Share } from "react-native";

export const canCopy = () => Platform.OS === "web";
export const canShare = () => Platform.OS !== "web" || typeof navigator.share === "function";

/** Throws where the browser doesn't allow it (no permission, or a page without https). */
export const copyCode = (code: string): Promise<void> => navigator.clipboard.writeText(code);

export async function shareCode(code: string): Promise<void> {
  try {
    await Share.share({ message: `Join my circle on EcoRise: open Circles, choose "I have a code" and enter ${code}` });
  } catch (error) {
    // Closing the browser's share sheet isn't a failure.
    if (!(error instanceof Error && error.name === "AbortError")) throw error;
  }
}
