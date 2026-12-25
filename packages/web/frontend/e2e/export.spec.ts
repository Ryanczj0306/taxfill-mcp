import { expect, test as mocked, type Page } from "@playwright/test";
import { en, type MessageKey } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import routes from "../tests/forms-routes.fixture.json" with { type: "json" };
import { FakeReturn, type Reply } from "../tests/fake-return";
import { watch } from "./engines";
import { look } from "./look";
import { startMock } from "./mock-server";
import { h1, kept, readPages, readyReturn, test } from "./real-server";

const answers = routes as unknown as Record<string, object & { goal: string }>;
const ROWS = [["r_n", "default", "new"], ["r_a", "checkup-1", "checkup"], ["r_m", "amend-1", "amend"]].map(([id, return_id, kind]) => ({
  id: id!, year: 2025, return_id: return_id!, kind: kind!, stage: "documents", documents: 1, updated: "2026-12-20T09:00:00-05:00",
}));
const t = (key: MessageKey) => en[key];

class Packet extends FakeReturn {
  forms = "forms_new";
  steps = "steps_refund";
  sent: Record<string, unknown>[] = [];
  override handle(method: string, rest: string, body: unknown): Reply | undefined {
    if (rest === "/forms") return { status: 200, body: answers[this.forms] };
    if (rest === "/filing-steps") return { status: 200, body: answers[this.steps] };
    if (rest === "/export") {
      this.sent.push(body as Record<string, unknown>);
      const headers = { "Content-Disposition": 'attachment; filename="TaxFill-2025-Form-1040.pdf"', "X-TaxFill-Stamp": "not_checked", "X-TaxFill-Revision": "after" };
      return { status: 200, body: "%PDF-1.7", type: "application/pdf", headers };
    }
    return super.handle(method, rest, body);
  }
}
const begin = async (page: Page, language: "en" | "zh" = "en") => {
  const fake = new Packet(2025);
  const mock = await startMock({ rows: ROWS, returns: { r_n: fake, r_a: fake, r_m: fake }, language, history: routes.history });
  const problems = watch(page, (url) => url.startsWith(mock.origin) || url.startsWith(`blob:${mock.origin}`));
  await page.goto(mock.launch);
  await expect(h1(page)).toBeVisible();
  const open = async (path: string) => {
    // By way of another page, so that the new answer is fetched.
    await page.evaluate(() => void (location.hash = "/settings"));
    await expect(h1(page)).toHaveText((language === "zh" ? zh : en)["settings.title"]);
    await page.evaluate((to) => void (location.hash = to), path);
  };
  return { fake, mock, problems, open };
};
const ROW_OF: Record<string, string> = { file: "r_n", compare: "r_a", amend: "r_m" };

for (const [language, words] of [["en", en], ["zh", zh]] as const)
  for (const [width, scheme] of [[360, "dark"], [1280, "light"]] as const)
    mocked(`every export, its steps and the history fit ${width} px, ${scheme}, ${language}, and pass axe`, async ({ page }) => {
      mocked.setTimeout(180_000);
      await page.setViewportSize({ width, height: 780 });
      await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
      const { fake, mock, problems, open } = await begin(page, language);
      for (const [name, { goal }] of Object.entries(answers)) {
        if (name.startsWith("forms_")) {
          fake.forms = name;
          await open(`/returns/${ROW_OF[goal]}/export?goal=${goal}`);
          await expect(page.locator("#export-make, #calculation-open")).toBeVisible();
        } else if (name.startsWith("steps_")) {
          fake.steps = name;
          await open(`/returns/${ROW_OF[goal]}/export/steps?goal=${goal}`);
          await expect(h1(page)).toHaveText(words["steps.title"]);
          await expect(page.locator("main .bg-sunken, main #steps-ask").first()).toBeVisible();
          for (const radio of await page.locator("#steps-ask ~ * input[type=radio]").all()) await radio.check();
        } else continue;
        await look(page, name);
      }
      await open("/history");
      await expect(page.locator("main [role=group]")).toHaveCount(routes.history.length);
      await look(page, "history");
      expect(problems).toEqual([]);
      await mock.stop();
    });

mocked("whoever has typed something is asked before the page is left, and nothing of it stays", async ({ page }) => {
  const { fake, mock, problems, open } = await begin(page);
  fake.forms = "forms_new_changed";
  await open("/returns/r_n/export");
  const taxId = page.getByLabel(t("detail.tax_id"));
  await taxId.fill("999-88-4586");
  const traces = () => page.evaluate(() => [location.href, document.title, JSON.stringify(localStorage), JSON.stringify(sessionStorage), JSON.stringify(history.state)].join(" "));
  expect(await traces()).not.toContain("4586");

  // By a link, and by the back button.
  const dialog = page.getByRole("dialog", { name: t("export.leave.title") });
  await page.locator("main").getByRole("link", { name: t("nav.forms"), exact: true }).click();
  await dialog.getByRole("button", { name: t("export.leave.stay") }).click();
  await expect(taxId).toHaveValue("999-88-4586");
  await expect(page).toHaveURL(/\/export$/);
  await page.goBack(); // to this page's own first entry
  await expect(taxId).toHaveValue("999-88-4586");
  await page.goBack();
  await expect(dialog).toBeVisible();
  await expect(page).toHaveURL(/\/export$/);
  await page.keyboard.press("Escape");
  await expect(taxId).toHaveValue("999-88-4586");

  // Once it is in a file, there is nothing to lose.
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: t("export.make.draft") }).click();
  expect((await download).suggestedFilename()).toBe("TaxFill-2025-Form-1040.pdf");
  await expect(page.getByRole("heading", { name: t("export.done.title_draft") })).toBeFocused();
  expect(fake.sent[0]!.personal).toEqual({ people: { taxpayer: { tax_id: "999-88-4586" } } });
  expect(await traces()).not.toContain("4586");
  await page.getByRole("link", { name: t("export.done.steps") }).click();
  await expect(h1(page)).toHaveText(t("steps.title"));
  await page.locator("main").getByRole("link", { name: t("nav.export"), exact: true }).click();
  await expect(taxId).toHaveValue("");

  // Something new: the browser asks before the tab is closed.
  await page.getByLabel(t("detail.city")).fill("Springfield");
  const asks = page.waitForEvent("dialog");
  await page.close({ runBeforeUnload: true });
  const question = await asks;
  expect(question.type()).toBe("beforeunload");
  await question.dismiss();
  await expect(page.getByLabel(t("detail.city"))).toHaveValue("Springfield");
  // And away without it.
  await page.locator("main").getByRole("link", { name: t("nav.forms"), exact: true }).click();
  await dialog.getByRole("button", { name: t("export.leave.go") }).click();
  await expect(page).toHaveURL(/\/forms\?goal=file$/);
  expect(problems).toEqual([]);
  await mock.stop();
});

test("a draft of the real forms has the details in it, and TaxFill keeps none of them", async ({ page, app, problems }) => {
  test.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
  test.setTimeout(180_000);
  const { own } = await readyReturn(page, app);

  await page.evaluate((to) => void (location.hash = to), `${own}/export`);
  await expect(page.locator("#export-make")).toBeVisible({ timeout: 60_000 });
  const fill = (key: MessageKey, value: string) => page.getByLabel(t(key), { exact: true }).fill(value);
  await fill("detail.first", "Quillon A.");
  await fill("detail.last", "Zyzzyva");
  await fill("detail.tax_id", "999-88-4586");
  await fill("detail.street", "77 Quagmire Row");
  await fill("detail.city", "Springfield");
  await page.getByLabel(t("detail.state"), { exact: true }).selectOption("IL");
  await fill("detail.zip", "6270");
  await page.getByRole("checkbox", { name: t("export.hand.will") }).check();
  const make = page.getByRole("button", { name: t("export.make.draft") });
  const refused = async (key: MessageKey) => {
    await make.click();
    await expect(page.getByText(t("export.wrong.title_one"))).toBeVisible({ timeout: 60_000 });
    // The browser writes down the refusal, without what was typed.
    await expect.poll(() => problems.splice(0)).toEqual([expect.stringContaining("status of 422")]);
    await page.getByRole("button", { name: t("export.wrong.go") }).click();
    await expect(page.getByLabel(t(key), { exact: true })).toBeFocused();
  };
  await refused("detail.zip");
  await page.keyboard.press("End");
  await page.keyboard.type("4");
  // Too long for its cell: only the paper itself shows that. A shorter word is all the next click needs.
  await fill("detail.occupation", "Beekeeper and ".repeat(12));
  await refused("detail.occupation");
  await fill("detail.occupation", "Beekeeper");
  const download = page.waitForEvent("download", { timeout: 60_000 });
  await make.click();
  const file = await (await download).path();
  await expect(page.getByRole("heading", { name: t("export.done.title_draft") })).toBeVisible();

  const pages = await readPages(file);
  expect(pages.length).toBeGreaterThanOrEqual(2);
  for (const one of pages) expect(one).toContain("DRAFT - NOT CHECKED - DO NOT FILE");
  for (const text of ["Quillon A.", "Zyzzyva", "77 Quagmire Row", "Springfield", "62704"]) expect(pages[0]).toContain(text);
  expect(pages[1]).toContain("Beekeeper");
  expect(kept(app.workspace)).not.toMatch(/Quagmire|999-?88-?4586|62704|Beekeeper/);
});
