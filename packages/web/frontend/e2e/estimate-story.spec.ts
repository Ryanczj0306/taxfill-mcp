import { expect, type Page } from "@playwright/test";
import type { MessageKey } from "../src/i18n/en";
import { choose } from "./look";
import { h1, kept, readPages, storyTest as test } from "./real-server";
import { LANGUAGES, steps } from "./steps";

/**
 * Three people and their estimate of 2026 on `taxfill web` itself, with the pages alone. They, their employers and the
 * amounts are invented. The server and the browser take December 24, 2026 for today, or the day a test names. What is
 * expected here was worked out by hand, from the 2026 forms, their instructions and the Tax Table of Publication 1040 (2026).
 *
 * STUDENT: single, a citizen of Brazil, which has no tax treaty with the US. F-1 from August 20, 2022, on OPT from June 15,
 * 2026, in California. Five calendar years as a student do not count, 2022 to 2026, so Form 1040-NR. No Form W-2 yet, only the
 * pay stub of December 15: paid 3,000 on the 15th and on the last day of the month, 36,000 so far.
 *    One pay day is still to come, December 31: pay 36,000 + 3,000 = 39,000, income tax withheld 3,960 + 330 = 4,290,
 *    California income tax 1,440 + 120 = 1,560. There is no standard deduction, and the state tax is itemized: 39,000 - 1,560 =
 *    37,440. The Tax Table works out the row 37,400 to 37,450 at its middle, 37,425: 10% of 12,400 is 1,240.00, and 12% of
 *    the other 25,025 is 3,003.00. Together 4,243. Back: 4,290 - 4,243 = 47.
 *    Then the Form W-2 comes, with a bonus on it: pay 39,500, withheld 4,345, California 1,580. 37,920, in the table at 37,925:
 *    1,240.00 + 12% of 25,525, which is 3,063.00. Together 4,303. Back: 4,345 - 4,303 = 42.
 *
 * CHANGED: hand case e27 (packages/core/tests/data/hand_cases_2026) and the filled-in paper pk26_f1_to_h1b. From F-1 to H-1B on
 * October 1, 2026, with a new employer, in Illinois. 273 days of 2026 do not count and 92 do, so Form 1040-NR.
 *    52,000 + 31,000 = 83,000, less the state tax 2,400 + 1,700 = 4,100: 78,900, in the table at 78,925: 1,240.00, 12% of the
 *    next 38,000 is 4,560.00, 22% of the 28,525 above 50,400 is 6,275.50. Together 12,075.50, printed as 12,076.
 *    Withheld 5,500 + 4,700 = 10,200. Still owed: 1,876, more than 1,000, so a payment until January 15, 2027 is offered.
 *
 * FAMILY: the filled-in paper pk26_family_held_back. A couple on H-1B and H-4 with three children, of 20, 17 and 11 years, all
 * US citizens, filing jointly in Texas.
 *    52,000 + 14,000 = 66,000, less 32,200: 33,800, in the table at 33,825: 10% of 24,800 is 2,480.00, 12% of the 9,025 above is
 *    1,083.00. Together 3,563. One child under 17 at 2,200 and two others at 500 are 3,200, which leaves 363.
 *    Earned income credit 888 (EIC Table). It covers the tax of 363, and the other 525 are not paid to somebody on
 *    H-1B or H-4 (Schedule 3-A). Withheld 1,240 + 260 = 1,500. Back: 1,500 + 363 - 363 = 1,500.
 */
const YEAR = 2026;
const TODAY = "2026-12-24";
const STUB = {
  pay_date: "2026-12-15", gross_current: "3,000.00", gross_ytd: "36,000.00", federal_withholding_current: "330.00", federal_withholding_ytd: "3,960.00",
  state_withholding_current: "120.00", state_withholding_ytd: "1,440.00", social_security_ytd: "0", medicare_ytd: "0",
};
const PAPER = {
  "pq.tax_residence.prompt": "BR", "pq.passport_country.prompt": "BR", "pq.days_present.prompt": "365", "pq.last_return.prompt": "none", "pq.visa_changes.prompt": "none",
};
/** What an estimate never asks for, as the labels of the export page of a return to file. */
const DETAILS = ["detail.tax_id", "detail.street", "detail.routing", "detail.account"] as const;

test.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
for (const [language, words, locale] of LANGUAGES) {
  test.describe(language, () => {
    test.describe.configure({ mode: "parallel" });
    test.use({ locale, viewport: { width: language === "zh" ? 390 : 1280, height: 900 }, actionTimeout: 30_000 });
    test.setTimeout(process.env.CI ? 480_000 : 240_000);

    function person(page: Page) {
      const go = steps(page, words, YEAR);
      const { t, main, link, region } = go;
      const of = (id: string, spouse: boolean) =>
        spouse ? page.getByRole("region", { name: t(`q.${id}.prompt.spouse` as MessageKey, { year: YEAR }), exact: true }) : region(id);
      const title = t("kind.new", { year: YEAR });
      const base = () => new URL(page.url()).hash.split("/").slice(0, 3).join("/");
      return {
        ...go, of,
        async start() {
          await main.getByRole("button", { name: t("home.start_label", { title }), exact: true }).click();
          await expect(h1(page)).toHaveText(title);
          await link("return.next.identity.action").click();
        },
        /** One of the parts of the return, by its address. */
        async at(part: string, heading: string) {
          const to = `${base()}${part}`;
          await page.evaluate((hash) => void (location.hash = hash), to);
          await expect(h1(page)).toHaveText(heading);
        },
        async visas(path: string, starts: string[], ends: string[], spouse = false) {
          await of("us_status", spouse).getByRole("radio", { name: t("q.us_status.option.neither") }).check();
          const visas = of("visa_periods", spouse);
          await visas.getByRole("button", { name: t(`visa.path.${path}` as MessageKey), exact: true }).click();
          for (const [n, start] of starts.entries()) {
            const period = visas.getByRole("group", { name: t("visa.row", { n: n + 1 }) });
            await period.getByLabel(t("visa.start_date")).fill(start);
            if (ends[n]) await period.getByLabel(t("visa.end_date")).fill(ends[n]);
          }
        },
        async stayedSince(day: string, spouse = false) {
          await of("first_entry", spouse).getByRole("textbox").fill(day);
          await of("presence", spouse).getByRole("radio", { name: new RegExp(`^${t("presence.stayed")}`) }).check();
        },
        /** From the household to the result: all year in one state, nothing out of the ordinary. */
        async rest(state: string, form: string) {
          await go.next("states");
          await go.oneState(state);
          await go.next("documents");
          await go.noOtherMoney(false);
          await go.next("earlier");
          await go.earlierForms(form);
          await go.next("result");
        },
        /** In the new year somebody can have asked for more time to file, so that is asked now: from the figures to it and back. */
        async noExtension() {
          await this.at("/calculation", t("nav.calculation"));
          await main.getByRole("link", { name: t("questions.place.named", { question: t("q.extension.name") }) }).click();
          await region("extension").getByRole("checkbox", { name: t("q.none.option"), exact: true }).check();
          await go.saved();
          await main.getByRole("button", { name: t("way.back", { place: t("nav.calculation") }) }).last().click();
          await expect(h1(page)).toHaveText(t("nav.calculation"));
        },
        async paper(kind: string, payer: string, boxes: Record<string, string>, owner?: "taxpayer" | "spouse") {
          const to = `${base()}/documents/new/${kind}`;
          await page.evaluate((hash) => void (location.hash = hash), to);
          await expect(page.locator(`[id="box-${Object.keys(boxes)[0]}"]`)).toBeVisible();
          if (owner) await page.getByRole("radio", { name: t(`doc.owner.${owner}`), exact: true }).check();
          await main.getByRole("textbox").first().fill(payer);
          for (const [box, value] of Object.entries(boxes)) await page.locator(`[id="box-${box}"]`).fill(value);
        },
        async save() {
          await page.getByRole("button", { name: t("doc.save"), exact: true }).click();
          await expect(page).not.toHaveURL(/\/new\//);
        },
        async toCalculation(kind: "refund" | "owed", amount: string) {
          await page.getByRole("button", { name: t("interview.next", { title: t("nav.calculation") }) }).click();
          await expect(main).toContainText(t(`calc.head.${kind}.estimate`, { amount, year: YEAR }));
        },
        /** The estimate as a file. Every page says that it is not for filing. */
        async file(): Promise<string[]> {
          await expect(h1(page)).toHaveText(t("nav.export.estimate"));
          await expect(main.getByRole("textbox")).toHaveCount(0);
          for (const detail of DETAILS) await expect(main.getByLabel(t(detail))).toHaveCount(0);
          const download = page.waitForEvent("download", { timeout: 60_000 });
          await main.getByRole("button", { name: t("export.make.estimate"), exact: true }).click();
          const pages = await readPages(await (await download).path());
          expect(pages.filter((text) => !text.includes("NOT FOR FILING"))).toEqual([]);
          await expect(page.getByRole("heading", { name: t("export.done.title"), exact: true })).toBeFocused();
          return pages;
        },
        /** The heading of a part of the steps. */
        part: (key: MessageKey) => page.getByRole("heading", { level: 2, name: new RegExp(t(key)) }),
      };
    }

    test("STUDENT on OPT with a pay stub, and then the Form W-2", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, main, link } = go;
      const first = await go.open(folder, servers, TODAY);
      await go.see("estimate-home");
      await go.start();
      await go.visas("f1_opt", ["2022-08-20", "2026-06-15"], ["2026-06-14"]);
      await choose(go.region("citizenship").getByRole("combobox"), "BR");
      await go.next("presence");
      await go.stayedSince("2022-08-20");
      await go.next("household");
      await go.alone("Test Student", "2002-03-04");
      await go.rest("CA", "1040-NR");
      await expect(main).toContainText(t("later.estimate"));
      await go.see("estimate-result");
      await go.at("/documents", t("nav.documents"));
      await expect(main).toContainText(go.day("2027-02-01")); // January 31 is a Sunday
      await go.see("estimate-documents");
      await link("doc.enter_stub").click();
      await go.paper("paystub", "Example Harbor Software", STUB);
      await go.see("estimate-paystub");
      await go.save();
      await go.at("/questions", t("checkup.part.questions"));
      await go.answerAll({ "q.job_goes_on.prompt": t("yes"), "q.usual_gross_pay.prompt": "3000", "q.pay_frequency.prompt": t("q.pay_frequency.option.semimonthly") });
      await go.toCalculation("refund", "$47");
      await expect(page.getByRole("heading", { name: t("calc.counts.title") })).toBeVisible();
      await expect(page.getByRole("heading", { name: t("calc.not_in.title") })).toHaveCount(0);
      await expect(link("calc.ahead_go")).toHaveCount(0); // little enough comes back
      await go.see("estimate-calculation");

      // The forms, and the file at once: nothing has to be looked at or answered before.
      await go.on("calc.to_forms", "nav.forms");
      await go.see("estimate-forms");
      await go.on("nav.export.estimate", "nav.export.estimate");
      await go.see("estimate-export");
      const pages = await go.file();
      expect(pages[0]).toContain("39000");
      expect(pages[1]).toContain("4243");
      await go.see("estimate-exported");
      await go.on("steps.title.estimate", "steps.title.estimate");
      await expect(main).toContainText(go.day("2027-02-01")); // when the Form W-2 has to be there
      await expect(main).toContainText(go.day("2027-04-15"));
      await expect(go.part("steps.wait")).toBeVisible();
      await expect(go.part("steps.ahead")).toHaveCount(0);
      await expect(go.part("steps.mail")).toHaveCount(0);
      await go.see("estimate-steps");

      // Whoever wants can look at every place.
      await go.at("/forms", t("nav.forms"));
      await go.on("forms.questions.go", "paper.title");
      await expect(main).toContainText(t("paper.intro.estimate"));
      await go.see("estimate-paper");
      await go.answerAll(PAPER, "0", true);
      await go.paperDone();
      await go.lookAt(1);
      await go.see("estimate-place");
      await go.toForms();
      await go.lookAt();
      await expect(main).toContainText(t("forms.estimate.w2"));
      await go.at("", t("kind.new", { year: YEAR }));
      await expect(page.getByRole("heading", { level: 2, name: t("return.next.later.title"), exact: true })).toBeVisible();
      await go.see("estimate-overview");
      const { hash } = new URL(page.url());
      expect(kept(folder)).not.toContain("999-88");
      expect(problems).toEqual([]);

      // February 2, 2027: the Form W-2 is there. Only what rests on it has to be looked at again.
      await first.stop();
      problems.length = 0;
      await go.open(folder, servers, "2027-02-02");
      await page.evaluate((to) => void (location.hash = to), hash);
      await expect(h1(page)).toHaveText(t("kind.new", { year: YEAR }));
      await go.paper("W-2", "Example Harbor Software", { "1": "39,500.00", "2": "4,345.00", "15_state": "CA", "16": "39,500.00", "17": "1,580.00" });
      await go.save();
      await go.noExtension();
      await expect(main).toContainText(t("calc.head.refund.estimate", { amount: "$42", year: YEAR }));
      await expect(main).not.toContainText("$39,000");
      await go.at("/forms/f1040nr", t("forms.lines", { form: t("form.short.f1040nr") }));
      expect((await go.marked("changed")).sort()).toEqual(["f1040nr.16", "f1040nr.1a", "f1040nr.25a"]);
      expect((await go.marked("checked")).length).toBeGreaterThan(0);
      await go.at("/forms/sched_oi", t("forms.lines", { form: t("form.short.sched_oi") }));
      expect(await go.marked("changed")).toEqual(["sched_oi.k.no"]); // paid less than $250,000: that goes by the pay
      expect(problems).toEqual([]);
    });

    test("CHANGED from F-1 to H-1B: tax is owed, and can be paid ahead until January 15", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, main, link } = go;
      const first = await go.open(folder, servers, TODAY);
      await go.start();
      await go.visas("f1_h1b", ["2022-08-10", "2026-06-15", "2026-10-01"], ["2026-06-14", "2026-09-30"]);
      await choose(go.region("citizenship").getByRole("combobox"), "BR");
      await go.next("presence");
      await go.stayedSince("2022-08-10");
      await go.next("household");
      await go.alone("Hugo Thistlewood", "1998-09-09");
      await go.rest("IL", "1040-NR");
      await go.paper("W-2", "Example Lakefront Software LLC", { "1": "52,000.00", "2": "5,500.00", "15_state": "IL", "16": "52,000.00", "17": "2,400.00" });
      await go.save();
      await go.paper("W-2", "Example Prairie Systems Inc", { "1": "31,000.00", "2": "4,700.00", "3": "31,000.00", "4": "1,922.00", "5": "31,000.00", "6": "449.50", "15_state": "IL", "16": "31,000.00", "17": "1,700.00" });
      await go.save();
      await go.at("/questions", t("checkup.part.questions"));
      await go.answerAll({});
      await go.toCalculation("owed", "$1,876");
      await expect(main).toContainText(go.day("2027-01-15"));
      await expect(page.getByRole("heading", { name: t("calc.not_in.title") })).toBeVisible(); // the penalty
      await go.see("owed-calculation");
      await link("calc.ahead_go").click();
      await expect(h1(page)).toHaveText(t("steps.title.estimate"));
      await expect(go.part("steps.ahead")).toBeVisible();
      await expect(main).toContainText(t("steps.ahead.none.last_year", { last_year_percent: 100, high_income_percent: 110, high_income: "$150,000", before: 2025 }));
      await expect(main.getByRole("link", { name: t("steps.ahead.form", { form: "1040-ES (NR)" }) })).toHaveAttribute("href", "https://www.irs.gov/pub/irs-prior/f1040esn--2026.pdf");
      await go.see("owed-steps");
      const { hash } = new URL(page.url());
      expect(problems).toEqual([]);

      // The day after, the offer is gone.
      await first.stop();
      problems.length = 0;
      await go.open(folder, servers, "2027-01-16");
      await page.evaluate((to) => void (location.hash = to), hash);
      await expect(h1(page)).toHaveText(t("steps.title.estimate"));
      await go.noExtension();
      await go.at("/export/steps", t("steps.title.estimate"));
      await expect(main).toContainText(t("steps.wait.in"));
      await expect(go.part("steps.wait")).toBeVisible();
      await expect(go.part("steps.ahead")).toHaveCount(0);
      expect(problems).toEqual([]);
    });

    test("FAMILY on H-1B and H-4: a part of the credits is not paid", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, main, link, region, of } = go;
      await go.open(folder, servers, TODAY);
      await go.start();
      await go.visas("h1b", ["2019-10-01"], []);
      await choose(region("citizenship").getByRole("combobox"), "IN");
      await go.next("presence");
      await go.stayedSince("2019-10-01");
      await go.next("household");
      await region("name").getByRole("textbox").fill("Dev Maplecroft");
      await region("birth_date").locator("input").fill("1980-03-22");
      await region("marital_status").getByRole("radio", { name: new RegExp(`^${t("q.marital_status.option.married")}`) }).check();
      await of("name", true).getByRole("textbox").fill("Asha Maplecroft");
      await go.pick("dependents", t("yes"));
      const children = region("dependents");
      for (const [n, name, born] of [[1, "Tara Maplecroft", "2006-04-18"], [2, "Kiran Maplecroft", "2009-09-02"], [3, "Nila Maplecroft", "2015-06-11"]] as const) {
        const child = children.locator(`li[data-row="${n - 1}"]`);
        if ((await child.count()) === 0) await children.getByRole("button", { name: t("dependents.add") }).click();
        await child.getByLabel(t("dependents.name")).fill(name);
        await child.getByLabel(t("dependents.relationship")).selectOption("child");
        await child.getByLabel(t("dependents.born")).fill(born);
        await child.getByLabel(t("dependents.has_ssn")).selectOption("yes");
        await child.getByLabel(t("dependents.us_status")).selectOption("us");
      }
      await go.pick("child_care", t("no"));
      await go.rest("TX", "1040");
      await go.link("step.status").click();
      await go.visas("h4", ["2019-10-01"], [], true);
      await region("ever_in_us").getByRole("radio", { name: t("yes"), exact: true }).check();
      await go.next("presence");
      await go.stayedSince("2019-10-01", true);
      await go.saved();
      await go.paper("W-2", "Example Bridge Works", { "1": "52,000.00", "2": "1,240.00", "3": "52,000.00", "4": "3,224.00", "5": "52,000.00", "6": "754.00" }, "taxpayer");
      await go.save();
      await go.paper("W-2", "Example Corner Bakery", { "1": "14,000.00", "2": "260.00", "3": "14,000.00", "4": "868.00", "5": "14,000.00", "6": "203.00" }, "spouse");
      await go.save();
      await go.at("/questions", t("checkup.part.questions"));
      const answers = { "q.filing_status.prompt": t("q.filing_status.option.married_filing_jointly"), "q.can_be_claimed.prompt": t("yes"), "q.lived_with_you.prompt": t("yes"),
        "q.resident_all_year.prompt": t("yes"), "q.lived_with_you_in_us.prompt": t("yes"), "q.full_time_student.prompt.dependent": t("yes"),
        "q.ssn_valid_for_work.prompt": t("yes"), "q.ssn_valid_for_work.prompt.spouse": t("yes"), "q.ssn_valid_for_work.prompt.dependent": t("yes"),
        "q.main_home_in_us.prompt": t("yes"), "q.main_home_in_us.prompt.spouse": t("yes") };
      await go.answerAll(answers);
      await link("questions.place.questionnaire").click(); // the age of the spouse, now that the income is known
      await of("birth_date", true).locator("input").fill("1982-11-05");
      await go.saved();
      await main.getByRole("button", { name: t("way.back", { place: t("checkup.part.questions") }) }).click();
      await expect(h1(page)).toHaveText(t("checkup.part.questions"));
      await go.answerAll(answers);
      await go.toCalculation("refund", "$1,500");
      await expect(main).toContainText(t("note.federal_public_benefit_not_paid", { amount: "$525" }));
      await go.see("family-estimate");
      await go.on("calc.to_forms", "nav.forms");
      await expect(main).toContainText(t("form.sched_3a"));
      await expect(main).toContainText(t("forms.hand.title.estimate")); // Schedule EIC, which TaxFill does not fill in
      await go.see("family-estimate-forms");
      await go.at("/forms/sched_3a", t("forms.lines", { form: t("form.short.sched_3a") }));
      await expect(main).toContainText("$888");
      await expect(main).toContainText("$525");
      await go.see("family-estimate-3a");
      expect(problems).toEqual([]);
    });
  });
}
