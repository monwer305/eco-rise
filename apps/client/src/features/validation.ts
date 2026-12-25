// Client-side checks, mirroring the API's rules (RegisterRequest, ProfileUpdate, the published
// password policy), so people hear about a problem on blur instead of after a round trip. The
// server still decides.

import type { Schemas } from "@ecorise/api-client";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function checkEmail(value: string): string | undefined {
  const email = value.trim();
  if (!email) return "Enter your email address.";
  if (!EMAIL.test(email)) return "That doesn't look like an email address. Check for typos.";
  return undefined;
}

export type PasswordPolicy = Schemas["PasswordPolicy"];
export type PasswordRule = PasswordPolicy["requires"][number];

/**
 * Used until GET /v1/auth/password-policy answers, or if it can't: what every shipped config
 * enforces. The server decides either way (a refused password is a 400 `weak_password` whose
 * message lists what's missing).
 */
export const FALLBACK_PASSWORD_POLICY: PasswordPolicy = { min_length: 12, max_bytes: 72, requires: ["upper", "lower", "digit", "symbol"] };

// The same character classes as auth-service (Python's str.isupper / islower / isdigit /
// not isalnum, per character): Unicode-aware, a space counts as a symbol.
const RULE_CHECKS: Record<PasswordRule, RegExp> = {
  upper: /\p{Lu}/u,
  lower: /\p{Ll}/u,
  digit: /\p{Nd}/u,
  symbol: /[^\p{L}\p{N}]/u,
};
const RULE_WORDS: Record<PasswordRule, string> = {
  upper: "an uppercase letter",
  lower: "a lowercase letter",
  digit: "a number",
  symbol: "a symbol",
};

/** Characters as the server counts them (code points, not UTF-16 units). */
function characters(value: string): number {
  return value.match(/./gsu)?.length ?? 0;
}

/** UTF-8 bytes (bcrypt's limit is in bytes). */
export function utf8Bytes(value: string): number {
  let bytes = 0;
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0;
    bytes += code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4;
  }
  return bytes;
}

function list(parts: string[]): string {
  return parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1) ?? ""}` : (parts[0] ?? "");
}

/** "At least 12 characters, with upper- and lowercase letters, a number and a symbol." */
export function passwordHint(policy: PasswordPolicy = FALLBACK_PASSWORD_POLICY): string {
  const rules = new Set(policy.requires);
  const parts: string[] = [];
  if (rules.has("upper") && rules.has("lower")) parts.push("upper- and lowercase letters");
  else if (rules.has("upper")) parts.push("an uppercase letter");
  else if (rules.has("lower")) parts.push("a lowercase letter");
  if (rules.has("digit")) parts.push("a number");
  if (rules.has("symbol")) parts.push("a symbol");
  const base = `At least ${String(policy.min_length)} characters`;
  return parts.length > 0 ? `${base}, with ${list(parts)}.` : `${base}.`;
}

/** What a new password still needs under `policy`, or undefined when it's fine. */
export function checkNewPassword(value: string, policy: PasswordPolicy = FALLBACK_PASSWORD_POLICY): string | undefined {
  if (!value) return "Choose a password.";
  if (utf8Bytes(value) > policy.max_bytes) {
    return `That's too long: use at most ${String(policy.max_bytes)} letters or numbers (fewer with accents or emoji).`;
  }
  const missing = policy.requires.filter((rule) => !RULE_CHECKS[rule].test(value)).map((rule) => RULE_WORDS[rule]);
  const short = characters(value) < policy.min_length;
  if (!short && missing.length === 0) return undefined;
  return `Use ${list([...(short ? [`at least ${String(policy.min_length)} characters`] : []), ...missing])}.`;
}

export function checkPassword(value: string): string | undefined {
  return value ? undefined : "Enter your password.";
}

export const NAME_MAX = 80;

export function checkName(value: string): string | undefined {
  if (value.trim().length > NAME_MAX) return `Keep it to ${String(NAME_MAX)} characters or fewer.`;
  return undefined;
}

export const CIRCLE_NAME_MAX = 40;

export function checkCircleName(value: string): string | undefined {
  if (!value.trim()) return "Give the circle a name.";
  if (characters(value.trim()) > CIRCLE_NAME_MAX) return `Keep it to ${String(CIRCLE_NAME_MAX)} characters or fewer.`;
  return undefined;
}
