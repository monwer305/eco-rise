import { checkEmail, checkName, checkNewPassword, passwordHint, utf8Bytes, type PasswordPolicy } from "../src/features/validation";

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

  it("follows whatever policy the server publishes", () => {
    const relaxed: PasswordPolicy = { min_length: 8, max_bytes: 72, requires: ["digit"] };
    expect(checkNewPassword("abcdefg1", relaxed)).toBeUndefined();
    expect(checkNewPassword("abcdefgh", relaxed)).toBe("Use a number.");
    expect(checkNewPassword("abc1", relaxed)).toBe("Use at least 8 characters.");
    expect(passwordHint(relaxed)).toBe("At least 8 characters, with a number.");
    expect(passwordHint({ min_length: 10, max_bytes: 72, requires: [] })).toBe("At least 10 characters.");
    expect(passwordHint()).toBe("At least 12 characters, with upper- and lowercase letters, a number and a symbol.");
  });

  it("counts characters like the server (code points) and bytes like bcrypt", () => {
    const policy: PasswordPolicy = { min_length: 3, max_bytes: 8, requires: [] };
    expect(utf8Bytes("aé😀")).toBe(1 + 2 + 4);
    // Three emoji: three characters (not six UTF-16 units), but 12 bytes.
    expect(checkNewPassword("😀😀😀", policy)).toMatch(/too long: use at most 8 letters or numbers/);
    expect(checkNewPassword("ab😀", policy)).toBeUndefined();
    expect(checkNewPassword("a😀", { ...policy, max_bytes: 72 })).toBe("Use at least 3 characters.");
    // A space is a symbol, as for the server.
    expect(checkNewPassword("ab c", { min_length: 1, max_bytes: 72, requires: ["symbol"] })).toBeUndefined();
  });

  it("keeps names to 80 characters", () => {
    expect(checkName("Ada")).toBeUndefined();
    expect(checkName("x".repeat(81))).toMatch(/80 characters/);
  });
});
