import { expect, test as mocked, type Page } from "@playwright/test";
import { en, type MessageKey } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import type { FormsView, Item } from "../src/lib/forms";
import routes from "../tests/forms-routes.fixture.json" with { type: "json" };
import { FakeReturn, type Reply } from "../tests/fake-return";
import { watch } from "./engines";
import { look } from "./look";
import { startMock } from "./mock-server";
import { h1, readyReturn, test } from "./real-server";

const answers = routes as unknown as Record<string, FormsView>;
const VIEWS = Object.keys(answers).filter((name) => name.startsWith("forms_"));
const t = (key: MessageKey, params: Record<string, string | number> = {}) => en[key].replace(/\{(\w+)\}/g, (whole, name: string) => String(params[name] ?? whole));
/** One white dot stands for each page. */
const DOT = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg==", "base64");

class Packet extends FakeReturn {
  view = answers.forms_new!;
  override handle(method: string, rest: string, body: unknown): Reply | undefined {
    if (rest === "/forms") return { status: 200, body: this.view };
    if (/^\/forms\/\w+\/\d+$/.test(rest)) return { status: 200, body: DOT as never, type: "image/png" };
    if (rest === "/forms/checked") {
      const next = structuredClone(this.view);
      for (const { sheet, line } of (body as { items: Item[] }).items) {
        for (const cell of next.cells[sheet] ?? []) if (cell.line === line) cell.state = "checked";
        for (const page of next.statements) if (page.code === sheet) page.state = "checked";
      }
      next.progress.checked += (body as { items: Item[] }).items.length;
      return { status: 200, body: (this.view = next) };
    }
    return super.handle(method, rest, body);
  }
}
const ROWS = [["r_file", "default", "new"], ["r_compare", "checkup-1", "checkup"], ["r_amend", "amend-1", "amend"]].map(([id, return_id, kind]) => ({
  id: id!, year: 2025, return_id: return_id!, kind: kind!, stage: "documents", documents: 1, updated: null,
}));
const begin = async (page: Page, language: "en" | "zh" = "en") => {
  const fake = new Packet(2025);
  const mock = await startMock({ rows: ROWS, returns: { r_file: fake, r_compare: fake, r_amend: fake }, language });
  const problems = watch(page, (url) => url.startsWith(mock.origin));
  await page.goto(mock.launch);
  await expect(h1(page)).toBeVisible();
  /** By way of another page, so that the new answer is fetched. */
  const open = async (name: string, at = "") => {
    fake.view = structuredClone(answers[name]!);
    await page.evaluate(() => void (location.hash = "/settings"));
    await expect(h1(page)).toHaveText((language === "zh" ? zh : en)["settings.title"]);
    await page.evaluate((to) => void (location.hash = to), `/returns/r_${fake.view.goal}/forms${at && `/${at}`}`);
  };
  return { fake, mock, problems, open };
};
const drawn = (page: Page) => expect(page.locator('[data-paper][data-shown="true"]')).toBeVisible({ timeout: 30_000 });
const move = (page: Page, at: string) => page.evaluate((to) => void (location.hash = location.hash.replace(/(\/forms)[^?]*/, `$1/${to}`)), at);
/** The button that confirms and goes on. */
const next = (page: Page) => page.locator("main button.min-w-40");

for (const [language, words] of [["en", en], ["zh", zh]] as const)
  for (const [width, scheme] of [[390, "dark"], [1024, "light"], [1280, "dark"]] as const)
    mocked(`every kind of place fits ${width} px, ${scheme}, ${language}, and passes axe`, async ({ page }) => {
      mocked.setTimeout(180_000);
      await page.setViewportSize({ width, height: 800 });
      await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
      const { mock, problems, open } = await begin(page, language);
      for (const name of VIEWS) {
        const view = answers[name]!;
        await open(name);
        await expect(h1(page)).toHaveText(words["nav.forms"]);
        await expect(page.locator("main h2").first()).toBeVisible();
        await look(page, name);
        const seen = new Set<string>();
        const places = [
          ...view.sheets.flatMap(({ key }) => [
            { at: key, kind: "sheet" },
            { at: `${key}.words`, kind: `words ${key}` },
            ...view.cells[key]!.map((cell) => ({ at: `${key}.${cell.line}`, kind: `${cell.kind} ${cell.state} ${cell.source.kind}` })),
            ...(view.blanks[key] ?? []).map((blank) => ({ at: `${key}.${blank.line}`, kind: blank.why })),
          ]),
          ...view.statements.map(({ code }) => ({ at: `${code}.text`, kind: "page of ours" })),
        ].filter(({ kind }) => !seen.has(kind) && seen.add(kind));
        for (const { at } of places) {
          await move(page, at);
          await expect(h1(page)).toBeFocused();
          await look(page, `${name} ${at}`);
        }
      }
      expect(problems).toEqual([]);
      await mock.stop();
    });

for (const width of [390, 1280])
  mocked(`from the first item to the last, the button stays where it is, ${width} px`, async ({ page }) => {
    mocked.setTimeout(120_000);
    await page.setViewportSize({ width, height: 800 });
    const { fake, mock, problems, open } = await begin(page);
    await open("forms_nonresident");
    await page.getByRole("link", { name: t("forms.start") }).click();
    const places = new Set<string>();
    for (let n = 0; n < 40 && !page.url().endsWith("/forms"); n++) {
      const before = page.url();
      const box = (await next(page).boundingBox())!;
      places.add([box.x, box.y].map(Math.round).join());
      await page.waitForTimeout(350);
      await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
      await expect.poll(() => page.url()).not.toBe(before);
    }
    expect([...places]).toHaveLength(1);
    expect(fake.view.progress.checked).toBe(fake.view.progress.items);
    await expect(page.getByRole("heading", { name: t("forms.done.open", { count: fake.view.questions_open }) })).toBeVisible();
    expect(problems).toEqual([]);
    await mock.stop();
  });

/** All of it on the screen, and inside every box that scrolls round it. */
const inView = (page: Page, selector: string) =>
  page.evaluate((selector) => {
    const box = document.querySelector(selector)?.getBoundingClientRect();
    if (!box || box.height === 0) return false;
    let [top, bottom] = [0, window.innerHeight];
    for (let on = document.querySelector(selector)!.parentElement; on; on = on.parentElement)
      if (/auto|scroll/.test(getComputedStyle(on).overflowY) && on !== document.body && on !== document.documentElement) {
        const { top: from, bottom: to } = on.getBoundingClientRect();
        [top, bottom] = [Math.max(top, from), Math.min(bottom, to)];
      }
    return box.top >= top - 1 && box.bottom <= bottom + 1;
  }, selector);

// A phone, a phone held sideways, a window at 200%, and a desk.
for (const [width, height] of [[390, 844], [740, 360], [640, 400], [1280, 800]] as const)
  mocked(`the frame and the name of the chosen place are both in view, ${width} x ${height}`, async ({ page }) => {
    mocked.setTimeout(120_000);
    await page.setViewportSize({ width, height });
    await page.emulateMedia({ reducedMotion: "reduce" });
    const { mock, problems, open } = await begin(page);
    await open("forms_nonresident");
    await expect(page.getByRole("link", { name: t("forms.start") })).toBeVisible();
    const { cells } = answers.forms_nonresident!;
    const places = Object.entries(cells).flatMap(([sheet, all]) => all.filter(({ kind, rects }) => rects.length > 0 && kind !== "amount").map(({ line }) => [sheet, line] as const));
    expect(places.length).toBeGreaterThan(15);
    for (const [sheet, line] of places) {
      await move(page, `${sheet}.${line}`);
      await expect(h1(page)).toBeFocused();
      const name = width < 1280 ? "main h1" : `[data-line="${line}"] h3`;
      const frame = `[data-place="${sheet}.${line}"][data-chosen]`;
      await expect.poll(async () => [await inView(page, name), await inView(page, frame)], { message: `${sheet}.${line}` }).toEqual([true, true]);
    }
    expect(problems).toEqual([]);
    await mock.stop();
  });

/** Ink of the filled-in values on the page that is shown: how much, how much of it outside every place, places without any. */
const ink = (page: Page) =>
  page.evaluate(() => {
    const canvas = document.querySelector<HTMLCanvasElement>("[data-paper] canvas")!;
    const paper = canvas.getBoundingClientRect();
    const { width, height } = canvas;
    // Read from a copy: Chromium warns about a canvas that is read twice.
    const copy = new OffscreenCanvas(width, height).getContext("2d", { willReadFrequently: true })!;
    copy.drawImage(canvas, 0, 0);
    const dots = copy.getImageData(0, 0, width, height).data;
    const blue = (at: number) => dots[4 * at + 2]! > 90 && dots[4 * at + 2]! - dots[4 * at]! > 60 && dots[4 * at + 2]! - dots[4 * at + 1]! > 60;
    const inside = new Uint8Array(width * height);
    const empty: string[] = [];
    for (const place of document.querySelectorAll<HTMLElement>("[data-place]")) {
      const box = place.getBoundingClientRect();
      const [x0, x1] = [box.left, box.right].map((x) => Math.round(((x - paper.left) / paper.width) * width)) as [number, number];
      const [y0, y1] = [box.top, box.bottom].map((y) => Math.round(((y - paper.top) / paper.height) * height)) as [number, number];
      let found = 0;
      for (let y = y0 - 1; y <= y1; y++) for (let x = x0 - 1; x <= x1; x++) {
        inside[y * width + x] = 1;
        found += Number(blue(y * width + x));
      }
      if (!found) empty.push(place.dataset.place!);
    }
    let [all, outside] = [0, 0];
    for (let at = 0; at < width * height; at++) if (blue(at)) {
      all++;
      outside += 1 - inside[at]!;
    }
    return { all, outside, empty };
  });

test("a real return is checked by the keys, corrected, and asked again only where it changed", async ({ page, app }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1280, height: 800 });
  const { own, send } = await readyReturn(page, app);

  const forms = `${own}/forms`;
  const to = (at = "") => page.evaluate((path) => void (location.hash = path), forms + (at && `/${at}`));
  await to("f1040.1a");
  // The places are where the ink is, on both pages.
  for (const [at, sheet] of [["f1040.1a", "f1040 1"], ["f1040.25a", "f1040 2"]] as const) {
    await to(at);
    await expect(page.locator(`[data-paper="${sheet}"][data-shown="true"]`)).toBeVisible({ timeout: 60_000 });
    const { all, outside } = await ink(page);
    expect(all).toBeGreaterThan(200);
    expect(outside).toBe(0);
    await look(page, at);
  }

  // Every item with Enter alone.
  await to();
  await page.getByRole("link", { name: t("forms.start") }).focus();
  await page.keyboard.press("Enter");
  for (let n = 0; n < 30 && !page.url().endsWith(forms); n++) {
    const before = page.url();
    await expect(h1(page)).toBeFocused();
    await page.waitForTimeout(350);
    await page.keyboard.press("Enter");
    await expect.poll(() => page.url()).not.toBe(before);
  }
  await expect(page.getByRole("heading", { name: t("forms.done.title") })).toBeVisible();

  // Box 2 was read wrongly: from the line to the document and back to the line.
  await to("f1040.25a");
  await page.getByRole("button", { name: t("forms.not_right") }).click();
  const place = page.locator("main .border-accent.bg-accent-soft").getByRole("link", { name: /Example Systems/ });
  await place.click();
  const box = page.getByRole("textbox", { name: /^Box 2 / });
  await box.fill("6900");
  await page.getByRole("button", { name: t("doc.save"), exact: true }).click();
  await expect.poll(async () => (await send("GET", `${own}/documents`)).documents[0].boxes["2"]).toMatch(/^6900/);
  await to();
  await expect(page).toHaveURL(/f1040\.25a$/);
  // It had been confirmed: what changed is said once.
  await expect(page.getByText(t("forms.changed.title"))).toBeVisible();
  await expect(page.getByRole("definition").filter({ hasText: /^\$6,[89]00$/ })).toHaveText(["$6,800", "$6,900", "$6,900"]);
  await expect(page.getByText(t("forms.back.title"))).toHaveCount(0);
  await drawn(page);
  await look(page, "changed");
  // Nothing but that line is asked again.
  await expect(page.locator("main")).toContainText(t("forms.progress", { done: 4, total: 5 }));
  await page.waitForTimeout(350);
  await next(page).click();
  await expect(page.getByRole("heading", { name: t("forms.done.title") })).toBeVisible();
});
