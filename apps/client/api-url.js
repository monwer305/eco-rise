// The gateway URL baked into a production export (EXPO_PUBLIC_API_URL) must be https: tokens and
// the session cookie travel to it. Checked by metro.config.js when bundling for production, so a
// release build without one fails instead of shipping. Local test builds (the e2e smoke test
// against the stack on this machine) opt in with ECORISE_LOCAL_API=1, which allows only
// http://localhost and http://127.0.0.1.

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1"]);

/**
 * @param {{ url: string | undefined, production: boolean, allowLocal: boolean }} options
 * @returns {string | null} why the URL can't be used, or null when it's fine
 */
function apiUrlProblem({ url, production, allowLocal }) {
  if (!production) return null;
  if (!url) return "Set EXPO_PUBLIC_API_URL to the gateway's https URL for a production build.";
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    return `EXPO_PUBLIC_API_URL isn't a URL: ${url}`;
  }
  if (parsed.protocol === "https:") return null;
  if (parsed.protocol === "http:" && allowLocal && LOCAL_HOSTS.has(parsed.hostname)) return null;
  return `EXPO_PUBLIC_API_URL must be https in a production build (got ${parsed.origin}). For a local test build against this machine, set ECORISE_LOCAL_API=1.`;
}

module.exports = { apiUrlProblem };
