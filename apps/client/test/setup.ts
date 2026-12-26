// Native modules and navigation the tests touch, replaced by mocks.
import type * as ReactTypes from "react";
import { AccessibilityInfo } from "react-native";

jest.mock("@react-native-community/netinfo", () => jest.requireActual<object>("@react-native-community/netinfo/jest/netinfo-mock.js"));

// `useFocusEffect` runs on mount, like a screen's first focus; `mockFocusAgain()` (read it with
// `jest.requireMock`) runs every mounted one again, like coming back to the screen,
// and `mockBlur()` cleans them up, like leaving it.
jest.mock("expo-router", () => {
  const focusEffects = new Set<() => (() => void) | undefined>();
  const cleanups = new Map<() => unknown, (() => void) | undefined>();
  const router = { push: jest.fn(), replace: jest.fn(), navigate: jest.fn(), dismissTo: jest.fn(), back: jest.fn(), canGoBack: jest.fn(() => false), setParams: jest.fn() };
  return {
    router,
    /** `dismissTo asChild`, the only way it's used: the child, going there when pressed. */
    Link: ({ href, children }: { href: string; children: ReactTypes.ReactElement<object> }) =>
      jest.requireActual<typeof ReactTypes>("react").cloneElement(children, { role: "link", onPress: () => { router.dismissTo(href); } } as object),
    useLocalSearchParams: jest.fn(() => ({})),
    Stack: () => null,
    useNavigation: jest.fn(() => ({ dispatch: jest.fn() })),
    usePreventRemove: jest.fn(),
    useFocusEffect: (effect: () => (() => void) | undefined) => {
      jest.requireActual<typeof ReactTypes>("react").useEffect(() => {
        focusEffects.add(effect);
        cleanups.set(effect, effect());
        return () => {
          cleanups.get(effect)?.();
          cleanups.delete(effect);
          focusEffects.delete(effect);
        };
      }, [effect]);
    },
    mockFocusAgain: () => {
      for (const effect of focusEffects) cleanups.set(effect, effect());
    },
    /** Like going to another tab: the screen stays mounted. */
    mockBlur: () => {
      for (const effect of focusEffects) {
        cleanups.get(effect)?.();
        cleanups.delete(effect);
      }
    },
  };
});

jest.mock("expo-haptics", () => ({
  notificationAsync: jest.fn(() => Promise.resolve()),
  impactAsync: jest.fn(() => Promise.resolve()),
  NotificationFeedbackType: { Success: "success" },
  ImpactFeedbackStyle: { Light: "light" },
}));

let mockUuid = 0;
jest.mock("expo-crypto", () => ({
  randomUUID: jest.fn(() => {
    mockUuid += 1;
    return `00000000-0000-4000-8000-${String(mockUuid).padStart(12, "0")}`;
  }),
}));

// Tests see final values at once (the count-up is tested in packages/ui).
jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
