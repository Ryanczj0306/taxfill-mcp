import { existsSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, type Page } from "@playwright/test";
import { en, type MessageKey } from "../src/i18n/en";
import { h1, taxfill, test } from "./real-server";

/**
 * The 2025 checkup on the real server. Invented: a single US citizen with one W-2, 68,000 of pay and 6,800 withheld. The
 * return says 6,200 were withheld. By hand from the 2025 instructions for Form 1040: standard deduction 15,750, taxable
 * 52,250, tax 1,192.50 + 12% of (48,475 - 11,925) + 22% of (52,250 - 48,475) = 6,409, by the tax table 6,415.
 */
const GATE = { "1a": "68000", "9": "68000", "11a": "68000", "12e": "15750", "15": "52250", "16": "6415", "24": "6415", "25a": "6200",
  "25d": "6200", "33": "6200", "37": "215" };
const t = (key: MessageKey, params: Record<string, string | number> = {}) =>
  en[key].replace(/\{(\w+)\}/g, (whole, name: string) => String(params[name] ?? whole));

/** Requests the page itself could send, for the parts other tests look at. */
const send = (page: Page, method: string, path: string, body?: object) =>
  page.evaluate(
    async ([verb, rest, json]) => {
      const id = decodeURIComponent(location.hash.split("/")[2]!);
      const headers = { "X-TaxFill-Key": sessionStorage.getItem("taxfill_key")!, "X-TaxFill": "1", "Content-Type": "application/json" };
      const response = await fetch(`/api/returns/${id}${rest}`, { method: verb as string, headers, body: json as string | undefined });
      return { status: response.status, body: response.status === 204 ? undefined : await response.json() };
    },
    [method, path, body && JSON.stringify(body)] as const,
  );
const citizenWithW2 = async (page: Page, address: string, more: Record<string, string> = {}) => {
  await page.goto(address);
  await page.getByRole("button", { name: "Start: 2025 checkup" }).click();
  await expect(h1(page)).toHaveText("2025 checkup");
  for (const [question, value] of Object.entries({
    us_status: "citizen", name: "Quillon Zyzzyva", birth_date: "1995-03-01", marital_status: "unmarried", dependents: [], home_for_relative: false,
    marketplace_insurance: false, foreign_accounts: false, itemizable_items: "none", estimated_payments: "none", extension: "none",
    prior_year_overpayment_applied: "none", ...more,
  })) {
    const { revision } = (await send(page, "GET", "/interview")).body;
    const said = await send(page, "PUT", "/answers", { question, person: "taxpayer", state: "answered", value, revision });
    expect(said.status, question).toBe(200);
  }
  for (const { id, person } of (await send(page, "GET", "/interview")).body.questions.filter((q: { state: string }) => q.state === "open")) {
    const { revision } = (await send(page, "GET", "/interview")).body;
    await send(page, "PUT", "/answers", { question: id, person, state: "unknown", revision });
  }
  const made = await send(page, "POST", "/documents", { kind: "W-2", owner: "taxpayer", payer: "Example Systems", boxes: { "1": "68000", "2": "6800" } });
  expect(made.status).toBe(201);
  await page.reload();
};
const nextStep = (page: Page, key: MessageKey) => expect(page.getByRole("heading", { level: 2, name: t(key) })).toBeVisible();

test("the whole checkup: type the return, say what happened, answer the rounds, see the difference", async ({ page, app }) => {
  test.setTimeout(90_000);
  await citizenWithW2(page, app.address);
  await nextStep(page, "return.next.filed.title");
  await page.getByRole("link", { name: t("return.next.filed.action") }).first().click();
  await page.getByRole("link", { name: t("filed.typed.action") }).click();
  await page.getByRole("radio", { name: t("form.f1040") }).check();
  await page.getByRole("radio", { name: t("q.filing_status.option.single"), exact: true }).check();
  for (const [line, amount] of Object.entries(GATE)) await page.locator(`[id="line-f1040-${line}"]`).fill(amount);
  await page.getByRole("button", { name: t("filed.lines.rest_blank") }).click();
  await page.getByRole("button", { name: t("filed.save") }).click();
  const saved = page.locator("main p.font-semibold", { hasText: t("filed.saved") });
  await expect(saved).toBeVisible();
  const files = readdirSync(join(app.workspace, "2025/returns/checkup-1"), { recursive: true, encoding: "utf8" });
  expect(files.filter((name) => name.endsWith("filed.json"))).toHaveLength(1);
  const { lines } = (await send(page, "GET", "/filed")).body.filed;
  expect(lines.f1040["1a"]).toMatchObject({ state: "amount", amount: "68000.00", how: "typed" });
  expect(lines.f1040["34"]).toMatchObject({ state: "blank" });
  // Not shown at first, so nobody looked at it: that is not the same as blank.
  expect(lines.f1040).not.toHaveProperty("2b");

  await page.getByRole("link", { name: t("interview.next", { title: t("history.title") }) }).click();
  await page.getByLabel(t("history.filed_on")).fill("2026-04-10");
  const group = (key: MessageKey) => page.getByRole("radiogroup", { name: t(key), exact: true });
  await group("history.extended").getByRole("radio", { name: t("no"), exact: true }).check();
  await group("history.paid").getByRole("radio", { name: t("yes"), exact: true }).check();
  await page.getByRole("radio", { name: t("history.payment.with_return") }).check();
  await page.getByLabel(t("history.payment.amount"), { exact: true }).fill("215");
  await page.getByLabel(t("history.payment.date")).fill("2026-04-10");
  // The return has 215 to pay, so nobody is asked for a refund.
  await expect(page.getByText(t("history.no_refund", { amount: "$215" }))).toBeVisible();
  await group("history.irs_changed").getByRole("radio", { name: t("no"), exact: true }).check();
  await group("history.amended_before").getByRole("radio", { name: t("no"), exact: true }).check();
  await page.getByRole("button", { name: t("history.save") }).click();
  await expect(page.locator("main p.font-semibold", { hasText: t("history.saved") })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel(t("history.payment.amount"), { exact: true })).toHaveValue("215.00");
  await page.goto(`${app.origin}/#/returns/${page.url().split("/returns/")[1]!.split("/")[0]}`);
  await nextStep(page, "return.next.questions.title");
  await page.getByRole("link", { name: t("return.next.questions.action") }).first().click();
  await expect(h1(page)).toHaveText(t("checkup.part.questions"));

  // Round after round: no, or none of these, until nothing is open.
  const cards = page.locator("main section[aria-labelledby$='-prompt']");
  await expect(cards.first()).toBeVisible();
  const answered = t("questions.answered");
  for (let i = 0; i < 40; i++) {
    const open = cards.filter({ hasNotText: answered });
    if ((await open.count()) === 0) break;
    const card = open.first();
    expect(await card.locator("input:checked").count()).toBe(0); // nothing chosen in advance
    const name = (await card.getByRole("heading", { level: 3 }).textContent())!;
    if ((await card.getByRole("radio", { name: t("no"), exact: true }).count()) > 0) await card.getByRole("radio", { name: t("no"), exact: true }).check();
    else {
      await card.getByRole("checkbox").first().check(); // none of these
      await card.getByRole("button", { name: t("questions.save_list") }).click();
    }
    await expect(page.getByRole("region", { name }).getByText(answered, { exact: true })).toBeVisible();
  }
  await expect(page.getByText(t("questions.none"))).toBeVisible();
  await page.reload();
  await expect(page.getByText(t("questions.none"))).toBeVisible();

  await page.getByRole("button", { name: t("interview.next", { title: t("checkup.part.results") }) }).click();
  await expect(page.getByText(t("results.summary.differences_found"), { exact: true })).toBeVisible();
  for (const amount of ["$215", "$385", "$600"]) await expect(page.locator("main")).toContainText(amount);

  // The menu leads back, and the return can be removed with everything said about it.
  await page.getByRole("navigation").getByRole("link", { name: t("checkup.part.filed") }).click();
  await page.getByRole("button", { name: t("filed.delete") }).click();
  await page.getByRole("button", { name: t("filed.delete.confirm"), exact: true }).click();
  await expect(page.getByRole("link", { name: t("filed.typed.action") })).toBeVisible();
  expect((await send(page, "GET", "/filed")).body).toMatchObject({ filed: null, history: { filed_on: null, payments: null } });
});

/** The same person gave 12,000 to charity and paid 4,000 of state tax that is not on the W-2: 16,000 is more than the
 *  standard deduction of 15,750. Taxable 52,000, tax 5,578.50 + 22% of (52,025 - 48,475) = 6,360 by the table, 440 back. */
test("an answer brings the next question below it, and nothing answered moves", async ({ page, app }) => {
  test.setTimeout(90_000);
  await citizenWithW2(page, app.address, { itemizable_items: "have" });
  await page.getByRole("navigation").getByRole("link", { name: t("checkup.part.questions") }).click();
  const prompts = page.locator("main section[aria-labelledby$='-prompt'] h3");
  const region = (key: MessageKey) => page.getByRole("region", { name: t(key, { year: 2025, next: 2026 }) });
  await expect(region("q.blind.prompt")).toBeVisible();
  const first = await prompts.allTextContents();
  expect(first).not.toContain(t("q.charity_not_cash.prompt"));

  const costs = region("q.itemized_amounts.prompt");
  await costs.getByLabel(t("q.itemized_amounts.option.state_local_tax")).fill("4,000");
  await costs.getByLabel(t("q.itemized_amounts.option.charity")).fill("$12,000");
  await costs.getByRole("button", { name: t("questions.save_list") }).click();
  for (const key of ["q.blind.prompt", "q.claimed_as_dependent.prompt"] as const) await region(key).getByRole("radio", { name: t("no"), exact: true }).check();
  await region("q.other_items.prompt").getByRole("checkbox", { name: t("q.other_items.none") }).check();
  await region("q.other_items.prompt").getByRole("button", { name: t("questions.save_list") }).click();
  await region("q.main_home_in_us.prompt").getByRole("radio", { name: t("yes"), exact: true }).check(); // for a box on page 1
  await expect(region("q.charity_not_cash.prompt")).toBeVisible();
  expect(await prompts.allTextContents()).toEqual([...first, t("q.charity_not_cash.prompt")]);

  await region("q.charity_not_cash.prompt").getByRole("textbox").fill("0");
  await expect(region("q.charity_not_cash.prompt").getByText(t("questions.answered"), { exact: true })).toBeVisible();
  await expect(page.getByText(t("questions.none"))).toBeVisible();
  const { totals } = (await send(page, "GET", "/checkup")).body;
  expect(totals.recomputed).toMatchObject({ total_tax: "6360.00", overpaid: "440.00" });
  // Opened again, what was answered is folded away and can still be changed.
  await page.reload();
  await page.getByText(t("questions.before", { count: first.length + 1 })).click();
  await expect(costs.getByLabel(t("q.itemized_amounts.option.charity"))).toHaveValue("12,000.00");
});

test("a filled form is read, looked over, saved, and its file is kept nowhere", async ({ page, app }) => {
  test.skip(!process.env.TAXFILL_BLANKS_CACHE && !process.env.CI, "needs the official blank forms: set TAXFILL_BLANKS_CACHE");
  test.setTimeout(90_000);
  const pdf = join(app.workspace, "..", "return.pdf");
  await taxfill(app.workspace, "call", "fill_form", JSON.stringify({
    form: "f1040", jurisdiction: "federal", year: 2025, out_path: pdf,
    values: { "name.first": "Quillon", "name.last": "Zyzzyva", identifying_number: "999-88-4586", "filing_status.single": true,
      ...Object.fromEntries(Object.entries({ ...GATE, "1z": "68000", "11b": "68000", "14": "15750", "18": "6415", "22": "6415" }).map(([line, amount]) => [line, Number(amount)])) },
  }));
  expect(existsSync(pdf)).toBe(true);
  await citizenWithW2(page, app.address);
  await page.getByRole("link", { name: t("return.next.filed.action") }).first().click();
  await page.getByTestId("pdf").setInputFiles(pdf);
  await expect(h1(page)).toHaveText(/copy|main lines/, { timeout: 60_000 });
  await expect(page.locator('[id="line-f1040-1a"]')).toHaveValue("68,000.00");
  await expect(page.locator('[id="line-f1040-25a"]')).toHaveValue("6,200.00");
  expect((await send(page, "GET", "/filed")).body.filed).toBeNull(); // nothing saved before the person says so
  await page.getByRole("button", { name: t("filed.save") }).click();
  await expect(page.locator("main p.font-semibold", { hasText: t("filed.saved") })).toBeVisible();
  expect((await send(page, "GET", "/filed")).body.filed).toMatchObject({ form: "1040", filing_status: "single" });
  const files = readdirSync(app.workspace, { recursive: true, encoding: "utf8" });
  expect(files.filter((name) => name.toLowerCase().endsWith(".pdf") && !name.includes("blanks"))).toEqual([]);
});
