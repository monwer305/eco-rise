// Serves the web export (dist/) on http://localhost:8081 for the end-to-end tests, falling back
// to index.html for app routes (/reset-password?token=...). LOCAL TESTING ONLY: it listens on
// localhost, and it isn't a production server. It does send the security headers a real host
// must send (docs/frontend-guidelines.md, "Security headers the web host must set"), so the
// e2e test proves the app works under them.
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize, resolve, sep } from "node:path";

const root = resolve(import.meta.dirname, "..", "dist");
const port = Number(process.env.PORT ?? 8081);
const gateway = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8080";
const types = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".png": "image/png",
  ".ttf": "font/ttf",
  ".ico": "image/x-icon",
};
const csp = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self'",
  `connect-src 'self' ${gateway}`,
  "frame-ancestors 'none'",
  "base-uri 'none'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");
const security = {
  "Content-Security-Policy": csp,
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
};
/** Pages opened from emailed one-time links: never cached. */
const noStore = new Set(["/reset-password", "/verify-email"]);

createServer((request, response) => {
  let path;
  try {
    path = decodeURIComponent(new URL(request.url ?? "/", "http://localhost").pathname);
  } catch {
    response.writeHead(400, security).end();
    return;
  }
  let file = normalize(join(root, path));
  // Inside dist/ only (root + separator: "/dist-other" must not pass as "/dist").
  if (!file.startsWith(root + sep) || !existsSync(file) || statSync(file).isDirectory()) file = join(root, "index.html");
  response.writeHead(200, {
    ...security,
    "Content-Type": types[extname(file)] ?? "application/octet-stream",
    ...(noStore.has(path) ? { "Cache-Control": "no-store" } : {}),
  });
  createReadStream(file).pipe(response);
}).listen(port, "localhost", () => {
  console.log(`Serving ${root} on http://localhost:${String(port)} (local testing only)`);
});
