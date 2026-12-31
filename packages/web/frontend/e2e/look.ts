import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, type Locator, type Page } from "@playwright/test";
import type { Result } from "axe-core";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

/** The page is there: nothing is wider than the window, and axe finds nothing. */
export async function look(page: Page, name: string) {
  await expect(page.locator("main .animate-pulse"), `${name} is still loading`).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${name} is wider than the window`).toBeLessThanOrEqual(0);
  // Chromium only: WebKit's screenshots add a style that the page's own rules refuse.
  if (process.env.SHOTS && page.context().browser()?.browserType().name() === "chromium") await page.screenshot({ path: `${process.env.SHOTS}/${name}-${await page.evaluate(() => `${document.documentElement.lang}-${innerWidth}`)}.png`, fullPage: !name.endsWith("-open") });
  await page.evaluate(AXE);
  const found = await page.evaluate(
    async () => (await (window as unknown as { axe: { run: () => Promise<{ violations: Result[] }> } }).axe.run()).violations,
  );
  expect(found.map((v) => `${name} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
}

/** Chooses the entry with this code: in a list of the browser's own, or by typing it into one that is searched. */
export async function choose(list: Locator, code: string) {
  if ((await list.evaluate((element) => element.tagName)) === "SELECT") return void (await list.selectOption(code));
  await list.click();
  await list.fill(code);
  await list.press("Enter");
}
