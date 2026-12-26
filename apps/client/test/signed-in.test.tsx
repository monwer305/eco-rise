// Signed-in screens: onboarding, Together, Me, delete account.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { Dimensions } from "react-native";
import Me from "../app/(tabs)/me";
import Together from "../app/(tabs)/together";
import DeleteAccount from "../app/delete-account";
import Onboarding from "../app/onboarding";
import Settings from "../app/settings";
import { apiError, json, makeSession, memoryStore, mockGateway, profile, renderWithApp, together, tokens, type Handler } from "./helpers";

function signedInGateway(routes: Record<string, Handler | object>) {
  return mockGateway({
    "POST /v1/auth/refresh": tokens,
    "GET /v1/users/me": profile,
    "GET /v1/me/cheers": { items: [], total: 0, limit: 20, offset: 0, days: 30, since: "2026-11-24", cheers: 0, people: 0 },
    ...routes,
  });
}

async function signedIn(routes: Record<string, Handler | object>) {
  const gateway = signedInGateway(routes);
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, session };
}

afterEach(() => {
  jest.clearAllMocks();
});

describe("Onboarding", () => {
  it("preselects anonymous, and skipping saves nothing", async () => {
    const { gateway } = await signedIn({});
    await renderWithApp(<Onboarding />, makeSession(gateway, { store: memoryStore("refresh-1") }));
    expect(screen.getByText("You're counted, not named.")).toBeOnTheScreen();
    expect(screen.getByRole("radio", { name: /^Stay anonymous/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /^Show my name/ })).not.toBeChecked();
    expect(screen.getByText("You can change this any time in Me.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Skip for now" }));
    expect(gateway.callsTo("PATCH /v1/users/me")).toHaveLength(0);
  });

  it("saves the choice to be shown by name", async () => {
    const { gateway, session } = await signedIn({ "PATCH /v1/users/me": json(200, { message: "Profile updated" }) });
    await renderWithApp(<Onboarding />, session);
    await fireEvent.press(screen.getByRole("radio", { name: /^Show my name/ }));
    await waitFor(() => {
      expect(screen.getByLabelText("The name people will see")).toHaveDisplayValue("Ada");
    });
    await fireEvent.press(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => {
      expect(gateway.callsTo("PATCH /v1/users/me")).toHaveLength(1);
    });
    expect(await gateway.callsTo("PATCH /v1/users/me")[0]?.json()).toEqual({ visibility: "public", display_name: "Ada" });
  });

  it("Continue waits until the profile has loaded", async () => {
    let answer: (response: Response) => void = () => undefined;
    const gateway = mockGateway({
      "POST /v1/auth/refresh": tokens,
      "GET /v1/users/me": () =>
        new Promise<Response>((done) => {
          answer = done;
        }),
    });
    const session = makeSession(gateway, { store: memoryStore("refresh-1") });
    await session.restore();
    await renderWithApp(<Onboarding />, session);
    const button = screen.getByRole("button", { name: "Continue" });
    expect(button).toBeDisabled();
    await fireEvent.press(button);
    expect(screen.getByText("You're counted, not named.")).toBeOnTheScreen();
    await act(async () => {
      answer(json(200, profile));
      await Promise.resolve();
    });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Continue" })).not.toBeDisabled();
    });
  });

  it("asks for a name before showing one", async () => {
    const { gateway, session } = await signedIn({ "GET /v1/users/me": { ...profile, display_name: null } });
    await renderWithApp(<Onboarding />, session);
    await fireEvent.press(screen.getByRole("radio", { name: /^Show my name/ }));
    await fireEvent.press(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByText("Add the name people will see, or stay anonymous.")).toBeOnTheScreen();
    expect(gateway.callsTo("PATCH /v1/users/me")).toHaveLength(0);
  });
});

describe("Together", () => {
  const catalogue: Record<string, string> = { "a-1": "Cycled instead of driving", "a-2": "Picked up litter" };
  function communityRoutes(people: number, items: { activity_id: string; people: number }[] = []) {
    return {
      "GET /v1/community/impact": (request: Request) => json(200, together(new URL(request.url).searchParams.get("period") ?? "today", people, { impact: { co2_kg: 3400, trees: 1 }, cheers: 4 })),
      "GET /v1/community/activities": (request: Request) =>
        json(200, {
          items: items.map((item) => ({
            ...together("today", item.people),
            ...item,
            others: null,
            cheered: null,
            title: catalogue[item.activity_id] ?? null,
            category: catalogue[item.activity_id] ? "OTHER" : null,
          })),
          total: items.length,
          limit: 20,
          offset: Number(new URL(request.url).searchParams.get("offset") ?? 0),
        }),
    };
  }
  it("shows the shared counters and what people did (titles from the feed, no lookups), nobody named", async () => {
    const { gateway, session } = await signedIn(
      communityRoutes(214, [
        { activity_id: "a-1", people: 120 },
        { activity_id: "gone", people: 3 },
        { activity_id: "gone-too", people: 4 },
      ]),
    );
    await renderWithApp(<Together />, session);
    expect(await screen.findByLabelText("214 people took part today")).toBeOnTheScreen();
    // A tile per metric, in a fixed order (never ranked), each read as one phrase.
    expect(screen.getByLabelText("3.4 t CO₂ saved")).toBeOnTheScreen();
    expect(screen.getByText("tonnes of CO₂ saved", { includeHiddenElements: true })).toBeOnTheScreen();
    expect(screen.getByLabelText("1 tree planted")).toBeOnTheScreen();
    expect(screen.getAllByTestId(/^metric-/).map((tile) => tile.props.testID as string)).toEqual(["metric-co2_kg", "metric-trees"]);
    // The meadow: 214 people at 10 per sprout (40 sprouts at most), read as one sentence.
    expect(screen.getByLabelText("214 people took part today, shown as a meadow. Each sprout is 10 people.")).toBeOnTheScreen();
    // Its caption says only what a sprout stands for: the number is right above it.
    expect(screen.getByText("Each sprout is 10 people", { includeHiddenElements: true })).toBeOnTheScreen();
    // The period switch: short labels on screen, the full names for screen readers.
    expect(screen.getByRole("radio", { name: "Today" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "This week" })).not.toBeChecked();
    expect(screen.getByText("Week")).toBeOnTheScreen();
    expect(screen.getByText("Everything everyone logged. Nobody is named.")).toBeOnTheScreen();
    expect(await screen.findByText("Cycled instead of driving")).toBeOnTheScreen();
    // Two retired activities: one line, their logs added up (3×2 + 4×2), not their people.
    expect(await screen.findByText("Activities that are no longer listed")).toBeOnTheScreen();
    expect(screen.getAllByTestId("community-activity-unlisted")).toHaveLength(1);
    expect(screen.getByText("Logged 14 times")).toBeOnTheScreen();
    expect(screen.queryByText("Ada")).toBeNull();
    expect(gateway.calls.filter((request) => new URL(request.url).pathname.startsWith("/v1/activities/"))).toHaveLength(0);
  });

  it("makes one comparison, labelled about, and says how it's worked out", async () => {
    const { session } = await signedIn(communityRoutes(214));
    await renderWithApp(<Together />, session);
    // 3,400 kg / 0.17 kg per km = 20,000 km.
    expect(await screen.findByText("That's about 20,000 km not driven by car.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "How we work this out" }));
    expect(await screen.findByText(/We divide the CO₂ everyone saved by 0.17 kg/)).toBeOnTheScreen();
    expect(screen.getByText(/UK Government's greenhouse gas conversion factors \(DESNZ and Defra\)/)).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(screen.queryByText(/We divide the CO₂ everyone saved/)).toBeNull();
    });
  });

  it.each([
    [390, "straight under the band", ["metric-co2_kg", "metric-trees", "recent", "comparison"]],
    [1219, "straight under the band", ["metric-co2_kg", "metric-trees", "recent", "comparison"]],
    [1220, "in the band", ["metric-co2_kg", "metric-trees", "recent", "comparison"]],
  ])("at %d px: a tile per metric, once, %s", async (width, _, order) => {
    const size = jest.spyOn(Dimensions, "get").mockReturnValue({ width, height: 900, scale: 1, fontScale: 1 });
    const { session } = await signedIn(communityRoutes(214));
    await renderWithApp(<Together />, session);
    await screen.findByText(/^That's about/);
    expect(screen.getAllByTestId(/^(metric-.+|recent|comparison)$/).map((node) => node.props.testID as string)).toEqual(order);
    expect(within(screen.getByTestId("together-band")).queryAllByTestId(/^metric-/)).toHaveLength(width === 1220 ? 2 : 0);
    size.mockRestore();
  });

  const hidden = { includeHiddenElements: true };
  it.each([
    ["with tiles, the moon leaves its corner for the number", 214, { co2_kg: 359 }, 0],
    ["nobody yet: no tiles, the moon in its corner", 0, {}, "9%"],
    ["nothing saved: no tiles, the moon in its corner", 3, { co2_kg: 0, trees: 0.4 }, "9%"],
  ])("on the widest windows, %s", async (_, people, saved, right) => {
    const size = jest.spyOn(Dimensions, "get").mockReturnValue({ width: 1280, height: 900, scale: 1, fontScale: 1 });
    let answer: (() => void) | undefined;
    const held = new Promise<void>((resolve) => (answer = resolve));
    const { session } = await signedIn({
      ...communityRoutes(people),
      "GET /v1/community/impact": async () => {
        await held;
        return json(200, together("today", people, { impact: saved }));
      },
    });
    await renderWithApp(<Together />, session);
    // While the tiles load, it already stands beside the number.
    expect(screen.getByTestId("together-band-sky", hidden)).toHaveStyle({ right: 0 });
    answer?.();
    await screen.findByTestId(people > 0 ? "impact" : "impact-empty");
    expect(screen.getByTestId("together-band-sky", hidden)).toHaveStyle({ right });
    expect(screen.queryAllByTestId("impact-tiles")).toHaveLength(right === 0 ? 1 : 0);
    size.mockRestore();
  });

  it("on the widest windows, old numbers stay in the band and say so once, under it", async () => {
    const size = jest.spyOn(Dimensions, "get").mockReturnValue({ width: 1280, height: 900, scale: 1, fontScale: 1 });
    let fail = false;
    const { session } = await signedIn({
      ...communityRoutes(5),
      "GET /v1/community/impact": () => (fail ? apiError(503, "unavailable", "x") : json(200, together("today", 5, { impact: { co2_kg: 359 } }))),
    });
    const { queryClient } = await renderWithApp(<Together />, session);
    await screen.findByTestId("impact-tiles");
    fail = true;
    await act(async () => {
      await queryClient.refetchQueries({ queryKey: ["community", "impact"] });
    });
    expect(await screen.findAllByText("We couldn't refresh these numbers. They're the last ones we had.")).toHaveLength(1);
    expect(within(screen.getByTestId("together-band")).getByTestId("metric-co2_kg")).toBeOnTheScreen();
    expect(within(screen.getByTestId("together-band")).queryByText(/^We couldn't refresh/)).toBeNull();
    size.mockRestore();
  });

  it("switches period", async () => {
    const { gateway, session } = await signedIn(communityRoutes(30));
    await renderWithApp(<Together />, session);
    await screen.findByLabelText("30 people took part today");
    await fireEvent.press(screen.getByRole("radio", { name: "This week" }));
    expect(await screen.findByLabelText("30 people took part this week")).toBeOnTheScreen();
    expect(gateway.callsTo("GET /v1/community/impact").map((request) => new URL(request.url).searchParams.get("period"))).toEqual(["today", "week"]);
  });

  it("a quiet day says 'be the first', with a way to see all time", async () => {
    const { session } = await signedIn(communityRoutes(0));
    await renderWithApp(<Together />, session);
    expect(await screen.findByText("Be the first today.")).toBeOnTheScreen();
    const empty = await screen.findByTestId("activities-empty");
    await fireEvent.press(within(empty).getByRole("button", { name: "See all time" }));
    expect(screen.getByRole("radio", { name: "All time" })).toBeChecked();
  });

  it("a failing panel doesn't blank the screen, and retries", async () => {
    let fail = true;
    const { session } = await signedIn({
      ...communityRoutes(5),
      "GET /v1/community/impact": () => (fail ? apiError(504, "gateway_timeout", "upstream timeout") : json(200, together("today", 5))),
    });
    await renderWithApp(<Together />, session);
    expect(await screen.findByText("We couldn't load the shared numbers")).toBeOnTheScreen();
    expect(await screen.findByText("What people did")).toBeOnTheScreen();
    fail = false;
    const [retry] = screen.getAllByRole("button", { name: "Try again" });
    expect(retry).toBeDefined();
    if (retry) await fireEvent.press(retry);
    expect(await screen.findByLabelText("5 people took part today")).toBeOnTheScreen();
  });

  it("pages with Show more", async () => {
    let page = 0;
    const { session } = await signedIn({
      ...communityRoutes(5),
      "GET /v1/community/activities": (request: Request) => {
        page += 1;
        const offset = Number(new URL(request.url).searchParams.get("offset") ?? 0);
        const id = offset === 0 ? "a-1" : "a-2";
        return json(200, {
          items: [{ ...together("today", 3), activity_id: id, others: null, cheered: null, title: catalogue[id] ?? null, category: "OTHER" }],
          total: 2,
          limit: 20,
          offset,
        });
      },
    });
    await renderWithApp(<Together />, session);
    expect(await screen.findByText("Cycled instead of driving")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Show more" }));
    expect(await screen.findByText("Picked up litter")).toBeOnTheScreen();
    expect(page).toBe(2);
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });
});

describe("Me", () => {
  it("shows an anonymous person as the neutral placeholder, never initials", async () => {
    const { session } = await signedIn({});
    await renderWithApp(<Me />, session);
    expect(await screen.findByText("ada@example.org")).toBeOnTheScreen();
    expect(screen.getByTestId("avatar-placeholder")).toBeOnTheScreen();
    expect(screen.queryByTestId("avatar-initials")).toBeNull();
  });

  it("reminds about email confirmation without blocking, and can resend", async () => {
    const { gateway, session } = await signedIn({
      "GET /v1/users/me": { ...profile, email_verified: false },
      "POST /v1/auth/verify-email/resend": json(200, { message: "Sent" }),
    });
    await renderWithApp(<Me />, session);
    expect(await screen.findByText("Confirm your email when you have a moment")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Send it again" }));
    expect(await screen.findByText(/Sent. Check your inbox/)).toBeOnTheScreen();
    expect(await gateway.callsTo("POST /v1/auth/verify-email/resend")[0]?.json()).toEqual({ email: "ada@example.org" });
  });

  it("asks before signing out everywhere", async () => {
    const { gateway, session } = await signedIn({ "POST /v1/auth/logout-all": json(204) });
    await renderWithApp(<Me />, session);
    await fireEvent.press(await screen.findByRole("button", { name: "Sign out on every device" }));
    expect(gateway.callsTo("POST /v1/auth/logout-all")).toHaveLength(0);
    await fireEvent.press(screen.getByRole("button", { name: "Yes, sign out everywhere" }));
    await waitFor(() => {
      expect(session.getSnapshot().reason).toBe("everywhere");
    });
  });

  it("an export outage says to try again later", async () => {
    const { session } = await signedIn({ "GET /v1/me/export": apiError(503, "export_unavailable", "activity-service down") });
    await renderWithApp(<Settings />, session);
    await fireEvent.press(await screen.findByRole("button", { name: "Download my data" }));
    expect(await screen.findByText("Your download isn't ready right now. Please try again in a few minutes.")).toBeOnTheScreen();
  });
});

describe("Delete account", () => {
  it("needs the password", async () => {
    const { gateway, session } = await signedIn({});
    await renderWithApp(<DeleteAccount />, session);
    await fireEvent.press(screen.getByRole("button", { name: "Delete my account" }));
    expect(screen.getByText("Enter your password to confirm.")).toBeOnTheScreen();
    expect(gateway.callsTo("DELETE /v1/users/me")).toHaveLength(0);
  });

  it("a wrong password says so and keeps the account", async () => {
    const { session } = await signedIn({ "DELETE /v1/users/me": apiError(401, "unauthorized", "Not authenticated") });
    await renderWithApp(<DeleteAccount />, session);
    await fireEvent.changeText(screen.getByLabelText("Your password"), "wrong");
    await fireEvent.press(screen.getByRole("button", { name: "Delete my account" }));
    expect(await screen.findByText("That password isn't right.")).toBeOnTheScreen();
    expect(session.getSnapshot().status).toBe("signed-in");
  });

  it("deletes with the password and ends the session", async () => {
    const store = memoryStore("refresh-1");
    const gateway = signedInGateway({ "DELETE /v1/users/me": json(202, { message: "Account deleted" }) });
    const session = makeSession(gateway, { store });
    await session.restore();
    await renderWithApp(<DeleteAccount />, session);
    await fireEvent.changeText(screen.getByLabelText("Your password"), "correct horse");
    await act(async () => {
      await fireEvent.press(screen.getByRole("button", { name: "Delete my account" }));
    });
    await waitFor(() => {
      expect(session.getSnapshot()).toEqual({ status: "signed-out", reason: "deleted" });
    });
    expect(await gateway.callsTo("DELETE /v1/users/me")[0]?.json()).toEqual({ password: "correct horse" });
    expect(store.value).toBeNull();
  });
});
