import { expect, test as mocked, type Page } from "@playwright/test";
import { en, type MessageKey } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import routes from "../tests/forms-routes.fixture.json" with { type: "json" };
import { FakeReturn, type Reply } from "../tests/fake-return";
import { watch } from "./engines";
import { look } from "./look";
import { startMock } from "./mock-server";
import { h1, kept, readPages, readyReturn, test } from "./real-server";
import { steps } from "./steps";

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
  await page.locator("main").getByRole("link", { name: t("nav.forms"), exact: true }).click();
  await expect(h1(page)).toHaveText(t("nav.forms"));
  await page.goBack();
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
  await expect(page).toHaveURL(/\/forms$/);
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

for (const [language, words, width] of [["zh", zh, 390], ["en", en, 1280]] as const)
  test(`a file to sign is named out of date wherever it is, until it fits again or there is a new one, ${language}`, async ({ page, app }) => {
    test.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
    test.setTimeout(process.env.CI ? 480_000 : 240_000);
    await page.setViewportSize({ width, height: 900 });
    const { own, send } = await readyReturn(page, app);
    await send("PUT", "/settings", { language });
    await page.reload();
    const { t, box, main, saved, see } = steps(page, words);
    /** The pages of the forms take a few seconds. */
    const to = async (path: string, title: string) => {
      await page.evaluate((hash) => void (location.hash = hash), path);
      await expect(h1(page)).toHaveText(title);
      await expect(main.locator(".animate-pulse")).toHaveCount(0, { timeout: 60_000 });
    };
    /** Every place that is still open, as if the person had looked at each. */
    const lookAtAll = async () => {
      const { goal, revision, cells } = await send("GET", `${own}/forms`);
      const items = Object.entries(cells as Record<string, { line: string; state: string }[]>)
        .flatMap(([sheet, all]) => all.filter(({ state }) => state === "open" || state === "changed").map(({ line }) => ({ sheet, line })));
      if (items.length > 0) await send("PUT", `${own}/forms/checked`, { goal, items, checked: true, revision });
    };
    const make = async () => {
      await main.getByRole("checkbox", { name: t("export.hand.will") }).check();
      const download = page.waitForEvent("download", { timeout: 60_000 });
      await main.getByRole("button", { name: t("export.make.final"), exact: true }).click();
      await download;
      await expect(page.getByRole("heading", { name: t("export.done.title"), exact: true })).toBeFocused();
    };
    // The words without the date, which is that of the computer.
    const part = (key: MessageKey) => t(key).split(/\{date\}/).sort((a, b) => b.length - a.length)[0]!.trim();
    /** What each page says of the last file. `before`: of an older one the history goes on saying it. */
    const said = async (old: boolean, { name, before = false }: { name?: string; before?: boolean } = {}) => {
      for (const [path, title, key] of [
        [own, "kind.new", "return.export.old"], ["/", "home.title", "stage.exported_before"], ["/returns", "returns.title", "stage.exported_before"],
        [`${own}/export`, "nav.export", "export.old.title"], [`${own}/export/steps`, "steps.title", "export.old.title"], ["/history", "nav.history", "past.outdated"],
      ] as const) {
        await to(path, t(title, { year: 2025 }));
        // Something of the last file, so that a page which is not there yet does not count as one that says nothing.
        if (path === own) await expect(main).toContainText(part(old ? "return.export.old" : "return.export.made"), { timeout: 60_000 });
        else if (path.endsWith("/export")) await expect(main.locator("#export-make")).toBeVisible();
        else if (path.endsWith("/steps")) await expect(main.locator("#steps-ask, .bg-sunken").first()).toBeVisible();
        else if (path === "/history") await expect(main).toContainText(t("past.goal.file"));
        else await expect(main).toContainText(part(old ? "stage.exported_before" : "stage.exported_on"));
        const notice = main.getByText(part(key));
        if (path === "/history") await expect(notice).toHaveCount(Number(old) + Number(before));
        else if (old) await expect(notice.first(), path).toBeVisible();
        else await expect(notice, path).toHaveCount(0);
        if (name) await see(`${name} ${path}`);
      }
    };
    const pay = async (amount: string) => {
      const [paper] = (await send("GET", `${own}/documents`)).documents;
      await to(`${own}/documents/${paper.id}`, t("doc.edit_title", { kind: paper.kind }));
      await box("1").fill(amount);
      await page.getByRole("button", { name: t("doc.save"), exact: true }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();
    };
    const digitalAssets = async (answer: MessageKey) => {
      await to(`${own}/paper/taxpayer.digital_assets`, t("paper.title"));
      await page.getByRole("region", { name: t("pq.digital_assets.prompt", { year: 2025 }) }).getByRole("radio", { name: t(answer), exact: true }).check();
      await saved();
    };

    for (const { id, person, state, optional } of (await send("GET", `${own}/paper-questions`)).questions) {
      if (state !== "open" || optional) continue;
      const { revision } = await send("GET", `${own}/paper-questions`);
      await send("PUT", `${own}/paper-answers`, { question: id, person, state: "answered", goal: null, revision, value: false });
    }
    await lookAtAll();
    await to(`${own}/export`, t("nav.export"));
    await make();
    await said(false);

    // An amount, and the same after the new figures were looked at.
    await pay("70,000.00");
    await said(true);
    await lookAtAll();
    await said(true, { name: "out of date" });
    await to(own, t("kind.new", { year: 2025 }));
    await expect(page.getByRole("heading", { level: 2, name: t("return.next.again.title"), exact: true })).toBeVisible();
    await main.getByRole("link", { name: t("return.next.again.action"), exact: true }).first().click();
    await expect(main).toContainText(t("export.old.sent"));
    await make();
    await expect(main).not.toContainText(t("export.old.sent"));
    await said(false, { before: true });

    // A word that only the paper has, and back.
    await digitalAssets("yes");
    await said(true, { before: true });
    await digitalAssets("no");
    await said(false, { before: true });

    // Without the W-2 there are no figures, and so no new file. The paper that was printed is as wrong as before.
    const [paper] = (await send("GET", `${own}/documents`)).documents;
    await send("DELETE", `${own}/documents/${paper.id}`);
    for (const [path, title] of [["/export", "nav.export"], ["/export/steps", "steps.title"]] as const) {
      await to(own + path, t(title));
      await expect(main.getByText(part("export.old.title")), path).toBeVisible();
      await expect(main).toContainText(t("export.old.sent"));
      await expect(main).not.toContainText(t("export.old.again"));
      await see(`without figures ${path}`);
    }

    // The digest it goes by is in this return's folder alone, and goes with it.
    const digests = [...kept(app.workspace).matchAll(/"grounds": "([0-9a-f]{64})"/g)].map(([, digest]) => digest!);
    expect(new Set(digests).size).toBe(2);
    expect(app.wrote()).not.toMatch(new RegExp(digests.join("|")));
    await to("/returns", t("returns.title"));
    await main.getByRole("button", { name: t("returns.delete_label", { title: t("kind.new", { year: 2025 }) }) }).click();
    await page.getByRole("dialog").getByRole("button", { name: t("delete.confirm") }).click();
    await expect(main.getByRole("listitem")).toHaveCount(0);
    expect(kept(`${app.workspace}/..`)).not.toMatch(new RegExp(digests.join("|")));
  });
