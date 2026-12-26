import { appendFileSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The saved theme is applied by the script, so the first paint waits for it.
const blockFirstPaint = {
  name: "block-first-paint",
  transformIndexHtml: { order: "post" as const, handler: (html: string) => html.replace('<script type="module"', '<script type="module" blocking="render"') },
};

const NOTICES = "notices-page.txt";
/** Vite lists the packages whose modules are in the script. The base styles of Tailwind are in the CSS, and the controls in
 *  src/components/ui began as copies from shadcn/ui, whose license is the same but for the name. */
const moreNotices = {
  name: "more-notices",
  writeBundle({ dir = "" }: { dir?: string }) {
    const { version } = JSON.parse(readFileSync("node_modules/tailwindcss/package.json", "utf8")) as { version: string };
    const license = readFileSync("node_modules/tailwindcss/LICENSE", "utf8").trim();
    const shadcn = license.replace("Tailwind Labs, Inc.", "2023 shadcn");
    appendFileSync(join(dir, NOTICES), `\n## tailwindcss - ${version} (MIT)\n\n${license}\n\n## shadcn/ui (MIT)\n\n${shadcn}\n`);
  },
};

// The server sends a CSP without inline script, inline style or data: URLs, so nothing may be inlined.
export default defineConfig({
  plugins: [react(), tailwindcss(), blockFirstPaint, moreNotices],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    outDir: "../src/taxfill_web/static",
    emptyOutDir: true,
    assetsInlineLimit: 0,
    sourcemap: false,
    license: { fileName: NOTICES },
    chunkSizeWarningLimit: 1000, // read from this computer, so one file is fine
  },
  test: {
    environment: "jsdom",
    include: ["tests/**/*.test.{ts,tsx}"],
    setupFiles: ["tests/setup.ts"],
    testTimeout: 30_000, // the usual five seconds are too close on a busy computer: a test that opens every page takes four
  },
});
