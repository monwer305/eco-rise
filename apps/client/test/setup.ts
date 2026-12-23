// Native modules and navigation the tests touch, replaced by mocks.
import { AccessibilityInfo } from "react-native";

jest.mock("@react-native-community/netinfo", () => jest.requireActual<object>("@react-native-community/netinfo/jest/netinfo-mock.js"));

jest.mock("expo-router", () => ({
  router: { push: jest.fn(), replace: jest.fn(), back: jest.fn(), canGoBack: jest.fn(() => false), setParams: jest.fn() },
  useLocalSearchParams: jest.fn(() => ({})),
  useNavigation: jest.fn(() => ({ dispatch: jest.fn() })),
  usePreventRemove: jest.fn(),
}));

// Tests see final values at once (the count-up is tested in packages/ui).
jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
