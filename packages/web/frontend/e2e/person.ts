import { expect, type Page } from "@playwright/test";
import type { MessageKey } from "../src/i18n/en";
import { choose } from "./look";
import { h1, kept, readPages, type App } from "./real-server";
import { LANGUAGES, steps } from "./steps";

export const DETAILS = { tax_id: "999-88-4586", occupation: "Beekeeper", street: "77 Quagmire Row", city: "Springfield", zip: "78701", phone: "512-555-0142",
  email: "quillon@example.com", routing: "123456780", account: "0099417722" } as const;
/** Typed for the file, and in no other place afterwards. A checksum in the files can have the digits of the ZIP code in it. */
export const SECRET = /999-?88-?4586|Beekeeper|Quagmire|(?<![0-9a-f])78701(?![0-9a-f])|555-0142|quillon@example|123456780|0099417722/;
/** On the paper an amount has no comma. */
export const printed = (page: string | undefined, ...texts: string[]) => expect(texts.filter((text) => !page?.includes(text))).toEqual([]);

/** One person on `taxfill web`, from the first page to the paper. */
export function person(page: Page, words: (typeof LANGUAGES)[number][1]) {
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
      if (kind === "new") return void (await link("return.next.identity.action").click());
      await this.nextStep("return.next.filed.title");
      await link("return.identity.open").click();
    },
    async toOverview(kind: "new" | "checkup" | "amend") {
      await link(`kind.${kind}`, { year: 2025 }).click();
      await expect(h1(page)).toHaveText(t(`kind.${kind}`, { year: 2025 }));
    },
    step: (key: MessageKey, amount: string) => main.getByRole("button", { name: `${t(key)} ${amount}`, exact: true }),
    nextStep: (key: MessageKey) => expect(page.getByRole("heading", { level: 2, name: t(key), exact: true })).toBeVisible(),

    /** Who the person is. */
    async single(accountsAbroad = false, state = "TX") {
      await go.pick("us_status", t("q.us_status.option.citizen"));
      await go.next("household");
      await this.rest("Quillon Zyzzyva", "1995-03-01", state, "1040", accountsAbroad);
    },
    async student() {
      await go.pick("us_status", t("q.us_status.option.neither"));
      await choose(go.region("citizenship").getByRole("combobox"), "BR");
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
    async rest(name: string, born: string, state: string, form: string, accountsAbroad = false) {
      await go.alone(name, born);
      await go.next("states");
      await go.oneState(state);
      await this.toResult(form, accountsAbroad);
    },
    async toResult(form: string, accountsAbroad = false) {
      await go.next("documents");
      await go.noOtherMoney(accountsAbroad);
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
    async sent(lines: Record<string, number>, filedOn: string, more: () => Promise<void>, next: MessageKey = "checkup.part.questions") {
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
      await main.getByRole("link", { name: t("interview.next", { title: t(next) }) }).click();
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
