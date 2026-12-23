// Client-side checks, mirroring the API's rules (RegisterRequest, ProfileUpdate), so people
// hear about a problem on blur instead of after a round trip. The server still decides.

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function checkEmail(value: string): string | undefined {
  const email = value.trim();
  if (!email) return "Enter your email address.";
  if (!EMAIL.test(email)) return "That doesn't look like an email address. Check for typos.";
  return undefined;
}

/**
 * The password policy auth-service enforces in every shipped config (config.yml, config.ci.yml:
 * PASSWORD_MIN_LENGTH 12 and all four PASSWORD_REQUIRE_* flags). The API doesn't publish it and
 * its refusal is a deliberately vague 400, so the app checks the same rules up front.
 */
export const PASSWORD_MIN = 12;
export const PASSWORD_HINT = "At least 12 characters, with upper- and lowercase letters, a number and a symbol.";

export function checkNewPassword(value: string): string | undefined {
  if (!value) return "Choose a password.";
  const missing: string[] = [];
  if (!/\p{Lu}/u.test(value)) missing.push("an uppercase letter");
  if (!/\p{Ll}/u.test(value)) missing.push("a lowercase letter");
  if (!/\p{Nd}/u.test(value)) missing.push("a number");
  if (!/[^\p{L}\p{Nd}]/u.test(value)) missing.push("a symbol");
  const short = value.length < PASSWORD_MIN;
  if (!short && missing.length === 0) return undefined;
  const parts = [...(short ? [`at least ${String(PASSWORD_MIN)} characters`] : []), ...missing];
  const list = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1) ?? ""}` : (parts[0] ?? "");
  return `Use ${list}.`;
}

export function checkPassword(value: string): string | undefined {
  return value ? undefined : "Enter your password.";
}

export const NAME_MAX = 80;

export function checkName(value: string): string | undefined {
  if (value.trim().length > NAME_MAX) return `Keep it to ${String(NAME_MAX)} characters or fewer.`;
  return undefined;
}
