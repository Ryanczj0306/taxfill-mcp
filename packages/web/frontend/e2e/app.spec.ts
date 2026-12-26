import { expect, test as base, type Page } from "@playwright/test";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import { studentReturn } from "../tests/fake-return";
import { tabKey, watch } from "./engines";
import { SAMPLE_ROWS, startMock } from "./mock-server";

type Mock = Awaited<ReturnType<typeof startMock>>;
type Fixtures = { saved: boolean; mock: Mock; problems: string[] };

// Every test fails on a console error, a CSP refusal, an uncaught exception, or a request to anywhere else.
const test = base.extend<Fixtures>({
  saved: [false, { option: true }],
  mock: async ({ saved }, use) => {
    const mock = await startMock(saved ? { rows: SAMPLE_ROWS, returns: { r_a: studentReturn() } } : {});
    await use(mock);
    await mock.stop();
  },
  problems: [
    async ({ page, mock }, use) => {
      const problems = watch(page, (url) => url.startsWith(mock.origin));
      await use(problems);
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

const STEPS = ["status", "presence", "household", "states", "documents", "earlier", "result"];
const PAGES = ["/", "/returns", "/returns/r_a", "/returns/r_b", "/documents", "/identity", "/calculation", "/history",
  "/settings", ...STEPS.map((step) => `/returns/r_a/identity/${step}`), "/returns/r_b/identity/status",
  "/returns/r_a/filed", "/returns/r_a/filed/lines", "/returns/r_a/filed/history", "/returns/r_a/questions",
  "/returns/r_a/documents", "/returns/r_a/documents/new", "/returns/r_a/documents/new/W-2", "/returns/r_a/documents/new/1099-B",
  "/returns/r_a/documents/new/1095-C", "/returns/r_a/documents/new/K-1%20(1041)", "/returns/r_a/documents/d_11", "/returns/r_b/documents",
  "/practice/1", "/practice/2", "/practice/3", "/practice/4", "/nowhere"];
const h1 = (page: Page) => page.getByRole("heading", { level: 1 });
const goto = async (page: Page, path: string) => {
  await page.evaluate((p) => void (location.hash = p), path);
  await expect(h1(page)).toBeVisible();
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
  await expect(page.locator("main .animate-pulse")).toHaveCount(0);
};

test("the token leaves the address bar, and a reload keeps the session", async ({ page, mock }) => {
  await page.goto(mock.launch);
  await expect(h1(page)).toHaveText(en["home.title"]);
  expect(page.url()).toBe(`${mock.origin}/#/`);
  await page.reload();
  await expect(h1(page)).toHaveText(en["home.title"]);
});

test("a press just after the page got shorter goes to what the person sees there", async ({ page, mock }) => {
  await page.goto(mock.launch);
  await expect(h1(page)).toHaveText(en["home.title"]);
  // At the end of the page: a button that stays in its place while something above it goes, as after an answer is saved.
  await page.evaluate(async () => {
    const main = document.querySelector("main")!;
    const put = (id: string, tag: string, height: number, where: "prepend" | "append") => {
      const made = Object.assign(document.createElement(tag), { id, textContent: id });
      Object.assign(made.style, { display: "block", height: `${height}px` });
      main[where](made);
    };
    put("goes", "div", 200, "prepend");
    put("tall", "div", 3000, "prepend");
    put("pressed", "button", 100, "append");
    window.scrollTo(0, 1e6);
    await new Promise((done) => requestAnimationFrame(() => setTimeout(done, 50)));
  });
  const { x, y, height } = (await page.locator("#pressed").boundingBox())!;
  await page.mouse.move(x + 20, y + height - 5);
  const pressed = page.evaluate(() => new Promise((done) => addEventListener("mousedown", ({ target }) => done((target as Element).id), { capture: true, once: true })));
  await Promise.all([
    // The press comes while the page is busy with the change, so before the next picture.
    page.evaluate(() => {
      for (const end = performance.now() + 100; performance.now() < end; );
      document.getElementById("goes")!.remove();
    }),
    page.mouse.down(),
  ]);
  expect(await pressed).toBe("pressed");
  expect((await page.locator("#pressed").boundingBox())!.y).toBeCloseTo(y, 0);
});

test.describe("with saved returns", () => {
  test.use({ saved: true });
  for (const width of [360, 768, 1280]) {
    test(`no page is wider than ${width} px, in either language`, async ({ page, mock }) => {
      await page.setViewportSize({ width, height: 800 });
      await page.goto(mock.launch);
      for (const language of ["中文", "English"]) {
        await page.getByRole("button", { name: language, exact: true }).click();
        for (const path of PAGES) {
          await goto(page, path);
          if (path === "/practice/3") {
            await page.getByRole("button", { name: /18/ }).click();
            await page.getByRole("button", { name: /15/ }).first().click();
          }
          const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
          expect(wide, `${language} ${path}`).toBeLessThanOrEqual(0);
        }
      }
    });
  }
});

test("by keyboard alone: create a return, then delete it", async ({ page, mock, browserName }) => {
  await page.goto(mock.launch);
  await expect(h1(page)).toBeVisible();
  const press = async (name: string | RegExp, role: "button" | "link" = "button") => {
    const target = page.getByRole(role, { name });
    for (let i = 0; i < 40 && !(await target.evaluate((el) => el === document.activeElement)); i++)
      await page.keyboard.press(tabKey(browserName));
    await expect(target).toBeFocused();
    await expect(target).not.toHaveCSS("outline-style", "none");
    await page.keyboard.press("Enter");
  };
  await expect(page.getByRole("button", { name: "Start: 2026 return" })).toBeEnabled();
  await press("Start: 2026 return");
  await expect(h1(page)).toHaveText("2026 return");
  await expect(h1(page)).toBeFocused();
  await press("Delete");
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByRole("button", { name: "Cancel" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(page.getByRole("button", { name: "Delete" })).toBeFocused();
  await page.keyboard.press("Enter");
  await press("Delete permanently");
  await expect(h1(page)).toHaveText(en["returns.title"]);
  await expect(page.getByText(en["returns.empty.title"])).toBeVisible();
  await expect(h1(page)).toBeFocused();
});

test("the create dialog opens on the kind that is chosen", async ({ page, mock }) => {
  await page.goto(mock.launch);
  await page.getByRole("button", { name: en["home.choose_year"] }).click();
  const amend = page.getByRole("radio", { name: new RegExp(en["create.kind.amend"]) });
  await expect(amend).toBeFocused();
  await page.keyboard.press("Space");
  await expect(amend).toBeChecked();
});

test("the phone menu opens, closes on Escape and moves to the page picked", async ({ page, mock }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto(mock.launch);
  const open = page.getByRole("button", { name: en["nav.open"] });
  await open.click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(open).toBeFocused();
  await open.click();
  await page.getByRole("dialog").getByRole("link", { name: en["nav.settings"] }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(h1(page)).toHaveText(en["settings.title"]);
  await expect(h1(page)).toBeFocused();
});

test("the theme and the language survive a reload", async ({ page, mock }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto(`${mock.launch}`);
  await goto(page, "/settings");
  const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const light = await background();
  await page.getByText(en["settings.theme.dark"]).click();
  await page.getByRole("radio", { name: "中文" }).click();
  await expect(h1(page)).toHaveText(zh["settings.title"]);
  await page.reload();
  await expect(h1(page)).toHaveText(zh["settings.title"]);
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  expect(await background()).not.toBe(light);
  await page.evaluate(() => (document.cookie = "taxfill_theme=; Max-Age=0; Path=/"));
});

test("a Chinese browser gets Chinese before anything is saved", async ({ browser, mock }) => {
  const context = await browser.newContext({ locale: "zh-CN" });
  const page = await context.newPage();
  await page.goto(mock.launch);
  await expect(h1(page)).toHaveText(zh["home.title"]);
  await context.close();
});

test("reduced motion stops every transition", async ({ page, mock }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(mock.launch);
  await expect(page.getByRole("link", { name: en["home.practice.action"] })).toHaveCSS("transition-property", "none");
});

test("no session, and a server that stopped", async ({ browser, page, mock }) => {
  await page.goto(mock.launch);
  await expect(h1(page)).toHaveText(en["home.title"]);
  // Failed requests are expected here, so these pages are not watched.
  const context = await browser.newContext();
  const other = await context.newPage();
  await other.goto(mock.origin);
  await expect(h1(other)).toHaveText(en["start.no_session.title"]);
  await context.close();
  page.removeAllListeners("console");
  await mock.stop();
  await page.getByRole("link", { name: en["nav.returns"] }).click();
  await expect(h1(page)).toHaveText(en["start.stopped.title"]);
  await expect(page.locator("img")).toHaveCount(0);
  await expect(page.locator("header svg").first()).toBeVisible();
});

/** Contrast of every visible piece of text against the first solid background behind it (WCAG AA). */
for (const scheme of ["light", "dark"] as const) {
  test.describe(`contrast, ${scheme}`, () => {
    test.use({ saved: true });
    test("text meets AA", async ({ page, mock }) => {
      await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
      await page.goto(mock.launch);
      for (const path of PAGES) {
        await goto(page, path);
        const low = await page.evaluate(() => {
          const context = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
          const rgba = (color: string) => {
            context.clearRect(0, 0, 1, 1);
            context.fillStyle = color;
            context.fillRect(0, 0, 1, 1);
            return [...context.getImageData(0, 0, 1, 1).data] as [number, number, number, number];
          };
          const luminance = ([r, g, b]: number[]) =>
            [r!, g!, b!].reduce((sum, c, i) => {
              const v = c / 255;
              return sum + (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4) * [0.2126, 0.7152, 0.0722][i]!;
            }, 0);
          const behind = (el: Element | null): number[] => {
            for (; el; el = el.parentElement) {
              const color = rgba(getComputedStyle(el).backgroundColor);
              if (color[3] === 255) return color;
            }
            return rgba("white");
          };
          const bad: string[] = [];
          const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
          for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            const el = node.parentElement!;
            if (!node.textContent?.trim() || !el.checkVisibility() || el.closest(":disabled")) continue;
            const [a, b] = [luminance(rgba(getComputedStyle(el).color)), luminance(behind(el))].sort((x, y) => y - x);
            const ratio = (a! + 0.05) / (b! + 0.05);
            if (ratio < 4.5) bad.push(`${ratio.toFixed(2)} ${node.textContent.trim().slice(0, 40)}`);
          }
          return bad;
        });
        expect(low, path).toEqual([]);
      }
    });
  });
}
