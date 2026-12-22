import { defineConfig } from "@playwright/test";

// Needs `npm run build` first. app.spec.ts starts a mock server for each test (e2e/mock-server.ts); real.spec.ts starts
// `taxfill web` itself, from the repo's .venv (`uv sync`) or the Python named in TAXFILL_PYTHON.
export default defineConfig({
  testDir: "e2e",
  testMatch: "*.spec.ts",
  outputDir: "node_modules/.cache/playwright",
  reporter: "list",
  use: { browserName: "chromium", locale: "en-US" },
});
