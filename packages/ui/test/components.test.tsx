import { act, fireEvent, render, screen } from "@testing-library/react-native";
import { AccessibilityInfo } from "react-native";
import {
  Avatar,
  Button,
  Checkbox,
  ChoiceCard,
  ChoiceGroup,
  ChipGroup,
  initialsOf,
  Notice,
  paletteIndex,
  SegmentedControl,
  Tally,
  TextField,
  ThemeProvider,
} from "../src";

function withTheme(children: React.ReactNode) {
  return <ThemeProvider scheme="light">{children}</ThemeProvider>;
}

beforeEach(() => {
  jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(false);
});

afterEach(() => {
  jest.restoreAllMocks();
  jest.useRealTimers();
});

describe("Button", () => {
  it("is a labelled button that calls onPress", async () => {
    const onPress = jest.fn();
    await render(withTheme(<Button label="Log in" onPress={onPress} />));
    await fireEvent.press(screen.getByRole("button", { name: "Log in" }));
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it("is disabled and busy while loading, so it can't be sent twice", async () => {
    const onPress = jest.fn();
    await render(withTheme(<Button label="Log in" loading onPress={onPress} />));
    const button = screen.getByRole("button", { name: "Log in" });
    expect(button).toBeDisabled();
    expect(button).toBeBusy();
    await fireEvent.press(button);
    expect(onPress).not.toHaveBeenCalled();
  });

  it("can be a toggle that says whether it's on", async () => {
    const view = await render(withTheme(<Button label="Cheer" pressed={false} onPress={jest.fn()} />));
    expect(screen.getByRole("button", { name: "Cheer" })).not.toBeSelected();
    await view.rerender(withTheme(<Button label="Cheer" pressed onPress={jest.fn()} />));
    expect(screen.getByRole("button", { name: "Cheer" })).toBeSelected();
  });
});

describe("TextField", () => {
  it("has a visible label and announces its error", async () => {
    await render(withTheme(<TextField label="Email" value="" onChangeText={jest.fn()} error="Enter your email address." />));
    expect(screen.getByText("Email")).toBeOnTheScreen();
    expect(screen.getByLabelText("Email")).toBeOnTheScreen();
    expect(screen.getByText("Enter your email address.")).toBeOnTheScreen();
  });

  it("hides a password until asked, and shows it again", async () => {
    await render(withTheme(<TextField label="Password" password value="secret" onChangeText={jest.fn()} />));
    expect(screen.getByLabelText("Password")).toHaveProp("secureTextEntry", true);
    await fireEvent.press(screen.getByRole("button", { name: "Show password" }));
    expect(screen.getByLabelText("Password")).toHaveProp("secureTextEntry", false);
    expect(screen.getByRole("button", { name: "Hide password" })).toBeOnTheScreen();
  });

  it("passes typing through", async () => {
    const onChangeText = jest.fn();
    await render(withTheme(<TextField label="Name" value="" onChangeText={onChangeText} />));
    await fireEvent.changeText(screen.getByLabelText("Name"), "Ada");
    expect(onChangeText).toHaveBeenCalledWith("Ada");
  });
});

describe("Avatar", () => {
  it("shows anonymous people as a neutral placeholder, never initials", async () => {
    await render(withTheme(<Avatar person={{ anonymous: true }} />));
    expect(screen.getByTestId("avatar-placeholder")).toBeOnTheScreen();
    expect(screen.getByLabelText("Someone")).toBeOnTheScreen();
    expect(screen.queryByTestId("avatar-initials")).toBeNull();
  });

  it("shows a public person's picture", async () => {
    await render(withTheme(<Avatar person={{ anonymous: false, displayName: "Ada Lovelace", avatarUrl: "https://img.example/a.webp" }} />));
    expect(screen.getByTestId("avatar-picture")).toBeOnTheScreen();
    expect(screen.getByLabelText("Picture of Ada Lovelace")).toBeOnTheScreen();
  });

  it("falls back to initials when a public person's picture fails", async () => {
    await render(withTheme(<Avatar person={{ anonymous: false, displayName: "Ada Lovelace", avatarUrl: "https://img.example/a.webp" }} />));
    await fireEvent(screen.getByTestId("avatar-picture"), "error");
    expect(screen.getByTestId("avatar-initials")).toBeOnTheScreen();
    expect(screen.getByText("AL")).toBeOnTheScreen();
  });

  it("uses the placeholder for a public person with neither name nor picture", async () => {
    await render(withTheme(<Avatar person={{ anonymous: false, displayName: "  ", avatarUrl: null }} />));
    expect(screen.getByTestId("avatar-placeholder")).toBeOnTheScreen();
  });

  it("derives initials and a stable colour from the name", () => {
    expect(initialsOf("ada")).toBe("A");
    expect(initialsOf("  Ada  King Lovelace ")).toBe("AL");
    expect(initialsOf("émile zola")).toBe("ÉZ");
    expect(paletteIndex("Ada", 5)).toBe(paletteIndex("Ada", 5));
    expect(paletteIndex("Ada", 5)).toBeLessThan(5);
  });
});

describe("Tally", () => {
  const format = (value: number) => Math.round(value).toLocaleString("en");

  it("says the final value to screen readers at once", async () => {
    await render(withTheme(<Tally value={1204} format={format} accessibilityLabel="1,204 people today" />));
    expect(screen.getByLabelText("1,204 people today")).toBeOnTheScreen();
  });

  it("counts up to the value", async () => {
    jest.useFakeTimers();
    await render(withTheme(<Tally value={500} format={format} testID="tally" />));
    await act(() => {
      jest.advanceTimersByTime(2000);
    });
    expect(screen.getByText("500", { includeHiddenElements: true })).not.toBeVisible();
  });

  it("jumps straight to the value with reduce motion on", async () => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
    await render(withTheme(<Tally value={42} format={format} />));
    expect(await screen.findByText("42", { includeHiddenElements: true })).toBeOnTheScreen();
  });
});

describe("choices", () => {
  it("SegmentedControl is a radio group with one checked", async () => {
    const onChange = jest.fn();
    await render(
      withTheme(
        <SegmentedControl
          accessibilityLabel="Period"
          value="today"
          onChange={onChange}
          options={[
            { value: "today", label: "Today" },
            { value: "week", label: "This week" },
          ]}
        />,
      ),
    );
    expect(screen.getByRole("radio", { name: "Today" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "This week" })).not.toBeChecked();
    await fireEvent.press(screen.getByRole("radio", { name: "This week" }));
    expect(onChange).toHaveBeenCalledWith("week");
  });

  it("ChipGroup is a wrapping radio group with one Tab stop", async () => {
    const onChange = jest.fn();
    await render(
      withTheme(
        <ChipGroup
          testID="chips"
          accessibilityLabel="Category"
          value="all"
          onChange={onChange}
          options={[
            { value: "all", label: "All" },
            { value: "energy", label: "Energy" },
            { value: "cleanup", label: "Cleanup" },
          ]}
        />,
      ),
    );
    // A plain View with a role isn't "accessible" to getByRole: check the props.
    expect(screen.getByTestId("chips")).toHaveProp("accessibilityRole", "radiogroup");
    expect(screen.getByTestId("chips")).toHaveProp("accessibilityLabel", "Category");
    expect(screen.getByRole("radio", { name: "All" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "All" })).toHaveProp("tabIndex", 0);
    expect(screen.getByRole("radio", { name: "Energy" })).toHaveProp("tabIndex", -1);
    await fireEvent.press(screen.getByRole("radio", { name: "Cleanup" }));
    expect(onChange).toHaveBeenCalledWith("cleanup");
  });

  it("ChoiceCard is a radio with its description", async () => {
    const onSelect = jest.fn();
    await render(withTheme(<ChoiceCard title="Anonymous" description="Counted, never named." selected onSelect={onSelect} />));
    const radio = screen.getByRole("radio", { name: "Anonymous. Counted, never named." });
    expect(radio).toBeChecked();
    await fireEvent.press(radio);
    expect(onSelect).toHaveBeenCalled();
  });

  it("radio groups have one Tab stop, the checked radio", async () => {
    await render(
      withTheme(
        <ChoiceGroup
          accessibilityLabel="How others see you"
          value="public"
          onChange={jest.fn()}
          options={[
            { value: "anonymous", title: "Anonymous", description: "Counted." },
            { value: "public", title: "Public", description: "Named." },
          ]}
        />,
      ),
    );
    expect(screen.getByRole("radio", { name: "Public. Named." })).toHaveProp("tabIndex", 0);
    expect(screen.getByRole("radio", { name: "Anonymous. Counted." })).toHaveProp("tabIndex", -1);
  });

  it("arrow keys move the choice (wrapping), Space selects, other keys do nothing", async () => {
    const onChange = jest.fn();
    await render(
      withTheme(
        <SegmentedControl
          accessibilityLabel="Period"
          value="today"
          onChange={onChange}
          options={[
            { value: "today", label: "Today" },
            { value: "week", label: "This week" },
            { value: "all", label: "All time" },
          ]}
        />,
      ),
    );
    const key = async (name: string, radio: string) => {
      const preventDefault = jest.fn();
      await fireEvent(screen.getByRole("radio", { name: radio }), "keyDown", { nativeEvent: { key: name }, preventDefault });
      return preventDefault;
    };
    expect(await key("ArrowRight", "Today")).toHaveBeenCalled();
    expect(onChange).toHaveBeenLastCalledWith("week");
    await key("ArrowLeft", "Today");
    expect(onChange).toHaveBeenLastCalledWith("all");
    await key("ArrowDown", "All time");
    expect(onChange).toHaveBeenLastCalledWith("today");
    await key("End", "Today");
    expect(onChange).toHaveBeenLastCalledWith("all");
    await key(" ", "This week");
    expect(onChange).toHaveBeenLastCalledWith("week");
    onChange.mockClear();
    expect(await key("a", "Today")).not.toHaveBeenCalled();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("Checkbox toggles", async () => {
    const onChange = jest.fn();
    await render(withTheme(<Checkbox label="Product news by email" checked={false} onChange={onChange} />));
    const box = screen.getByRole("checkbox", { name: "Product news by email" });
    expect(box).not.toBeChecked();
    await fireEvent.press(box);
    expect(onChange).toHaveBeenCalledWith(true);
  });
});

describe("Notice", () => {
  it("an error is an alert with a retry", async () => {
    const onPress = jest.fn();
    await render(withTheme(<Notice testID="notice" tone="danger" message="Couldn't load this." action={{ label: "Try again", onPress }} />));
    expect(screen.getByTestId("notice")).toHaveProp("accessibilityRole", "alert");
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    expect(onPress).toHaveBeenCalled();
  });
});
