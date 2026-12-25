import { expect } from "@playwright/test";
import { REFUSED } from "./engines";
import { h1, storyTest as test, taxfill } from "./real-server";
import { LANGUAGES, steps } from "./steps";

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

for (const [language, words, locale] of LANGUAGES) {
  test.describe(language, () => {
    test.use({ locale });
    test("F-1, OPT, STEM OPT, then H-1B: answered in three sittings", async ({ page, folder, servers, problems }) => {
      test.setTimeout(180_000);
      const { t, region, pick, saved, next, box, open, ...go } = steps(page, words);
      const title = t("kind.new", { year: 2025 });

      // First sitting: the visa history and part of the days.
      let app = await open(folder, servers);
      await page.getByRole("link", { name: t("nav.returns"), exact: true }).first().click();
      await page.getByRole("button", { name: t("returns.create") }).first().click();
      await page.getByRole("radio", { name: new RegExp(t("create.kind.new")) }).check();
      await page.getByLabel(t("create.year"), { exact: true }).selectOption("2025");
      await page.getByRole("dialog").getByRole("button", { name: t("create.submit"), exact: true }).click();
      await expect(h1(page)).toHaveText(title);
      await page.getByRole("link", { name: t("return.next.identity.action") }).click();
      await expect(h1(page)).toHaveText(t("step.status"));
      const panel = page.getByRole("complementary", { name: t("conclusion.so_far") });
      await go.studentThenWorker();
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

      // Second sitting: everything finished is there, and the page goes on where the first open question is.
      app = await open(folder, servers);
      // A refused request can be written down after the page has said that the server is gone, so look only now.
      expect(problems.filter((text) => !REFUSED.test(text))).toEqual([]);
      problems.length = 0;
      await page.getByRole("main").getByRole("listitem").getByRole("link", { name: title }).first().click();
      await expect(h1(page)).toHaveText(title);
      await expect(page.locator("main")).toContainText(t("return.next.go_on.body", { step: t("step.presence") }));
      await page.getByRole("link", { name: t("return.next.go_on.action") }).click();
      await expect(h1(page)).toHaveText(t("step.presence"));
      await expect(region("first_entry").getByRole("textbox")).toHaveValue("2021-08-20");
      await go.tripHome();
      await expect(panel).toContainText(t("conclusion.nonresident.title", { year: 2025 }));
      await next("household");
      await go.alone("Test Student", "1999-03-04");
      await next("states");
      await go.oneState("CA");
      await next("documents");
      await pick("marketplace_insurance", t("no"));
      await pick("foreign_accounts", t("yes"));
      await next("earlier");
      await go.earlierForms("1040-NR");
      await next("result");
      const main = page.locator("main");
      await expect(main).toContainText(t("conclusion.nonresident.title", { year: 2025 }));
      await expect(main).toContainText(t("conclusion.count.full", { year: 2025, days: COUNTED }));
      await expect(main).toContainText(t("choice.first_year_choice.title"));

      // The two papers. A half-copied one is not a document, so the second is typed after the second stop.
      await page.getByRole("link", { name: t("return.documents.open") }).click();
      // Social security and Medicare tax only on pay after October 1: 17,000 x 6.2% and x 1.45%.
      await go.w2("Example LLC", { "1": "68,000.00", "2": "6,800.00", "3": "17,000.00", "4": "1,054.00", "5": "17,000.00", "6": "246.50" });
      await expect(box("14")).toBeVisible();
      await expect(box("14b")).toBeHidden();
      await page.getByRole("button", { name: t("doc.save") }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();
      expect(problems).toEqual([]);
      await app.kill();

      app = await open(folder, servers);
      // The page before was still reading its list again when the server went.
      problems.length = 0;
      await page.getByRole("main").getByRole("listitem").getByRole("link", { name: title }).first().click();
      await page.getByRole("link", { name: t("return.documents.open") }).click();
      await expect(page.getByText(t("doc.title", { kind: "W-2", payer: "Example LLC" })).first()).toBeVisible();
      await page.getByRole("link", { name: t("doc.add"), exact: true }).click();
      await page.getByRole("link", { name: /^1099-INT/ }).first().click();
      await page.getByLabel(t("doc.payer"), { exact: true }).fill("Example Bank");
      await box("1").fill("152.40");
      await page.getByRole("button", { name: t("doc.save") }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();

      // The papers raise questions of their own; "none" is an answer. Then the return leads on to its own questions.
      await page.locator("form").getByRole("link", { name: t("doc.back_to_list") }).click();
      await page.getByRole("link", { name: title }).click();
      await page.getByRole("link", { name: t("return.next.go_on.action") }).click();
      await expect(h1(page)).toHaveText(t("step.documents"));
      const none = page.getByRole("checkbox", { name: t("q.none.option") });
      for (let left = await none.count(); left > 0; left--) {
        await none.nth(left - 1).check();
        await saved();
      }
      await page.getByRole("link", { name: title }).click();
      await expect(page.getByRole("heading", { level: 2, name: t("return.next.questions.title") })).toBeVisible();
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
