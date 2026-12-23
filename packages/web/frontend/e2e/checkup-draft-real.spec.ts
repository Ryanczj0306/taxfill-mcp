import { expect, type Page } from "@playwright/test";
import { en, type MessageKey } from "../src/i18n/en";
import { h1, test } from "./real-server";

/**
 * From the main lines, typed in, to a finished draft of Form 1040-X on the real server. Invented: a single US citizen
 * with one W-2, 68,000 of pay and 6,800 withheld; the return says 6,200. Tax by the 2025 table: 6,415, so 215 was paid
 * with the return. By hand from the instructions for Form 1040-X: 6,800 + 215 = 7,015 paid, less 6,415 is 600.
 */
const LINES = { "1a": "68000", "9": "68000", "11a": "68000", "12e": "15750", "15": "52250", "16": "6415", "24": "6415", "25a": "6200",
  "25d": "6200", "33": "6200", "34": null, "37": "215" };
const HISTORY = { filed_on: "2026-04-10", extended: false, payments: [{ kind: "with_return", amount: "215", paid_on: "2026-04-10" }],
  refund_received: "0", refund_difference: null, irs_changed: false, irs_adjusted: null, amended_before: false, spouse_filed: null,
  fica_parts: {}, fica_repaid: {} };
const NO = { yes_no: false, items: [], amounts: {}, money: "0", choice: "none" } as const;
const t = (key: MessageKey) => en[key];

/** A request the page itself could send, with the revision that the last answer carried. */
const send = async (page: Page, method: string, path: string, body?: object) => {
  const { status, json } = await page.evaluate(
    async ([verb, rest, text]) => {
      const id = decodeURIComponent(location.hash.split("/")[2]!);
      const headers = { "X-TaxFill-Key": sessionStorage.getItem("taxfill_key")!, "X-TaxFill": "1", "Content-Type": "application/json" };
      const response = await fetch(`/api/returns/${id}${rest}`, { method: verb as string, headers, body: text as string | undefined });
      return { status: response.status, json: await response.json() };
    },
    [method, path, body && JSON.stringify(body)] as const,
  );
  expect(status, `${method} ${path} ${JSON.stringify(body)}`).toBeLessThan(300);
  return json;
};
const answer = async (page: Page, list: string, to: string, question: string, person: string, value?: unknown) => {
  const { revision } = await send(page, "GET", list);
  await send(page, "PUT", to, { question, person, revision, ...(value === undefined ? { state: "unknown" } : { state: "answered", value }) });
};

test("whoever typed the main lines gets to a finished draft", async ({ page, app }) => {
  test.setTimeout(90_000);
  await page.goto(app.address);
  await page.getByRole("button", { name: "Start: 2025 checkup" }).click();
  await expect(h1(page)).toHaveText("2025 checkup");
  const said = { us_status: "citizen", birth_date: "1995-03-01", marital_status: "unmarried", dependents: [], home_for_relative: false,
    marketplace_insurance: false, foreign_accounts: false, itemizable_items: "none", estimated_payments: "none", extension: "none",
    prior_year_overpayment_applied: "none" };
  for (const [question, value] of Object.entries(said)) await answer(page, "/interview", "/answers", question, "taxpayer", value);
  for (const q of (await send(page, "GET", "/interview")).questions) if (q.state === "open") await answer(page, "/interview", "/answers", q.id, q.person);
  await send(page, "POST", "/documents", { kind: "W-2", owner: "taxpayer", payer: "Example Systems", boxes: { "1": "68000", "2": "6800" } });
  const typed = Object.fromEntries(
    Object.entries(LINES).map(([line, amount]) => [line, { state: amount === null ? "blank" : "amount", amount, how: "typed", page: null, confirm: false }]),
  );
  const { revision } = await send(page, "GET", "/filed");
  const filed = await send(page, "PUT", "/filed", { form: "1040", filing_status: "single", lines: { f1040: typed }, revision });
  await send(page, "PUT", "/filed/history", { history: HISTORY, revision: filed.revision });
  // Every round of questions: no, or none.
  for (let round = 0; round < 40; round++) {
    const open = (await send(page, "GET", "/return-questions")).questions.find((q: { needed: boolean; state: string }) => q.needed && q.state === "open");
    if (!open) break;
    await answer(page, "/return-questions", "/return-answers", open.id, open.person, NO[open.control as keyof typeof NO]);
  }

  const menu = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true });
  const askForDraft = async () => {
    await menu(t("checkup.part.results")).click();
    await page.getByRole("link", { name: t("results.amend.action") }).click();
    await expect(page.locator("#amendment-draft")).toHaveCount(0); // never by itself
    await page.getByRole("button", { name: t("amendment.action") }).click();
    await expect(page.locator("#amendment-draft")).toBeFocused();
  };
  await askForDraft();
  const missing = page.getByRole("region", { name: t("amendment.missing") });
  await expect(missing).toContainText("These lines of Form 1040 are needed: 13a, 13b, 17, 18, 21, 22, 23, 26, 27a, 28, 29, 30, 31, 32, 35a, 36, 38.");

  // The way there has a box for each of them.
  await missing.getByRole("link").click();
  await expect(h1(page)).toHaveText(t("filed.typed.title"));
  await page.getByRole("button", { name: /^Show more lines/ }).click();
  for (const line of ["18", "22"]) await page.locator(`[id="line-f1040-${line}"]`).fill("6415");
  await page.getByRole("button", { name: t("filed.lines.rest_blank") }).click();
  await page.getByRole("button", { name: t("filed.save") }).click();
  await expect(page.locator("main p.font-semibold", { hasText: t("filed.saved") })).toBeVisible();

  await askForDraft();
  await expect(page.getByRole("heading", { name: "A further refund of $600 would be claimed" })).toBeVisible();
  const columns = page.getByRole("table", { name: t("amendment.columns") });
  await expect(columns.locator("tbody", { hasText: /^12: / })).toContainText("$6,200+$600$6,800");
  await expect(page.getByRole("region", { name: t("amendment.lines") })).toContainText(/22: [^$]*\$600/);
});
