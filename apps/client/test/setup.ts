// Native modules and navigation the tests touch, replaced by mocks.
import type * as ReactTypes from "react";
import { AccessibilityInfo } from "react-native";

jest.mock("@react-native-community/netinfo", () => jest.requireActual<object>("@react-native-community/netinfo/jest/netinfo-mock.js"));

// `useFocusEffect` runs on mount, like a screen's first focus; `mockFocusAgain()` (read it with
// `jest.requireMock`) runs every mounted one again, like coming back to the screen.
jest.mock("expo-router", () => {
  const focusEffects = new Set<() => void>();
  return {
    router: { push: jest.fn(), replace: jest.fn(), navigate: jest.fn(), dismissTo: jest.fn(), back: jest.fn(), canGoBack: jest.fn(() => false), setParams: jest.fn() },
    useLocalSearchParams: jest.fn(() => ({})),
    Stack: () => null,
    useNavigation: jest.fn(() => ({ dispatch: jest.fn() })),
    usePreventRemove: jest.fn(),
    useFocusEffect: (effect: () => void) => {
      jest.requireActual<typeof ReactTypes>("react").useEffect(() => {
        focusEffects.add(effect);
        effect();
        return () => {
          focusEffects.delete(effect);
        };
      }, [effect]);
    },
    mockFocusAgain: () => {
      for (const effect of focusEffects) effect();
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
