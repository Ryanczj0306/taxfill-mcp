import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import routes from "../tests/checkup-routes.fixture.json" with { type: "json" };
import formRoutes from "../tests/forms-routes.fixture.json" with { type: "json" };
import { FakeReturn, studentReturn, type Reply } from "../tests/fake-return";
import { watch } from "./engines";
import { look } from "./look";
import { SAMPLE_ROWS, startMock } from "./mock-server";
import { h1, readPages } from "./real-server";

const answers = routes as unknown as Record<string, object>;
const VIEWS = Object.keys(answers).filter((name) => name.startsWith("checkup_"));

class Checked extends FakeReturn {
  view = "checkup_differences";
  override handle(method: string, rest: string, body: unknown): Reply | undefined {
    if (rest === "/checkup") return { status: 200, body: answers[this.view] };
    if (rest === "/filing-steps") return { status: 200, body: formRoutes.steps_owed };
    return super.handle(method, rest, body);
  }
}
const begin = async (page: Page, language: "en" | "zh") => {
  const fake = new Checked(2025);
  for (const [key, value] of studentReturn().answers) fake.answers.set(key, value);
  const mock = await startMock({ rows: SAMPLE_ROWS, returns: { r_a: fake }, language });
  const problems = watch(page, (url) => url.startsWith(mock.origin));
  await page.goto(mock.launch);
  await expect(h1(page)).toBeVisible();
  const open = async (path: string) => {
    await page.evaluate(() => void (location.hash = "/settings"));
    await expect(h1(page)).toHaveText((language === "zh" ? zh : en)["settings.title"]);
    await page.evaluate((to) => void (location.hash = to), path);
  };
  return { fake, mock, problems, open };
};
/** On paper there is nothing to press, nothing of the menu, and black on white in a dark room too. */
const onPaper = async (page: Page) => {
  await page.emulateMedia({ media: "print", colorScheme: "dark" });
  for (const gone of ["aside", "header:not(main header)", "footer", "main button", "main select", "main svg"])
    for (const one of await page.locator(gone).all()) await expect(one).toBeHidden();
  const [paper, ink] = await page.evaluate(() => [getComputedStyle(document.body).backgroundColor, getComputedStyle(document.body).color]);
  expect([paper, ink]).toEqual(["rgb(255, 255, 255)", "rgb(0, 0, 0)"]);
};

for (const [language, words] of [["en", en], ["zh", zh]] as const)
  for (const [width, scheme] of [[360, "light"], [1280, "dark"]] as const)
    test(`every report fits ${width} px, ${scheme}, ${language}, and passes axe`, async ({ page }) => {
      test.setTimeout(180_000);
      await page.setViewportSize({ width, height: 780 });
      const { fake, mock, problems, open } = await begin(page, language);
      for (const view of VIEWS) {
        fake.view = view;
        await page.emulateMedia({ media: "screen", colorScheme: scheme, reducedMotion: "reduce" });
        await open("/returns/r_a/report");
        await expect(h1(page)).toHaveText(words["report.title"].replace("{year}", "2025"));
        await look(page, view);
      }
      expect(problems).toEqual([]);
      await mock.stop();
    });

test("the report and the steps on paper", async ({ page, browserName }) => {
  const { mock, problems, open } = await begin(page, "en");
  await open("/returns/r_a/checkup");
  await page.getByRole("link", { name: en["report.open"] }).click();
  const card = page.getByRole("article", { name: /Form 1040, line 25a/ });
  await expect(card).toBeVisible();
  await onPaper(page);
  await expect(card).toHaveCSS("break-inside", "avoid");
  await expect(card).toContainText("$6,800");
  if (browserName === "chromium") {
    // The sheets themselves: the date and the version on the first, every reason and its source somewhere.
    const folder = mkdtempSync(join(tmpdir(), "taxfill-report-"));
    try {
      const file = join(folder, "report.pdf");
      writeFileSync(file, await page.pdf({ preferCSSPageSize: true }));
      const sheets = await readPages(file);
      expect(sheets[0]).toContain("with TaxFill, version 0.1.0");
      for (const text of [en["report.why"], en["report.how"], "https://www.irs.gov/", en["results.unable.title"]]) expect(sheets.join("\n")).toContain(text);
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  }
  await page.emulateMedia({ media: "screen", colorScheme: "light" });
  await page.evaluate(() => void (location.hash = "/returns/r_a/export/steps?goal=amend"));
  await page.getByLabel(en["steps.ask.where"]).selectOption("TX");
  await page.getByRole("radio", { name: en["steps.ask.pay_check"] }).check();
  await expect(page.getByRole("button", { name: en["steps.print"] })).toBeVisible();
  await onPaper(page);
  await expect(page.getByText("Louisville, KY 40293-1000")).toBeVisible();
  expect(problems).toEqual([]);
  await mock.stop();
});
