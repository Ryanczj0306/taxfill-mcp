import { defineConfig } from "@playwright/test";

// Needs `npm run build` first. Some specs start a mock server for each test (e2e/mock-server.ts), the others `taxfill web`
// itself (e2e/real-server.ts), from the repo's .venv (`uv sync`) or the Python named in TAXFILL_PYTHON.
//
// Every spec runs in both engines: Chromium, and WebKit for Safari and a Mac app. One of them: --project=webkit
//
// GitHub's runner is two to four times slower than the computers these tests are written on: there one browser at a time,
// and more time for each wait. test.setTimeout() in a test overrides `timeout`.
const ci = !!process.env.CI;

// One browser of Playwright's WebKit 26 on a Mac stops loading pages at about the 64th page that is opened in it one after another
// (later, but still, with a new context each time), whatever server it asks: no request comes any more. A worker has one browser,
// so repeat tests in parts (--repeat-each) or with more workers. A new browser, or one page that goes on loading, does not stop.
export default defineConfig({
  testDir: "e2e",
  testMatch: "*.spec.ts",
  outputDir: "node_modules/.cache/playwright",
  reporter: "list",
  workers: ci ? 1 : undefined,
  timeout: ci ? 120_000 : 30_000,
  expect: { timeout: ci ? 20_000 : 5_000 },
  use: { locale: "en-US" },
  projects: (["chromium", "webkit"] as const).map((browserName) => ({ name: browserName, use: { browserName } })),
});
