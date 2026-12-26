import { expect, type Page } from "@playwright/test";
import { en, type MessageKey } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import { formatDate } from "../src/lib/format";
import { look } from "./look";
import { h1, start, type App } from "./real-server";

export const LANGUAGES = [["zh", zh, "zh-CN"], ["en", en, "en-US"]] as const;
type Words = (typeof LANGUAGES)[number][1];

/** The pages as a person goes through them, everything found by its words on the screen. `year`: that of the return. */
export function steps(page: Page, words: Words, year = 2025) {
  const t = (key: MessageKey, params: Record<string, string | number> = {}) =>
    words[key].replace(/\{(\w+)\}/g, (whole, name: string) => String(params[name] ?? whole));
  const day = (iso: string) => formatDate(iso, words === zh ? "zh-CN" : "en");
  /** The card of a question: "states", or "first_year_choice.sent" for its other wording. */
  const region = (id: string) => {
    const [name, wording = ""] = id.split(/(?=\.sent$)/);
    const card = (key: string) => page.getByRole("region", { name: t(key as MessageKey, { year, next: year + 1 }) });
    // Until the year is over it is asked about a day still to come.
    if (name === "marital_status") return card(`q.${name}.prompt`).or(card(`q.${name}.prompt.running`));
    const both = `q.${name}.prompt.couple`; // what is asked of a couple together
    return both in words && !wording ? card(`q.${name}.prompt`).or(card(both)) : card(`q.${name}.prompt${wording}`);
  };
  // Not exact: an option's hint is part of its name.
  const pick = (id: string, name: string) => region(id).getByRole("radio", { name }).check();
  const saved = () => expect(page.getByText(t("interview.save.saved"))).toBeVisible();
  const box = (number: string) => page.getByRole("textbox", { name: new RegExp(`^${t("doc.box", { box: number })} `) });
  const main = page.locator("main");
  const link = (key: MessageKey, params = {}) => main.getByRole("link", { name: t(key, params), exact: true }).first();
  const on = async (key: MessageKey, title: MessageKey) => {
    await link(key).click();
    await expect(h1(page)).toHaveText(t(title));
  };
  const drawn = () => expect(page.locator('[data-paper][data-shown="true"]')).toBeVisible({ timeout: 60_000 });
  return {
    t, day, region, pick, saved, box, main, link, on,

    /** The page at both widths. */
    async see(name: string) {
      const before = page.viewportSize()!;
      for (const width of [390, 1280]) {
        await page.setViewportSize({ width, height: 900 });
        await look(page, name);
      }
      await page.setViewportSize(before);
    },
    /** From the page of all forms: every item, or so many of them, with the one button that says it matches. */
    async lookAt(many = Infinity) {
      const { hash } = new URL(page.url());
      await main.getByRole("link", { name: new RegExp(`^(${t("forms.start")}|${t("forms.go_on")})$`) }).click();
      for (let n = 0; n < many && !page.url().endsWith(hash); n++) {
        const before = page.url();
        await drawn().catch(() => expect(main.locator("article").first()).toBeVisible()); // a page of our own has no picture
        await page.waitForTimeout(350); // a click right after a place has come counts for nothing
        await main.locator("button.min-w-40").click();
        await expect.poll(() => page.url()).not.toBe(before);
      }
    },
    /** The lines of the sheet on the screen that have this mark. */
    marked: (state: "checked" | "changed" | "open") =>
      main.locator("li", { has: page.getByText(t(`cell_state.${state}`), { exact: true }) })
        .evaluateAll((all) => all.map((one) => one.querySelector("a")!.getAttribute("href")!.split("/forms/")[1])),
    async toForms() {
      await main.getByRole("link").first().click(); // the way up, to the lines of the sheet
      await main.getByRole("link", { name: t("forms.all") }).click();
      await expect(h1(page)).toHaveText(t("nav.forms"));
    },

    /** `taxfill web` on this folder, and the page it opens. `today`: another day than that of this computer, for both. */
    async open(folder: string, servers: App[], today?: string): Promise<App> {
      if (today) await page.clock.setFixedTime(new Date(`${today}T12:00:00`));
      const app = await start(folder, today);
      servers.push(app);
      await page.goto(app.address);
      await expect(h1(page)).toHaveText(t("home.title"));
      return app;
    },
    /** From the questions of the paper on to the forms. */
    async paperDone() {
      await main.getByRole("button", { name: t("interview.next", { title: t("nav.forms") }) }).click();
      await expect(h1(page)).toHaveText(t("nav.forms"));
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
      await pick("dependents", t("no"));
      await pick("other_filers", t("no"));
    },
    /** Lived and worked in one state, all year or from a day in it. */
    async oneState(state: string, from?: string) {
      for (const part of ["states.lived", "states.worked"] as const) {
        const places = page.getByRole("region", { name: t(part), exact: true });
        await places.getByRole("button", { name: t("states.add") }).click();
        await places.getByLabel(t("states.state"), { exact: true }).selectOption(state);
        if (from === undefined) await places.getByRole("button", { name: t("states.all_year", { year }) }).click();
        else {
          await places.getByLabel(t("states.from"), { exact: true }).fill(from);
          await places.getByLabel(t("states.to"), { exact: true }).fill(`${year}-12-31`);
        }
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
      for (const before of [1, 2, 3]) {
        await page.getByLabel(t("filed_forms.year", { year: year - before })).selectOption(form);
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
    /** The same W-2, saved. */
    async saveW2(employer: string, boxes: Record<string, string>) {
      await this.w2(employer, boxes);
      const mine = page.getByRole("radio", { name: t("doc.owner.taxpayer"), exact: true });
      if (await mine.count()) await mine.check(); // asked of a couple
      await page.getByRole("button", { name: t("doc.save") }).click();
      await expect(page.getByText(t("doc.saved.none"))).toBeVisible();
    },
    /** Round after round until no question is open: what `answers` has for one, else no, none of these, or `text`. Those that
     *  can be skipped are, unless `every` one is wanted. */
    async answerAll(answers: Record<string, string>, text = "0", every = false) {
      const cards = page.locator("main section[aria-labelledby$='-prompt']");
      const done = t("questions.answered");
      const said = (key: string) => t(key as MessageKey, { year, next: year + 1 }).split(/\{\w+\}/); // without the names in it
      await expect(cards.first()).toBeVisible();
      for (let i = 0; i < 40; i++) {
        const open = cards.filter({ hasNotText: done });
        const card = (every ? open : open.filter({ hasNotText: t("questions.can_skip") })).first();
        if ((await card.count()) === 0) return;
        const name = (await card.getByRole("heading", { level: 3 }).textContent())!;
        const answer = Object.entries(answers).find(([key]) => said(key).every((part) => name.includes(part)))?.[1];
        const choice = card.getByRole("radio", { name: answer ?? t("no"), exact: answer === undefined });
        const fields = card.getByRole("textbox");
        const list = card.getByRole("button", { name: t("questions.save_list") });
        if (answer !== "none" && (await choice.count())) await choice.first().check();
        else if (answer !== "none" && (await card.getByRole("combobox").count())) await card.getByRole("combobox").first().selectOption(answer!);
        else if (answer !== "none" && (await fields.count())) for (const field of await fields.all()) await field.fill(answer ?? text);
        else await card.getByRole("checkbox", answer && answer !== "none" ? { name: answer } : {}).first().check();
        if (await list.count()) await list.click();
        else await page.keyboard.press("Tab");
        await saved();
        await expect(cards.filter({ has: page.getByRole("heading", { level: 3, name, exact: true }) }).first()).toContainText(done);
      }
    },
  };
}
