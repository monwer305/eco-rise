// The tab bar: Log is the designed 56 px circle on phones, and a filled pill beside wide screens.
import { screen } from "@testing-library/react-native";
import { StyleSheet } from "react-native";
import { sizes } from "@ecorise/ui";
import { AppTabBar, type AppTabBarProps } from "../src/components/AppTabBar";
import { makeSession, mockGateway, renderWithApp } from "./helpers";

function props(wide: boolean): AppTabBarProps {
  const routes = [
    { key: "together-1", name: "together" },
    { key: "log-1", name: "log" },
    { key: "me-1", name: "me" },
  ];
  // Only what the bar reads: the navigator passes much more.
  return {
    wide,
    state: { index: 0, routes },
    descriptors: Object.fromEntries(routes.map(({ key, name }) => [key, { options: { title: name === "log" ? "Log" : name } }])),
    emitter: { emit: jest.fn(() => ({ defaultPrevented: false })) },
    navigateToTab: jest.fn(),
    insets: { top: 0, right: 0, bottom: 0, left: 0 },
  } as unknown as AppTabBarProps;
}

it("draws the Log button at its designed size, from the token", async () => {
  await renderWithApp(<AppTabBar {...props(false)} />, makeSession(mockGateway({})));
  expect(sizes.tabAction).toBe(56);
  expect(StyleSheet.flatten(screen.getByTestId("tab-action").props.style as object)).toMatchObject({ width: 56, height: 56 });
});

it("has no raised button beside wide screens", async () => {
  await renderWithApp(<AppTabBar {...props(true)} />, makeSession(mockGateway({})));
  expect(screen.queryByTestId("tab-action")).toBeNull();
  expect(screen.getByLabelText("Log something good")).toBeOnTheScreen();
});
