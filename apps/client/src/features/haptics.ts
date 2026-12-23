// A small "it worked" tap on iOS and Android after a log. Never fails the log if the device
// has no haptics or they're off.
import * as Haptics from "expo-haptics";

export function celebrateHaptic(): void {
  Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => undefined);
}

/** A light tap for a cheer. */
export function cheerHaptic(): void {
  Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => undefined);
}
