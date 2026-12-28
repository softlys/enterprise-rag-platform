import { defineConfig } from "@playwright/test";
const origin = process.env.E2E_BASE_URL || "http://127.0.0.1:3200";
export default defineConfig({
  testDir: "tests",
  testMatch: "**/*.spec.ts",
  timeout: 120_000,
  expect: { timeout: 15000 },
  workers: 1,
  reporter: "line",
  use: {
    baseURL: origin,
    channel: process.env.PLAYWRIGHT_CHANNEL,
    viewport: { width: 1440, height: 940 },
    reducedMotion: "reduce",
    locale: "en-US",
    timezoneId: "UTC",
  },
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : { command: "node tests/serve.mjs", url: origin, timeout: 60000, reuseExistingServer: false },
});
