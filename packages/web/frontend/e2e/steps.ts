import { expect, type Page } from "@playwright/test";
import { en, type MessageKey } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import { formatDate } from "../src/lib/format";
import { h1, start, type App } from "./real-server";

export const LANGUAGES = [["zh", zh, "zh-CN"], ["en", en, "en-US"]] as const;
type Words = (typeof LANGUAGES)[number][1];

/** The pages as a person goes through them, everything found by its words on the screen. */
export function steps(page: Page, words: Words) {
  const t = (key: MessageKey, params: Record<string, string | number> = {}) =>
    words[key].replace(/\{(\w+)\}/g, (whole, name: string) => String(params[name] ?? whole));
  const day = (iso: string) => formatDate(iso, words === zh ? "zh-CN" : "en");
  /** The card of a question: "states", or "first_year_choice.sent" for its other wording. */
  const region = (id: string) => {
    const [name, wording = ""] = id.split(/(?=\.sent$)/);
    return page.getByRole("region", { name: t(`q.${name}.prompt${wording}` as MessageKey, { year: 2025, next: 2026 }) });
  };
  // Not exact: an option's hint is part of its name.
  const pick = (id: string, name: string) => region(id).getByRole("radio", { name }).check();
  const saved = () => expect(page.getByText(t("interview.save.saved"))).toBeVisible();
  const box = (number: string) => page.getByRole("textbox", { name: new RegExp(`^${t("doc.box", { box: number })} `) });
  return {
    t, day, region, pick, saved, box,

    /** `taxfill web` on this folder, and the page it opens. */
    async open(folder: string, servers: App[]): Promise<App> {
      const app = await start(folder);
      servers.push(app);
      await page.goto(app.address);
      await expect(h1(page)).toHaveText(t("home.title"));
      return app;
    },
    /** On to the next step of the questionnaire, once the last answer is saved. */
    async next(step: string) {
      await saved();
      await page.getByRole("button", { name: t("interview.next", { title: t(`step.${step}` as MessageKey) }) }).click();
      await expect(h1(page)).toHaveText(t(`step.${step}` as MessageKey));
    },
    /** F-1 from August 20, 2021, OPT, STEM OPT, and H-1B from October 1, 2025. Citizen of China. */
    async studentThenWorker() {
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
    },
    /** One trip home, December 15, 2023 to January 10, 2024. The days strictly between are away: 16 in 2023, and 9 in
     *  2024, a leap year. */
    async tripHome() {
      const days = region("presence");
      await days.getByRole("radio", { name: new RegExp(`^${t("presence.left")}`) }).check();
      await days.getByLabel(t("presence.left_on")).fill("2023-12-15");
      await days.getByLabel(t("presence.returned_on")).fill("2024-01-10");
      for (const count of [365, 357, 349]) await expect(days).toContainText(t("presence.days", { days: count }));
    },
    /** Unmarried, nobody else on the return. */
    async alone(name: string, born: string) {
      await region("name").getByRole("textbox").fill(name);
      await region("birth_date").locator("input").fill(born);
      await pick("marital_status", t("q.marital_status.option.unmarried"));
      await pick("home_for_relative", t("no"));
      await pick("dependents", t("no"));
      await pick("other_filers", t("no"));
    },
    /** Lived and worked all of 2025 in one state. */
    async oneState(state: string) {
      for (const part of ["states.lived", "states.worked"] as const) {
        const places = page.getByRole("region", { name: t(part), exact: true });
        await places.getByRole("button", { name: t("states.add") }).click();
        await places.getByLabel(t("states.state"), { exact: true }).selectOption(state);
        await places.getByRole("button", { name: t("states.all_year", { year: 2025 }) }).click();
      }
    },
    /** No health plan from the Marketplace, no such costs or payments. */
    async noOtherMoney(accountsAbroad: boolean) {
      await pick("marketplace_insurance", t("no"));
      await pick("foreign_accounts", t(accountsAbroad ? "yes" : "no"));
      for (const name of [t("q.none.option"), t("q.itemizable_items.none")]) {
        const boxes = page.getByRole("checkbox", { name, exact: true });
        for (let left = await boxes.count(); left > 0; left--) {
          await boxes.nth(left - 1).check();
          await saved();
        }
      }
    },
    /** The same form in each of the three years before. */
    async earlierForms(form: string) {
      for (const year of [2024, 2023, 2022]) {
        await page.getByLabel(t("filed_forms.year", { year })).selectOption(form);
        await saved();
      }
    },
    /** From the list of documents to a W-2 with these boxes filled in, not saved yet. */
    async w2(employer: string, boxes: Record<string, string>) {
      await page.getByRole("link", { name: t("doc.add"), exact: true }).click();
      await page.getByRole("link", { name: /^W-2/ }).first().click();
      await page.getByLabel(t("doc.payer.W-2")).fill(employer);
      for (const [number, amount] of Object.entries(boxes)) await box(number).fill(amount);
    },
  };
}
