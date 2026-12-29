import { expect } from "@playwright/test";
import type { MessageKey } from "../src/i18n/en";
import { person } from "./person";
import { h1, readPages, storyTest as test } from "./real-server";
import { LANGUAGES } from "./steps";

/**
 * STATE TAX, on `taxfill web` itself: single, a US citizen, pay of 68,000, all year in one state. The person and the amounts are
 * invented. Worked out by hand from the 2025 booklets.
 *
 * California: 68,000 - 5,706 = 62,294, by the tax table 2,368, less the exemption credit of 153 = 2,215. Withheld 2,900: 685 back.
 * New York City: 68,000 - 8,000 = 60,000. State 3,137, city 2,202, together 5,339. Withheld 3,000 + 1,900, school tax credits
 *    63 + 130: 5,093. To pay: 246.
 */
const W2 = { "1": "68,000.00", "2": "6,800.00", "3": "68,000.00", "4": "4,216.00", "5": "68,000.00", "6": "986.00" };
const STORIES = [
  { state: "CA", boxes: { "15": "CA", "16": "68,000.00", "17": "2,900.00" }, head: "refund", amount: "$685", pages: 6, on: "2,368|2368",
    said: { health_coverage: "yes" }, money: ["use_tax", "paid_ahead"] },
  { state: "NY", boxes: { "15": "NY", "16": "68,000.00", "17": "3,000.00", "18": "68,000.00", "19": "1,900.00", "20": "NYC" }, head: "owed", amount: "$246", pages: 4,
    on: "5,?339", said: { city: "city.nyc", yonkers_work: "no" }, money: ["retirement_414h", "college_savings", "use_tax", "paid_ahead"] },
] as const;

test.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
for (const [language, words, locale] of LANGUAGES) {
  for (const story of STORIES) {
    test.describe(`${language} ${story.state}`, () => {
      test.use({ locale, viewport: { width: language === "zh" ? 390 : 1280, height: 900 }, actionTimeout: 30_000 });
      test.setTimeout(process.env.CI ? 480_000 : 240_000);

      test("STATE TAX: from the W-2 to the draft of the state's form", async ({ page, folder, servers, problems }) => {
        const go = person(page, words);
        const { t, main, link } = go;
        await go.open(folder, servers, "2026-03-03");
        await go.start("new");
        await go.single(false, story.state);
        await go.papers("Example Systems", { ...W2, ...story.boxes }, "checkup.part.questions");
        await go.answerAll({}, "0", true);
        await page.getByRole("button", { name: t("interview.next", { title: t("nav.calculation") }) }).click();
        await expect(h1(page)).toHaveText(t("nav.calculation"));
        await link("return.states.open").click();
        await expect(h1(page)).toHaveText(t("nav.states"));
        await expect(main).toContainText(t("st.head.waiting"));
        await go.see(`state-${story.state}-questions`);

        for (const [id, answer] of Object.entries(story.said)) {
          const text = answer === "yes" || answer === "no" ? t(`st.${answer}`) : t(`st.q.${answer}` as MessageKey);
          const choice = main.getByRole("group", { name: t(`st.q.${id}` as MessageKey), exact: true }).getByRole("radio", { name: text, exact: true });
          await choice.click();
          await expect(choice).toBeChecked();
        }
        for (const id of story.money) {
          const form = main.locator("form").filter({ has: page.getByLabel(t(`st.q.${id}` as MessageKey), { exact: true }) });
          await form.getByRole("textbox").fill("0");
          await form.getByRole("button", { name: t("st.save") }).click();
          await expect(form.getByRole("button", { name: t("st.save") })).toHaveCount(0);
        }
        await main.getByRole("checkbox", { name: t("st.items_none") }).check();
        await main.getByRole("button", { name: t("st.save") }).click();

        await expect(main).toContainText(t(`st.head.${story.head}`, { state: t(`st.name.${story.state}`), amount: story.amount }));
        await main.getByRole("button", { name: new RegExp(t("st.lines")) }).click();
        await go.see(`state-${story.state}-figures`);
        if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${language}-${story.state}.png`, fullPage: true });

        const download = page.waitForEvent("download", { timeout: 60_000 });
        await main.getByRole("button", { name: t("st.draft.action") }).click();
        const pages = await readPages(await (await download).path());
        expect(pages).toHaveLength(story.pages);
        expect(pages.filter((text) => !text.includes("DRAFT"))).toEqual([]);
        expect(pages.join()).toMatch(new RegExp(story.on));
        expect(pages.join()).not.toContain("Zyzzyva");
        // The answers are there after a new start.
        await page.reload();
        await expect(main).toContainText(story.amount);
        expect(problems).toEqual([]);
      });
    });
  }
}
