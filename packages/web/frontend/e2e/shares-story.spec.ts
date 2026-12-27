import { expect } from "@playwright/test";
import type { MessageKey } from "../src/i18n/en";
import { DETAILS, person, printed } from "./person";
import { h1, storyTest as test } from "./real-server";
import { LANGUAGES } from "./steps";

/**
 * SHARES, on `taxfill web` itself: single, a US citizen, in Texas. The person, the employer, the broker and the amounts are
 * invented. What is expected here was worked out by hand, from the 2025 forms, instructions and Tax Table.
 *
 * W-2: pay 84,000, withheld 11,300, and in box 14 "RSU 9000". That is 60 shares at $150, which came on March 14, 2025. They were
 * sold on September 19, 2025 for 9,660. The broker shows a cost of 0.00 and did not report it to the IRS: box B of Form 8949.
 *    As sent, with the cost of 0: a gain of 9,660, so 84,000 + 9,660 = 93,660, less 15,750 is 77,910. The Tax Table works out
 *    the row 77,900 to 77,950 at its middle, 77,925: 10% of 11,925 is 1,192.50, 12% of the next 36,550 is 4,386.00, and 22% of
 *    the 29,450 above 48,475 is 6,479.00. Together 12,057.50, printed as 12,058. Paid with it: 12,058 - 11,300 = 758.
 *    With the cost of 0 + 9,000: a gain of 660, so 84,660, less 15,750 is 68,910, in the table at 68,925: 1,192.50 + 4,386.00 +
 *    22% of 20,450, which is 4,499.00. Together 10,077.50, printed as 10,078.
 *    Back: 11,300 + 758 - 10,078 = 1,980, line 22 of Form 1040-X. The change of the tax is the same: 12,058 - 10,078.
 */
const W2 = { "1": "84,000.00", "2": "11,300.00", "3": "84,000.00", "4": "5,208.00", "5": "84,000.00", "6": "1,218.00", "14": "RSU 9000.00" };
const SALE = { "1a": "60 sh Example Systems", "1b": "03/14/2025", "1c": "09/19/2025", "1d": "9,660.00", "1e": "0.00" };
const SENT = { "1a": 84000, "7a": 9660, "9": 93660, "11a": 93660, "12e": 15750, "15": 77910, "16": 12058, "24": 12058, "25a": 11300, "25d": 11300, "33": 11300, "37": 758 };

test.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
for (const [language, words, locale] of LANGUAGES) {
  test.describe(language, () => {
    test.use({ locale, viewport: { width: language === "zh" ? 390 : 1280, height: 900 }, actionTimeout: 30_000 });
    test.setTimeout(process.env.CI ? 480_000 : 240_000);

    test("SHARES: a cost of 0 on the return that was sent, up to Form 1040-X", async ({ page, folder, servers, problems }) => {
      const go = person(page, words);
      const { t, main, link } = go;
      await go.open(folder, servers);
      await go.start("checkup");
      await go.single();
      await link("return.documents.open").click();
      await go.saveW2("Example Systems", W2);
      if (await link("doc.back_to_list").count()) await link("doc.back_to_list").click();
      await page.getByRole("link", { name: t("doc.add"), exact: true }).click();
      await page.getByRole("link", { name: /1099-B/ }).first().click();
      await page.getByLabel(t("doc.payer.1099-B"), { exact: true }).fill("Example Broker");
      for (const [number, value] of Object.entries(SALE)) await go.box(number).fill(value);
      // Box 2, short-term, and box 5, not reported to the IRS.
      for (const box of ["2", "5"]) await page.getByRole("checkbox", { name: new RegExp(`^${t("doc.box", { box })} `) }).first().check();
      await go.see("shares-sale");
      await page.getByRole("button", { name: t("doc.save") }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();
      if (await link("doc.back_to_list").count()) await link("doc.back_to_list").click();
      await main.getByRole("link", { name: t("interview.next", { title: t("checkup.part.filed") }) }).click();
      await go.sent(SENT, "2026-04-10", async () => {
        await go.said("history.paid", "yes");
        await page.getByRole("radio", { name: t("history.payment.with_return") }).check();
        await page.getByLabel(t("history.payment.amount"), { exact: true }).fill("758");
        await page.getByLabel(t("history.payment.date")).fill("2026-04-10");
      });

      // Box 14 says that there are shares from the employer and that their pay is on the W-2. Asked is what no paper says.
      await expect(main).toContainText(t("q.share_source.option.rsu"));
      await go.see("shares-questions");
      await go.answerAll({ "q.share_source.prompt": t("q.share_source.option.rsu"), "q.adjusted_cost.prompt": "9000" });
      await go.see("shares-questions-done");
      await page.getByRole("button", { name: t("interview.next", { title: t("checkup.part.results") }) }).click();
      await expect(main).toContainText("$1,980");
      await expect(main).toContainText("$9,000"); // the reason: the cost with the pay in it
      await go.see("shares-results");
      await go.on("results.next.draft", "amendment.title");
      await go.draft("$1,980");
      await go.see("shares-draft");

      await go.on("amendment.to_forms", "nav.forms");
      await go.on("forms.questions.go", "paper.title");
      // Why the return changes is said already, so nobody is asked for it.
      await expect(main).not.toContainText(t("pq.change_reason.prompt" as MessageKey));
      await go.answerAll({});
      await go.paperDone();
      const forms = page.url();
      for (const [place, name] of [["f8949", "sheet"], ["f8949.short_term.1.row01.e", "cost"], ["share_cost.text", "page"]] as const) {
        await page.goto(forms.replace("/forms", `/forms/${place}`));
        await expect(main).toContainText(name === "sheet" ? "9,660" : "9,000");
        await go.see(`shares-${name}`);
      }
      await page.goto(forms);
      await expect(h1(page)).toHaveText(t("nav.forms"));
      await go.lookAt();
      await go.see("shares-forms");

      await go.on("forms.export", "nav.export");
      const pages = (await go.export("export.make.final", { tax_id: DETAILS.tax_id })).map((text) => text.replace(/\s+/g, " "));
      printed(pages[0], "1040-X", "93660", "84660", "12058", "10078", "758", "1980");
      printed(pages[1], "The original return used the cost shown on Form 1099-B, $0. My cost is $9,000, of which $9,000 was taxed as pay.");
      printed(pages.find((text) => text.includes("Sales and Other Dispositions of Capital Assets")), "60 sh Example Systems", "03/14/2025", "09/19/2025", "9660", "9000", "660");
      printed(pages.at(-1), "Explanation of the Cost of Shares from an Employer", "Taxed as pay (Form W-2 for 2025): $9,000.00", "My cost: $9,000.00",
        "Cost shown on Form 1099-B: $0.00");
      await go.on("export.done.steps", "steps.title");
      await main.getByLabel(t("steps.ask.where")).selectOption("TX");
      await expect(main.locator("address").first()).toContainText("Austin, TX 73301-0052"); // Instructions for Form 1040-X, "Where To File"
      await expect(main).toContainText(t("statement.share_cost"));
      await go.see("shares-steps");
      await go.leavesNothing(folder, servers);
      expect(problems).toEqual([]);
    });
  });
}
