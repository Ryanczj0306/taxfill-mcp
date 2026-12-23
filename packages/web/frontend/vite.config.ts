import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The saved theme is applied by the script, so the first paint waits for it.
const blockFirstPaint = {
  name: "block-first-paint",
  transformIndexHtml: { order: "post" as const, handler: (html: string) => html.replace('<script type="module"', '<script type="module" blocking="render"') },
};

// The server sends a CSP without inline script, inline style or data: URLs, so nothing may be inlined.
export default defineConfig({
  plugins: [react(), tailwindcss(), blockFirstPaint],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    outDir: "../src/taxfill_web/static",
    emptyOutDir: true,
    assetsInlineLimit: 0,
    sourcemap: false,
    chunkSizeWarningLimit: 1000, // read from this computer, so one file is fine
  },
  test: {
    environment: "jsdom",
    include: ["tests/**/*.test.{ts,tsx}"],
    setupFiles: ["tests/setup.ts"],
    testTimeout: 30_000, // the usual five seconds are too close on a busy computer: a test that opens every page takes four
  },
});
