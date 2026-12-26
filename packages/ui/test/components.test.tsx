import { act, fireEvent, render, renderHook, screen } from "@testing-library/react-native";
import { AccessibilityInfo, Animated, Dimensions, StyleSheet } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";
import {
  activityLook,
  ActivityTile,
  ActivityTiles,
  Avatar,
  Band,
  BandSky,
  Button,
  Card,
  Checkbox,
  ChoiceCard,
  ChoiceGroup,
  ChipGroup,
  categoryKind,
  CategoryBadge,
  fieldUnit,
  Notice,
  Meadow,
  ProgressBar,
  progressPercent,
  Screen,
  MEADOW_MAX,
  ImpactTile,
  ImpactTiles,
  MeadowGround,
  type MeadowGroundProps,
  MeadowScene,
  type MeadowSceneProps,
  meadowGround,
  meadowScene,
  motion,
  sceneSpot,
  sproutSpot,
  tuftSpots,
  SegmentedControl,
  Sheet,
  SproutScene,
  Tally,
  Text,
  TextField,
  ThemeProvider,
  useFeedback,
  shadows,
} from "../src";
import { breeze, leanAway } from "../src/components/sceneMotion";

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
  it("inline: no side padding, the touch area kept by hitSlop", async () => {
    await render(withTheme(<Button variant="quiet" inline label="Back" onPress={jest.fn()} />));
    const button = screen.getByRole("button", { name: "Back" });
    expect(button).toHaveProp("hitSlop", { left: 12, right: 12 });
    expect(String(button.props.className)).toContain("px-0");
  });

  it("an arrow back is for the eye only, and only when asked for", async () => {
    const arrows = () => screen.root?.queryAll((node) => node.props.d === "M9.5 6l6 6-6 6") ?? [];
    const view = await render(withTheme(<Button variant="quiet" inline label="Back" onPress={jest.fn()} />));
    expect(arrows()).toHaveLength(0);
    await view.rerender(withTheme(<Button variant="quiet" inline backArrow label="Back" onPress={jest.fn()} />));
    expect(arrows()).toHaveLength(1);
    expect(screen.getByRole("button")).toHaveAccessibleName("Back");
  });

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

  it("disabled: a quiet well with muted text, not a faded fill", async () => {
    await render(withTheme(<Button label="Save name" disabled onPress={jest.fn()} />));
    const button = screen.getByRole("button", { name: "Save name" });
    expect(button).toBeDisabled();
    expect(String(button.props.className)).toContain("bg-surface-sunken");
    expect(String(button.props.className)).not.toContain("opacity-60");
    expect(String(screen.getByText("Save name").props.className)).toContain("text-ink-muted");
  });

  it("under a mouse: its hover colour at once, and back; never for a finger or while it's off", async () => {
    const classes = () => String(screen.getByRole("button", { name: "Log in" }).props.className);
    const over = async (pointerType: string) => {
      await fireEvent(screen.getByRole("button", { name: "Log in" }), "pointerEnter", { nativeEvent: { pointerType } });
    };
    const view = await render(withTheme(<Button label="Log in" onPress={jest.fn()} />));
    await over("touch");
    expect(classes()).not.toContain("bg-primary-hover");
    await over("mouse");
    expect(classes()).toContain("bg-primary-hover");
    // Turned off with the pointer still over it: a disabled button doesn't answer.
    await view.rerender(withTheme(<Button label="Log in" disabled onPress={jest.fn()} />));
    expect(classes()).not.toContain("bg-primary-hover");
    await view.rerender(withTheme(<Button label="Log in" onPress={jest.fn()} />));
    await fireEvent(screen.getByRole("button", { name: "Log in" }), "pointerLeave");
    expect(classes()).not.toContain("bg-primary-hover");
  });

  it("keeps the caller's own press handlers", async () => {
    const onPressIn = jest.fn();
    const onPressOut = jest.fn();
    await render(withTheme(<Button label="Log in" onPressIn={onPressIn} onPressOut={onPressOut} />));
    await fireEvent(screen.getByRole("button", { name: "Log in" }), "pressIn");
    await fireEvent(screen.getByRole("button", { name: "Log in" }), "pressOut");
    expect([onPressIn, onPressOut].map((call) => call.mock.calls.length)).toEqual([1, 1]);
  });

  it("can be a toggle that says whether it's on", async () => {
    const view = await render(withTheme(<Button label="Cheer" pressed={false} onPress={jest.fn()} />));
    expect(screen.getByRole("button", { name: "Cheer" })).not.toBeSelected();
    await view.rerender(withTheme(<Button label="Cheer" pressed onPress={jest.fn()} />));
    expect(screen.getByRole("button", { name: "Cheer" })).toBeSelected();
  });
});

describe("useFeedback", () => {
  let timing: jest.SpyInstance;
  beforeEach(() => {
    timing = jest.spyOn(Animated, "timing");
  });
  afterEach(() => {
    jest.restoreAllMocks();
  });
  const targets = () => timing.mock.calls.map(([, config]) => (config as { toValue: number }).toValue);

  it("shrinks while pressed and comes back, also when it's turned off mid-press", async () => {
    const { result, rerender } = await renderHook(({ enabled }: { enabled: boolean }) => useFeedback({ enabled }), { initialProps: { enabled: true } });
    expect(targets()).toEqual([]);
    await act(() => {
      result.current.pressProps.onPressIn();
    });
    expect(targets()).toEqual([1]);
    await rerender({ enabled: false });
    expect(targets()).toEqual([1, 0]);
  });

  it("reduce motion: nothing moves, colours still answer", async () => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
    const { result } = await renderHook(() => useFeedback({ lift: 1 }));
    await act(() => {
      result.current.hoverProps.onPointerEnter({ nativeEvent: { pointerType: "mouse" } } as never);
    });
    const { hovered, style, badgeStyle, iconStyle, chevronStyle } = result.current;
    expect(hovered).toBe(true);
    expect([style, badgeStyle, iconStyle, chevronStyle]).toEqual([undefined, undefined, undefined, undefined]);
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
  it("shows anonymous people as the neutral sprout, never initials", async () => {
    await render(withTheme(<Avatar person={{ anonymous: true }} />));
    expect(screen.getByTestId("avatar-placeholder")).toBeOnTheScreen();
    expect(screen.getByLabelText("Someone")).toBeOnTheScreen();
    expect(screen.queryByText(/^[A-Z]{1,2}$/)).toBeNull();
  });

  it("shows a public person's picture", async () => {
    await render(withTheme(<Avatar person={{ anonymous: false, displayName: "Ada Lovelace", avatarUrl: "https://img.example/a.webp" }} />));
    expect(screen.getByTestId("avatar-picture")).toBeOnTheScreen();
    expect(screen.getByLabelText("Picture of Ada Lovelace")).toBeOnTheScreen();
  });

  it("falls back to the same sprout, named, when a public person's picture fails", async () => {
    await render(withTheme(<Avatar person={{ anonymous: false, displayName: "Ada Lovelace", avatarUrl: "https://img.example/a.webp" }} />));
    await fireEvent(screen.getByTestId("avatar-picture"), "error");
    expect(screen.getByTestId("avatar-placeholder")).toBeOnTheScreen();
    expect(screen.getByLabelText("Ada Lovelace")).toBeOnTheScreen();
    expect(screen.queryByText("AL")).toBeNull();
  });

  it("gives everyone without a picture the same look: no colour or letters of their own", async () => {
    const first = await render(withTheme(<Avatar person={{ anonymous: false, displayName: "Ada", avatarUrl: null }} />));
    const ada = JSON.stringify(first.toJSON()).replace(/"Ada"/g, "");
    await first.unmount();
    const second = await render(withTheme(<Avatar person={{ anonymous: false, displayName: "Grace", avatarUrl: null }} />));
    expect(JSON.stringify(second.toJSON()).replace(/"Grace"/g, "")).toBe(ada);
  });

  it("uses the placeholder, labelled Someone, for a public person with neither name nor picture", async () => {
    await render(withTheme(<Avatar person={{ anonymous: false, displayName: "  ", avatarUrl: null }} />));
    expect(screen.getByTestId("avatar-placeholder")).toBeOnTheScreen();
    expect(screen.getByLabelText("Someone")).toBeOnTheScreen();
  });
});

describe("category icons", () => {
  it("finds the icon family from the category's words, with a fallback", () => {
    expect(categoryKind("TRANSPORT")).toBe("transport");
    expect(categoryKind("WATER")).toBe("water");
    expect(categoryKind("home_energy")).toBe("energy");
    expect(categoryKind("NATURE")).toBe("nature");
    expect(categoryKind("Community garden")).toBe("nature");
    expect(categoryKind("WASTE")).toBe("waste");
    expect(categoryKind("recycling")).toBe("waste");
    expect(categoryKind("FOOD")).toBe("food");
    expect(categoryKind("CARBON")).toBe("other");
    expect(categoryKind("")).toBe("other");
  });

  it("is hidden from screen readers (the label next to it says the category)", async () => {
    await render(withTheme(<CategoryBadge category="WATER" testID="badge" />));
    expect(screen.getByTestId("badge", { includeHiddenElements: true }).props.accessibilityElementsHidden).toBe(true);
  });
});

describe("Screen", () => {
  it("draws the page canvas behind the content, hidden from screen readers", async () => {
    await render(
      <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
        {withTheme(
          <Screen>
            <Text>Hello</Text>
          </Screen>,
        )}
      </SafeAreaProvider>,
    );
    expect(screen.getByText("Hello")).toBeOnTheScreen();
    expect(screen.getByTestId("canvas", { includeHiddenElements: true })).toHaveProp("aria-hidden", true);
    expect(screen.queryByTestId("canvas")).toBeNull();
  });
});

describe("illustrations", () => {
  it("picks a nice number of people per sprout", () => {
    expect(fieldUnit(1)).toBe(1);
    expect(fieldUnit(60)).toBe(1);
    expect(fieldUnit(61)).toBe(2);
    expect(fieldUnit(465)).toBe(10);
    expect(fieldUnit(1_000_000)).toBe(20_000);
  });

  it("gives 1 for a count that isn't a positive finite number, instead of looping forever", () => {
    expect(fieldUnit(0)).toBe(1);
    expect(fieldUnit(-3)).toBe(1);
    expect(fieldUnit(Number.NaN)).toBe(1);
    expect(fieldUnit(Number.POSITIVE_INFINITY)).toBe(1);
    expect(fieldUnit(Number.NaN, MEADOW_MAX)).toBe(1);
  });

  it("keeps a billion people to the maximum number of sprouts or fewer", () => {
    const unit = fieldUnit(1e9, MEADOW_MAX);
    expect(Math.floor(1e9 / unit)).toBeLessThanOrEqual(MEADOW_MAX);
    expect(unit).toBe(50_000_000);
  });

  it("draws an empty hill for NaN or Infinity people, without hanging", async () => {
    await render(withTheme(<Meadow people={Number.NaN} peopleLabel="people" phrase="today" height={112} testID="meadow" />));
    expect(screen.getByText("Each sprout is one person", { includeHiddenElements: true })).toBeOnTheScreen();
    await render(withTheme(<Meadow people={Number.POSITIVE_INFINITY} peopleLabel="people" phrase="today" height={112} testID="meadow" />));
    expect(screen.getByText("Each sprout is one person", { includeHiddenElements: true })).toBeOnTheScreen();
  });

  it("keeps the meadow to 40 sprouts or fewer", () => {
    expect(fieldUnit(40, MEADOW_MAX)).toBe(1);
    expect(fieldUnit(41, MEADOW_MAX)).toBe(2);
    expect(fieldUnit(481, MEADOW_MAX)).toBe(20);
  });

  it("puts each sprout in a place of its own that never moves, 18-28 px, tilted at most 6 degrees", () => {
    expect(sproutSpot(7)).toEqual(sproutSpot(7));
    for (let index = 0; index < MEADOW_MAX; index += 1) {
      const spot = sproutSpot(index);
      expect(spot.size).toBeGreaterThanOrEqual(18);
      expect(spot.size).toBeLessThanOrEqual(28);
      expect(Math.abs(spot.tilt)).toBeLessThanOrEqual(6);
      expect(spot.x).toBeGreaterThan(0);
      expect(spot.x).toBeLessThan(1);
      expect(spot.y).toBeLessThanOrEqual(0.94);
    }
  });

  it("reads the meadow as one sentence and shows what each sprout stands for", async () => {
    await render(withTheme(<Meadow people={481} peopleLabel="481 people" phrase="so far" height={120} testID="meadow" />));
    expect(screen.getByLabelText("481 people so far, shown as a meadow. Each sprout is 20 people.")).toBeOnTheScreen();
    // The caption says only what a sprout stands for: the number is right above the meadow.
    expect(screen.getByText("Each sprout is 20 people", { includeHiddenElements: true })).toBeOnTheScreen();
  });

  it("formats the people per sprout like the count, and reads them out in full", async () => {
    const compact = (value: number) => new Intl.NumberFormat("en", { notation: "compact" }).format(value);
    await render(withTheme(<Meadow people={1e9} peopleLabel="1B people" phrase="so far" height={112} formatCount={compact} />));
    expect(screen.getByText("Each sprout is 50M people", { includeHiddenElements: true })).toBeOnTheScreen();
    expect(screen.getByLabelText("1B people so far, shown as a meadow. Each sprout is 50,000,000 people.")).toBeOnTheScreen();
  });

  it("says one person per sprout for a small group", async () => {
    await render(withTheme(<Meadow people={3} peopleLabel="3 people" phrase="today" height={120} />));
    expect(screen.getByText("Each sprout is one person", { includeHiddenElements: true })).toBeOnTheScreen();
  });

  it("counts something else by a fixed amount, and stays full past its most sprouts", async () => {
    const rides = { one: "bike ride", many: "bike rides" };
    await render(withTheme(<Meadow people={38} noun={rides} unit={5} peopleLabel="38 bike rides" phrase="so far" height={112} />));
    expect(screen.getByLabelText("38 bike rides so far, shown as a meadow. Each sprout is 5 bike rides.")).toBeOnTheScreen();
    await render(withTheme(<Meadow people={1} noun={rides} unit={1} peopleLabel="1 bike ride" phrase="so far" height={112} />));
    expect(screen.getByLabelText("1 bike ride so far, shown as a meadow. Each sprout is one bike ride.")).toBeOnTheScreen();
  });

  it("draws a seed for the rest, but nothing past a full meadow of a fixed unit", async () => {
    const hidden = { includeHiddenElements: true };
    const marks = async (people: number, unit?: number) => {
      await render(withTheme(<Meadow people={people} unit={unit} peopleLabel="" phrase="" height={112} testID="meadow" />));
      const hill = screen.getByTestId("meadow", hidden).children[0] as never;
      await fireEvent(hill, "layout", { nativeEvent: { layout: { width: 390, height: 112 } } });
      return (screen.getByTestId("meadow", hidden).children[0] as unknown as { children: unknown[] }).children.length - 1;
    };
    expect(await marks(80)).toBe(40);
    expect(await marks(81)).toBe(41);
    expect(await marks(81, 2)).toBe(40);
  });

  it("has two tufts for each missing sprout up to 7, which never move as sprouts come", () => {
    expect([0, 1, 6, 7, 40].map((sprouts) => tuftSpots(sprouts).length)).toEqual([14, 12, 2, 0, 0]);
    expect(tuftSpots(1)).toEqual(tuftSpots(0).slice(2));
    expect(tuftSpots(0)[0]?.spot).toEqual(sproutSpot(0));
  });

  it("draws tufts only when asked, and without a count neither a legend nor words", async () => {
    const hidden = { includeHiddenElements: true };
    const layout = (id: string) => fireEvent(screen.getByTestId(id, hidden).children[0] as never, "layout", { nativeEvent: { layout: { width: 390, height: 112 } } });
    await render(withTheme(<Meadow people={null} tufts peopleLabel="" phrase="" height={112} testID="bare" />));
    await layout("bare");
    expect(screen.getAllByTestId("meadow-tuft", hidden)).toHaveLength(14);
    expect(screen.queryByText(/Each sprout/, hidden)).toBeNull();
    expect(screen.queryByLabelText(/meadow/)).toBeNull();
    await render(withTheme(<Meadow people={0} peopleLabel="0 people" phrase="today" height={112} testID="together" />));
    await layout("together");
    expect(screen.queryAllByTestId("meadow-tuft", hidden)).toHaveLength(0);
  });

  it("renders the scene still when the system asks for less motion", async () => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
    await render(withTheme(<SproutScene settle testID="scene" />));
    expect(screen.getByTestId("scene", { includeHiddenElements: true }).props.accessibilityElementsHidden).toBe(true);
  });
});

describe("Band", () => {
  it("holds its content and the meadow at its foot", async () => {
    await render(
      <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
        {withTheme(
          <Band foot={<Text>foot</Text>} testID="band">
            <Text tone="onBand">Together</Text>
          </Band>,
        )}
      </SafeAreaProvider>,
    );
    expect(screen.getByText("Together")).toBeOnTheScreen();
    expect(screen.getByText("foot")).toBeOnTheScreen();
    expect(screen.queryByTestId("band-sky", { includeHiddenElements: true })).toBeNull();
  });

  it.each([
    ["shown in the corner, below the top inset", 390, 1, true],
    ["left out where the intro reaches it", 360, 1, false],
    ["left out with large text", 390, 1.3, false],
  ])("the moon or sun: decorative, %s", async (_, width, fontScale, shown) => {
    jest.spyOn(Dimensions, "get").mockReturnValue({ width, height: 844, scale: 2, fontScale });
    await render(
      <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width, height: 844 }, insets: { top: 47, left: 0, right: 0, bottom: 0 } }}>
        {withTheme(
          <Band sky testID="band">
            <Text tone="onBand">Together</Text>
          </Band>,
        )}
      </SafeAreaProvider>,
    );
    const sky = screen.queryByTestId("band-sky", { includeHiddenElements: true });
    expect(sky !== null).toBe(shown);
    if (sky) {
      expect(sky.props).toMatchObject({ accessibilityElementsHidden: true, pointerEvents: "none" });
      expect(sky).toHaveStyle({ top: meadowScene.phone.sky.top + 47 });
    }
    jest.restoreAllMocks();
  });
});

it.each([
  [1220, 1.3, true],
  [1220, 1.31, false],
])("the moon beside a number, at %d px and %d times the text: %s", async (width, fontScale, shown) => {
  jest.spyOn(Dimensions, "get").mockReturnValue({ width, height: 900, scale: 1, fontScale });
  await render(withTheme(<BandSky beside testID="sky" />));
  const sky = screen.queryByTestId("sky", { includeHiddenElements: true });
  expect(sky !== null).toBe(shown);
  if (sky) expect(sky).toHaveStyle({ top: meadowScene.skyBeside, right: 0, width: meadowScene.wide.sky.size });
  jest.restoreAllMocks();
});

describe("MeadowScene", () => {
  const hidden = { includeHiddenElements: true };
  const scene = (people: number | null, phrase = "took part today") => withTheme(<MeadowScene wide people={people} peopleLabel={`${String(people)} people`} phrase={phrase} testID="scene" />);
  const growth = () => jest.spyOn(Animated, "stagger");
  beforeEach(() => {
    breeze.blown = true;
  });
  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("is read as one sentence: a sprout per so many people, a seed for the rest", async () => {
    await render(scene(209));
    expect(screen.getByLabelText("209 people took part today, shown as a meadow. Each sprout is 10 people.")).toBeOnTheScreen();
    expect(screen.getAllByTestId("scene-sprout", hidden)).toHaveLength(20);
    expect(screen.getAllByTestId("scene-seed", hidden)).toHaveLength(1);
  });

  it.each([null, 0, Number.NaN])("no count (%s): the hills alone, nothing read out, no caption", async (people) => {
    await render(scene(people));
    expect(screen.queryAllByTestId("scene-sprout", hidden)).toHaveLength(0);
    expect(screen.queryByText(/sprout/, hidden)).toBeNull();
    expect(screen.queryByLabelText(/meadow/)).toBeNull();
  });

  it("loading: keeps the caption's room", async () => {
    const boxes = async (loading: boolean) => {
      const view = await render(withTheme(<MeadowScene wide loading={loading} people={null} peopleLabel="" phrase="today" testID="scene" />));
      const { length } = screen.getByTestId("scene", hidden).children;
      await view.unmount();
      return length;
    };
    expect([await boxes(false), await boxes(true)]).toEqual([1, 2]);
  });

  it("keeps every sprout where it is when more people join, without growing them in again", async () => {
    const run = growth();
    const places = () => screen.getAllByTestId("scene-sprout", hidden).map((sprout) => StyleSheet.flatten(sprout.props.style as object) as { left: string; top: string }).map(({ left, top }) => `${left} ${top}`);
    const view = await render(scene(12));
    const before = places();
    await view.rerender(scene(15));
    expect(places()).toEqual(expect.arrayContaining(before));
    expect(run).toHaveBeenCalledTimes(1);
    // Another period is another picture: it grows in.
    await view.rerender(scene(15, "took part this week"));
    expect(run).toHaveBeenCalledTimes(2);
  });

  it.each([
    ["wide", true, 240],
    ["phone", false, 140],
  ])("stands every plant on the edge of its hill, in px (%s)", async (_, wide, height) => {
    await render(withTheme(<MeadowScene wide={wide} people={MEADOW_MAX} peopleLabel="40 people" phrase="today" testID="scene" />));
    // The hill as drawn: its path is in hundredths of a box 14 px taller than the scene.
    const edge = (hill: string) => {
      const d = String(screen.getByTestId(`scene-hill-${hill}`, hidden).props.d);
      const points = [...d.matchAll(/L([\d.]+) ([\d.]+)/g)].map((match) => [Number(match[1]), (Number(match[2]) * (height + 14)) / 100] as const);
      return (x: number) => {
        const at = Math.min(39, Math.floor(x / 2.5));
        const [[from = 0, top = 0] = [], [, next = 0] = []] = [points[at], points[at + 1]];
        return top + ((next - top) * (x - from)) / 2.5;
      };
    };
    const tops = { mid: edge("mid"), near: edge("near") };
    /** How far below the edge its base is, in px. */
    const depths = (testID: string, hill?: "mid" | "near") =>
      screen.getAllByTestId(testID, hidden).map((plant) => {
        const { left, top, opacity } = StyleSheet.flatten(plant.props.style as object) as { left: string; top: string; opacity: number };
        return (parseFloat(top) * height) / 100 - tops[hill ?? (opacity === 1 ? "near" : "mid")](parseFloat(left));
      });
    const sprouts = depths("scene-sprout");
    expect(sprouts).toHaveLength(MEADOW_MAX);
    for (const depth of [...sprouts, ...depths("scene-grass-mid", "mid"), ...depths("scene-grass-near", "near")]) expect(depth).toBeGreaterThan(1);
    expect(Array.from({ length: MEADOW_MAX }, (__, index) => sceneSpot(index)).filter((spot) => spot.far)).toHaveLength(12);
  });

  it("waits to hear about reduce motion before anything grows", async () => {
    let answer: (value: boolean) => void = () => undefined;
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockReturnValue(new Promise((resolve) => (answer = resolve)));
    const run = growth();
    const scale = () => (StyleSheet.flatten(screen.getAllByTestId("scene-sprout", hidden)[0]?.props.style as object) as { transform: { scale?: number }[] }).transform.at(-1)?.scale;
    // The count is there at once, from the cache.
    const view = await render(scene(12));
    expect([run.mock.calls.length, scale()]).toEqual([0, 0]);
    await act(async () => {
      answer(true);
      await Promise.resolve();
    });
    await view.rerender(scene(12));
    expect([run.mock.calls.length, scale()]).toEqual([0, 1]);
  });
});

describe("MeadowScene in motion", () => {
  const hidden = { includeHiddenElements: true };
  let timing: jest.SpyInstance;
  beforeEach(() => {
    jest.useFakeTimers();
    timing = jest.spyOn(Animated, "timing");
    breeze.blown = true;
  });
  afterEach(() => {
    jest.useRealTimers();
    jest.restoreAllMocks();
  });
  const scene = (props: Partial<MeadowSceneProps> = {}) => withTheme(<MeadowScene wide people={209} peopleLabel="209 people" phrase="took part today" testID="scene" {...props} />);
  const box = () => screen.getByTestId("scene-box", hidden);
  const settle = () =>
    act(() => {
      jest.advanceTimersByTime(6000);
    });
  const open = async (props?: Partial<MeadowSceneProps>) => {
    const view = await render(scene(props));
    await fireEvent(box(), "layout", { nativeEvent: { layout: { width: 960, height: 240 } } });
    await settle();
    timing.mockClear();
    return view;
  };
  const touch = async (locationX: number, locationY: number) => {
    await fireEvent(box(), "touchMove", { nativeEvent: { locationX, locationY } });
  };
  const frame = () =>
    act(() => {
      jest.advanceTimersByTime(20);
    });
  const targets = () => timing.mock.calls.map(([, config]) => (config as { toValue: number }).toValue);

  it("plants lean away from the pointer, most when it's near, not at all 80 px off", () => {
    expect(leanAway(-1, 0)).toBeLessThan(-0.9);
    expect(leanAway(40, 0)).toBeGreaterThan(0.5);
    expect(leanAway(40, 0)).toBeLessThan(leanAway(10, 0));
    expect([leanAway(80, 0), leanAway(-60, 60)]).toEqual([0, 0]);
  });

  it("a finger: only the plants near it move, once a frame, and stand up again when it lifts", async () => {
    await open();
    await touch(300, 190);
    await touch(480, 190);
    expect(targets()).toEqual([]);
    await frame();
    const leaning = targets().length;
    expect(leaning).toBeGreaterThan(2);
    expect(leaning).toBeLessThan(30); // of 66
    timing.mockClear();
    await touch(480, 190);
    await frame();
    expect(targets()).toEqual([]);
    await fireEvent(box(), "touchCancel", { nativeEvent: {} });
    expect(targets()).toEqual(Array.from({ length: leaning }, () => 0));
  });

  it("only watches: it never claims a touch, so the page can always scroll", async () => {
    await open();
    for (const claim of ["onStartShouldSetResponder", "onMoveShouldSetResponder", "onStartShouldSetResponderCapture", "onMoveShouldSetResponderCapture"]) {
      expect(box().props[claim]).toBeUndefined();
    }
  });

  it("one breeze per launch, six groups of plants, once there's a count", async () => {
    breeze.blown = false;
    const blows = () => timing.mock.calls.filter(([, config]) => (config as { duration: number }).duration === meadowScene.breeze.duration).length;
    const view = await render(scene({ loading: true, people: null }));
    expect(blows()).toBe(0);
    await view.rerender(scene());
    expect(blows()).toBe(6);
    await view.unmount();
    await render(scene());
    expect(blows()).toBe(6);
  });

  it("back to a period before the next one has grown in: its sprouts grow again, never left half-grown", async () => {
    // Runs that end only when told to (Jest's own Animated never moves).
    const runs: { state: string; finish: () => void }[] = [];
    jest.spyOn(Animated, "stagger").mockImplementation(() => {
      let done: ((result: { finished: boolean }) => void) | undefined;
      const run = { state: "made", finish: () => done?.({ finished: true }) };
      runs.push(run);
      return {
        start: (callback?: typeof done) => {
          done = callback;
          run.state = "growing";
        },
        stop: () => {
          run.state = "stopped";
        },
        reset: jest.fn(),
      };
    });
    const states = () => runs.map(({ state }) => state);
    const week = { phrase: "took part this week" };
    const view = await render(scene());
    runs[0]?.finish();
    // Nobody in between: today is still full-grown.
    await view.rerender(scene({ people: 0 }));
    await view.rerender(scene());
    expect(runs).toHaveLength(1);
    await view.rerender(scene(week));
    await view.rerender(scene());
    expect(states()).toEqual(["stopped", "stopped", "growing"]);
    // The same with nobody in between, while it's growing.
    await view.rerender(scene({ people: 0 }));
    await view.rerender(scene());
    expect(states().slice(2)).toEqual(["stopped", "growing"]);
  });

  it("nobody yet: still hears a finger, still hidden from screen readers", async () => {
    await open({ people: 0 });
    expect(screen.getByTestId("scene", hidden).props).toMatchObject({ pointerEvents: "box-none", accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" });
    await touch(480, 190);
    await frame();
    expect(targets().length).toBeGreaterThan(0);
  });

  it.each([
    ["hidden", { active: false }, false],
    ["with reduce motion", {}, true],
  ])("%s: grown, and nothing answers", async (_, props, reduce) => {
    breeze.blown = false;
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(reduce);
    const view = await render(scene({ ...props, people: null }));
    await view.rerender(scene(props));
    await touch(480, 190);
    await frame();
    expect(targets()).toEqual([]);
    const { transform } = StyleSheet.flatten(screen.getAllByTestId("scene-sprout", hidden)[0]?.props.style as object) as { transform: object[] };
    expect(transform.at(-1)).toEqual({ scale: 1 });
  });
});

describe("ImpactTile", () => {
  const tile = (key: string) => <ImpactTile key={key} testID={key} kind="water" name="Water" value={1520} format={(value) => Math.round(value).toLocaleString("en")} unit="litres of water saved" accessibilityLabel="1,520 L of water saved" />;
  const box = (testID: string) => StyleSheet.flatten(screen.getByTestId(testID).parent?.props.style as object) as { maxWidth?: number; flex?: number; flexBasis?: string };

  it("says its number once, and is no control", async () => {
    await render(withTheme(tile("water")));
    expect(screen.getByLabelText("1,520 L of water saved")).toBeOnTheScreen();
    expect(screen.getByText("litres of water saved", { includeHiddenElements: true })).toBeOnTheScreen();
    // The unit and the digits are only seen, the label says both: all else that's read out is the name.
    expect(screen.getAllByText(/./).map((node) => node.props.children as string)).toEqual(["Water"]);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("a little lower on the band", async () => {
    const heights = () => screen.toJSON() && JSON.stringify(screen.toJSON()).match(/"minHeight":1\d\d/g);
    const view = await render(withTheme(tile("water")));
    expect(heights()).toEqual(['"minHeight":150']);
    await view.rerender(withTheme(<ImpactTile inBand kind="water" name="Water" value={1} format={String} unit="litres" accessibilityLabel="1 L" />));
    expect(heights()).toEqual(['"minHeight":138']);
  });

  it("two in a row, or all in one; alone in a row it stays a tile", async () => {
    const view = await render(withTheme(<ImpactTiles>{[tile("a"), tile("b"), tile("c")]}</ImpactTiles>));
    expect(box("c")).toMatchObject({ flexGrow: 1, flexBasis: "40%" });
    await view.rerender(withTheme(<ImpactTiles row>{[tile("a"), tile("b"), tile("c")]}</ImpactTiles>));
    expect(box("c")).toMatchObject({ flex: 1 });
    expect(box("c").maxWidth).toBeUndefined();
    await view.rerender(withTheme(<ImpactTiles row>{[tile("a")]}</ImpactTiles>));
    expect(box("a").maxWidth).toBe(404);
  });
});

describe("ActivityTile", () => {
  const tile = (props: object = {}) => <ActivityTile key="a" testID="tile" title="Cycle instead of driving" category="TRANSPORT" categoryName="Transport" accessibilityHint="Opens the form to log it" onPress={jest.fn()} {...props} />;
  const flat = (testID: string) => StyleSheet.flatten(screen.getByTestId(testID).props.style as object) as { borderColor: string };
  const window = (width: number, fontScale = 1) => jest.spyOn(Dimensions, "get").mockReturnValue({ width, height: 800, scale: 1, fontScale });

  it("picks a picture by the title's words, else the category's; the tint is always the category's", () => {
    const pictures: [string, string, string, string][] = [
      ["Take the bus or train", "TRANSPORT", "bus", "sky"],
      ["Refill a water bottle", "WASTE", "bottle", "leaf"],
      ["Line-dry the washing", "ENERGY", "shirt", "sun"],
      ["Pick up litter", "WASTE", "bag", "leaf"],
      ["Compost food scraps", "WASTE", "compost", "leaf"],
      ["Take a shorter shower", "WATER", "shower", "sky"],
      ["Wash clothes cold", "ENERGY", "washer", "sun"],
      ["Cycle instead of driving", "TRANSPORT", "transport", "sky"],
      // Words inside other words don't count.
      ["Business training without glitter", "CARBON", "sprout", "green"],
      ["Washington trail walk", "TRANSPORT", "transport", "sky"],
      ["Plant a dry garden", "NATURE", "nature", "leaf"],
      ["Dry January", "FOOD", "food", "sun"],
    ];
    for (const [title, category, icon, tint] of pictures) expect([title, activityLook(title, category)]).toEqual([title, { icon, tint }]);
  });

  it("is one button that says its title and category, whole; the small one doesn't show the category", async () => {
    const onPress = jest.fn();
    const long = "Cycle to the farmers' market by the river with the children and their grandparents instead of driving";
    const view = await render(withTheme(tile({ title: long, onPress })));
    const button = screen.getByRole("button", { name: `${long}. Transport` });
    expect(button).toHaveProp("accessibilityHint", "Opens the form to log it");
    expect(screen.getByText(long).props.numberOfLines).toBeUndefined();
    expect(screen.getByText("Transport")).toBeOnTheScreen();
    await fireEvent.press(button);
    expect(onPress).toHaveBeenCalledTimes(1);
    await view.rerender(withTheme(tile({ small: true })));
    expect(screen.queryByText("Transport")).toBeNull();
    expect(screen.getByRole("button", { name: "Cycle instead of driving. Transport" })).toBeOnTheScreen();
  });

  it("answers the keyboard as it does a pointer: its edge at once, and it rises", async () => {
    const timing = jest.spyOn(Animated, "timing");
    await render(withTheme(tile()));
    const rest = flat("tile").borderColor;
    await fireEvent(screen.getByTestId("tile"), "focus");
    expect(flat("tile").borderColor).not.toBe(rest);
    expect(timing.mock.calls.map(([, config]) => config.toValue)).toEqual([1]);
    await fireEvent(screen.getByTestId("tile"), "blur");
    expect(flat("tile").borderColor).toBe(rest);
  });

  it.each([
    [1280, 1, "33%", "25%"],
    [390, 1, "50%", "50%"],
    [339, 1, "100%", "100%"],
    [390, 1.4, "100%", "100%"],
  ])("at %i px and text x%f: %s wide, small ones %s", async (width, fontScale, normal, small) => {
    window(width, fontScale);
    const cell = () => parseInt((StyleSheet.flatten(screen.getByTestId("tile").parent?.parent?.parent?.props.style as object) as { width: string }).width, 10);
    const view = await render(withTheme(<ActivityTiles>{[tile()]}</ActivityTiles>));
    expect(`${String(cell())}%`).toBe(normal);
    await view.rerender(withTheme(<ActivityTiles small>{[tile({ small: true })]}</ActivityTiles>));
    expect(`${String(cell())}%`).toBe(small);
  });
});

describe("ProgressBar arriving", () => {
  const bar = (props: object = {}) => withTheme(<ProgressBar arrives value={0.6} accessibilityLabel="Progress" valueText="6 of 10 t" testID="bar" {...props} />);
  const at = () => {
    const { transform, width } = StyleSheet.flatten(screen.getByTestId("bar-fill").props.style as object) as { transform: { translateX: number }[]; width: string };
    return { x: transform[0]?.translateX, width };
  };
  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("starts out of sight and ends at its value, which is said at once", async () => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(false);
    const timing = jest.spyOn(Animated, "timing").mockReturnValue({ start: jest.fn(), stop: jest.fn(), reset: jest.fn() });
    const view = await render(bar());
    expect(at().x).toBeLessThan(-100);
    expect(timing).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("progressbar")).toHaveProp("aria-valuenow", 60);
    // The screen is left: at its value.
    await view.rerender(bar({ active: false }));
    expect(at()).toEqual({ x: 0, width: "60%" });
  });

  it("reduce motion: at its value", async () => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
    await render(bar());
    expect(at()).toEqual({ x: 0, width: "60%" });
  });

  it("unless asked for, nothing moves (a circle's challenge)", async () => {
    const timing = jest.spyOn(Animated, "timing");
    await render(bar({ arrives: false }));
    expect(StyleSheet.flatten(screen.getByTestId("bar-fill").props.style as object)).toEqual({ width: "60%" });
    expect(timing).not.toHaveBeenCalled();
  });
});

describe("MeadowGround on Me", () => {
  const hidden = { includeHiddenElements: true };
  afterEach(() => {
    jest.restoreAllMocks();
  });

  it.each([true, false])("wide %s: a fixed few sprouts that grow in, low on the hill, none of them yours", async (wide) => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(false);
    const grows = jest.spyOn(Animated, "stagger");
    await render(withTheme(<MeadowGround me wide={wide} />));
    const { sprouts, height } = meadowGround.me[wide ? "wide" : "phone"];
    const standing = screen.getAllByTestId("ground-neighbour", hidden).map((node) => StyleSheet.flatten(node.props.style as object) as { top: string; width?: number; marginTop: number });
    expect(standing).toHaveLength(sprouts);
    for (const { top, marginTop } of standing) {
      expect(parseFloat(top)).toBeLessThanOrEqual(100);
      expect(-marginTop).toBeGreaterThanOrEqual(20);
      expect(-marginTop).toBeLessThanOrEqual(34);
      expect(height).toBeGreaterThan(-marginTop * 2);
    }
    expect(screen.queryByTestId("ground-mine-sprout", hidden)).toBeNull();
    expect(grows).toHaveBeenCalled();
  });

  it("reduce motion: grown already", async () => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
    const timing = jest.spyOn(Animated, "timing");
    await render(withTheme(<MeadowGround me wide />));
    const { transform } = StyleSheet.flatten(screen.getAllByTestId("ground-neighbour", hidden)[0]?.props.style as object) as { transform: object[] };
    expect(transform.at(-1)).toEqual({ scale: 1 });
    expect(timing).not.toHaveBeenCalled();
  });
});

describe("MeadowGround: planting yours", () => {
  const hidden = { includeHiddenElements: true };
  const ground = (props: Partial<MeadowGroundProps> = {}) => withTheme(<MeadowGround wide mine="sprout" drop {...props} />);
  const style = (testID: string) => StyleSheet.flatten(screen.getAllByTestId(testID, hidden)[0]?.props.style as object) as { opacity: number; transform: Record<string, unknown>[] };
  let clock: Animated.Value;
  let stop: jest.Mock;
  beforeEach(() => {
    stop = jest.fn();
    // The clock stands still: the tests turn it.
    jest.spyOn(Animated, "timing").mockImplementation((value) => {
      clock = value as Animated.Value;
      return { start: jest.fn(), stop, reset: jest.fn() };
    });
  });
  afterEach(() => {
    jest.restoreAllMocks();
  });
  const at = async (ms: number) => {
    await act(() => {
      clock.setValue(ms / motion.seedDrop.duration);
    });
    return { button: style("ground-button").opacity, seed: style("ground-falling").opacity, fallen: style("ground-falling").transform[0]?.translateY as number, mine: style("ground-mine-sprout").transform.at(-1)?.scale as number, leaning: style("ground-neighbour").transform.at(-1)?.rotate };
  };

  it("the button fades, a seed falls and is gone, then yours grows while the others lean in and stand up", async () => {
    await render(ground());
    expect(await at(0)).toMatchObject({ button: 1, seed: 0, fallen: 0, mine: 0, leaning: "0deg" });
    expect(await at(120)).toMatchObject({ button: 0, seed: 1, mine: 0 });
    const halfway = await at(390);
    expect(halfway.fallen).toBeGreaterThan(10);
    const landed = await at(660);
    expect(landed).toMatchObject({ seed: 1, mine: expect.closeTo(0.05, 1) as number });
    expect(halfway.fallen).toBeLessThan(landed.fallen / 2); // it speeds up
    expect(parseFloat((await at(816)).leaning as string)).toBeGreaterThan(3);
    expect(await at(1200)).toMatchObject({ button: 0, seed: 0, mine: 1, leaning: "0deg" });
  });

  it.each<[string, Partial<MeadowGroundProps>]>([
    ["the screen is left", { active: false }],
    ["the same for one waiting to be sent", { active: false, mine: "seed" }],
  ])("planted at once when %s mid-fall", async (_, change) => {
    const view = await render(ground());
    await at(300);
    await view.rerender(ground(change));
    expect(stop).toHaveBeenCalled();
    expect(style(`ground-mine-${change.mine ?? "sprout"}`).transform.at(-1)).toEqual({ scale: 1 });
    expect(style("ground-falling").opacity).toBe(0);
  });

  it("without a drop there's nothing to fall", async () => {
    await render(ground({ drop: false }));
    expect(screen.queryByTestId("ground-falling", hidden)).toBeNull();
    expect(Animated.timing).not.toHaveBeenCalled();
  });
});

describe("Sheet", () => {
  it("shows its title and content and closes from its button", async () => {
    const onClose = jest.fn();
    await render(
      withTheme(
        <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
          <Sheet visible title="How we work this out" onClose={onClose}>
            <Text>We divide by 0.17.</Text>
          </Sheet>
        </SafeAreaProvider>,
      ),
    );
    expect(screen.getByRole("header", { name: "How we work this out" })).toBeOnTheScreen();
    expect(screen.getByText("We divide by 0.17.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Close" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("has one Close control: the scrim has no label and can't take focus", async () => {
    await render(
      withTheme(
        <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
          <Sheet visible title="How we work this out" onClose={jest.fn()} testID="sheet">
            <Text>We divide by 0.17.</Text>
          </Sheet>
        </SafeAreaProvider>,
      ),
    );
    expect(screen.getAllByLabelText("Close", { includeHiddenElements: true })).toHaveLength(1);
    expect(screen.getByTestId("sheet-heading")).toBeOnTheScreen();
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

  it("hero: the band's number at the phone step under the wide breakpoint", async () => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
    await render(withTheme(<Tally size="hero" value={1204} format={format} />));
    const number = await screen.findByText("1,204", { includeHiddenElements: true });
    expect(String(number.props.className)).toContain("text-heroPhone");
    expect(number.props.maxFontSizeMultiplier).toBe(1.3);
  });

  it("jumps straight to the value with reduce motion on", async () => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);
    await render(withTheme(<Tally value={42} format={format} />));
    expect(await screen.findByText("42", { includeHiddenElements: true })).toBeOnTheScreen();
  });
});

describe("choices", () => {
  it("SegmentedControl shows the short label and gives screen readers the full name", async () => {
    await render(
      withTheme(
        <SegmentedControl
          accessibilityLabel="Period"
          tone="band"
          value="week"
          onChange={jest.fn()}
          options={[
            { value: "today", label: "Today", accessibilityLabel: "Today" },
            { value: "week", label: "Week", accessibilityLabel: "This week" },
          ]}
        />,
      ),
    );
    expect(screen.getByRole("radio", { name: "This week" })).toBeChecked();
    expect(screen.getByText("Week")).toBeOnTheScreen();
    expect(screen.getByText("Week")).toHaveProp("numberOfLines", 1);
  });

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

  it("a card has the subtle border and the card shadow, which set it apart from the page", async () => {
    await render(withTheme(<Card testID="card" />));
    const card = screen.getByTestId("card");
    expect(String(card.props.className).split(" ")).toEqual(expect.arrayContaining(["border", "border-border-subtle", "bg-surface-elevated"]));
    expect(card).toHaveStyle({ boxShadow: shadows.light.card });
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

  it("Checkbox toggles, with Space too", async () => {
    const onChange = jest.fn();
    await render(withTheme(<Checkbox label="Product news by email" checked={false} onChange={onChange} />));
    const box = screen.getByRole("checkbox", { name: "Product news by email" });
    expect(box).not.toBeChecked();
    await fireEvent.press(box);
    await fireEvent(box, "keyDown", { nativeEvent: { key: " " }, preventDefault: jest.fn() });
    expect(onChange.mock.calls).toEqual([[true], [true]]);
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

describe("ProgressBar", () => {
  it("whole percentages, clamped, with nothing for NaN, Infinity or below 0", () => {
    expect([0.64, 1.04, 0.999, 0, -1, Number.NaN, Number.POSITIVE_INFINITY, 1e12].map(progressPercent)).toEqual([64, 100, 99, 0, 0, 0, 0, 100]);
  });

  it("is a progressbar with min, max, now and its words; a tiny start still shows", async () => {
    await render(withTheme(<ProgressBar testID="bar" value={0.001} accessibilityLabel="Progress towards A tonne" valueText="1 of 1,000 kg CO₂" />));
    expect(screen.getByRole("progressbar", { name: "Progress towards A tonne" }).props).toMatchObject({
      "aria-valuemin": 0,
      "aria-valuemax": 100,
      "aria-valuenow": 0,
      "aria-valuetext": "1 of 1,000 kg CO₂",
    });
    expect(screen.getByTestId("bar-fill")).toHaveStyle({ width: "2%" });
  });
});
