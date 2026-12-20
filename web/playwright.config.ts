import { defineConfig, devices } from "@playwright/test";

// Addresses of their own, beside a stack or a development server already running. The build writes
// the API's address into its rewrites, so the same variable reaches the build.
const API_URL = process.env.API_URL ?? "http://127.0.0.1:8010";
const WEB_PORT = 3010;

export const SIGNED_IN = "test-results/signed-in.json";

export default defineConfig({
  testDir: "e2e",
  // The flows share one database, so they run one at a time.
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [["list"], ["github"]] : "list",
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "first-admin",
      testMatch: "first-admin.spec.ts",
      use: { ...devices["Desktop Chrome"] },
    },
    {
      name: "signed-in",
      testIgnore: "first-admin.spec.ts",
      dependencies: ["first-admin"],
      use: { ...devices["Desktop Chrome"], storageState: SIGNED_IN },
    },
  ],
  webServer: [
    {
      command: `uv run python ../scripts/serve_seed_dataset.py --port ${new URL(API_URL).port}`,
      url: `${API_URL}/ready`,
      timeout: 300_000,
      // The database is removed as the process ends, which a kill would skip.
      gracefulShutdown: { signal: "SIGTERM", timeout: 20_000 },
    },
    {
      command: `npm run start -- -p ${WEB_PORT}`,
      url: `http://localhost:${WEB_PORT}/api/ready`,
      env: { API_URL },
    },
  ],
});
