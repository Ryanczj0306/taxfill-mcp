import { expect, test, type Page } from "@playwright/test";
import { en, type MessageKey } from "../src/i18n/en";
import { studentReturn } from "../tests/fake-return";
import { SAMPLE_ROWS, startMock } from "./mock-server";
import { h1, readyReturn, test as real } from "./real-server";

// The page as the desktop app shows it: the variable is set before it runs, and the app's addresses are caught, as the app does.
const t = (key: MessageKey) => en[key];
const asShell = (page: Page) =>
  page.addInitScript(() => {
    const asked: string[] = [];
    Object.assign(window, { __TAXFILL_SHELL__: true, asked });
    document.addEventListener("click", (event) => {
      const link = event.target instanceof Element ? event.target.closest("a") : null;
      if (!link || !/^(taxfill-shell|https):/.test(link.href)) return;
      event.preventDefault();
      asked.push(link.href);
    }, true);
  });
const asked = (page: Page) => page.evaluate(() => (window as unknown as { asked: string[] }).asked);
const saved = (page: Page, name: string) => page.evaluate((to) => void window.dispatchEvent(new CustomEvent("taxfill:saved", { detail: { name: to } })), name);

test("in the app: outside links are plain https, and the lost page names no terminal", async ({ page }) => {
  const mock = await startMock({ rows: SAMPLE_ROWS, returns: { r_a: studentReturn() } });
  await asShell(page);
  await page.goto(mock.launch);
  await expect(h1(page)).toHaveText(t("home.title"));
  await page.evaluate(() => void (location.hash = "/returns/r_a/identity/presence"));
  await page.getByRole("link", { name: t("presence.i94_link") }).click();
  expect(await asked(page)).toEqual([expect.stringMatching(/^https:\/\/i94\.cbp\.dhs\.gov\//)]);
  await mock.stop();
  await page.getByRole("link", { name: t("nav.returns") }).click();
  await expect(h1(page)).toHaveText(t("start.app.title"));
  await expect(page.getByText("taxfill web")).toHaveCount(0);
});

real("in the app: a real file is saved and found", async ({ page, app, problems }) => {
  real.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
  real.setTimeout(180_000);
  await asShell(page);
  const { own } = await readyReturn(page, app);
  await page.evaluate((to) => void (location.hash = to), `${own}/export`);
  await expect(page.locator("#export-make")).toBeVisible({ timeout: 60_000 });
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: t("export.make.draft") }).click();
  const name = (await download).suggestedFilename().replace(".pdf", " 2.pdf");
  await expect(page.getByText(t("export.done.saving"))).toBeVisible();
  await saved(page, name);
  await expect(page.getByText(t("export.done.saved").replace("{name}", name))).toBeVisible();
  await page.getByRole("button", { name: t("export.done.show") }).click();
  expect(await asked(page)).toEqual(["taxfill-shell:show-file"]);
  expect(problems).toEqual([]);
});
