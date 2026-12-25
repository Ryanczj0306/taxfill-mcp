import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, type Page } from "@playwright/test";
import type { Result } from "axe-core";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

/** The page is there: nothing is wider than the window, and axe finds nothing. */
export async function look(page: Page, name: string) {
  await expect(page.locator("main .animate-pulse"), `${name} is still loading`).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${name} is wider than the window`).toBeLessThanOrEqual(0);
  await page.evaluate(AXE);
  const found = await page.evaluate(
    async () => (await (window as unknown as { axe: { run: () => Promise<{ violations: Result[] }> } }).axe.run()).violations,
  );
  expect(found.map((v) => `${name} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
}
