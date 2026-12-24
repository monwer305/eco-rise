// Native modules and navigation the tests touch, replaced by mocks.
import type * as ReactTypes from "react";
import { AccessibilityInfo } from "react-native";

jest.mock("@react-native-community/netinfo", () => jest.requireActual<object>("@react-native-community/netinfo/jest/netinfo-mock.js"));

jest.mock("expo-router", () => ({
  router: { push: jest.fn(), replace: jest.fn(), navigate: jest.fn(), dismissTo: jest.fn(), back: jest.fn(), canGoBack: jest.fn(() => false), setParams: jest.fn() },
  useLocalSearchParams: jest.fn(() => ({})),
  useNavigation: jest.fn(() => ({ dispatch: jest.fn() })),
  usePreventRemove: jest.fn(),
  // Runs on mount, like the first focus of a screen.
  useFocusEffect: (effect: () => void) => {
    jest.requireActual<typeof ReactTypes>("react").useEffect(effect, [effect]);
  },
}));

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
