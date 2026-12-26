// PR 3: cheering everyone who did something today (optimistic, undo, rollback), the cheers
// you received in Me, and the privacy and settings screen (each field saved on its own, rolled
// back on its own).
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { sizes } from "@ecorise/ui";
import { Dimensions } from "react-native";
import * as Haptics from "expo-haptics";
import { router } from "expo-router";
import Me from "../app/(tabs)/me";
import Together from "../app/(tabs)/together";
import Settings from "../app/settings";
import { cheerWho } from "../src/features/ActivitiesPanel";
import { cheerLine, dayPhrase, windowLine } from "../src/features/CheersReceived";
import { knownTimeZones, searchTimeZones } from "../src/features/SettingsSections";
import { applySettings, revertSettings, type Settings as UserSettings } from "../src/api/queries";
import { apiError, json, makeSession, memoryStore, mockGateway, profile, renderWithApp, together, tokens, type Handler } from "./helpers";

async function signedIn(routes: Record<string, Handler | object>) {
  const gateway = mockGateway({ "POST /v1/auth/refresh": tokens, "GET /v1/users/me": profile, "GET /v1/me/cheers": cheersPage([]), ...routes });
  const session = makeSession(gateway, { store: memoryStore("refresh-1") });
  await session.restore();
  return { gateway, session };
}

function row(extra: Record<string, unknown> = {}) {
  return { ...together("today", 12), activity_id: "a-bike", others: 12, cheered: false, cheers: 3, title: "Cycled instead of driving", category: "ENERGY", ...extra };
}

function feed(items: unknown[]) {
  return (request: Request) => json(200, { items, total: items.length, limit: 20, offset: Number(new URL(request.url).searchParams.get("offset") ?? 0) });
}

function cheersPage(items: unknown[], extra: Record<string, unknown> = {}) {
  return { items, total: items.length, limit: 20, offset: 0, days: 30, since: "2026-11-24", cheers: 0, people: 0, ...extra };
}

function counters(extra: Record<string, unknown>) {
  return { ...together("today", 12), activity_id: "a-bike", others: 12, ...extra };
}

afterEach(() => {
  jest.clearAllMocks();
});

function shortDate(year: number, month: number, day: number): string {
  return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", timeZone: "UTC" }).format(Date.UTC(year, month, day));
}

describe("cheering", () => {
  it("names a group, never a person: everyone, or everyone else when you did it too", () => {
    // Without "others" (no token): no number that could wrongly include you.
    expect(cheerWho({ people: 12, others: null })).toBe("everyone");
    expect(cheerWho({ people: 12, others: 12 })).toBe("the 12 people");
    expect(cheerWho({ people: 1, others: 1 })).toBe("the 1 person");
    expect(cheerWho({ people: 12, others: 11 })).toBe("the 11 other people");
    expect(cheerWho({ people: 2, others: 1 })).toBe("the 1 other person");
    expect(cheerWho({ people: 1, others: 0 })).toBeNull();
    expect(cheerWho({ people: 1234, others: 1234 })).toBe("the 1,234 people");
  });

  it("cheers at once, with a tap, then takes it back", async () => {
    const { gateway, session } = await signedIn({
      "GET /v1/community/impact": together("today", 12),
      "GET /v1/community/activities": feed([row()]),
      "POST /v1/community/activities/a-bike/cheers": counters({ cheered: true, cheers: 4 }),
      "DELETE /v1/community/activities/a-bike/cheers": counters({ cheered: false, cheers: 3 }),
    });
    await renderWithApp(<Together />, session);
    const button = await screen.findByRole("button", { name: 'Cheer the 12 people who did "Cycled instead of driving" today' });
    expect(button).not.toBeSelected();
    expect(screen.getByText("12 people, 24 times, 3 cheers")).toBeOnTheScreen();
    await fireEvent.press(button);
    expect(Haptics.impactAsync).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(screen.getByTestId("cheer")).toBeSelected();
    });
    expect(screen.getByText(/They'll see how many people cheered, never who/)).toBeOnTheScreen();
    await waitFor(() => {
      expect(screen.getByText("12 people, 24 times, 4 cheers")).toBeOnTheScreen();
    });
    expect(gateway.callsTo("POST /v1/community/activities/a-bike/cheers")).toHaveLength(1);
    await waitFor(() => {
      expect(screen.getByTestId("cheer")).toBeEnabled();
    });
    await fireEvent.press(screen.getByTestId("cheer"));
    await waitFor(() => {
      expect(screen.getByTestId("cheer")).not.toBeSelected();
    });
    expect(gateway.callsTo("DELETE /v1/community/activities/a-bike/cheers")).toHaveLength(1);
    expect(Haptics.impactAsync).toHaveBeenCalledTimes(1);
  });

  it("rolls back when the cheer is refused, and says so kindly", async () => {
    const { session } = await signedIn({
      "GET /v1/community/impact": together("today", 12),
      "GET /v1/community/activities": feed([row()]),
      "POST /v1/community/activities/a-bike/cheers": apiError(503, "unavailable", "upstream down"),
    });
    await renderWithApp(<Together />, session);
    await fireEvent.press(await screen.findByTestId("cheer"));
    expect(await screen.findByText(/That cheer didn't go through, so nothing changed/)).toBeOnTheScreen();
    expect(screen.getByTestId("cheer")).not.toBeSelected();
    expect(screen.getByText("12 people, 24 times, 3 cheers")).toBeOnTheScreen();
    expect(screen.queryByText(/upstream down/)).toBeNull();
  });

  it("nobody left to cheer (404 nothing_to_cheer): kind words", async () => {
    const { session } = await signedIn({
      "GET /v1/community/impact": together("today", 12),
      "GET /v1/community/activities": feed([row()]),
      "POST /v1/community/activities/a-bike/cheers": apiError(404, "nothing_to_cheer", "Nothing to cheer"),
    });
    await renderWithApp(<Together />, session);
    await fireEvent.press(await screen.findByTestId("cheer"));
    expect(await screen.findByText("Nobody has logged this today any more, so there's no one to cheer.")).toBeOnTheScreen();
  });

  it("without 'others' in the feed, cheers everyone, with no number that could be wrong", async () => {
    const { session } = await signedIn({
      "GET /v1/community/impact": together("today", 12),
      "GET /v1/community/activities": feed([row({ others: null, cheered: null })]),
      "POST /v1/community/activities/a-bike/cheers": counters({ cheered: true, cheers: 4 }),
    });
    await renderWithApp(<Together />, session);
    const button = await screen.findByRole("button", { name: 'Cheer everyone who did "Cycled instead of driving" today' });
    expect(button).not.toBeSelected();
    await fireEvent.press(button);
    await waitFor(() => {
      expect(screen.getByTestId("cheer")).toBeSelected();
    });
  });

  it("once cheered, the toggle stays even with nobody else left, to take it back", async () => {
    const { gateway, session } = await signedIn({
      "GET /v1/community/impact": together("today", 1),
      "GET /v1/community/activities": feed([row({ people: 1, others: 0, cheered: true, cheers: 1 })]),
      "DELETE /v1/community/activities/a-bike/cheers": counters({ people: 1, others: 0, cheered: false, cheers: 0 }),
    });
    await renderWithApp(<Together />, session);
    const button = await screen.findByRole("button", { name: 'Take back your cheer for "Cycled instead of driving"' });
    expect(button).toBeSelected();
    await fireEvent.press(button);
    await waitFor(() => {
      expect(gateway.callsTo("DELETE /v1/community/activities/a-bike/cheers")).toHaveLength(1);
    });
    await waitFor(() => {
      expect(screen.queryByTestId("cheer")).toBeNull();
    });
  });

  it("only today, only with someone else to cheer, never on an unlisted activity", async () => {
    const { session } = await signedIn({
      "GET /v1/community/impact": (request: Request) => json(200, together(new URL(request.url).searchParams.get("period") ?? "today", 3)),
      "GET /v1/community/activities": feed([
        row({ people: 1, others: 0, title: "Only me" }),
        row({ activity_id: "a-gone", title: null, category: null }),
        row({ activity_id: "a-2", people: 2, others: 1, title: "Picked up litter" }),
      ]),
    });
    await renderWithApp(<Together />, session);
    expect(await screen.findByRole("button", { name: 'Cheer the 1 other person who did "Picked up litter" today' })).toBeOnTheScreen();
    expect(screen.getAllByTestId("cheer")).toHaveLength(1);
    await fireEvent.press(screen.getByRole("radio", { name: "This week" }));
    await waitFor(() => {
      expect(screen.queryAllByTestId("cheer")).toHaveLength(0);
    });
  });
});

describe("cheers received", () => {
  const now = new Date("2026-12-23T12:00:00Z");

  it("says days warmly, in UTC like the API", () => {
    expect(dayPhrase("2026-12-23", now)).toBe("today");
    expect(dayPhrase("2026-12-22", now)).toBe("yesterday");
    const monday = new Intl.DateTimeFormat(undefined, { weekday: "long", timeZone: "UTC" }).format(Date.UTC(2026, 11, 21));
    expect(dayPhrase("2026-12-21", now)).toBe(`on ${monday}`);
    expect(dayPhrase("2026-12-03", now)).toBe(`on ${shortDate(2026, 11, 3)}`);
  });

  it("counts people, never names them", () => {
    expect(cheerLine({ day: "2026-12-22", activity_id: "a", title: "Bike ride", category: null, cheers: 12 }, now)).toBe('12 people cheered your "Bike ride" yesterday');
    expect(cheerLine({ day: "2026-12-23", activity_id: "a", title: null, category: null, cheers: 1 }, now)).toBe("1 person cheered an activity that's no longer listed today");
    expect(windowLine({ cheers: 31, people: 18, days: 30 })).toBe("In the last 30 days, 31 cheers from 18 people");
    expect(windowLine({ cheers: 1, people: 1, days: 30 })).toBe("In the last 30 days, 1 cheer from 1 person");
  });

  it("nobody yet: a warm line and a way to Together, never shaming", async () => {
    const { session } = await signedIn({});
    await renderWithApp(<Me />, session);
    expect(await screen.findByText(/No cheers in the last 30 days yet/)).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "See what people did today" }));
    expect(router.navigate).toHaveBeenCalledWith("/together");
  });

  it("shows the window's total and each day, paged", async () => {
    const first = Array.from({ length: 20 }, (_, index) => ({ day: "2026-12-01", activity_id: `a-${String(index)}`, title: `Thing ${String(index)}`, category: null, cheers: 2 }));
    const { gateway, session } = await signedIn({
      "GET /v1/me/cheers": (request: Request) => {
        const offset = Number(new URL(request.url).searchParams.get("offset") ?? 0);
        const items = offset === 0 ? first : [{ day: "2026-11-30", activity_id: "a-last", title: "Last thing", category: null, cheers: 1 }];
        return json(200, cheersPage(items, { total: 21, offset, cheers: 41, people: 18 }));
      },
    });
    await renderWithApp(<Me />, session);
    expect(await screen.findByText("In the last 30 days, 41 cheers from 18 people.")).toBeOnTheScreen();
    const list = screen.getByTestId("cheers-list");
    expect(within(list).getByText(`2 people cheered your "Thing 0" on ${shortDate(2026, 11, 1)}.`)).toBeOnTheScreen();
    await fireEvent.press(within(list).getByRole("button", { name: "Show more" }));
    expect(await screen.findByText(`1 person cheered your "Last thing" on ${shortDate(2026, 10, 30)}.`)).toBeOnTheScreen();
    expect(new URL(gateway.callsTo("GET /v1/me/cheers")[1]?.url ?? "").searchParams.get("offset")).toBe("20");
    expect(within(screen.getByTestId("cheers-received")).queryByRole("button", { name: "Show more" })).toBeNull();
  });

  it("says when it can't load, and retries", async () => {
    let fail = true;
    const { session } = await signedIn({
      "GET /v1/me/cheers": () => (fail ? apiError(500, "internal_error", "boom") : json(200, cheersPage([]))),
    });
    await renderWithApp(<Me />, session);
    expect(await screen.findByText(/We couldn't load your cheers/)).toBeOnTheScreen();
    fail = false;
    await fireEvent.press(within(screen.getByTestId("cheers-received")).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/No cheers in the last 30 days yet/)).toBeOnTheScreen();
  });

  it("your profile stands on a meadow that says nothing, also when it can't load", async () => {
    const meadow = () => screen.getByTestId("me-meadow", { includeHiddenElements: true });
    const { session } = await signedIn({ "GET /v1/users/me": apiError(500, "internal_error", "boom") });
    await renderWithApp(<Me />, session);
    expect(await screen.findByText("We couldn't load your profile")).toBeOnTheScreen();
    expect(within(meadow()).getAllByTestId("ground-neighbour", { includeHiddenElements: true })).toHaveLength(Dimensions.get("window").width >= sizes.wide ? 8 : 5);
    expect(meadow().props).toMatchObject({ accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" });
    expect(within(meadow()).queryByText(/./)).toBeNull();
  });

  it("Me opens privacy and settings", async () => {
    const { session } = await signedIn({});
    await renderWithApp(<Me />, session);
    await fireEvent.press(await screen.findByRole("button", { name: "Open privacy and settings" }));
    expect(router.push).toHaveBeenCalledWith("/settings");
  });
});

describe("privacy and settings", () => {
  const base = profile.settings as UserSettings;

  it("applies and reverts only the fields a change touched", () => {
    const change = { units: "imperial" as const, notifications: { cheers: false } };
    const applied = applySettings(base, change);
    expect(applied).toMatchObject({ units: "imperial", time_zone: "UTC", notifications: { cheers: false, milestones: true } });
    // Meanwhile the time zone changed too: rolling back the first change keeps it.
    const later = { ...applied, time_zone: "Europe/Berlin" };
    expect(revertSettings(later, change, base)).toEqual({ ...base, time_zone: "Europe/Berlin" });
  });

  it("finds time zones by city or region, with this device's and UTC always there", () => {
    const zones = knownTimeZones(["Mars/Olympus_Mons"]);
    expect(zones).toContain("UTC");
    expect(zones).toContain("Mars/Olympus_Mons");
    expect(searchTimeZones(["America/New_York", "Europe/Berlin", "America/Los_Angeles"], "new york")).toEqual(["America/New_York"]);
    expect(searchTimeZones(["America/New_York", "Europe/Berlin"], "america/")).toEqual(["America/New_York"]);
    expect(searchTimeZones(["Europe/Berlin"], "   ")).toEqual([]);
  });

  it("phones without Intl.supportedValuesOf get the bundled list", () => {
    const spy = jest.spyOn(Intl, "supportedValuesOf").mockImplementation(() => {
      throw new TypeError("not a function");
    });
    try {
      const zones = knownTimeZones([undefined]);
      expect(zones.length).toBeGreaterThan(300);
      expect(searchTimeZones(zones, "berlin")).toEqual(["Europe/Berlin"]);
      expect(zones).toContain("UTC");
    } finally {
      spy.mockRestore();
    }
  });

  it("a double tap on a units option sends one save", async () => {
    let answer: () => void = () => undefined;
    const { gateway, session } = await signedIn({
      "PATCH /v1/users/me/settings": () =>
        new Promise<Response>((done) => {
          answer = () => {
            done(json(200, { ...profile.settings, units: "imperial" }));
          };
        }),
    });
    await renderWithApp(<Settings />, session);
    const imperial = await screen.findByRole("radio", { name: "Imperial (lb, gal)" });
    await fireEvent.press(imperial);
    await fireEvent.press(imperial);
    await act(() => {
      answer();
    });
    await waitFor(() => {
      expect(screen.getByRole("radio", { name: "Imperial (lb, gal)" })).toBeChecked();
    });
    expect(gateway.callsTo("PATCH /v1/users/me/settings")).toHaveLength(1);
  });

  it("saves go one after another, and a refused one goes back to what the server holds", async () => {
    const answers: (() => void)[] = [];
    const { gateway, session } = await signedIn({
      "PATCH /v1/users/me/settings": async (request: Request) => {
        const body = (await request.json()) as { units?: string };
        return new Promise<Response>((done) => {
          answers.push(() => {
            done(body.units === "metric" ? apiError(500, "internal_error", "boom") : json(200, { ...profile.settings, units: body.units }));
          });
        });
      },
    });
    await renderWithApp(<Settings />, session);
    await fireEvent.press(await screen.findByRole("radio", { name: "Imperial (lb, gal)" }));
    await waitFor(() => {
      expect(screen.getByRole("radio", { name: "Imperial (lb, gal)" })).toBeChecked();
    });
    await fireEvent.press(screen.getByRole("radio", { name: "Metric (kg, L)" }));
    // The second waits for the first.
    await waitFor(() => {
      expect(gateway.callsTo("PATCH /v1/users/me/settings")).toHaveLength(1);
    });
    await act(() => {
      answers[0]?.();
    });
    await waitFor(() => {
      expect(gateway.callsTo("PATCH /v1/users/me/settings")).toHaveLength(2);
    });
    await act(() => {
      answers[1]?.();
    });
    // Refused: back to imperial, what the server holds now.
    expect(await within(screen.getByTestId("settings-units")).findByText(/We couldn't save that/)).toBeOnTheScreen();
    expect(screen.getByRole("radio", { name: "Imperial (lb, gal)" })).toBeChecked();
  });

  it("says a privacy change reaches others within 30 seconds", async () => {
    const { session } = await signedIn({});
    await renderWithApp(<Settings />, session);
    expect(await screen.findByText(/A change reaches others within 30 seconds/)).toBeOnTheScreen();
  });

  it("uses the onboarding words for named or counted, and rolls the choice back if refused", async () => {
    const { session } = await signedIn({ "PATCH /v1/users/me": apiError(500, "internal_error", "boom") });
    await renderWithApp(<Settings />, session);
    expect(await screen.findByText(/You're counted, not named/)).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("radio", { name: /^Show my name/ }));
    expect(await screen.findByText(/We couldn't save that, so nothing changed/)).toBeOnTheScreen();
    expect(screen.getByRole("radio", { name: /^Stay anonymous/ })).toBeChecked();
  });

  it("saves the name", async () => {
    const { gateway, session } = await signedIn({ "PATCH /v1/users/me": json(200, { message: "Profile updated" }) });
    await renderWithApp(<Settings />, session);
    const field = await screen.findByLabelText("Name");
    expect(screen.getByRole("button", { name: "Save name" })).toBeDisabled();
    await fireEvent.changeText(field, "Ada Lovelace");
    await fireEvent.press(screen.getByRole("button", { name: "Save name" }));
    await waitFor(() => {
      expect(gateway.callsTo("PATCH /v1/users/me")).toHaveLength(1);
    });
    expect(await gateway.callsTo("PATCH /v1/users/me")[0]?.json()).toEqual({ display_name: "Ada Lovelace" });
  });

  it("changes units at once and keeps them when saved", async () => {
    const { gateway, session } = await signedIn({
      "PATCH /v1/users/me/settings": json(200, { ...profile.settings, units: "imperial" }),
    });
    await renderWithApp(<Settings />, session);
    await fireEvent.press(await screen.findByRole("radio", { name: "Imperial (lb, gal)" }));
    await waitFor(() => {
      expect(screen.getByRole("radio", { name: "Imperial (lb, gal)" })).toBeChecked();
    });
    await waitFor(() => {
      expect(gateway.callsTo("PATCH /v1/users/me/settings")).toHaveLength(1);
    });
    expect(await gateway.callsTo("PATCH /v1/users/me/settings")[0]?.json()).toEqual({ units: "imperial" });
    expect(screen.getByRole("radio", { name: "Imperial (lb, gal)" })).toBeChecked();
  });

  it("a refused change goes back, with its error next to that field only", async () => {
    const { session } = await signedIn({ "PATCH /v1/users/me/settings": apiError(422, "validation_error", "bad") });
    await renderWithApp(<Settings />, session);
    await fireEvent.press(await screen.findByRole("radio", { name: "Imperial (lb, gal)" }));
    const units = screen.getByTestId("settings-units");
    expect(await within(units).findByText(/We couldn't save that, so it's back as it was/)).toBeOnTheScreen();
    expect(screen.getByRole("radio", { name: "Metric (kg, L)" })).toBeChecked();
    expect(within(screen.getByTestId("settings-email")).queryByText(/We couldn't save that/)).toBeNull();
  });

  it("offers this device's time zone, and a searchable list", async () => {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    const { gateway, session } = await signedIn({
      "PATCH /v1/users/me/settings": async (request: Request) => json(200, { ...profile.settings, ...((await request.json()) as object) }),
    });
    await renderWithApp(<Settings />, session);
    const card = await screen.findByTestId("settings-time-zone");
    if (zone !== "UTC") {
      expect(within(card).getByRole("button", { name: `Use this device's: ${zone.replace(/_/g, " ")}` })).toBeOnTheScreen();
    }
    expect(within(card).getByText(/For now, every day is counted in UTC/)).toBeOnTheScreen();
    await fireEvent.press(within(card).getByRole("button", { name: "Choose another time zone" }));
    await fireEvent.changeText(within(card).getByLabelText("Find a time zone"), "zzz-nowhere");
    expect(within(card).getByText('No time zone matches "zzz-nowhere".')).toBeOnTheScreen();
    await fireEvent.changeText(within(card).getByLabelText("Find a time zone"), "UTC");
    await fireEvent.press(within(card).getByRole("button", { name: "UTC" }));
    // Choosing the zone already saved sends nothing.
    expect(gateway.callsTo("PATCH /v1/users/me/settings")).toHaveLength(0);
  });

  it("is honest: only English, no notifications sent yet, product email off unless chosen", async () => {
    const { gateway, session } = await signedIn({
      "PATCH /v1/users/me/settings": json(200, { ...profile.settings, notifications: { ...profile.settings.notifications, product_email: true } }),
    });
    await renderWithApp(<Settings />, session);
    expect(await screen.findByText("EcoRise is only in English for now.")).toBeOnTheScreen();
    expect(screen.getByText(/EcoRise doesn't send notifications yet/)).toBeOnTheScreen();
    const email = screen.getByRole("checkbox", { name: "Send me occasional EcoRise news by email" });
    expect(email).not.toBeChecked();
    await fireEvent.press(email);
    await waitFor(() => {
      expect(screen.getByRole("checkbox", { name: "Send me occasional EcoRise news by email" })).toBeChecked();
    });
    await waitFor(() => {
      expect(gateway.callsTo("PATCH /v1/users/me/settings")).toHaveLength(1);
    });
    expect(await gateway.callsTo("PATCH /v1/users/me/settings")[0]?.json()).toEqual({ notifications: { product_email: true } });
  });

  it("two changes at once: one refused goes back, the other stays", async () => {
    const { session } = await signedIn({
      "PATCH /v1/users/me/settings": async (request: Request) => {
        const body = (await request.json()) as { notifications?: Record<string, boolean> };
        if (body.notifications?.cheers === false) return apiError(500, "internal_error", "boom");
        return json(200, { ...profile.settings, notifications: { ...profile.settings.notifications, ...body.notifications } });
      },
    });
    await renderWithApp(<Settings />, session);
    // The second goes before the first is answered (each control saves on its own).
    await fireEvent.press(await screen.findByRole("checkbox", { name: "When people cheer something you did" }));
    await fireEvent.press(screen.getByRole("checkbox", { name: "Your own milestones" }));
    await waitFor(() => {
      expect(screen.getByRole("checkbox", { name: "When people cheer something you did" })).toBeChecked();
    });
    expect(screen.getByRole("checkbox", { name: "Your own milestones" })).not.toBeChecked();
    expect(screen.getAllByText(/We couldn't save that, so it's back as it was/)).toHaveLength(1);
  });

  it("links to your data: download and delete", async () => {
    const { session } = await signedIn({});
    await renderWithApp(<Settings />, session);
    expect(await screen.findByRole("button", { name: "Download my data" })).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Delete my account" }));
    expect(router.push).toHaveBeenCalledWith("/delete-account");
  });

  it("shows the shape while loading, and a retry when it can't load", async () => {
    let fail = true;
    let answer: () => void = () => undefined;
    const gateway = mockGateway({
      "POST /v1/auth/refresh": tokens,
      "GET /v1/users/me": () =>
        fail
          ? new Promise<Response>((done) => {
              answer = () => {
                done(apiError(500, "internal_error", "boom"));
              };
            })
          : json(200, profile),
    });
    const session = makeSession(gateway, { store: memoryStore("refresh-1") });
    await session.restore();
    await renderWithApp(<Settings />, session);
    expect(screen.getByLabelText("Loading your settings")).toBeOnTheScreen();
    await act(() => {
      answer();
    });
    expect(await screen.findByText("We couldn't load your settings")).toBeOnTheScreen();
    fail = false;
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("radio", { name: "Metric (kg, L)" })).toBeChecked();
  });
});
