import { expect, type Page } from "@playwright/test";
import type { MessageKey } from "../src/i18n/en";
import { h1, kept, readPages, storyTest as test, type App } from "./real-server";
import { LANGUAGES, steps } from "./steps";

/**
 * Eight people on `taxfill web` itself, from the first page to the paper, with the pages alone. They, their employers and
 * the amounts are invented. What is expected here was worked out by hand, from the 2025 forms, instructions and Tax Table.
 *
 * WORKER: single, a US citizen, in Texas. W-2: pay 68,000, withheld 6,800.
 *    68,000 - 15,750 = 52,250. The Tax Table works out the row 52,250 to 52,300 at its middle, 52,275: 10% of 11,925 is
 *    1,192.50, 12% of the next 36,550 is 4,386.00, and 22% of the 3,800 above 48,475 is 836.00. Together 6,414.50, printed
 *    as 6,415. Back: 6,800 - 6,415 = 385.
 *
 * AMENDING: the same person and W-2. The return that was sent says 6,200 withheld.
 *    To pay as filed: 6,415 - 6,200 = 215. New: 385 back. The change: 215 + 385 = 600, line 22 of Form 1040-X.
 *
 * STUDENT: single, a citizen of Brazil, which has no tax treaty with the US. F-1 from August 20, 2021, on OPT from June
 * 2025, in California. Five calendar years as a student do not count, 2021 to 2025, so Form 1040-NR. W-2: pay 60,000, income
 * tax withheld 8,200, California income tax 2,500.
 *    There is no standard deduction, and the state income tax is itemized: 60,000 - 2,500 = 57,500, in the table at 57,525:
 *    1,192.50 + 4,386.00 + 22% of 9,050, which is 1,991.00. Together 7,569.50, printed as 7,570. Back: 8,200 - 7,570 = 630.
 *
 * MISTAKEN: the same person and W-2, but Form 1040 was sent, with the standard deduction.
 *    60,000 - 15,750 = 44,250, in the table at 44,275: 1,192.50 + 12% of 32,350, which is 3,882.00. Together 5,074.50, printed
 *    as 5,075. That brought 8,200 - 5,075 = 3,125, and 630 is right: 3,125 - 630 = 2,495 to pay, the same as 7,570 - 5,075.
 *
 * FAMILY: a couple, both US citizens, with children born in 2016 and 2020, filing jointly in Texas. One W-2: pay 110,000,
 * withheld 6,000.
 *    110,000 - 31,500 = 78,500, in the table at 78,525: 10% of 23,850 is 2,385.00, 12% of the 54,675 above is 6,561.00,
 *    together 8,946. Two children at 2,200 are 4,400: 8,946 - 4,400 = 4,546. Back: 6,000 - 4,546 = 1,454.
 *    Then box 1 turns out to be 112,000: 80,500, at 80,525: 2,385.00 + 12% of 56,675, which is 6,801.00, together 9,186.
 *    9,186 - 4,400 = 4,786. Back: 6,000 - 4,786 = 1,214.
 *
 * ARRIVING: single, a citizen of India, first in the US on May 1, 2025, on H-1B from then on. 245 days in 2025, more than 183: a
 * tax resident from May 1 (Pub. 519, chapter 1), a nonresident before, without income then. W-2: pay 60,000, withheld 8,800.
 *    No standard deduction in such a year (Pub. 519, chapter 6), and Texas has no income tax: 60,000, in the table at 60,025:
 *    1,192.50 + 4,386.00 + 22% of 11,550, which is 2,541.00. Together 8,119.50, printed as 8,120. Back: 8,800 - 8,120 = 680.
 *
 * FREELANCE: the worker, with a business beside the job. TaxFill does not work that out.
 *
 * STUDYING: single, a citizen of Brazil, on F-1 since August 15, 2023, without any income. No Form 1040-NR (its Instructions
 * (2025), p. 7, Exceptions), but Form 8843, by June 15, 2026. Then a W-2 turns up after all: pay 24,000, withheld 2,600.
 *    There is no standard deduction, and no state tax is entered: 24,000, in the table at 24,025: 1,192.50 + 12% of 12,100, which is 1,452.00.
 *    Together 2,644.50, printed as 2,645. To pay: 2,645 - 2,600 = 45.
 */
const pay = (wages: string, withheld: string, social: string, medicare: string) => ({ "1": wages, "2": withheld, "3": wages, "4": social, "5": wages, "6": medicare });
const W2 = {
  worker: pay("68,000.00", "6,800.00", "4,216.00", "986.00"),
  student: { "1": "60,000.00", "2": "8,200.00", "15": "CA", "16": "60,000.00", "17": "2,500.00" },
  family: pay("110,000.00", "6,000.00", "6,820.00", "1,595.00"),
  family_now: pay("112,000.00", "6,000.00", "6,944.00", "1,624.00"),
  arriving: pay("60,000.00", "8,800.00", "3,720.00", "870.00"),
};
const SENT = {
  amending: { "1a": 68000, "9": 68000, "11a": 68000, "12e": 15750, "15": 52250, "16": 6415, "24": 6415, "25a": 6200, "25d": 6200, "33": 6200, "37": 215 },
  mistaken: { "1a": 60000, "9": 60000, "11a": 60000, "12e": 15750, "15": 44250, "16": 5075, "24": 5075, "25a": 8200, "25d": 8200, "33": 8200, "34": 3125 },
};
/** The paper's own questions of somebody from Brazil, who changed nothing about the visa and never left. */
const PAPER = {
  "pq.tax_residence.prompt": "BR", "pq.passport_country.prompt": "BR", "pq.days_present.prompt": "365", "pq.last_return.prompt": "none", "pq.visa_changes.prompt": "none",
  "pq.change_reason.prompt": "I copied the wrong amount of tax withheld.",
};
const DETAILS = { tax_id: "999-88-4586", occupation: "Beekeeper", street: "77 Quagmire Row", city: "Springfield", zip: "78701", phone: "512-555-0142",
  email: "quillon@example.com", routing: "123456780", account: "0099417722" } as const;
/** Typed for the file, and in no other place afterwards. A checksum in the files can have the digits of the ZIP code in it. */
const SECRET = /999-?88-?4586|Beekeeper|Quagmire|(?<![0-9a-f])78701(?![0-9a-f])|555-0142|quillon@example|123456780|0099417722/;
/** On the paper an amount has no comma. */
const printed = (page: string | undefined, ...texts: string[]) => expect(texts.filter((text) => !page?.includes(text))).toEqual([]);
/** One width to go through all of it. What `see` looks at, it looks at in both. */
const WIDTH = { zh: 390, en: 1280 };

test.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
for (const [language, words, locale] of LANGUAGES) {
  test.describe(language, () => {
    test.describe.configure({ mode: "parallel" });
    test.use({ locale, viewport: { width: WIDTH[language], height: 900 }, actionTimeout: 30_000 });
    test.setTimeout(process.env.CI ? 480_000 : 240_000);

    function person(page: Page) {
      const go = steps(page, words);
      const { t, main, link } = go;
      return {
        ...go,
        async start(kind: "new" | "checkup" | "amend") {
          const title = t(`kind.${kind}`, { year: 2025 });
          if (kind !== "amend") await main.getByRole("button", { name: t("home.start_label", { title }), exact: true }).click();
          else {
            await page.getByRole("button", { name: t("home.choose_year") }).click();
            await page.getByRole("dialog").getByRole("button", { name: t("create.submit") }).click();
          }
          await expect(h1(page)).toHaveText(title);
          await link("return.next.identity.action").click();
        },
        async toOverview(kind: "new" | "checkup" | "amend") {
          await link(`kind.${kind}`, { year: 2025 }).click();
          await expect(h1(page)).toHaveText(t(`kind.${kind}`, { year: 2025 }));
        },
        step: (key: MessageKey, amount: string) => main.getByRole("button", { name: `${t(key)} ${amount}`, exact: true }),
        nextStep: (key: MessageKey) => expect(page.getByRole("heading", { level: 2, name: t(key), exact: true })).toBeVisible(),

        /** Who the person is. */
        async single() {
          await go.pick("us_status", t("q.us_status.option.citizen"));
          await go.next("household");
          await this.rest("Quillon Zyzzyva", "1995-03-01", "TX", "1040");
        },
        async student() {
          await go.pick("us_status", t("q.us_status.option.neither"));
          await go.region("citizenship").getByRole("combobox").selectOption("BR");
          const visas = go.region("visa_periods");
          await visas.getByRole("button", { name: t("visa.path.f1_opt") }).click();
          const period = (n: number) => visas.getByRole("group", { name: t("visa.row", { n }) });
          await period(1).getByLabel(t("visa.start_date")).fill("2021-08-20");
          await period(1).getByLabel(t("visa.end_date")).fill("2025-06-14");
          await period(2).getByRole("button", { name: t("visa.use_day_after", { date: go.day("2025-06-15") }) }).click();
          await this.stayedSince("2021-08-20");
          await this.rest("Test Student", "2002-03-04", "CA", "1040-NR");
        },
        async stayedSince(day: string) {
          await go.next("presence");
          await go.region("first_entry").getByRole("textbox").fill(day);
          await go.region("presence").getByRole("radio", { name: new RegExp(`^${t("presence.stayed")}`) }).check();
          await go.next("household");
        },
        /** From the household on: alone, all year in one state, nothing out of the ordinary. */
        async rest(name: string, born: string, state: string, form: string) {
          await go.alone(name, born);
          await go.next("states");
          await go.oneState(state);
          await this.toResult(form);
        },
        async toResult(form: string) {
          await go.next("documents");
          await go.noOtherMoney(false);
          await go.next("earlier");
          await go.earlierForms(form);
          await go.next("result");
        },
        /** The W-2, and on to `next`. */
        async papers(employer: string, boxes: Record<string, string>, next: MessageKey) {
          await link("return.documents.open").click();
          await go.saveW2(employer, boxes);
          if (await link("doc.back_to_list").count()) await link("doc.back_to_list").click();
          await main.getByRole("link", { name: t("interview.next", { title: t(next) }) }).click();
          await expect(h1(page)).toHaveText(t(next));
        },
        async toCalculation(head: MessageKey, amount: string) {
          await page.getByRole("button", { name: t("interview.next", { title: t("nav.calculation") }) }).click();
          await expect(main).toContainText(t(head, { amount }));
        },
        /** The return that was sent, line by line, and what happened to it. */
        async sent(lines: Record<string, number>, filedOn: string, more: () => Promise<void>) {
          await link("filed.typed.action").click();
          await page.getByRole("radio", { name: t("form.f1040") }).check();
          await page.getByRole("radio", { name: t("q.filing_status.option.single"), exact: true }).check();
          for (const [line, amount] of Object.entries(lines)) await page.locator(`[id="line-f1040-${line}"]`).fill(String(amount));
          await page.getByRole("button", { name: t("filed.lines.rest_blank") }).click();
          await page.getByRole("button", { name: t("filed.save") }).click();
          await main.getByRole("link", { name: t("interview.next", { title: t("history.title") }) }).click();
          await page.getByLabel(t("history.filed_on")).fill(filedOn);
          await this.said("history.extended", "no");
          await more();
          await this.said("history.irs_changed", "no");
          await this.said("history.amended_before", "no");
          await page.getByRole("button", { name: t("history.save") }).click();
          await main.getByRole("link", { name: t("interview.next", { title: t("checkup.part.questions") }) }).click();
        },
        said: (key: MessageKey, answer: MessageKey) =>
          page.getByRole("radiogroup", { name: t(key), exact: true }).getByRole("radio", { name: t(answer), exact: true }).check(),
        /** The draft of the amended return, whose open lines are all blank on the return that was sent. */
        async draft(amount: string) {
          await expect(main).toContainText(amount);
          await main.getByRole("button", { name: t("amendment.open.blank"), exact: true }).click();
          await expect(main.getByRole("button", { name: t("amendment.open.blank"), exact: true })).toHaveCount(0);
          await expect(main.locator("#amendment-draft")).toBeVisible();
        },

        /** The details of one person, the pen, and the file. */
        async export(button: MessageKey, details: Partial<Record<keyof typeof DETAILS, string>> = {}): Promise<string[]> {
          for (const [name, value] of Object.entries(details)) await main.locator(`[id$=".${name}"], #detail-${name}`).first().fill(value);
          for (const box of await main.getByRole("checkbox", { name: t("export.hand.will") }).all()) await box.check();
          const download = page.waitForEvent("download", { timeout: 60_000 });
          await main.getByRole("button", { name: t(button), exact: true }).click();
          const pages = await readPages(await (await download).path());
          const drafts = pages.filter((text) => text.includes("DRAFT - NOT CHECKED - DO NOT FILE"));
          expect(drafts).toHaveLength(button === "export.make.draft" ? pages.length : 0);
          return pages;
        },
        /** Nothing of what was typed for the file is in a file of TaxFill's, in what it writes, or in the browser. */
        async leavesNothing(folder: string, servers: App[]) {
          expect(kept(folder)).not.toMatch(SECRET);
          expect(servers.map((app) => app.wrote()).join()).not.toMatch(SECRET);
          const browser = await page.evaluate(async () => JSON.stringify([
            { ...localStorage }, { ...sessionStorage }, document.cookie, history.state, location.href, document.title, await indexedDB.databases(), await caches.keys(),
          ]));
          expect(browser).not.toMatch(SECRET);
        },
      };
    }

    test("WORKER: from the home card to the paper to sign, and what to do with it", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, main } = go;
      await go.open(folder, servers);
      await go.see("home");
      await go.start("new");
      await go.single();
      await go.papers("Example Systems", W2.worker, "checkup.part.questions");
      await go.answerAll({});
      await go.toCalculation("calc.head.refund", "$385");
      await go.see("worker-calculation");
      await go.link("calc.paper_go").click();
      await go.answerAll({});
      await go.paperDone();
      await go.see("worker-forms");
      await go.lookAt(1);
      await go.see("worker-place");
      await go.toForms();
      await go.lookAt();
      await expect(main).toContainText(t("export.open.none"));
      await go.see("worker-forms-done");

      await go.on("forms.export", "nav.export");
      await main.getByRole("button", { name: t("export.names.use", { name: "Quillon Zyzzyva" }) }).click();
      await main.getByLabel(t("detail.state"), { exact: true }).selectOption("TX");
      await main.getByRole("radio", { name: t("export.bank.checking") }).check();
      await go.see("worker-export");
      const pages = await go.export("export.make.final", DETAILS);
      expect(pages).toHaveLength(2);
      printed(pages[0], "Quillon", "Zyzzyva", "77 Quagmire Row", "Springfield", "78701", "68000");
      printed(pages[1], "52250", "6415", "6800", "385", "Beekeeper");
      await expect(page.getByRole("heading", { name: t("export.done.title"), exact: true })).toBeFocused();
      await go.see("worker-exported");

      await go.on("export.done.steps", "steps.title");
      await expect(main).toContainText(t("steps.ask.told")); // the state and the account of the export
      await expect(main.getByLabel(t("steps.ask.where"))).toHaveValue("TX");
      await expect(main.getByRole("radio", { name: t("steps.ask.yes"), exact: true })).toBeChecked();
      await expect(main.locator("address").first()).toContainText("Austin, TX 73301-0002"); // Instructions for Form 1040 (2025)
      await go.see("worker-steps");
      await go.leavesNothing(folder, servers);
      expect(problems).toEqual([]);
    });

    test("STUDENT on OPT: Form 1040-NR", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, main } = go;
      await go.open(folder, servers);
      await go.start("new");
      await go.student();
      await go.see("student-result");
      await go.papers("Example LLC", W2.student, "checkup.part.questions");
      await go.see("student-questions");
      await go.answerAll({});
      await go.toCalculation("calc.head.refund", "$630");
      // Each step comes to the line of the form that was worked out by hand.
      await expect(go.step("calc.step.taxable", "$57,500")).toBeVisible();
      await go.step("calc.step.deduction", "−$2,500").click();
      await go.step("calc.step.tax", "$7,570").click();
      await page.locator("#step-tax-panel summary").first().click();
      await go.see("student-calculation");
      await go.link("calc.paper_go").click();
      await expect(h1(page)).toHaveText(t("paper.title"));
      await go.see("student-paper");
      await go.answerAll(PAPER);
      await go.see("student-paper-done");
      await main.getByRole("link", { name: t("way.back", { place: t("nav.calculation") }) }).last().click();
      await expect(h1(page)).toHaveText(t("nav.calculation"));
      await expect(go.link("calc.paper_go")).toHaveCount(0);
      await go.toOverview("new");
      await go.nextStep("return.next.calculation.title");
      await go.on("return.forms.open", "nav.forms");
      await go.see("student-forms");
      expect(problems).toEqual([]);
    });

    test("MISTAKEN: Form 1040 was sent, Form 1040-NR was due, and the amended return to mail", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, main } = go;
      await go.open(folder, servers);
      await go.start("checkup");
      await go.student();
      await go.papers("Example LLC", W2.student, "checkup.part.filed");
      await go.sent(SENT.mistaken, "2026-03-20", async () => {
        await go.said("history.paid", "history.paid_none");
        await page.getByLabel(t("history.refund")).fill("3125");
      });
      await go.answerAll({});
      await page.getByRole("button", { name: t("interview.next", { title: t("checkup.part.results") }) }).click();
      await expect(main).toContainText(t("total.connection.received", { amount: "$3,125" }));
      await expect(main).toContainText("$2,495");
      await go.see("mistaken-results");
      await go.on("results.next.draft", "amendment.title");
      await go.draft("$2,495");
      await go.see("mistaken-draft");
      await go.on("amendment.to_forms", "nav.forms");
      await go.on("forms.questions.go", "paper.title");
      await go.answerAll(PAPER);
      await go.paperDone();
      await expect(main).toContainText(t("forms.start"));
      await go.see("mistaken-forms");
      // A look at the W-2 behind an amount leads back to the same place of the amended return.
      await go.lookAt(1);
      await main.getByRole("button", { name: t("forms.not_right") }).click();
      const { hash } = new URL(page.url());
      await main.getByRole("link", { name: /Example LLC/ }).first().click();
      await main.getByRole("link", { name: t("way.back", { place: t("nav.forms") }) }).first().click();
      await expect(main).toContainText(t("forms.back.title"));
      expect(new URL(page.url()).hash).toBe(hash);
      await go.toForms();
      await go.lookAt();
      await go.on("forms.export", "nav.export");
      await go.see("mistaken-export");
      const pages = await go.export("export.make.final", { tax_id: DETAILS.tax_id, street: DETAILS.street });
      printed(pages[0], "1040-X", "77 Quagmire Row");
      printed(pages.join("\n"), "1040-NR", "SCHEDULE OI", "8843", "7570");
      await go.see("mistaken-exported");
      await go.on("export.done.steps", "steps.title");
      await main.getByLabel(t("steps.ask.where")).selectOption("CA");
      await main.getByRole("radio", { name: t("steps.ask.pay_check") }).check();
      await expect(main.locator("address").first()).toContainText("Austin, TX 73301-0215"); // Instructions for Form 1040-X, "Where To File"
      await expect(main).toContainText("$2,495");
      await go.see("mistaken-steps");
      await go.leavesNothing(folder, servers);
      expect(problems).toEqual([]);
    });

    test("AMENDING: 6,200 on the return and 6,800 on the W-2", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, main } = go;
      await go.open(folder, servers);
      await page.getByRole("button", { name: t("home.choose_year") }).click();
      await go.see("amend-dialog");
      await page.keyboard.press("Escape");
      await go.start("amend");
      await go.single();
      await go.papers("Example Systems", W2.worker, "checkup.part.filed");
      await go.sent(SENT.amending, "2026-04-10", async () => {
        await go.said("history.paid", "yes");
        await page.getByRole("radio", { name: t("history.payment.with_return") }).check();
        await page.getByLabel(t("history.payment.amount"), { exact: true }).fill("215");
        await page.getByLabel(t("history.payment.date")).fill("2026-04-10");
      });
      await go.answerAll({});
      await go.toOverview("amend");
      await go.nextStep("return.next.amended.title");
      await go.see("amend-overview");
      await go.on("return.next.amended.action", "amendment.title");
      await go.draft("$600");
      await go.see("amend-draft");
      await go.on("amendment.to_forms", "nav.forms");
      await go.on("forms.questions.go", "paper.title");
      await go.answerAll(PAPER);
      await go.paperDone();
      await go.lookAt();
      await go.see("amend-forms");
      await go.on("forms.export", "nav.export");
      const pages = await go.export("export.make.final", { tax_id: DETAILS.tax_id });
      printed(pages[0], "1040-X", "68000", "6200", "6800", "600");
      printed(pages.join("\n"), "wrong amount of tax withheld");
      await go.on("export.done.steps", "steps.title");
      await main.getByLabel(t("steps.ask.where")).selectOption("TX");
      await expect(main.locator("address").first()).toContainText("Austin, TX 73301-0052"); // Instructions for Form 1040-X, "Where To File"
      await go.see("amend-steps");
      await go.leavesNothing(folder, servers);
      expect(problems).toEqual([]);
    });

    test("FAMILY: a draft with places left open, then another W-2 after half of them", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, region, main } = go;
      await go.open(folder, servers);
      await go.start("new");
      await go.pick("us_status", t("q.us_status.option.citizen"));
      await go.next("household");
      await region("name").getByRole("textbox").fill("Sam Example");
      await region("birth_date").locator("input").fill("1985-03-04");
      await region("marital_status").getByRole("radio", { name: new RegExp(`^${t("q.marital_status.option.married")}`) }).check();
      const spouse = (id: string) => page.getByRole("region", { name: t(`q.${id}.prompt.spouse` as MessageKey, { year: 2025 }), exact: true });
      await spouse("name").getByRole("textbox").fill("Kim Example");
      await go.pick("dependents", t("yes"));
      const children = region("dependents");
      for (const [n, name, born] of [[1, "Robin Example", "2016-02-03"], [2, "Alex Example", "2020-07-08"]] as const) {
        const child = children.locator(`li[data-row="${n - 1}"]`);
        if ((await child.count()) === 0) await children.getByRole("button", { name: t("dependents.add") }).click();
        await child.getByLabel(t("dependents.name")).fill(name);
        await child.getByLabel(t("dependents.relationship")).selectOption("child");
        await child.getByLabel(t("dependents.born")).fill(born);
        await child.getByLabel(t("dependents.has_ssn")).selectOption("yes");
        await child.getByLabel(t("dependents.us_status")).selectOption("us");
      }
      await go.see("family-household");
      await go.pick("child_care", t("no"));
      await go.next("states");
      await go.oneState("TX");
      await go.toResult("1040");
      await go.see("family-result");
      // Whether the spouse is a citizen too is asked in the first step, once there is a spouse.
      await go.link("step.status").click();
      await spouse("us_status").getByRole("radio", { name: t("q.us_status.option.citizen") }).check();
      await go.saved();
      await page.goto(page.url().replace(/identity.*/, "identity/result"));
      await go.papers("Example Works", W2.family, "checkup.part.questions");
      await go.see("family-questions");
      await go.answerAll({ "q.filing_status.prompt": t("q.filing_status.option.married_filing_jointly"), "q.can_be_claimed.prompt": t("yes"), "q.lived_with_you.prompt": t("yes"),
        "q.ssn_valid_for_work.prompt": t("yes"), "q.ssn_valid_for_work.prompt.spouse": t("yes"), "q.ssn_valid_for_work.prompt.dependent": t("yes") });
      // A joint return needs the age of both, which has its place among the questions about the household.
      await go.link("questions.place.questionnaire").click();
      await spouse("birth_date").locator("input").fill("1986-05-06");
      await go.saved();
      await main.getByRole("button", { name: t("way.back", { place: t("checkup.part.questions") }) }).click();
      await expect(h1(page)).toHaveText(t("checkup.part.questions"));
      await go.toCalculation("calc.head.refund", "$1,454");
      await go.see("family-calculation");
      await go.link("calc.paper_go").click();
      await go.see("family-paper");
      await go.answerAll({});
      await go.paperDone();

      // Half of the places, and a draft that says so.
      await go.lookAt(4);
      await go.toForms();
      await go.see("family-forms");
      await go.on("forms.export", "nav.export");
      await go.see("family-export");
      const pages = await go.export("export.make.draft", { tax_id: DETAILS.tax_id });
      printed(pages[0], "110000");
      await go.see("family-exported");
      // The way on is to what is open. The steps of a draft are not offered, and have no address.
      await expect(go.link("export.done.steps")).toHaveCount(0);
      await page.evaluate(() => void (location.hash += "/steps"));
      await expect(h1(page)).toHaveText(t("steps.title"));
      await expect(main.locator("address")).toHaveCount(0);
      await go.see("family-steps");

      // Box 1 was read wrongly: from its line to the W-2 and back to the line.
      await go.on("nav.export", "nav.export");
      await go.on("nav.forms", "nav.forms");
      await main.locator('a[href$="/forms/f1040"]').click();
      await expect(h1(page)).toHaveText(t("forms.lines", { form: t("form.short.f1040") }));
      expect(await go.marked("checked")).toEqual(["f1040.1a", "f1040.12e", "f1040.16", "f1040.25a"]);
      await go.see("family-lines");
      await main.locator('a[href$="/forms/f1040.1a"]').click();
      await main.getByRole("button", { name: t("forms.not_right") }).click();
      await main.getByRole("link", { name: /Example Works/ }).first().click();
      for (const [number, amount] of Object.entries(W2.family_now)) await go.box(number).fill(amount);
      await page.getByRole("button", { name: t("doc.save"), exact: true }).click();
      await main.getByRole("link", { name: t("way.back", { place: t("nav.forms") }) }).first().click();
      await expect(main).toContainText(t("forms.changed.title"));
      await expect(main).toContainText(t("forms.changed.value", { what: "", before: "$110,000", now: "$112,000" }));
      await go.see("family-place-changed");
      // The pay and the tax on it are asked again. The standard deduction and the tax withheld do not rest on box 1.
      await go.toForms();
      await main.locator('a[href$="/forms/f1040"]').click();
      await expect(h1(page)).toHaveText(t("forms.lines", { form: t("form.short.f1040") }));
      expect(await go.marked("changed")).toEqual(["f1040.1a", "f1040.16"]);
      expect(await go.marked("checked")).toEqual(["f1040.12e", "f1040.25a"]);
      await main.getByRole("link", { name: t("forms.all") }).click();
      await go.lookAt();
      await go.on("forms.export", "nav.export");
      const again = await go.export("export.make.final", { tax_id: DETAILS.tax_id });
      printed(again[0], "112000");
      printed(again[1], "9186", "4786", "1214");
      await go.leavesNothing(folder, servers);
      expect(problems).toEqual([]);
    });

    test("ARRIVING in May: a year with two parts", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t } = go;
      await go.open(folder, servers);
      await go.start("new");
      await go.pick("us_status", t("q.us_status.option.neither"));
      await go.region("citizenship").getByRole("combobox").selectOption("IN");
      const visas = go.region("visa_periods");
      await visas.getByRole("button", { name: t("visa.path.h1b") }).click();
      await visas.getByRole("group", { name: t("visa.row", { n: 1 }) }).getByLabel(t("visa.start_date")).fill("2025-05-01");
      await go.stayedSince("2025-05-01");
      await go.alone("Test Arrival", "1996-07-08");
      await go.next("states");
      await go.oneState("TX", "2025-05-01");
      await go.toResult("not_filed");
      await go.see("arriving-result");
      await go.papers("Example Labs", W2.arriving, "checkup.part.questions");
      await go.answerAll({});
      await go.toCalculation("calc.head.refund", "$680");
      await go.see("arriving-calculation");
      await go.link("calc.paper_go").click();
      await go.answerAll(PAPER);
      await go.see("arriving-paper-done");
      await go.paperDone();
      await go.see("arriving-forms");
      await go.lookAt();
      await go.on("forms.export", "nav.export");
      const pages = await go.export("export.make.final", { tax_id: DETAILS.tax_id });
      printed(pages[0], "Dual", "60000");
      printed(pages.join("\n"), "8120", "680", "1040-NR", "SCHEDULE OI");
      await go.on("export.done.steps", "steps.title");
      await go.see("arriving-steps");
      await go.leavesNothing(folder, servers);
      expect(problems).toEqual([]);
    });

    test("FREELANCE: what TaxFill does not work out is said, and nothing leads to an empty page", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, main } = go;
      await go.open(folder, servers);
      await go.start("new");
      await go.single();
      await go.papers("Example Systems", W2.worker, "checkup.part.questions");
      await go.answerAll({ "q.other_items.prompt": t("q.other_items.option.self_employment") });
      await go.see("freelance-questions");
      await page.getByRole("button", { name: t("interview.next", { title: t("nav.calculation") }) }).click();
      await expect(h1(page)).toHaveText(t("nav.calculation"));
      const said = main.getByRole("region", { name: t("results.not_covered.title") });
      await expect(said).toContainText(t("q.other_items.option.self_employment"));
      await go.see("freelance-calculation");
      for (const part of ["forms", "export"] as const) {
        await page.evaluate((to) => void (location.hash = location.hash.replace("calculation", to).replace("forms", to)), part);
        await expect(h1(page)).toHaveText(t(`nav.${part}`));
        await expect(said).toBeVisible();
      }
      // It can have been ticked by mistake, so the way to the answer stands beside it.
      await said.getByRole("link").click();
      await expect(page).toHaveURL(/questions\/.*other_items\?back=export$/);
      const card = main.locator("section[aria-labelledby$='-prompt']").filter({ hasText: t("q.other_items.option.self_employment") });
      await card.getByRole("checkbox", { name: t("questions.none_of_these") }).check();
      await card.getByRole("button", { name: t("questions.save_list") }).click();
      await page.getByRole("button", { name: t("way.back", { place: t("nav.export") }) }).click();
      await expect(h1(page)).toHaveText(t("nav.export"));
      await expect(main.getByRole("heading", { name: t("export.make.title") })).toBeVisible();
      await expect(said).toHaveCount(0);
      await go.see("freelance-export");
      await go.on("nav.forms", "nav.forms");
      await go.toOverview("new");
      await go.see("freelance-overview");
      expect(problems).toEqual([]);
    });

    test("STUDYING without income: perhaps no return, only Form 8843, until there is a W-2", async ({ page, folder, servers, problems }) => {
      const go = person(page);
      const { t, main } = go;
      await go.open(folder, servers, "2026-06-15");
      await go.start("new");
      const own = new URL(page.url()).hash.split("/identity")[0]!;
      const to = async (path: string, title: MessageKey) => {
        await page.evaluate((hash) => void (location.hash = hash), own + path);
        await expect(h1(page)).toHaveText(t(title, { year: 2025 }));
      };
      await go.pick("us_status", t("q.us_status.option.neither"));
      await go.region("citizenship").getByRole("combobox").selectOption("BR");
      const visas = go.region("visa_periods");
      await visas.getByRole("button", { name: t("visa.path.f1"), exact: true }).click();
      await visas.getByRole("group", { name: t("visa.row", { n: 1 }) }).getByLabel(t("visa.start_date")).fill("2023-08-15");
      await go.stayedSince("2023-08-15");
      await go.rest("Test Student", "2004-03-04", "TX", "not_filed");
      // There is no paper to enter, so the way goes on to the questions: "no" to a Form W-2, to a job, and to other income.
      await to("", "kind.new");
      await go.nextStep("return.next.documents.title");
      await go.see("studying-no-paper");
      await go.on("return.next.documents.none", "checkup.part.questions");
      await expect(main).not.toContainText(t("q.any_job.prompt", { year: 2025 })); // only after the "no" to the form
      await go.answerAll({});

      const title = page.getByRole("heading", { level: 2, name: t("calc.no_return.title"), exact: true });
      await to("", "kind.new");
      await go.nextStep("return.next.only_8843.title");
      await go.see("studying-overview");
      await go.on("return.next.only_8843.action", "nav.calculation");
      for (const [path, name] of [["/calculation", "nav.calculation"], ["/forms", "nav.forms"], ["/export", "nav.export"], ["/export/steps", "steps.title"]] as const) {
        await to(path, name);
        await expect(title).toBeVisible();
        await expect(main.getByRole("heading", { level: 2 })).toHaveText([t("calc.no_return.title"), t("f8843.title")]);
        await expect(main).toContainText(go.day("2026-06-15"));
        await expect(main).not.toContainText(t("f8843.passed")); // it is that day
        await expect(main.locator("address")).toContainText("Austin, TX 73301-0215"); // Form 8843 (2025), "When and Where To File"
        await expect(main.getByRole("link", { name: /Instructions for Form 1040-NR \(2025\), Exceptions, p\. 7/ })).toBeVisible();
        await go.see(`studying${path}`);
      }

      await main.getByRole("link", { name: new RegExp(t("nav.documents")) }).first().click();
      await expect(h1(page)).toHaveText(t("nav.documents"));
      await expect(main).toContainText(t("doc.empty.idle")); // no word of a W-2 any more
      await go.see("studying-documents");
      await go.saveW2("Example University", { "1": "24,000.00", "2": "2,600.00" });
      await to("/calculation", "nav.calculation");
      await expect(main).toContainText(t("calc.head.owed", { amount: "$45" }));
      await expect(main).toContainText(go.day("2026-04-15")); // with wages it was due then
      await expect(title).toHaveCount(0);
      await to("", "kind.new");
      await go.nextStep("return.next.calculation.title");
      await to("/forms", "nav.forms");
      await expect(main.locator('a[href$="/forms/f1040nr"]')).toBeVisible({ timeout: 60_000 });
      await expect(title).toHaveCount(0);
      expect(problems).toEqual([]);
    });
  });
}
