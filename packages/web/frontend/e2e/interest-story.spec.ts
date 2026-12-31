import { expect } from "@playwright/test";
import { DETAILS, person, printed } from "./person";
import { choose } from "./look";
import { h1, storyTest as test } from "./real-server";
import { LANGUAGES } from "./steps";

/**
 * INTEREST, on `taxfill web` itself: single, a US citizen, in Texas, with a savings account in China. The person, the employer,
 * the bank and the amounts are invented. What is expected here was worked out by hand, from the 2025 forms and Tax Table, the
 * average rate of the IRS for 2025 (7.129 yuan to the dollar) and the Treasury rate of December 31, 2025 (6.998).
 *
 * W-2: pay 68,000, withheld 6,800. Interest of 4,562.56 yuan, and 276,000 yuan at most in the account.
 *    As sent, without the interest: 68,000 - 15,750 = 52,250. The Tax Table works out the row 52,250 to 52,300 at its middle,
 *    52,275: 10% of 11,925 is 1,192.50, 12% of the next 36,550 is 4,386.00, and 22% of the 3,800 above 48,475 is 836.00. Together
 *    6,414.50, printed as 6,415. Refund: 6,800 - 6,415 = 385.
 *    With it: 4,562.56 / 7.129 = 640.00. 68,640 - 15,750 = 52,890, in the table at 52,875: 1,192.50 + 4,386.00 + 22% of 4,400,
 *    which is 968.00. Together 6,546.50, printed as 6,547. To pay: 6,547 - 6,415 = 132, line 20 of Form 1040-X.
 *    276,000 / 6.998 = 39,439.8, rounded up to 39,440: more than 10,000, so an FBAR; less than 50,000, so no Form 8938.
 */
const W2 = { "1": "68,000.00", "2": "6,800.00", "3": "68,000.00", "4": "4,216.00", "5": "68,000.00", "6": "986.00" };
const SENT = { "1a": 68000, "9": 68000, "11a": 68000, "12e": 15750, "15": 52250, "16": 6415, "24": 6415, "25a": 6800, "25d": 6800, "33": 6800, "34": 385 };
const BANK = "Example Bank of Hangzhou";

test.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
for (const [language, words, locale] of LANGUAGES) {
  test.describe(language, () => {
    test.use({ locale, viewport: { width: language === "zh" ? 390 : 1280, height: 900 }, actionTimeout: 30_000 });
    test.setTimeout(process.env.CI ? 480_000 : 240_000);

    test("INTEREST: a bank in China left out of the return that was sent, up to Form 1040-X", async ({ page, folder, servers, problems }) => {
      const go = person(page, words);
      const { t, main, link } = go;
      await go.open(folder, servers, "2026-08-03");
      await go.start("checkup");
      await go.single(true);
      await link("return.documents.open").click();
      await go.saveW2("Example Systems", W2);
      if (await link("doc.back_to_list").count()) await link("doc.back_to_list").click();
      await page.getByRole("link", { name: t("doc.add"), exact: true }).click();
      await page.locator('a[href$="/documents/new/Foreign%20bank%20interest"]').first().click();
      await page.getByLabel(t("doc.payer.Foreign bank interest"), { exact: true }).fill(BANK);
      await choose(main.locator('input[id$="country"]'), "CN");
      await choose(main.locator('input[id$="currency"]'), "CNY");
      await main.locator('input[id$="interest"]').fill("4,562.56");
      await main.locator('input[id$="highest_balance"]').fill("276,000");
      // The dollars stand beside what is typed, so a slip of the decimal point shows at once.
      for (const amount of ["$640", "$39,440"]) await expect(main).toContainText(t("doc.in_dollars", { amount }));
      await go.see("interest-entry");
      await page.getByRole("button", { name: t("doc.save") }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();
      if (await link("doc.back_to_list").count()) await link("doc.back_to_list").click();
      await main.getByRole("link", { name: t("interview.next", { title: t("checkup.part.filed") }) }).click();
      await go.sent(SENT, "2026-04-10", async () => {
        await go.said("history.paid", "history.paid_none");
        await page.getByLabel(t("history.refund")).fill("385");
      });

      await expect(main).toContainText(t("q.foreign_account_products.option.bank_interest"));
      await go.see("interest-questions");
      await go.answerAll({
        "q.foreign_account_products.prompt": t("q.foreign_account_products.option.bank_interest"), "q.foreign_accounts_all_entered.prompt": t("yes"),
      }, "0", true);
      await go.see("interest-questions-done");
      await page.getByRole("button", { name: t("interview.next", { title: t("checkup.part.results") }) }).click();
      await expect(main).toContainText("$640"); // the reason: this bank
      await expect(main).toContainText("$132");
      await expect(main).toContainText(t("next.file_fbar.extended")); // August 3 is after April 15
      await go.see("interest-results");

      // Whether an earlier year has the same gap decides whether TaxFill makes a draft at all.
      await expect(link("results.next.draft")).toHaveCount(0);
      await main.getByRole("link", { name: t("results.go", { place: t("history.title") }) }).first().click();
      await expect(h1(page)).toHaveText(t("history.title"));
      await go.said("history.abroad_before", "history.abroad_before.no");
      await go.see("interest-history");
      await page.getByRole("button", { name: t("history.save") }).click();
      await main.getByRole("link", { name: t("way.back", { place: t("checkup.part.results") }) }).last().click();
      await go.on("results.next.draft", "amendment.title");
      await go.draft("$132");
      await go.see("interest-draft");

      await go.on("amendment.to_forms", "nav.forms");
      await go.on("forms.questions.go", "paper.title");
      // Why the return changes is said already, and so are the countries of the accounts.
      await expect(main).not.toContainText(t("pq.change_reason.prompt"));
      await expect(main).not.toContainText(t("pq.foreign_account_countries.prompt", { year: 2025 }));
      await go.answerAll({});
      await go.paperDone();
      const forms = page.url();
      for (const [place, text] of [["sched_b.interest_1.amount", "7.129"], ["sched_b.7b", "China"], ["f1040.2b", "640"]] as const) {
        await page.goto(forms.replace("/forms", `/forms/${place}`));
        await expect(main).toContainText(text);
        await go.see(`interest-${place}`);
      }
      await page.goto(forms);
      await expect(h1(page)).toHaveText(t("nav.forms"));
      await go.lookAt();
      await go.see("interest-forms");

      await go.on("forms.export", "nav.export");
      const pages = (await go.export("export.make.final", { tax_id: DETAILS.tax_id })).map((text) => text.replace(/\s+/g, " "));
      printed(pages[0], "1040-X", "68000", "640", "68640", "52890", "6415", "6547", "132");
      printed(pages[1], "I left out interest of $640 (4,562.56 CNY at 7.129) from a bank account in China. The corrected return includes it, with Schedule B.");
      printed(pages.find((text) => text.includes("Interest and Ordinary Dividends")), `${BANK} (China)`, "640", "China");
      await go.see("interest-done");
      await expect(main).toContainText(t("export.done.title"));
      await go.on("export.done.steps", "steps.title");
      await main.getByLabel(t("steps.ask.where")).selectOption("TX");
      // The report is a step of its own, with its day, its address, and what to copy. On August 3 the second day counts.
      const report = page.getByRole("region", { name: new RegExp(t("steps.beside")) });
      for (const text of [go.day("2026-04-15"), go.day("2026-10-15"), t("step_value.time.extended")]) await expect(report).toContainText(text);
      await expect(report).toContainText(BANK);
      await expect(report).toContainText("$39,440");
      await expect(report.getByRole("link", { name: t("steps.fbar.site") })).toHaveAttribute("href", "https://bsaefiling.fincen.gov/");
      await expect(main).not.toContainText("Form 8938");
      await go.see("interest-steps");
      await go.leavesNothing(folder, servers);
      expect(problems).toEqual([]);
    });
  });
}
