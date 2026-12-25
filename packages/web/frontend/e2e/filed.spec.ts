import { chmodSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, test, type Page } from "@playwright/test";
import type { Result } from "axe-core";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import { refuse, ROUTES } from "../tests/fake-filed";
import { studentReturn } from "../tests/fake-return";
import { tabKey, watch } from "./engines";
import { SAMPLE_ROWS, startMock } from "./mock-server";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const PDF = { name: "return.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7 made up") };
const h1 = (page: Page) => page.getByRole("heading", { level: 1 });

const start = async (page: Page, language: "en" | "zh" = "en", scheme: "light" | "dark" = "light") => {
  const fake = studentReturn();
  for (const q of fake.interview().questions) if (q.state === "open") fake.answers.set(`${q.person}.${q.id}`, { state: "unknown", value: null });
  const mock = await startMock({ rows: SAMPLE_ROWS, returns: { r_a: fake }, language });
  const problems = watch(page, (url) => url.startsWith(mock.origin));
  await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
  await page.goto(mock.launch);
  await expect(h1(page)).toBeVisible();
  const open = async (path: string, title: string) => {
    await page.evaluate((to) => void (location.hash = to), path);
    await expect(h1(page)).toHaveText(title);
    await expect(page.locator("main .animate-pulse")).toHaveCount(0);
  };
  return { filed: fake.checkup, mock, problems, open };
};
const look = async (page: Page, name: string) => {
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(wide, `${name} is wider than the window`).toBeLessThanOrEqual(0);
  await page.evaluate(AXE);
  const found = await page.evaluate(
    async () => (await (window as unknown as { axe: { run: () => Promise<{ violations: Result[] }> } }).axe.run()).violations,
  );
  expect(found.map((v) => `${name} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
  const dir = process.env.TAXFILL_SHOTS;
  if (dir) await page.screenshot({ path: `${dir}/${name}.png`, fullPage: true });
};

for (const [language, texts] of [["en", en], ["zh", zh]] as const)
  for (const [width, scheme] of [[360, "dark"], [1280, "light"]] as const)
    test(`each page fits ${width} px, ${scheme}, ${language}, and passes axe`, async ({ page }) => {
      test.setTimeout(90_000);
      await page.setViewportSize({ width, height: 780 });
      const { filed, mock, problems, open } = await start(page, language, scheme);
      const at = (name: string) => look(page, `${name}-${language}-${width}`);
      await open("/returns/r_a", texts["kind.checkup"].replace("{year}", "2025"));
      await at("overview");
      await open("/returns/r_a/filed", texts["checkup.part.filed"]);
      await at("filed-empty");
      await open("/returns/r_a/filed/lines", texts["filed.typed.title"]);
      await page.getByRole("radio", { name: texts["form.f1040nr"] }).check();
      await page.getByRole("button", { name: texts["filed.schedules.add"] }).click();
      await at("lines-typed");
      await page.getByRole("button", { name: texts["doc.discard"] }).click();
      await open("/returns/r_a/filed", texts["checkup.part.filed"]);
      await page.getByTestId("pdf").setInputFiles(PDF);
      await expect(h1(page)).toHaveText(texts["filed.lines.title"]);
      await at("lines-read");
      filed.change({ filed: ROUTES.filed.filed });
      await page.getByRole("button", { name: texts["filed.save"] }).click();
      await expect(page.getByText(texts["filed.conflict.title"])).toBeVisible();
      await page.getByRole("button", { name: texts["filed.lines.read_blank_show"] }).click();
      await at("lines-conflict");
      await open("/returns/r_a/filed/history", texts["history.title"]);
      for (const key of ["history.paid", "history.irs_changed"] as const)
        await page.getByRole("radiogroup", { name: texts[key] }).getByRole("radio").first().check();
      await page.getByRole("button", { name: texts["history.adjusted.columns"] }).click();
      await page.getByRole("textbox", { name: texts["history.refund"] }).fill("12");
      await at("history");
      for (const story of ["questions_round", "questions_elsewhere", "questions_first_year_choice", "questions_answered", "questions_filing_status",
        "questions_without_w2"] as const) {
        filed.sheet = structuredClone(ROUTES[story]);
        await open("/settings", texts["settings.title"]);
        await page.reload(); // or the page shows the sheet of the story before until this one is there
        await open("/returns/r_a/questions", texts["checkup.part.questions"]);
        // The answers given before stand folded, with headings of their own.
        const earlier = page.locator("main details > summary", { has: page.getByRole("heading", { level: 2 }) });
        if (story === "questions_answered") await expect(earlier).toHaveCount(1);
        if (await earlier.count()) await earlier.click();
        await at(story);
      }
      // The change in another window, which the browser writes down as a failed request.
      expect(problems).toEqual(["Failed to load resource: the server responded with a status of 409 (Conflict)"]);
      await mock.stop();
    });

test("by keyboard alone: type the lines, save them, and go on to the history", async ({ page, browserName }) => {
  const TAB = tabKey(browserName);
  await page.setViewportSize({ width: 1280, height: 700 });
  const { filed, mock, problems, open } = await start(page);
  await open("/returns/r_a/filed/lines", en["filed.typed.title"]);
  const focused = page.locator(":focus");
  /** What has the focus is never under the bar with the Save button. False once it is in the bar. */
  const clearOfBar = async () => {
    // Not by ":focus": Chromium does not say it of a date field while its calendar button has the focus.
    const at = await page.evaluate(() => {
      const [here, bar] = [document.activeElement!, document.querySelector("[data-save-bar]")!];
      const { top, bottom } = here.getBoundingClientRect();
      return { inside: bar.contains(here), top, bottom, bar: bar.getBoundingClientRect().top, what: here.outerHTML.slice(0, 200) };
    });
    if (at.inside) return false;
    expect(at.bottom, at.what).toBeLessThanOrEqual(at.bar);
    expect(at.top, at.what).toBeGreaterThanOrEqual(0);
    return true;
  };
  const tabTo = async (name: string, role: "radio" | "textbox") => {
    const target = page.getByRole(role, { name }).first();
    for (let i = 0; i < 60 && !(await target.evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press(TAB);
    await expect(target).toBeFocused();
  };
  await tabTo(en["form.f1040"], "radio");
  await page.keyboard.press("Space");
  await tabTo(en["q.filing_status.option.single"], "radio");
  await page.keyboard.press("Space");
  await tabTo("Line 1a", "textbox");
  const amounts = page.locator("[data-col=amount]");
  for (let i = 0; i < (await amounts.count()); i++) {
    await expect(amounts.nth(i)).toBeFocused();
    expect(await clearOfBar()).toBe(true);
    if (i === 1) {
      // Beside it is the box for a line that is blank on the return.
      await page.keyboard.press(TAB);
      await page.keyboard.press("Space");
      await expect(focused).toBeChecked();
      await page.keyboard.press("Enter");
      await page.keyboard.press(`Shift+${TAB}`);
    } else {
      await page.keyboard.type(String(100 + i));
      await page.keyboard.press("Enter");
    }
  }
  await expect(page.getByRole("button", { name: en["filed.save"] })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("main p.font-semibold", { hasText: en["filed.saved"] })).toBeVisible();
  const lines = Object.values(filed.filed!.lines.f1040!);
  expect(lines).toHaveLength(await amounts.count());
  expect(lines.filter((line) => line.state === "blank")).toHaveLength(1);
  // The way on has the focus already.
  await expect(page.getByRole("link", { name: "Next: What happened afterwards" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(h1(page)).toHaveText(en["history.title"]);
  // Fields, choices and buttons alike, down to the bar itself. A date field is three places, on Linux in WebKit only one.
  await page.getByRole("radiogroup", { name: en["history.irs_changed"] }).getByRole("radio", { name: en["yes"] }).check();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.getByLabel(en["history.filed_on"]).focus();
  let places = 0;
  for (; places < 80 && (await clearOfBar()); places++) await page.keyboard.press(TAB);
  expect(places).toBeGreaterThan(9);
  await expect(page.getByRole("button", { name: en["history.save"] })).toBeFocused();
  expect(problems).toEqual([]);
  await mock.stop();
});

test("a PDF that needs a blank form asks before the download", async ({ page }) => {
  const { filed, mock, open } = await start(page);
  filed.imports = [refuse(422, "blank_needed", { forms: ["f1040"], reason: "blank_needed" })];
  const asked: string[] = [];
  page.on("request", (r) => asked.push(new URL(r.url()).pathname));
  await open("/returns/r_a/filed", en["checkup.part.filed"]);
  await page.getByTestId("pdf").setInputFiles(PDF);
  await expect(page.getByText(en["filed.blanks.title"])).toBeVisible();
  expect(asked).not.toContain("/api/blanks");
  await page.getByRole("button", { name: en["filed.blanks.action"] }).click();
  await expect(h1(page)).toHaveText(en["filed.lines.title"]);
  expect(asked).toContain("/api/blanks");
  await mock.stop();
});

test("a PDF this browser may not open says so, and one that is gone after the choice is read all the same", async ({ page }, info) => {
  test.skip(process.getuid?.() === 0, "root may open every file");
  const { filed, mock, open } = await start(page);
  const at = info.outputPath("return.pdf");
  writeFileSync(at, PDF.buffer);
  chmodSync(at, 0o000);
  await open("/returns/r_a/filed", en["checkup.part.filed"]);
  await page.getByTestId("pdf").setInputFiles(at);
  await expect(page.getByRole("alert")).toContainText(en["read.file_missing"]);
  await expect(h1(page)).toHaveText(en["checkup.part.filed"]);

  chmodSync(at, 0o600);
  filed.imports = [refuse(422, "blank_needed", { forms: ["f1040"], reason: "blank_needed" })];
  await page.getByTestId("pdf").setInputFiles(at);
  await expect(page.getByText(en["filed.blanks.title"])).toBeVisible();
  rmSync(at);
  await page.getByRole("button", { name: en["filed.blanks.action"] }).click();
  await expect(h1(page)).toHaveText(en["filed.lines.title"]);
  await mock.stop();
});

test("a request the browser could not send does not end the page while the program runs", async ({ page }) => {
  const { mock, open } = await start(page);
  await open("/returns/r_a/filed/history", en["history.title"]);
  await page.getByRole("radio", { name: en["yes"] }).first().check();
  await page.route("**/filed/history", (route) => route.abort("accessdenied"));
  await page.getByRole("button", { name: en["history.save"] }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(h1(page)).toHaveText(en["history.title"]);
  await page.unroute("**/filed/history");
  await page.getByRole("button", { name: en["history.save"] }).click();
  await expect(page.locator("main p.font-semibold", { hasText: en["history.saved"] })).toBeVisible();
  await mock.stop();
});

test("what comes of a save is in the window, with the focus on it, however long the form is", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 640 });
  const { filed, mock, open } = await start(page);
  const said = async (text: string) => {
    const message = page.locator(":focus").getByRole("alert");
    await expect(message).toContainText(text);
    await expect(message).toBeInViewport();
  };
  const saved = async (text: string, next: string) => {
    const way = page.getByRole("link", { name: next });
    await expect(way).toBeFocused();
    await expect(way).toBeInViewport();
    await expect(page.locator("[data-save-bar]").getByText(text)).toBeInViewport();
  };
  await open("/returns/r_a/filed/lines", en["filed.typed.title"]);
  await page.getByRole("radio", { name: en["form.f1040"] }).check();
  await page.getByRole("radio", { name: en["q.filing_status.option.single"] }).check();
  const [last, saveLines] = [page.locator("[data-col=amount]").last(), page.getByRole("button", { name: en["filed.save"] })];
  await last.fill("some");
  await saveLines.click();
  await said(en["doc.fix.title"]);
  await last.fill("5");
  filed.next = refuse(503, "workspace_busy");
  await saveLines.click();
  await said(en["filed.save_failed"]);
  await last.focus();
  await saveLines.click();
  await saved(en["filed.saved"], "Next: What happened afterwards");

  await open("/returns/r_a/filed/history", en["history.title"]);
  await page.getByRole("radiogroup", { name: en["history.amended_before"] }).getByRole("radio", { name: en["no"], exact: true }).check();
  filed.next = refuse(503, "workspace_busy");
  await page.getByRole("button", { name: en["history.save"] }).click();
  await said(en["history.save_failed"]);
  await page.getByRole("button", { name: en["history.save"] }).click();
  await saved(en["history.saved"], "Next: ");

  await open("/returns/r_a/documents/new/W-2", "New W-2");
  await page.getByRole("radio", { name: en["doc.owner.taxpayer"] }).check();
  await page.getByRole("textbox", { name: /^Box 20 / }).fill("999-88-4586");
  await page.getByRole("button", { name: en["doc.save"] }).click();
  await said(en["doc.fix.title"]);

  await open("/returns/r_a/filed", en["checkup.part.filed"]);
  filed.imports = [refuse(422, "pdf_encrypted", { reason: "encrypted" })];
  await page.getByTestId("pdf").setInputFiles(PDF);
  await said(en["filed.import.failed"]);
  await mock.stop();
});

test("typing goes on through a pause, in a new answer and in an emptied one", async ({ page }) => {
  const { filed, mock, problems, open } = await start(page);
  const wages = {
    id: "nonresident_period_wages", person: "taxpayer", control: "money", options: [], state: "open", value: null, needed: true, optional: false, documents: [],
  } as const;
  filed.sheet = { revision: "", elsewhere: [], problems: [], questions: [{ ...wages, options: [], documents: [] }] };
  await open("/returns/r_a/questions", en["checkup.part.questions"]);
  const field = page.getByRole("region", { name: en["q.nonresident_period_wages.prompt"].replace("{year}", "2025") }).getByRole("textbox");
  const value = () => filed.sheet.questions[0]!.value;
  await field.click();
  await page.keyboard.type("15");
  await expect.poll(value).toBe("15.00");
  await expect(page.getByText(en["interview.save.saved"])).toBeVisible();
  await page.keyboard.type("000");
  await expect.poll(value).toBe("15000.00");
  await expect(field).toBeFocused();
  await expect(field).toHaveValue("15000");
  await field.blur();
  await expect(field).toHaveValue("15,000.00");

  // Opened again another day: the earlier answer is folded, and somebody corrects it with a look at the paper.
  await open("/settings", en["settings.title"]);
  await open("/returns/r_a/questions", en["checkup.part.questions"]);
  await page.getByText(en["questions.before_one"]).click();
  await field.click();
  await field.selectText();
  await page.keyboard.press("Backspace");
  await page.waitForTimeout(1200); // longer than the page waits before it saves
  await expect(field).toBeFocused();
  expect(value()).toBe("15000.00");
  await page.keyboard.type("30000");
  await expect.poll(value).toBe("30000.00");
  await expect(field).toHaveValue("30000");
  expect(problems).toEqual([]);
  await mock.stop();
});

test("a date typed halfway is no date, and can be thrown away", async ({ page, browserName }) => {
  test.skip(browserName === "webkit" && process.platform === "linux", "its date field is picked, not typed: there is no half");
  const { filed, mock, problems, open } = await start(page);
  await open("/returns/r_a/filed/history", en["history.title"]);
  const day = page.getByLabel(en["history.filed_on"]);
  const half = () => day.evaluate((field: HTMLInputElement) => field.validity.badInput);
  const [save, bar] = [page.getByRole("button", { name: en["history.save"] }), page.locator("[data-save-bar]")];
  await day.focus();
  await page.keyboard.type("04");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.type("10");
  await expect(bar).toContainText(en["doc.unsaved"]);
  await save.click();
  await expect(page.getByText(en["history.problem.date"])).toBeVisible();
  await expect(day).toBeFocused();
  expect(filed.history.filed_on).toBeNull();
  // Chromium marks its parts, WebKit the whole: either way nothing of it is left on the page.
  await page.getByRole("button", { name: en["doc.discard"] }).click();
  await expect(bar).not.toContainText(en["doc.unsaved"]);
  expect(await half()).toBe(false);
  await day.fill("2026-04-10");
  await save.click();
  await expect(bar).toContainText(en["history.saved"]);
  expect(filed.history.filed_on).toBe("2026-04-10");
  expect(problems).toEqual([]);
  await mock.stop();
});

test("reading can be cancelled, and the focus never falls out of the page", async ({ page, browserName }) => {
  await page.setViewportSize({ width: 360, height: 780 });
  const { filed, mock, problems, open } = await start(page);
  const focused = page.locator(":focus");
  await page.route("**/filed/import", () => undefined); // no answer, as while a long PDF is read
  await open("/returns/r_a/filed", en["checkup.part.filed"]);
  const choose = page.getByRole("button", { name: en["filed.import.action"] });
  await page.getByTestId("pdf").setInputFiles(PDF);
  await expect(focused).toHaveText(en["common.cancel"]);
  await page.keyboard.press("Enter");
  await expect(choose).toBeFocused();
  await expect(choose).toBeEnabled();
  await page.unroute("**/filed/import");

  filed.change({ filed: ROUTES.filed.filed });
  await open("/settings", en["settings.title"]);
  await open("/returns/r_a/filed", en["checkup.part.filed"]);
  await expect(page.getByRole("link", { name: en["filed.lines.go"], exact: true })).toBeVisible();
  await page.getByTestId("pdf").setInputFiles(PDF);
  await expect(page.getByRole("dialog", { name: en["filed.replace.title"] })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(choose).toBeFocused();

  // The questions: each of these takes away the button that was pressed.
  await open("/returns/r_a/questions", en["checkup.part.questions"]);
  const card = (id: "worked_outside_us" | "other_items") =>
    page.getByRole("region", { name: en[`q.${id}.prompt`].replace("{year}", "2025") });
  await card("worked_outside_us").getByRole("button", { name: en["interview.dont_know"] }).press("Enter");
  await expect(card("worked_outside_us")).toBeFocused();
  await card("worked_outside_us").getByRole("button", { name: en["interview.answer_now"] }).press("Enter");
  await expect(card("worked_outside_us")).toBeFocused();
  await expect(card("worked_outside_us").getByRole("radio").first()).toBeVisible();
  await page.keyboard.press(tabKey(browserName));
  await expect(card("worked_outside_us").locator(":focus")).toHaveCount(1);
  await card("other_items").getByRole("checkbox", { name: en["q.other_items.none"] }).check();
  await card("other_items").getByRole("button", { name: en["questions.save_list"] }).press("Enter");
  await expect(card("other_items")).toBeFocused();
  expect(problems).toEqual([]);
  await mock.stop();
});

test("when the program is gone the page says so", async ({ page }) => {
  const { mock, open } = await start(page);
  await open("/returns/r_a/filed/history", en["history.title"]);
  await page.getByRole("radio", { name: en["yes"] }).first().check();
  await mock.stop();
  await page.getByRole("button", { name: en["history.save"] }).click();
  await expect(page.getByText(en["start.stopped.title"])).toBeVisible();
});

test("the warning before closing the tab comes only with something unsaved", async ({ page }) => {
  const { mock, open } = await start(page);
  await open("/returns/r_a/filed/lines", en["filed.typed.title"]);
  const asks = () => page.evaluate(() => !window.dispatchEvent(new Event("beforeunload", { cancelable: true })));
  expect(await asks()).toBe(false);
  await page.getByRole("radio", { name: en["form.f1040"] }).check();
  expect(await asks()).toBe(true);
  await page.getByRole("button", { name: en["doc.discard"] }).click();
  await expect.poll(asks).toBe(false);
  await mock.stop();
});
