// The state matrix of each screen: loading, empty, error, success, forms.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { router, useLocalSearchParams } from "expo-router";
import ForgotPassword from "../app/forgot-password";
import LogIn from "../app/log-in";
import ResetPassword from "../app/reset-password";
import SignUp from "../app/sign-up";
import Welcome from "../app/index";
import { SharedCount } from "../src/features/SharedCount";
import { apiError, json, makeSession, memoryStore, mockGateway, renderWithApp, together, tokens } from "./helpers";

afterEach(() => {
  jest.clearAllMocks();
});

describe("Welcome and the shared number", () => {
  it("shows a skeleton while loading, then today's people", async () => {
    let resolve: (response: Response) => void = () => undefined;
    const gateway = mockGateway({
      "GET /v1/community/impact": () =>
        new Promise<Response>((done) => {
          resolve = done;
        }),
    });
    await renderWithApp(<SharedCount />, makeSession(gateway));
    expect(screen.getByLabelText("Loading what everyone did today")).toBeOnTheScreen();
    await act(async () => {
      resolve(json(200, together("today", 92)));
      await Promise.resolve();
    });
    expect(await screen.findByLabelText("92 people did something good for the planet today")).toBeOnTheScreen();
  });

  it("falls back to everyone so far on a quiet day, never '0 people'", async () => {
    const gateway = mockGateway({
      "GET /v1/community/impact": (request: Request) =>
        json(200, together(new URL(request.url).searchParams.get("period") ?? "today", new URL(request.url).searchParams.get("period") === "all" ? 1204 : 0)),
    });
    await renderWithApp(<SharedCount />, makeSession(gateway));
    expect(await screen.findByLabelText("1,204 people have joined in so far")).toBeOnTheScreen();
    expect(screen.queryByText(/\b0 people/)).toBeNull();
  });

  it("invites the first person when nobody has logged anything yet", async () => {
    const gateway = mockGateway({ "GET /v1/community/impact": json(200, together("today", 0)) });
    await renderWithApp(<SharedCount />, makeSession(gateway));
    expect(await screen.findByText("Be the first to start the count.")).toBeOnTheScreen();
  });

  it("an outage gets a kind message and a retry, never the server's text", async () => {
    let fail = true;
    const gateway = mockGateway({
      "GET /v1/community/impact": () => (fail ? apiError(503, "service_unavailable", "leaderboard-service unreachable: ECONNREFUSED") : json(200, together("today", 3))),
    });
    await renderWithApp(<SharedCount />, makeSession(gateway));
    expect(await screen.findByText("EcoRise is taking a short break. Please try again in a moment.")).toBeOnTheScreen();
    expect(screen.queryByText(/ECONNREFUSED/)).toBeNull();
    fail = false;
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByLabelText("3 people did something good for the planet today")).toBeOnTheScreen();
  });

  it("offers the way in", async () => {
    const gateway = mockGateway({ "GET /v1/community/impact": json(200, together("today", 5)) });
    await renderWithApp(<Welcome />, makeSession(gateway));
    await fireEvent.press(screen.getByRole("button", { name: "Join EcoRise" }));
    expect(router.push).toHaveBeenCalledWith("/sign-up");
    await fireEvent.press(screen.getByRole("button", { name: "I already have an account" }));
    expect(router.push).toHaveBeenCalledWith("/log-in");
  });

  it("says why the last session ended", async () => {
    const gateway = mockGateway({ "GET /v1/community/impact": json(200, together("today", 5)) });
    const session = makeSession(gateway);
    await session.endLocally("deleted");
    await renderWithApp(<Welcome />, session);
    expect(screen.getByText("Your account is deleted. Thank you for everything you did with EcoRise.")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "OK" }));
    expect(screen.queryByText(/account is deleted/)).toBeNull();
  });
});

describe("Log in", () => {
  it("checks the fields before sending anything", async () => {
    const gateway = mockGateway({});
    await renderWithApp(<LogIn />, makeSession(gateway));
    await fireEvent.press(screen.getByRole("button", { name: "Log in" }));
    expect(screen.getByText("Enter your email address.")).toBeOnTheScreen();
    expect(screen.getByText("Enter your password.")).toBeOnTheScreen();
    expect(gateway.callsTo("POST /v1/auth/login")).toHaveLength(0);
  });

  it("validates the email on blur", async () => {
    await renderWithApp(<LogIn />, makeSession(mockGateway({})));
    const email = screen.getByLabelText("Email");
    await fireEvent.changeText(email, "ada@");
    await fireEvent(email, "blur");
    expect(screen.getByText("That doesn't look like an email address. Check for typos.")).toBeOnTheScreen();
  });

  it("one generic message for a wrong email or password", async () => {
    const gateway = mockGateway({ "POST /v1/auth/login": apiError(401, "unauthorized", "Invalid email or password") });
    await renderWithApp(<LogIn />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("Email"), "ada@example.org");
    await fireEvent.changeText(screen.getByLabelText("Password"), "wrong-password");
    await fireEvent.press(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByText("That email and password don't match. Check them and try again.")).toBeOnTheScreen();
  });

  it("says when to try again after too many attempts", async () => {
    const gateway = mockGateway({
      "POST /v1/auth/login": () => json(429, { error: { code: "rate_limited", message: "Too many login attempts." } }, { "Retry-After": "120" }),
    });
    await renderWithApp(<LogIn />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("Email"), "ada@example.org");
    await fireEvent.changeText(screen.getByLabelText("Password"), "whatever1");
    await fireEvent.press(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByText("That's a lot of tries in a short time. Please wait about 2 minutes.")).toBeOnTheScreen();
  });

  it("can't be sent twice while the first is in flight", async () => {
    let resolve: (response: Response) => void = () => undefined;
    const gateway = mockGateway({
      "POST /v1/auth/login": () =>
        new Promise<Response>((done) => {
          resolve = done;
        }),
    });
    const session = makeSession(gateway);
    await renderWithApp(<LogIn />, session);
    await fireEvent.changeText(screen.getByLabelText("Email"), "ada@example.org");
    await fireEvent.changeText(screen.getByLabelText("Password"), "correct horse");
    await fireEvent.press(screen.getByRole("button", { name: "Log in" }));
    expect(screen.getByRole("button", { name: "Log in" })).toBeBusy();
    await fireEvent.press(screen.getByRole("button", { name: "Log in" }));
    expect(gateway.callsTo("POST /v1/auth/login")).toHaveLength(1);
    await act(async () => {
      resolve(json(200, tokens));
      await Promise.resolve();
    });
    await waitFor(() => {
      expect(session.getSnapshot().status).toBe("signed-in");
    });
  });
});

describe("Sign up", () => {
  it("leaves the product news opt-in unchecked", async () => {
    await renderWithApp(<SignUp />, makeSession(mockGateway({})));
    expect(screen.getByRole("checkbox", { name: "Send me occasional EcoRise news by email" })).not.toBeChecked();
  });

  it("creates the account, logs in, and doesn't opt in to email by itself", async () => {
    const store = memoryStore();
    const gateway = mockGateway({
      "POST /v1/auth/register": json(201, { id: "x" }),
      "POST /v1/auth/login": tokens,
    });
    const session = makeSession(gateway, { store });
    await renderWithApp(<SignUp />, session);
    await fireEvent.changeText(screen.getByLabelText("Email"), "  new@example.org ");
    await fireEvent.changeText(screen.getByLabelText("Password"), "A long password 1!");
    await fireEvent.press(screen.getByRole("button", { name: "Create my account" }));
    await waitFor(() => {
      expect(session.getSnapshot().status).toBe("signed-in");
    });
    expect(await gateway.callsTo("POST /v1/auth/register")[0]?.json()).toEqual({
      email: "new@example.org",
      password: "A long password 1!",
      display_name: null,
    });
    expect(store.value).toBe("refresh-2");
    expect(gateway.callsTo("PATCH /v1/users/me/settings")).toHaveLength(0);
  });

  it("follows the server's published password rules", async () => {
    const gateway = mockGateway({ "GET /v1/auth/password-policy": { min_length: 8, max_bytes: 72, requires: ["digit"] } });
    await renderWithApp(<SignUp />, makeSession(gateway));
    expect(await screen.findByText("At least 8 characters, with a number.")).toBeOnTheScreen();
    await fireEvent.changeText(screen.getByLabelText("Email"), "new@example.org");
    await fireEvent.changeText(screen.getByLabelText("Password"), "eightchr");
    await fireEvent.press(screen.getByRole("button", { name: "Create my account" }));
    expect(screen.getByText("Use a number.")).toBeOnTheScreen();
    expect(gateway.callsTo("POST /v1/auth/register")).toHaveLength(0);
  });

  it("falls back to the usual rules when the policy can't load", async () => {
    const gateway = mockGateway({ "GET /v1/auth/password-policy": apiError(503, "service_unavailable", "down") });
    await renderWithApp(<SignUp />, makeSession(gateway));
    await waitFor(() => {
      expect(gateway.callsTo("GET /v1/auth/password-policy")).toHaveLength(1);
    });
    expect(screen.getByText("At least 12 characters, with upper- and lowercase letters, a number and a symbol.")).toBeOnTheScreen();
  });

  it("shows the server's weak_password message on the password field", async () => {
    const gateway = mockGateway({
      "POST /v1/auth/register": apiError(400, "weak_password", "The password needs a symbol (anything but a letter or a number, a space too)."),
    });
    await renderWithApp(<SignUp />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("Email"), "new@example.org");
    await fireEvent.changeText(screen.getByLabelText("Password"), "A long password 1!");
    await fireEvent.press(screen.getByRole("button", { name: "Create my account" }));
    expect(await screen.findByText("The password needs a symbol (anything but a letter or a number, a space too).")).toBeOnTheScreen();
  });

  it("turns product email on only when ticked", async () => {
    const gateway = mockGateway({
      "POST /v1/auth/register": json(201, { id: "x" }),
      "POST /v1/auth/login": tokens,
      "PATCH /v1/users/me/settings": json(200, {}),
    });
    await renderWithApp(<SignUp />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("Email"), "new@example.org");
    await fireEvent.changeText(screen.getByLabelText("Password"), "A long password 1!");
    await fireEvent.press(screen.getByRole("checkbox", { name: "Send me occasional EcoRise news by email" }));
    await fireEvent.press(screen.getByRole("button", { name: "Create my account" }));
    await waitFor(() => {
      expect(gateway.callsTo("PATCH /v1/users/me/settings")).toHaveLength(1);
    });
    expect(await gateway.callsTo("PATCH /v1/users/me/settings")[0]?.json()).toEqual({ notifications: { product_email: true } });
  });

  it("puts a refused email next to the email field", async () => {
    const gateway = mockGateway({ "POST /v1/auth/register": apiError(409, "conflict", "Registration failed") });
    await renderWithApp(<SignUp />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("Email"), "taken@example.org");
    await fireEvent.changeText(screen.getByLabelText("Password"), "A long password 1!");
    await fireEvent.press(screen.getByRole("button", { name: "Create my account" }));
    expect(await screen.findByText("That email can't be used for a new account. If it's yours, try logging in.")).toBeOnTheScreen();
  });

  it("maps the server's field errors onto the fields", async () => {
    const gateway = mockGateway({
      "POST /v1/auth/register": apiError(422, "validation_error", "Invalid request", {
        fields: [{ field: "body.display_name", message: "String should have at most 80 characters" }],
      }),
    });
    await renderWithApp(<SignUp />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("Email"), "new@example.org");
    await fireEvent.changeText(screen.getByLabelText("Password"), "A long password 1!");
    await fireEvent.press(screen.getByRole("button", { name: "Create my account" }));
    expect(await screen.findByText("String should have at most 80 characters")).toBeOnTheScreen();
  });

  it("asks for at least 8 characters", async () => {
    await renderWithApp(<SignUp />, makeSession(mockGateway({})));
    await fireEvent.changeText(screen.getByLabelText("Email"), "new@example.org");
    await fireEvent.changeText(screen.getByLabelText("Password"), "short");
    await fireEvent.press(screen.getByRole("button", { name: "Create my account" }));
    expect(screen.getByText("Use at least 12 characters, an uppercase letter, a number and a symbol.")).toBeOnTheScreen();
  });
});

describe("Reset password", () => {
  it("explains an incomplete link", async () => {
    jest.mocked(useLocalSearchParams).mockReturnValue({});
    await renderWithApp(<ResetPassword />, makeSession(mockGateway({})));
    expect(screen.getByText("This link isn't complete")).toBeOnTheScreen();
  });

  it("handles a used or expired link kindly, with a way to get a new one", async () => {
    jest.mocked(useLocalSearchParams).mockReturnValue({ token: "used-token" });
    const gateway = mockGateway({ "POST /v1/auth/reset-password": apiError(400, "bad_request", "Invalid or expired token") });
    await renderWithApp(<ResetPassword />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("New password"), "A brand new one 1!");
    await fireEvent.changeText(screen.getByLabelText("New password again"), "A brand new one 1!");
    await fireEvent.press(screen.getByRole("button", { name: "Save my new password" }));
    expect(await screen.findByText(/already been used or has expired/)).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Ask for a new link" }));
    expect(router.replace).toHaveBeenCalledWith("/forgot-password");
  });

  it("a refused password is a field error, not a bad link", async () => {
    jest.mocked(useLocalSearchParams).mockReturnValue({ token: "fresh" });
    const gateway = mockGateway({ "POST /v1/auth/reset-password": apiError(400, "weak_password", "The password needs a number.") });
    await renderWithApp(<ResetPassword />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("New password"), "A brand new one 1!");
    await fireEvent.changeText(screen.getByLabelText("New password again"), "A brand new one 1!");
    await fireEvent.press(screen.getByRole("button", { name: "Save my new password" }));
    expect(await screen.findByText("The password needs a number.")).toBeOnTheScreen();
    expect(screen.queryByText(/already been used or has expired/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Ask for a new link" })).toBeNull();
  });

  it("takes the one-time token out of the route at once, and still uses it", async () => {
    // The first render sees ?token=; after setParams the route has none.
    jest.mocked(useLocalSearchParams).mockReturnValueOnce({ token: "from-email" }).mockReturnValue({});
    const gateway = mockGateway({ "POST /v1/auth/reset-password": json(200, { message: "Password updated" }) });
    await renderWithApp(<ResetPassword />, makeSession(gateway));
    expect(router.setParams).toHaveBeenCalledWith({ token: undefined });
    await fireEvent.changeText(screen.getByLabelText("New password"), "A brand new one 1!");
    await fireEvent.changeText(screen.getByLabelText("New password again"), "A brand new one 1!");
    await fireEvent.press(screen.getByRole("button", { name: "Save my new password" }));
    expect(await screen.findByText("Your password is changed")).toBeOnTheScreen();
    expect(await gateway.callsTo("POST /v1/auth/reset-password")[0]?.json()).toEqual({ token: "from-email", new_password: "A brand new one 1!" });
  });

  it("checks the two passwords match", async () => {
    jest.mocked(useLocalSearchParams).mockReturnValue({ token: "t" });
    const gateway = mockGateway({});
    await renderWithApp(<ResetPassword />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("New password"), "A brand new one 1!");
    await fireEvent.changeText(screen.getByLabelText("New password again"), "A brand new two 2!");
    await fireEvent.press(screen.getByRole("button", { name: "Save my new password" }));
    expect(screen.getByText("The two passwords don't match.")).toBeOnTheScreen();
    expect(gateway.callsTo("POST /v1/auth/reset-password")).toHaveLength(0);
  });

  it("sets the new password with the token from the link", async () => {
    jest.mocked(useLocalSearchParams).mockReturnValue({ token: "good-token" });
    const gateway = mockGateway({ "POST /v1/auth/reset-password": json(200, { message: "Password updated" }) });
    await renderWithApp(<ResetPassword />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("New password"), "A brand new one 1!");
    await fireEvent.changeText(screen.getByLabelText("New password again"), "A brand new one 1!");
    await fireEvent.press(screen.getByRole("button", { name: "Save my new password" }));
    expect(await screen.findByText("Your password is changed")).toBeOnTheScreen();
    expect(await gateway.callsTo("POST /v1/auth/reset-password")[0]?.json()).toEqual({ token: "good-token", new_password: "A brand new one 1!" });
  });
});

describe("Forgot password", () => {
  it("after a limit, shows only the limit, not an earlier 'Check your inbox'", async () => {
    let calls = 0;
    const gateway = mockGateway({
      "POST /v1/auth/forgot-password": () => {
        calls += 1;
        return calls === 1
          ? json(200, { message: "If the account exists, an email was sent" })
          : json(429, { error: { code: "rate_limited", message: "Rate limit exceeded. Please try again later." } }, { "Retry-After": "30" });
      },
    });
    await renderWithApp(<ForgotPassword />, makeSession(gateway));
    await fireEvent.changeText(screen.getByLabelText("Email"), "ada@example.org");
    await fireEvent.press(screen.getByRole("button", { name: "Send me a link" }));
    expect(await screen.findByText("Check your inbox")).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole("button", { name: "Send another link" }));
    expect(await screen.findByText("That's a lot of tries in a short time. Please wait 30 seconds.")).toBeOnTheScreen();
    expect(screen.queryByText("Check your inbox")).not.toBeOnTheScreen();
  });
});
