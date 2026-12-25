// The tab bar: tabs that are hidden aren't there at all, and Log is a filled pill beside wide screens.
import { screen } from "@testing-library/react-native";
import { AppTabBar, type AppTabBarProps } from "../src/components/AppTabBar";
import { makeSession, mockGateway, renderWithApp } from "./helpers";

function props(wide: boolean, hidden: readonly string[] = [], index = 0): AppTabBarProps {
  const routes = [
    { key: "together-1", name: "together" },
    { key: "circles-1", name: "circles" },
    { key: "log-1", name: "log" },
    { key: "me-1", name: "me" },
  ];
  // Only what the bar reads: the navigator passes much more.
  return {
    wide,
    hidden,
    state: { index, routes },
    descriptors: Object.fromEntries(routes.map(({ key, name }) => [key, { options: { title: name === "log" ? "Log" : name } }])),
    emitter: { emit: jest.fn(() => ({ defaultPrevented: false })) },
    navigateToTab: jest.fn(),
    insets: { top: 0, right: 0, bottom: 0, left: 0 },
  } as unknown as AppTabBarProps;
}

it("has Log as a labelled pill beside wide screens", async () => {
  await renderWithApp(<AppTabBar {...props(true)} />, makeSession(mockGateway({})));
  expect(screen.getByLabelText("Log something good")).toBeOnTheScreen();
});

it.each([true, false])("leaves a hidden tab out, and selects the right one after it (wide: %s)", async (wide) => {
  await renderWithApp(<AppTabBar {...props(wide, ["circles"], 3)} />, makeSession(mockGateway({})));
  expect(screen.queryByTestId("tab-circles")).toBeNull();
  expect(screen.getByTestId("tab-me")).toBeSelected();
  expect(screen.getByTestId("tab-log")).not.toBeSelected();
});

it.each([true, false])("keeps the order Together, Circles, Log, Me (wide: %s)", async (wide) => {
  await renderWithApp(<AppTabBar {...props(wide)} />, makeSession(mockGateway({})));
  expect(screen.getAllByTestId(/^tab-/).map((tab) => tab.props.testID as string)).toEqual(["tab-together", "tab-circles", "tab-log", "tab-me"]);
});
