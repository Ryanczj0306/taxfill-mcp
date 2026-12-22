import { expect, test as base } from "@playwright/test";
import { en, type MessageKey } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import { formatDate } from "../src/lib/format";
import { h1, newFolder, removeFolder, start, taxfill, type App } from "./real-server";

/**
 * One person's whole way through the app, in both languages, with the server killed twice on the way. All invented:
 * F-1 since August 2021, OPT, STEM OPT, H-1B from October 1, 2025, one trip home over New Year 2024, one W-2 and one
 * 1099-INT.
 *
 * By hand from IRS Pub. 519 (2025), chapter 1: 2021 to 2025 are the five calendar years in which a student's days do not
 * count, so in 2025 only October 1 to December 31 count, 31 + 30 + 31 = 92 days. That is under 183: a nonresident, who
 * files Form 1040-NR.
 */
const COUNTED = 92;

const test = base.extend<{ folder: string; servers: App[]; problems: string[] }>({
  folder: async ({}, use) => {
    const folder = newFolder();
    await use(folder);
    removeFolder(folder);
  },
  servers: async ({ folder }, use) => {
    void folder;
    const servers: App[] = [];
    await use(servers);
    for (const server of servers) await server.stop();
  },
  problems: async ({ page }, use) => {
    const problems: string[] = [];
    page.on("console", (m) => ["error", "warning"].includes(m.type()) && problems.push(m.text()));
    page.on("pageerror", (e) => problems.push(String(e)));
    page.on("request", (r) => /^http:\/\/127\.0\.0\.1:/.test(r.url()) || problems.push(`left this computer: ${r.url()}`));
    await use(problems);
  },
});

for (const [language, words, locale] of [["zh", zh, "zh-CN"], ["en", en, "en"]] as const) {
  test.describe(language, () => {
    test.use({ locale: language === "zh" ? "zh-CN" : "en-US" });
    test("F-1, OPT, STEM OPT, then H-1B: answered in three sittings", async ({ page, folder, servers, problems }) => {
      test.setTimeout(60_000);
      const t = (key: MessageKey, params: Record<string, string | number> = {}) =>
        words[key].replace(/\{(\w+)\}/g, (whole, name: string) => String(params[name] ?? whole));
      const day = (iso: string) => formatDate(iso, locale);
      const region = (id: string) => page.getByRole("region", { name: t(`q.${id}.prompt` as MessageKey, { year: 2025 }) });
      const pick = (id: string, name: string) => region(id).getByRole("radio", { name }).check();
      const saved = () => expect(page.getByText(t("interview.save.saved"))).toBeVisible();
      const next = async (step: string) => {
        await saved();
        await page.getByRole("button", { name: t("interview.next", { title: t(`step.${step}` as MessageKey) }) }).click();
        await expect(h1(page)).toHaveText(t(`step.${step}` as MessageKey));
      };
      const open = async (): Promise<App> => {
        const app = await start(folder);
        servers.push(app);
        await page.goto(app.address);
        await expect(h1(page)).toHaveText(t("home.title"));
        return app;
      };
      const title = t("kind.new", { year: 2025 });

      // First sitting: the visa history and part of the days.
      let app = await open();
      await page.getByRole("link", { name: t("nav.returns"), exact: true }).first().click();
      await page.getByRole("button", { name: t("returns.create") }).first().click();
      await page.getByRole("radio", { name: new RegExp(t("create.kind.new")) }).check();
      await page.getByLabel(t("create.year"), { exact: true }).selectOption("2025");
      await page.getByRole("dialog").getByRole("button", { name: t("create.submit"), exact: true }).click();
      await expect(h1(page)).toHaveText(title);
      await page.getByRole("link", { name: t("return.next.identity.action") }).click();
      await expect(h1(page)).toHaveText(t("step.status"));
      const panel = page.getByRole("complementary", { name: t("conclusion.so_far") });
      await pick("us_status", t("q.us_status.option.neither"));
      await region("citizenship").getByRole("combobox").selectOption("CN");
      const visas = region("visa_periods");
      await visas.getByRole("button", { name: t("visa.path.f1_stem_h1b") }).click();
      const period = (n: number) => visas.getByRole("group", { name: t("visa.row", { n }) });
      await period(1).getByLabel(t("visa.start_date")).fill("2021-08-20");
      for (const [n, end, following] of [
        [1, "2023-06-14", "2023-06-15"],
        [2, "2024-06-14", "2024-06-15"],
        [3, "2025-09-30", "2025-10-01"],
      ] as const) {
        await period(n).getByLabel(t("visa.end_date")).fill(end);
        await period(n + 1).getByRole("button", { name: t("visa.use_day_after", { date: day(following) }) }).click();
      }
      await expect(period(4).getByLabel(t("visa.start_date"))).toHaveValue("2025-10-01");
      await expect(period(4).getByLabel(t("visa.ongoing"))).toBeChecked();
      await expect(panel).toContainText(t("conclusion.undetermined.title", { year: 2025 }));
      await next("presence");
      await region("first_entry").getByRole("textbox").fill("2021-08-20");
      await saved();
      await expect(panel).toContainText(t("q.presence.name"));

      // The server is killed while a trip is half typed; the page says that it is gone.
      const days = region("presence");
      await days.getByRole("radio", { name: new RegExp(`^${t("presence.left")}`) }).check();
      await days.getByLabel(t("presence.left_on")).fill("2023-12-15");
      await app.kill();
      await days.getByLabel(t("presence.returned_on")).fill("2024-01-10");
      await expect(page.getByRole("heading", { name: t("start.stopped.title") })).toBeVisible();
      expect(problems.filter((text) => !/ERR_CONNECTION_REFUSED/.test(text))).toEqual([]);
      problems.length = 0;

      // Second sitting: everything finished is there, and the page goes on where the first open question is.
      app = await open();
      await page.getByRole("main").getByRole("link", { name: title }).click();
      await expect(h1(page)).toHaveText(title);
      await expect(page.locator("main")).toContainText(t("return.next.go_on.body", { step: t("step.presence") }));
      await page.getByRole("link", { name: t("return.next.go_on.action") }).click();
      await expect(h1(page)).toHaveText(t("step.presence"));
      await expect(region("first_entry").getByRole("textbox")).toHaveValue("2021-08-20");
      await days.getByRole("radio", { name: new RegExp(`^${t("presence.left")}`) }).check();
      await days.getByLabel(t("presence.left_on")).fill("2023-12-15");
      await days.getByLabel(t("presence.returned_on")).fill("2024-01-10");
      // The days strictly between are away: 16 in 2023 and 9 in 2024, a leap year.
      for (const count of [365, 357, 349]) await expect(days).toContainText(t("presence.days", { days: count }));
      await expect(panel).toContainText(t("conclusion.nonresident.title", { year: 2025 }));
      await next("household");
      await region("name").getByRole("textbox").fill("Test Student");
      await region("birth_date").locator("input").fill("1999-03-04");
      await pick("marital_status", t("q.marital_status.option.unmarried"));
      await pick("home_for_relative", t("no"));
      await pick("dependents", t("no"));
      await pick("other_filers", t("no"));
      await next("states");
      for (const part of ["states.lived", "states.worked"] as const) {
        const places = page.getByRole("region", { name: t(part), exact: true });
        await places.getByRole("button", { name: t("states.add") }).click();
        await places.getByLabel(t("states.state"), { exact: true }).selectOption("CA");
        await places.getByRole("button", { name: t("states.all_year", { year: 2025 }) }).click();
      }
      await next("documents");
      await pick("marketplace_insurance", t("no"));
      await pick("foreign_accounts", t("yes"));
      await next("earlier");
      for (const year of [2024, 2023, 2022]) {
        await page.getByLabel(t("filed_forms.year", { year })).selectOption("1040-NR");
        await saved();
      }
      await next("result");
      const main = page.locator("main");
      await expect(main).toContainText(t("conclusion.nonresident.title", { year: 2025 }));
      await expect(main).toContainText(t("conclusion.count.full", { year: 2025, days: COUNTED }));
      await expect(main).toContainText(t("choice.first_year_choice.title"));

      // The two papers. A half-copied one is not a document, so the second is typed after the second stop.
      await page.getByRole("link", { name: t("return.documents.open") }).click();
      await page.getByRole("link", { name: t("doc.add"), exact: true }).click();
      await page.getByRole("link", { name: /^W-2/ }).first().click();
      const box = (number: string) => page.getByRole("textbox", { name: new RegExp(`^${t("doc.box", { box: number })} `) });
      await page.getByLabel(t("doc.payer.W-2")).fill("Example LLC");
      await expect(box("14")).toBeVisible();
      await expect(box("14b")).toBeHidden();
      // Social security and Medicare tax only on pay after October 1: 17,000 x 6.2% and x 1.45%.
      for (const [number, amount] of [["1", "68,000.00"], ["2", "6,800.00"], ["3", "17,000.00"], ["4", "1,054.00"], ["5", "17,000.00"], ["6", "246.50"]] as const)
        await box(number).fill(amount);
      await page.getByRole("button", { name: t("doc.save") }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();
      await app.kill();
      problems.length = 0;

      app = await open();
      await page.getByRole("main").getByRole("link", { name: title }).click();
      await page.getByRole("link", { name: t("return.documents.open") }).click();
      await expect(page.getByText(t("doc.title", { kind: "W-2", payer: "Example LLC" })).first()).toBeVisible();
      await page.getByRole("link", { name: t("doc.add"), exact: true }).click();
      await page.getByRole("link", { name: /^1099-INT/ }).first().click();
      await page.getByLabel(t("doc.payer"), { exact: true }).fill("Example Bank");
      await box("1").fill("152.40");
      await page.getByRole("button", { name: t("doc.save") }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();

      // The papers raise questions of their own; "none" is an answer. Then the return says there is nothing left to do.
      await page.getByRole("link", { name: t("doc.back_to_list") }).click();
      await page.getByRole("link", { name: title }).click();
      await page.getByRole("link", { name: t("return.next.go_on.action") }).click();
      await expect(h1(page)).toHaveText(t("step.documents"));
      const none = page.getByRole("checkbox", { name: t("q.none.option") });
      for (let left = await none.count(); left > 0; left--) {
        await none.nth(left - 1).check();
        await saved();
      }
      await page.getByRole("link", { name: title }).click();
      await expect(page.getByRole("heading", { name: t("return.next.done.title") })).toBeVisible();
      await expect(main).toContainText(t("return.documents.count", { n: 2 }));
      await expect(main).toContainText(t("return.identity.steps", { done: 6, total: 6 }));

      // What the page says is what the engine says, and the CLI and the MCP tools read the same files.
      const call = async (tool: string, args: object) => JSON.parse(await taxfill(app.workspace, "call", tool, JSON.stringify(args)));
      const { profile, status } = await call("workspace_load", { year: 2025 });
      expect(status.documents.length).toBeGreaterThan(0);
      expect(profile.immigration.visa_timeline.map((p: { status: string; start: string }) => [p.status, p.start])).toEqual([
        ["F-1", "2021-08-20"], ["F-1", "2023-06-15"], ["F-1", "2024-06-15"], ["H-1B", "2025-10-01"],
      ]);
      expect(profile.income_documents.filter((d: { status: string }) => d.status === "have").map((d: { kind: string }) => d.kind))
        .toEqual(["W-2", "1099-INT"]);
      const checklist = await call("intake_checklist", { profile, tax_year: 2025 });
      const asked: string[] = checklist.next_questions.map((q: { id: string }) => q.id);
      expect(asked.filter((id) => /visa|days_in_us|first_us_entry|undetermined/.test(id))).toEqual([]);
      expect(problems).toEqual([]);
    });
  });
}
