// End-to-end smoke test of the web app against the local stack (gateway on :8080, with
// CORS_ALLOW_ORIGINS including http://localhost:8081). Build first: `pnpm build`.
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8081",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "phone", use: { ...devices["Pixel 7"], viewport: { width: 320, height: 640 } } },
    { name: "desktop", use: { ...devices["Desktop Chrome"], colorScheme: "dark" } },
  ],
  webServer: {
    command: "node e2e/serve.mjs",
    url: "http://localhost:8081",
    reuseExistingServer: true,
  },
});
