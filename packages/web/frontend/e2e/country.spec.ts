import { expect } from "@playwright/test";
import { person } from "./person";
import { storyTest as test } from "./real-server";
import { LANGUAGES } from "./steps";

/** The list of countries on the page itself: found by typing, in both languages, and inside the window on a phone. */
for (const [language, words, locale] of LANGUAGES) {
  test.describe(language, () => {
    test.use({ locale, viewport: { width: language === "zh" ? 390 : 1280, height: 900 } });
    test("COUNTRY: China is there at once, and by its Chinese and English name", async ({ page, folder, servers, problems }) => {
      const go = person(page, words);
      await go.open(folder, servers);
      await go.start("new");
      await go.pick("us_status", go.t("q.us_status.option.neither"));
      const field = go.region("citizenship").getByRole("combobox");
      const name = language === "zh" ? "中国" : "China";
      await field.click();
      await expect(page.getByRole("option").first()).toHaveText(name);
      await expect(page.getByRole("option").first()).toBeInViewport();
      await go.see("country-open");
      await field.click();
      for (const typed of ["中", "中国", "china", "zhongguo"]) {
        await field.fill(typed);
        await expect(page.getByRole("option").first()).toHaveText(name);
      }
      await page.getByRole("option").first().click();
      await expect(field).toHaveValue(name);
      await go.saved();
      await page.reload();
      await expect(field).toHaveValue(name);
      expect(problems).toEqual([]);
    });
  });
}
