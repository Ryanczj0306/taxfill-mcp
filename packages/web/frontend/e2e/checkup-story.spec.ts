import { readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, type Locator, type Page } from "@playwright/test";
import type { MessageKey } from "../src/i18n/en";
import { REFUSED } from "./engines";
import { choose } from "./look";
import { h1, printForm, storyTest as test, taxfill } from "./real-server";
import { LANGUAGES, steps } from "./steps";

/**
 * Two whole checkups of a 2025 return on `taxfill web` itself, in both languages, done with the pages alone. The people,
 * the employers and the amounts are invented. What is expected here was worked out by hand, from the 2025 forms,
 * instructions and Tax Table. None of it was copied from the program.
 *
 * ONE: the other form was due. "Test Student", single, a citizen of China: F-1 from August 20, 2021, then OPT, STEM OPT,
 * and H-1B from October 1, 2025, with one trip home over New Year 2024. One job in California all year, 7,000 a month.
 * Form 1040 was filed on March 20, 2026.
 *
 *  Which form (Pub. 519, chapter 1). A student's days do not count in up to five calendar years, here 2021 to 2025. So in
 *    2025 only October 1 to December 31 count: 31 + 30 + 31 = 92 days, under 183. A nonresident files Form 1040-NR.
 *  The W-2. Pay 12 x 7,000 = 84,000, income tax withheld 10,500, social security 84,000 x 6.2% = 5,208.00, Medicare
 *    84,000 x 1.45% = 1,218.00, California income tax 3,900.
 *  As filed. 84,000 less the standard deduction of 15,750 is 68,250. The Tax Table works out the row 68,250 to 68,300 at
 *    its middle, 68,275: 10% of 11,925 is 1,192.50, 12% of the next 36,550 is 4,386.00, and 22% of the 19,800 above 48,475
 *    is 4,356.00. Together 9,934.50, printed as 9,935. Refund: 10,500 - 9,935 = 565.
 *  On Form 1040-NR. There is no standard deduction, but the state income tax can be itemized: 84,000 - 3,900 = 80,100. The
 *    row 80,100 to 80,150 at 80,125: 1,192.50 + 4,386.00 + 22% of 31,650, which is 6,963.00. Together 12,541.50, printed
 *    as 12,542. To pay: 12,542 - 10,500 = 2,042.
 *  The difference. 565 back became 2,042 to pay: 565 + 2,042 = 2,607, the same as 12,542 - 9,935. Because the 565 arrived,
 *    all of the 2,607 is open: 10,500 - 565 = 9,935 is what the IRS kept, and 12,542 - 9,935 = 2,607.
 *  Social security and Medicare tax, which are no part of that. A nonresident on F-1, OPT included, does not owe them (IRC
 *    3121(b)(19)): January to September, 9 x 7,000 = 63,000. 6.2% is 3,906.00 and 1.45% is 913.50, together 4,819.50. The
 *    W-2 alone has only the whole year, 5,208 + 1,218 = 6,426 at most. The rest needs the pay stubs.
 *  Dates. Due April 15, 2026, and interest on the 2,607 runs from that day. A return sent early counts as filed on the due
 *    date, so the three years for the other two taxes end on April 15, 2029, a Sunday. Monday is Emancipation Day in
 *    Washington, so April 17, 2029. No day for a refund of income tax: there is none to claim.
 *  The draft. The printed sums leave two things open: what stands between the 9,935 on line 16 and on line 24 (lines 17, 21
 *    and 23), and how the 565 of line 34 was split. "Lines 35a, 36, and 38 must equal line 34" (Instructions for Form 1040, p. 65),
 *    so 36 and 38 give 35a.
 *
 * TWO: one number copied wrong. "Quillon Zyzzyva", single, H-1B from the first day on, October 1, 2021, never away:
 * 365 + 366 / 3 + 365 / 6 = 365 + 122 + 60 5/6 = 547 5/6 days, not under 183, so a tax resident, Form 1040. W-2: 68,000
 * of pay and 6,800 withheld, social security 68,000 x 6.2% = 4,216.00, Medicare 68,000 x 1.45% = 986.00. The return says
 * 6,200 were withheld. It was sent, with the 215, on April 10, 2026.
 *
 *  As filed. 68,000 - 15,750 = 52,250, in the table at 52,275: 1,192.50 + 4,386.00 + 22% of 3,800, which is 836.00.
 *    Together 6,414.50, printed as 6,415. To pay: 6,415 - 6,200 = 215.
 *  Worked out again. The same tax, and 6,800 - 6,415 = 385 back. The difference: 215 + 385 = 600.
 *  Form 1040-X. Line 12: 6,200, +600, 6,800. Line 16: the 215. Line 17: 6,800 + 215 = 7,015, all of it kept, line 19. Less
 *    the tax of 6,415: 600 overpaid on line 21, and the refund on line 22.
 */
const FIRST = {
  w2: { "1": "84,000.00", "2": "10,500.00", "3": "84,000.00", "4": "5,208.00", "5": "84,000.00", "6": "1,218.00", "15": "CA", "16": "84,000.00", "17": "3,900.00" },
  lines: { "1a": "84000", "9": "84000", "11a": "84000", "12e": "15750", "15": "68250", "16": "9935", "24": "9935", "25a": "10500", "25d": "10500",
    "33": "10500", "34": "565" },
};
const SECOND = {
  w2: { "1": "68,000.00", "2": "6,800.00", "3": "68,000.00", "4": "4,216.00", "5": "68,000.00", "6": "986.00" },
  lines: { "1a": 68000, "1z": 68000, "9": 68000, "11a": 68000, "11b": 68000, "12e": 15750, "14": 15750, "15": 52250, "16": 6415, "18": 6415, "22": 6415,
    "24": 6415, "25a": 6200, "25d": 6200, "33": 6200, "37": 215 },
};

/** The pages of a checkup after the questionnaire, as both people go through them. */
function checkup(page: Page, words: (typeof LANGUAGES)[number][1]) {
  const go = steps(page, words);
  const { t } = go;
  const title = t("kind.checkup", { year: 2025 });
  const answered = (key: MessageKey, answer: MessageKey) =>
    page.getByRole("radiogroup", { name: t(key), exact: true }).getByRole("radio", { name: t(answer), exact: true }).check();
  const isSaved = (key: MessageKey) => expect(page.locator("main p.font-semibold", { hasText: t(key) })).toBeVisible();
  return {
    ...go, title, answered, isSaved,
    lineBox: (line: string) => page.locator(`[id="line-f1040-${line}"]`),
    part: (key: MessageKey, params = {}) => page.getByRole("region", { name: t(key, params), exact: true }),
    /** The first card, and a part of the details, unfolded. */
    summary: page.locator("section[aria-labelledby=checkup-summary]"),
    async unfold(key: MessageKey) {
      const region = page.getByRole("region", { name: t(key), exact: true });
      const closed = region.locator("h2 button[aria-expanded=false]");
      if (await closed.count()) await closed.click();
      return region;
    },
    async start() {
      await page.getByRole("button", { name: t("home.start_label", { title: t("kind.checkup", { year: 2025 }) }) }).click();
      await expect(h1(page)).toHaveText(title);
      await page.getByRole("link", { name: t("return.identity.open") }).click();
      await expect(h1(page)).toHaveText(t("step.status"));
    },
    /** The link that leads on from what was just saved. */
    async onTo(key: MessageKey) {
      await page.getByRole("link", { name: t("interview.next", { title: t(key) }) }).click();
      await expect(h1(page)).toHaveText(t(key));
    },
    async saveLines() {
      await page.getByRole("button", { name: t("filed.save") }).click();
      await isSaved("filed.saved");
    },
    async saveHistory() {
      await page.getByRole("button", { name: t("history.save") }).click();
      await isSaved("history.saved");
    },
    /** To the results, and from there to a draft. */
    async askForDraft() {
      await page.getByRole("navigation").getByRole("link", { name: t("checkup.part.results"), exact: true }).click();
      await page.getByRole("link", { name: t("results.next.draft") }).click();
      await expect(h1(page)).toHaveText(t("amendment.title"));
      await expect(page.locator("#amendment-draft")).toBeVisible();
    },
  };
}
const spoken = (list: Locator) => list.evaluateAll((all) => all.map((row) => [...row.children].map((cell) => (cell.textContent ?? "").trim())));
/** A list of amounts as it stands on the page: [label, amount] for each. */
const amounts = (list: Locator) => spoken(list.locator(":scope > div"));
/** The same by line number: "16: Tax" is "16". */
const byLine = async (list: Locator) => Object.fromEntries((await amounts(list)).map(([label, amount]) => [label!.split(/[:：]/)[0], amount]));
/** A table of three columns: the name of each row with its three amounts. */
const rows = (table: Locator) =>
  table.locator("tbody").evaluateAll((all) => all.map((row) => [...row.querySelectorAll("th, td")].map((cell) => (cell.textContent ?? "").trim())));

for (const [language, words, locale] of LANGUAGES) {
  test.describe(language, () => {
    test.use({ locale });

    test("ONE: Form 1040 was filed, Form 1040-NR was due; the server is killed on the way", async ({ page, folder, servers, problems }) => {
      test.setTimeout(180_000);
      const { t, region, pick, next, part, lineBox, ...go } = checkup(page, words);

      // The questions about the person, and what they mean for 2025.
      let app = await go.open(folder, servers);
      await go.start();
      await go.studentThenWorker();
      await next("presence");
      await region("first_entry").getByRole("textbox").fill("2021-08-20");
      await go.tripHome();
      await next("household");
      await go.alone("Test Student", "1999-03-04");
      await next("states");
      await go.oneState("CA");
      await next("documents");
      await go.noOtherMoney(true);
      await next("earlier");
      await go.earlierForms("1040-NR");
      await next("result");
      await expect(page.locator("main")).toContainText(t("conclusion.nonresident.title", { year: 2025 }));
      await expect(page.locator("main")).toContainText(t("conclusion.count.full", { year: 2025, days: 92 }));

      // The W-2, and the return as it was filed, line by line.
      await page.getByRole("link", { name: t("return.documents.open") }).click();
      await go.w2("Example LLC", FIRST.w2);
      await page.getByRole("button", { name: t("doc.save") }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();
      await go.onTo("checkup.part.filed");
      await page.getByRole("link", { name: t("filed.typed.action") }).click();
      await expect(h1(page)).toHaveText(t("filed.typed.title"));
      await page.getByRole("radio", { name: t("form.f1040") }).check();
      await page.getByRole("radio", { name: t("q.filing_status.option.single"), exact: true }).check();
      for (const [line, amount] of Object.entries(FIRST.lines)) await lineBox(line).fill(amount);
      await page.getByRole("button", { name: t("filed.lines.rest_blank") }).click();
      await go.saveLines();

      // What happened afterwards is half typed when the server is killed. The page says that the program is gone, and it is
      // the click that finds out: nothing the page asked for by itself is still on its way.
      // The questions are read twice: for the form, and for where it leads on to.
      const reads = ["/interview", "/interview", "/checkup", "/filed", "/documents"];
      const asked = page.waitForResponse((response) => {
        const i = reads.findIndex((end) => response.url().endsWith(end));
        if (i >= 0) reads.splice(i, 1);
        return reads.length === 0;
      });
      await go.onTo("history.title");
      await page.getByLabel(t("history.filed_on")).fill("2026-03-20");
      await go.answered("history.extended", "no");
      await asked;
      await app.kill();
      await page.getByRole("button", { name: t("history.save") }).click();
      await expect(page.getByRole("heading", { name: t("start.stopped.title") })).toBeVisible();

      // Started again: the saved lines are there, and the half-typed answers, never saved, are asked again.
      app = await go.open(folder, servers);
      // A refused request can be written down after the page has said that the server is gone, so look only now.
      expect(problems.filter((text) => !REFUSED.test(text))).toEqual([]);
      problems.length = 0;
      await page.getByRole("main").getByRole("link", { name: go.title }).first().click();
      await expect(h1(page)).toHaveText(go.title);
      await page.getByRole("link", { name: t("return.filed.open") }).click();
      await page.getByRole("link", { name: t("filed.lines.go"), exact: true }).click();
      await expect(page.getByRole("radio", { name: t("form.f1040") })).toBeChecked();
      await expect(lineBox("1a")).toHaveValue("84,000.00");
      await expect(lineBox("34")).toHaveValue("565.00");
      await page.getByRole("navigation").getByRole("link", { name: t("checkup.part.filed"), exact: true }).click();
      await page.getByRole("link", { name: t("history.open"), exact: true }).click();
      await expect(h1(page)).toHaveText(t("history.title"));
      await expect(page.getByLabel(t("history.filed_on"))).toHaveValue("");
      await page.getByLabel(t("history.filed_on")).fill("2026-03-20");
      await go.answered("history.extended", "no");
      await go.answered("history.paid", "history.paid_none");
      await page.getByLabel(t("history.refund")).fill("565");
      await go.answered("history.irs_changed", "no");
      await go.answered("history.amended_before", "no");
      await go.saveHistory();

      // Three questions. Two of them may stay open: a claim that the law offers, and whether the return that was sent made a
      // choice. Nothing is ticked for the person. Work abroad is not asked about: the days say that they were here all of 2025.
      await go.onTo("checkup.part.questions");
      for (const id of ["other_items", "treaty_exemption", "first_year_choice.sent"]) await expect(region(id)).toBeVisible();
      await expect(region("worked_outside_us")).toHaveCount(0);
      await expect(page.locator("main input:checked")).toHaveCount(0);
      const isAnswered = (id: string) => expect(region(id).getByText(t("questions.answered"), { exact: true })).toBeVisible();
      await region("other_items").getByRole("checkbox", { name: t("q.other_items.none") }).check();
      await region("other_items").getByRole("button", { name: t("questions.save_list") }).click();
      await isAnswered("other_items");
      for (const [id, answer] of [
        ["treaty_exemption", "q.treaty_exemption.option.do_not_claim"],
        ["first_year_choice.sent", "no"],
      ] as [string, MessageKey][]) {
        await pick(id, t(answer));
        await isAnswered(id);
      }
      await expect(page.getByText(t("questions.none"))).toBeVisible();

      // The results: the form, the money, and the other two taxes on their own.
      await page.getByRole("button", { name: t("interview.next", { title: t("checkup.part.results") }) }).click();
      const summary = go.summary;
      // 565 came back and 2,042 is due: 2,607.
      const nowDue = t("total.connection.received", { amount: "$565" });
      await expect(summary).toContainText(nowDue);
      await expect(summary).toContainText(t("total.connection.owed_more", { owed: "$2,042", amount: "$2,607" }));
      const form = await go.unfold("results.form.title");
      await expect(form).toContainText(t("form.f1040"));
      await expect(form).toContainText(t("form.f1040nr"));
      const moneyIsRight = async () => {
        const money = await go.unfold("results.money.title");
        expect(await amounts(money.locator("dl").nth(0))).toEqual([
          [t("results.money.total_tax"), "$9,935"], [t("results.money.total_payments"), "$10,500"], [t("results.money.refund"), "$565"],
        ]);
        expect(await amounts(money.locator("dl").nth(1))).toEqual([
          [t("results.money.total_tax"), "$12,542"], [t("results.money.total_payments"), "$10,500"], [t("results.money.owed"), "$2,042"],
        ]);
        expect(await amounts(money.locator("dl").nth(2))).toEqual([[t("results.money.paid"), "$0"], [t("results.money.refunded"), "$565"]]);
      };
      await moneyIsRight();
      const fica = await go.unfold("results.fica.title");
      await expect(fica).toContainText(t("results.fica.at_most", { amount: "$6,426" }));
      await expect(fica).not.toContainText("$4,819.50");
      const dates = await (await go.unfold("results.dates.title")).locator("time").evaluateAll((all) => all.map((time) => time.getAttribute("datetime")));
      expect(dates).toEqual(["2026-04-15", "2026-04-15", "2029-04-17"]);

      // The pay stubs say how much of it was withheld until September 30.
      await fica.getByRole("link", { name: t("results.go", { place: t("history.title") }) }).click();
      await expect(h1(page)).toHaveText(t("history.title"));
      await page.getByLabel(t("history.fica_parts.social_security")).fill("3906");
      await page.getByLabel(t("history.fica_parts.medicare")).fill("913.50");
      await page.getByLabel(t("history.fica_repaid")).fill("0");
      await go.saveHistory();
      // Opened from the results, the page leads back there.
      await page.getByRole("link", { name: t("way.back", { place: t("checkup.part.results") }) }).last().click();
      await expect(h1(page)).toHaveText(t("checkup.part.results"));
      await expect(summary).toContainText(t("results.first.fica", { amount: "$4,819.50" }));
      expect(await amounts(fica.locator("dl"))).toEqual([
        [t("history.fica_parts.social_security"), "$3,906"], [t("history.fica_parts.medicare"), "$913.50"], [t("results.fica.withheld"), "$4,819.50"],
      ]);
      await moneyIsRight();
      await expect(summary).toContainText(nowDue);

      // A draft needs lines that nobody typed. It names them, and asks whether they are all blank.
      await go.askForDraft();
      const waiting = page.locator("[aria-labelledby=amendment-draft]");
      for (const line of ["17", "21", "23", "36", "38"]) await expect(waiting).toContainText(t("results.line.number", { line }));
      await waiting.getByRole("button", { name: t("amendment.open.blank") }).click();
      await expect(page.getByRole("heading", { name: t("amendment.owed", { amount: "$2,607" }) })).toBeVisible();
      const none = t("amendment.no_line");
      expect(await rows(part("amendment.comparison").getByRole("table"))).toEqual([
        [t("amendment.role.agi"), "$84,000", "$0", "$84,000"],
        [t("amendment.role.deductions"), "$15,750", "−$11,850", "$3,900"],
        [t("amendment.role.taxable_income"), "$68,250", "+$11,850", "$80,100"],
        [t("amendment.role.tax"), "$9,935", "+$2,607", "$12,542"],
        [t("amendment.role.credits"), "$0", "$0", "$0"],
        [t("amendment.role.nec_tax"), none, "–", "$0"],
        [t("amendment.role.other_taxes"), "$0", "$0", "$0"],
        [t("amendment.role.total_tax"), "$9,935", "+$2,607", "$12,542"],
        [t("amendment.role.withholding"), "$10,500", "$0", "$10,500"],
        [t("amendment.role.estimated"), "$0", "$0", "$0"],
        [t("amendment.role.refundable_credits"), "$0", "$0", "$0"],
        [t("amendment.role.total_payments"), "$10,500", "$0", "$10,500"],
        [t("amendment.role.overpaid"), "$565", "−$565", "$0"],
        [t("amendment.role.owed"), "$0", "+$2,042", "$2,042"],
      ]);
      expect(await amounts(part("amendment.settlement.title").locator("dl"))).toEqual([
        [t("amendment.settlement.corrected_total_payments"), "$10,500"],
        [t("amendment.settlement.paid_with_original"), "$0"],
        [t("amendment.settlement.paid_after_filing"), "$0"],
        [t("amendment.settlement.total_paid"), "$10,500"],
        [t("amendment.settlement.original_overpayment"), "$565"],
        [t("amendment.settlement.net_payments_kept"), "$9,935"],
        [t("amendment.settlement.corrected_total_tax"), "$12,542"],
        [t("amendment.settlement.further_refund"), "$0"],
        [t("amendment.settlement.tax_to_pay_now"), "$2,607"],
      ]);
      const whole = page.locator("[aria-labelledby=amendment-new]");
      await expect(whole.getByRole("heading")).toContainText("Form 1040-NR");
      expect(await byLine(whole.locator("dl"))).toEqual({
        "1a": "$84,000", "1z": "$84,000", "9": "$84,000", "11a": "$84,000", "11b": "$84,000", "12": "$3,900", "14": "$3,900", "15": "$80,100",
        "16": "$12,542", "18": "$12,542", "22": "$12,542", "24": "$12,542", "25a": "$10,500", "25d": "$10,500", "33": "$10,500", "37": "$2,042",
      });
      await expect(part("amendment.explanation")).toContainText(
        "Form 1040-NR attached, in place of the original Form 1040: I was a nonresident alien for 2025.",
      );
      await expect(page.locator("main")).toContainText(t("amendment.fica"));
      expect(problems).toEqual([]);
    });

    test("TWO: 6,200 on the return and 6,800 on the W-2, from the PDF to the draft", async ({ page, folder, servers, problems }) => {
      test.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
      test.setTimeout(180_000);
      const { t, region, next, part, lineBox, ...go } = checkup(page, words);
      const app = await go.open(folder, servers);
      // The copy of the return, in the folder beside the workspace: once with its fields, once as printed.
      const filled = join(folder, "form.pdf");
      const printed = join(folder, "printed.pdf");
      await taxfill(app.workspace, "call", "fill_form", JSON.stringify({
        form: "f1040", jurisdiction: "federal", year: 2025, out_path: filled,
        values: { "name.first": "Quillon", "name.last": "Zyzzyva", identifying_number: "999-88-4586", "filing_status.single": true, ...SECOND.lines },
      }));
      await printForm(filled, printed);

      await go.start();
      await go.pick("us_status", t("q.us_status.option.neither"));
      await choose(region("citizenship").getByRole("combobox"), "IN");
      const visas = region("visa_periods");
      await visas.getByRole("button", { name: t("visa.path.h1b") }).click();
      await visas.getByRole("group", { name: t("visa.row", { n: 1 }) }).getByLabel(t("visa.start_date")).fill("2021-10-01");
      await next("presence");
      await region("first_entry").getByRole("textbox").fill("2021-10-01");
      await region("presence").getByRole("radio", { name: new RegExp(`^${t("presence.stayed")}`) }).check();
      await next("household");
      await go.alone("Quillon Zyzzyva", "1995-03-01");
      await next("states");
      await go.oneState("TX");
      await next("documents");
      await go.noOtherMoney(false);
      await next("earlier");
      await go.earlierForms("1040");
      await next("result");
      await expect(page.locator("main")).toContainText(t("conclusion.count.total", { total: "547 5/6" }));
      await page.getByRole("link", { name: t("return.documents.open") }).click();
      await go.w2("Example Systems", SECOND.w2);
      await page.getByRole("button", { name: t("doc.save") }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();
      await go.onTo("checkup.part.filed");

      // In Chinese the printed copy, where each amount was found by its place on the page and waits for a tick. In English
      // the form with its fields, where an amount is what the field says.
      const asPrinted = language === "zh";
      await page.getByTestId("pdf").setInputFiles(asPrinted ? printed : filled);
      await expect(h1(page)).toHaveText(t("filed.lines.title"), { timeout: 60_000 });
      for (const [line, amount] of Object.entries(SECOND.lines))
        await expect(lineBox(line), line).toHaveValue(amount.toLocaleString("en-US", { minimumFractionDigits: 2 }));
      const ticks = page.getByRole("checkbox", { name: new RegExp(`^${t("filed.lines.confirm_label", { line: ".+" })}$`) });
      await expect(ticks).toHaveCount(asPrinted ? Object.keys(SECOND.lines).length : 0);
      if (asPrinted) {
        for (const tick of await ticks.all()) await tick.check();
        await page.getByRole("checkbox", { name: t("filed.status.confirm_label") }).check();
        await page.getByRole("button", { name: t("filed.lines.read_blank_show") }).click();
        await page.getByRole("checkbox", { name: t("filed.lines.all_blank") }).check();
      }
      await go.saveLines();
      // Every line has been looked at, and no copy of the PDF was kept.
      await expect(page.getByRole("button", { name: t("filed.ticks.go") })).toHaveCount(0);
      await expect(page.locator("main [data-tick]:not(:checked)")).toHaveCount(0);
      expect(readdirSync(app.workspace, { recursive: true, encoding: "utf8" }).filter((name) => /\.pdf$/i.test(name) && !name.includes("blanks"))).toEqual([]);

      await go.onTo("history.title");
      await page.getByLabel(t("history.filed_on")).fill("2026-04-10");
      await go.answered("history.extended", "no");
      await go.answered("history.paid", "yes");
      await page.getByRole("radio", { name: t("history.payment.with_return") }).check();
      await page.getByLabel(t("history.payment.amount"), { exact: true }).fill("215");
      await page.getByLabel(t("history.payment.date")).fill("2026-04-10");
      // The return has 215 to pay, so nobody is asked for a refund.
      await expect(page.getByText(t("history.no_refund", { amount: "$215" }))).toBeVisible();
      await expect(page.getByLabel(t("history.refund"))).toHaveCount(0);
      await go.answered("history.irs_changed", "no");
      await go.answered("history.amended_before", "no");
      await go.saveHistory();

      // Round after round, no or none of these, until nothing is open.
      await go.onTo("checkup.part.questions");
      const cards = page.locator("main section[aria-labelledby$='-prompt']");
      await expect(cards.first()).toBeVisible();
      await expect(page.locator("main input:checked")).toHaveCount(0);
      const answered = t("questions.answered");
      for (let i = 0; i < 40; i++) {
        const card = cards.filter({ hasNotText: answered }).first();
        if ((await card.count()) === 0) break;
        const name = (await card.getByRole("heading", { level: 3 }).textContent())!;
        const no = card.getByRole("radio", { name: t("no"), exact: true });
        if (await no.count()) await no.check();
        else {
          await card.getByRole("checkbox").first().check(); // none of these
          await card.getByRole("button", { name: t("questions.save_list") }).click();
        }
        await expect(page.getByRole("region", { name }).getByText(answered, { exact: true })).toBeVisible();
      }
      await expect(page.getByText(t("questions.none"))).toBeVisible();

      await page.getByRole("button", { name: t("interview.next", { title: t("checkup.part.results") }) }).click();
      const summary = go.summary;
      await expect(summary).toContainText(t("formcheck.same_form", { filed: t("form.short.f1040") }));
      await expect(summary).toContainText(t("total.connection.refund_more", { refund: "$385", amount: "$600" }));
      const money = await go.unfold("results.money.title");
      expect(await amounts(money.locator("dl").nth(0))).toEqual([
        [t("results.money.total_tax"), "$6,415"], [t("results.money.total_payments"), "$6,200"], [t("results.money.owed"), "$215"],
      ]);
      expect(await amounts(money.locator("dl").nth(1))).toEqual([
        [t("results.money.total_tax"), "$6,415"], [t("results.money.total_payments"), "$6,800"], [t("results.money.refund"), "$385"],
      ]);
      // One place where it starts, line 25a, with the box of the W-2 behind it. The other five lines only follow.
      const lines = await go.unfold("results.lines.title");
      await expect(lines.getByText(t("results.lines.root"), { exact: true })).toHaveCount(1);
      await expect(lines.getByRole("heading", { level: 3 })).toContainText("25a");
      expect((await amounts(lines.locator("dl").first())).map(([, amount]) => amount)).toEqual(["$6,200", "$6,800", "+$600"]);
      await expect(lines.getByRole("button", { name: t("results.lines.followers", { count: 5 }) })).toBeVisible();
      await lines.getByRole("button", { name: t("results.lines.details") }).click();
      await expect(lines.getByRole("link", { name: /Example Systems.*2/ })).toBeVisible();

      await go.askForDraft();
      await expect(page.getByRole("heading", { name: t("amendment.refund", { amount: "$600" }) })).toBeVisible();
      const columns = Object.fromEntries((await rows(part("amendment.columns").getByRole("table"))).map(([name, ...cells]) => [name!.split(/[:：]/)[0], cells]));
      expect(columns).toEqual({
        "1": ["$68,000", "$0", "$68,000"], "2": ["$15,750", "$0", "$15,750"], "3": ["$52,250", "$0", "$52,250"], "4a": ["$0", "$0", "$0"],
        "4b": ["$0", "$0", "$0"], "5": ["$52,250", "$0", "$52,250"], "6": ["$6,415", "$0", "$6,415"], "7": ["$0", "$0", "$0"],
        "8": ["$6,415", "$0", "$6,415"], "10": ["$0", "$0", "$0"], "11": ["$6,415", "$0", "$6,415"], "12": ["$6,200", "+$600", "$6,800"],
        "13": ["$0", "$0", "$0"], "14": ["$0", "$0", "$0"], "15": ["$0", "$0", "$0"],
      });
      expect(await byLine(part("amendment.lines").locator("dl"))).toEqual({
        "16": "$215", "17": "$7,015", "18": "$0", "19": "$7,015", "20": "$0", "21": "$600", "22": "$600", "23": "$0",
      });
      expect(problems).toEqual([]);
    });
  });
}
