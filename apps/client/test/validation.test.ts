import { checkEmail, checkName, checkNewPassword } from "../src/features/validation";

describe("validation", () => {
  it("checks email addresses", () => {
    expect(checkEmail("")).toBe("Enter your email address.");
    expect(checkEmail("ada@")).toMatch(/doesn't look like an email/);
    expect(checkEmail(" ada@example.org ")).toBeUndefined();
  });

  it("follows auth-service's password policy and says what's missing", () => {
    expect(checkNewPassword("")).toBe("Choose a password.");
    expect(checkNewPassword("short")).toBe("Use at least 12 characters, an uppercase letter, a number and a symbol.");
    expect(checkNewPassword("lowercase only here")).toBe("Use an uppercase letter and a number.");
    expect(checkNewPassword("Long enough pass!")).toBe("Use a number.");
    expect(checkNewPassword("A long & happy password 1")).toBeUndefined();
    expect(checkNewPassword("Ünïcode pässwörd 1")).toBeUndefined();
  });

  it("keeps names to 80 characters", () => {
    expect(checkName("Ada")).toBeUndefined();
    expect(checkName("x".repeat(81))).toMatch(/80 characters/);
  });
});
