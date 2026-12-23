import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, test, type Page } from "@playwright/test";
import type { Result } from "axe-core";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import routes from "../tests/checkup-routes.fixture.json" with { type: "json" };
import { FakeReturn, studentReturn, type Reply } from "../tests/fake-return";
import { SAMPLE_ROWS, startMock } from "./mock-server";

// Every real answer of the two routes in tests/checkup-routes.fixture.json, drawn in a browser.
const answers = routes as unknown as Record<string, { summary: { income_tax: "differences_found" }; op?: string }>;
const VIEWS = Object.keys(answers).filter((name) => name.startsWith("checkup_"));
const DRAFTS = Object.keys(answers).filter((name) => name.startsWith("amendment"));
const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

class Answered extends FakeReturn {
  view = "checkup_differences";
  draft = "amendment";
  override handle(method: string, rest: string, body: unknown): Reply | undefined {
    if (rest === "/checkup") return { status: 200, body: answers[this.view] };
    if (rest === "/checkup/amendment" && method === "POST") return { status: 200, body: answers[this.draft] };
    return super.handle(method, rest, body);
  }
}

const start = async (page: Page, language: "en" | "zh", scheme: "light" | "dark") => {
  const fake = new Answered(2025);
  for (const [key, value] of studentReturn().answers) fake.answers.set(key, value);
  const mock = await startMock({ rows: SAMPLE_ROWS, returns: { r_a: fake }, language });
  const problems: string[] = [];
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("request", (r) => r.url().startsWith(mock.origin) || problems.push(`left this origin: ${r.url()}`));
  await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
  await page.goto(mock.launch);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const open = async (path: string) => {
    // By way of another page, so that the new answer is fetched.
    await page.evaluate(() => void (location.hash = "/settings"));
    await expect(page.getByRole("heading", { level: 1 })).toHaveText((language === "zh" ? zh : en)["settings.title"]);
    await page.evaluate((to) => void (location.hash = to), path);
  };
  return { fake, mock, problems, open };
};

/** Everything that opens, the steps inside steps too: each line behind a line, down to the boxes. */
const openAll = async (page: Page) => {
  for (let i = 0; i < 40; i++) {
    const closed = page.locator("main button[aria-expanded=false]").first();
    if ((await closed.count()) === 0) break;
    await closed.click();
  }
  await page.evaluate(() => document.querySelectorAll("main details").forEach((fold) => ((fold as HTMLDetailsElement).open = true)));
};
const fits = async (page: Page, name: string) => {
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(wide, `${name} is wider than the window`).toBeLessThanOrEqual(0);
};
const look = async (page: Page, name: string) => {
  await fits(page, name);
  await page.evaluate(AXE);
  const found = await page.evaluate(
    async () => (await (window as unknown as { axe: { run: () => Promise<{ violations: Result[] }> } }).axe.run()).violations,
  );
  expect(found.map((v) => `${name} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
};

for (const [language, texts] of [["en", en], ["zh", zh]] as const)
  for (const [width, scheme] of [[360, "dark"], [360, "light"], [1280, "light"], [1280, "dark"]] as const) {
    test(`every result and draft fits ${width} px, ${scheme}, ${language}, and passes axe`, async ({ page }) => {
      test.setTimeout(90_000);
      await page.setViewportSize({ width, height: 780 });
      const { fake, mock, problems, open } = await start(page, language, scheme);
      for (const view of VIEWS) {
        fake.view = view;
        await open("/returns/r_a/checkup");
        await expect(page.getByRole("heading", { level: 2, name: texts[`results.summary.${answers[view]!.summary.income_tax}`] })).toBeVisible();
        const third = page.locator("[aria-labelledby=checkup-summary] dl > div").nth(2).locator("dd > *").first();
        const end = await third.evaluate((e) => e.getBoundingClientRect().bottom + scrollY);
        expect(end, `${view}: the first screen answers what could not be checked`).toBeLessThanOrEqual(780);
        await openAll(page);
        await look(page, view);
        if (width === 360) {
          await page.setViewportSize({ width: 320, height: 780 });
          await fits(page, `${view} at 320 px`);
          await page.setViewportSize({ width, height: 780 });
        }
      }
      for (const draft of DRAFTS) {
        fake.draft = draft;
        await open("/returns/r_a/checkup/amend");
        await page.getByRole("button", { name: texts["amendment.action"] }).click();
        await expect(page.locator("#amendment-draft")).toBeFocused();
        await look(page, draft);
      }
      expect(problems).toEqual([]);
      await mock.stop();
    });
  }

test("from the results to the cause, to the draft, and back", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 });
  const { fake, mock, problems, open } = await start(page, "en", "light");
  fake.view = "checkup_wrong_form";
  await open("/returns/r_a/checkup");
  await page.getByRole("button", { name: en["results.answer.see_unable"] }).click();
  await expect(page.locator("#checkup-unable")).toBeInViewport();
  fake.view = "checkup_differences";
  await open("/returns/r_a/checkup/f1040.34");
  const line = page.getByRole("heading", { level: 4, name: /Form 1040, line 34/ });
  await expect(line).toBeFocused();
  await expect(line).toBeInViewport();
  await page.locator("article", { has: line }).last().getByRole("button", { name: "See where it starts: Form 1040, line 25a" }).click();
  await expect(page.locator('[id="line-f1040.25a"]')).toBeInViewport();
  await page.getByRole("link", { name: en["results.amend.action"] }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(en["amendment.title"]);
  await page.getByRole("button", { name: en["amendment.action"] }).click();
  await expect(page.getByRole("heading", { name: "A further refund of $600 would be claimed" })).toBeVisible();
  await page.getByRole("link", { name: en["amendment.back"] }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(en["checkup.part.results"]);
  expect(problems).toEqual([]);
  await mock.stop();
});
