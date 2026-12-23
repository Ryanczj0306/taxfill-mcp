import { chmodSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, test, type Page } from "@playwright/test";
import type { Result } from "axe-core";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import { refuse, ROUTES } from "../tests/fake-filed";
import { studentReturn } from "../tests/fake-return";
import { SAMPLE_ROWS, startMock } from "./mock-server";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const PDF = { name: "return.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7 made up") };
const h1 = (page: Page) => page.getByRole("heading", { level: 1 });

const start = async (page: Page, language: "en" | "zh" = "en", scheme: "light" | "dark" = "light") => {
  const fake = studentReturn();
  for (const q of fake.interview().questions) if (q.state === "open") fake.answers.set(`${q.person}.${q.id}`, { state: "unknown", value: null });
  const mock = await startMock({ rows: SAMPLE_ROWS, returns: { r_a: fake }, language });
  const problems: string[] = [];
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("request", (r) => r.url().startsWith(mock.origin) || problems.push(`left this origin: ${r.url()}`));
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
      await open("/returns/r_a", texts["checkup.title"].replace("{year}", "2025"));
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
      for (const story of ["questions_round", "questions_elsewhere", "questions_first_year_choice", "questions_answered", "questions_two_nonresidents",
        "questions_without_w2"] as const) {
        filed.sheet = structuredClone(ROUTES[story]);
        await open("/settings", texts["settings.title"]);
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

test("by keyboard alone: type the lines, save them, and go on to the history", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 700 });
  const { filed, mock, problems, open } = await start(page);
  await open("/returns/r_a/filed/lines", en["filed.typed.title"]);
  const focused = page.locator(":focus");
  const tabTo = async (name: string, role: "radio" | "textbox" | "link") => {
    const target = page.getByRole(role, { name }).first();
    for (let i = 0; i < 60 && !(await target.evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press("Tab");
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
    // The field in use is never under the bar with the Save button.
    const [field, bar] = await Promise.all([focused.boundingBox(), page.locator("[data-save]").boundingBox()]);
    expect(field!.y + field!.height).toBeLessThanOrEqual(bar!.y);
    expect(field!.y).toBeGreaterThanOrEqual(0);
    if (i === 1) {
      // Beside it is the box for a line that is blank on the return.
      await page.keyboard.press("Tab");
      await page.keyboard.press("Space");
      await expect(focused).toBeChecked();
      await page.keyboard.press("Enter");
      await page.keyboard.press("Shift+Tab");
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
  await tabTo("Next: What happened afterwards", "link");
  await page.keyboard.press("Enter");
  await expect(h1(page)).toHaveText(en["history.title"]);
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

test("reading can be cancelled, and the focus never falls out of the page", async ({ page }) => {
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
  await page.keyboard.press("Tab");
  await expect(card("worked_outside_us").locator(":focus")).toHaveCount(1);
  await card("other_items").getByRole("checkbox").last().check();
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
