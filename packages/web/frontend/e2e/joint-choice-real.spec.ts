import { expect, type Page } from "@playwright/test";
import { look } from "./look";
import { h1, start, storyTest as test } from "./real-server";

/** A couple who both came as students and changed to work visas in October 2025, on March 1, 2026: section 6013(h), with a
 *  First-Year Choice of each that has to wait until June. All people and amounts are invented. */
const SINCE = { us_status: "neither", first_entry: "2021-08-20", presence: { trips: [], no_trips: true, day_counts: {} } };
const visas = (student: string, activity: string | null, worker: string) => [
  { status: student, activity, start: "2021-08-20", end: "2025-09-30" }, { status: worker, activity: null, start: "2025-10-01", end: null },
];
const TAXPAYER = { marital_status: "married", ...SINCE, citizenship: "NP", visa_periods: visas("F-1", "student", "H-1B"), birth_date: "1995-03-01",
  dependents: [], marketplace_insurance: false, foreign_accounts: false, itemizable_items: "none", estimated_payments: "none", extension: "none",
  prior_year_overpayment_applied: "none" };
const SPOUSE = { ...SINCE, visa_periods: visas("F-2", null, "H-4"), birth_date: "1994-02-03" };
const QUIET: Record<string, unknown> = { yes_no: false, items: [], amounts: {}, money: "0", choice: "none" };
const YES = new Set(["spouse_no_income_not_filing", "any_w2", "main_home_in_us", "ssn_valid_for_work"]);
const DECIDE = new Set(["joint_choice", "first_year_choice", "filing_status"]);

async function theCouple(page: Page) {
  const send = async (method: string, path: string, body?: object) => {
    const { status, json } = await page.evaluate(
      async ([verb, at, text]) => {
        const headers = { "X-TaxFill-Key": sessionStorage.getItem("taxfill_key")!, "X-TaxFill": "1", "Content-Type": "application/json" };
        const response = await fetch(`/api${at}`, { method: verb as string, headers, body: text as string | undefined });
        return { status: response.status, json: await response.json() };
      },
      [method, path, body && JSON.stringify(body)] as const,
    );
    expect(status, `${method} ${path} ${JSON.stringify(json)}`).toBeLessThan(300);
    return json;
  };
  const own = `/returns/${(await send("POST", "/returns", { year: 2025, kind: "new" })).id}`;
  for (const [person, said] of Object.entries({ taxpayer: TAXPAYER, spouse: SPOUSE }))
    for (const [question, value] of Object.entries(said)) {
      const { revision } = await send("GET", `${own}/interview`);
      await send("PUT", `${own}/answers`, { question, person, revision, state: "answered", value });
    }
  await send("POST", `${own}/documents`, { kind: "W-2", owner: "taxpayer", payer: "Example Systems", boxes: { "1": "68000", "2": "6800" } });
  /** All that the couple is asked besides the choice. */
  const answerRest = async () => {
    for (let round = 0; round < 60; round++) {
      const { questions, revision } = await send("GET", `${own}/return-questions`);
      const next = questions.find((q: { id: string; state: string }) => q.state === "open" && !DECIDE.has(q.id));
      if (!next) return;
      const value = YES.has(next.id) ? true : QUIET[next.control];
      await send("PUT", `${own}/return-answers`, { question: next.id, person: next.person, revision, state: "answered", value });
    }
    throw new Error("the questions do not end");
  };
  await answerRest();
  return { own, send, answerRest };
}

test("a couple learns of the joint return by choice, sees both figures, and chooses", async ({ page, folder, servers, problems }) => {
  test.setTimeout(60_000);
  const app = await start(folder, "2026-03-01");
  servers.push(app);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(app.address);
  await expect(h1(page)).toBeVisible();
  const { own, send, answerRest } = await theCouple(page);

  await page.goto(`${app.origin}/#${own}/calculation`);
  const choice = page.locator("section", { has: page.getByRole("heading", { name: "A joint return by choice" }) }).last();
  await expect(choice).toContainText("Both of you answer for all of the tax");
  await expect(choice).toContainText("Nothing is chosen, and everything stays as it is.");
  await expect(choice).toContainText("Jun 2, 2026");
  const figures = choice.getByRole("table");
  await expect(figures.getByRole("columnheader")).toHaveText(["Amount", "Joint return by choice", "Without the choice"]);
  await expect(figures.getByRole("row", { name: /^Total tax/ })).toHaveText(/\$3,906.*\$9,880/);
  await look(page, "calculation");
  await choice.getByRole("link", { name: "Go to the question" }).click();

  // Nothing is picked before they say it. "I don't know" keeps everything as it was.
  const mine = page.getByRole("region", { name: /^Do you choose one joint return/ });
  const theirs = page.getByRole("region", { name: /^Does your spouse choose the same/ });
  for (const card of [mine, theirs]) await expect(card.getByRole("radio", { checked: true })).toHaveCount(0);
  await look(page, "questions");
  await mine.getByText("Choose it", { exact: true }).click();
  await theirs.getByRole("button", { name: "I don’t know" }).click();
  await expect(theirs).toContainText("Nothing is chosen, and everything stays as it is.");
  await expect.poll(async () => (await send("GET", `${own}/joint-choice`)).answers).toEqual({ taxpayer: "choose", spouse: "unknown" });

  // Both say yes, and then each is asked for the First-Year Choice that it takes.
  await page.reload();
  await theirs.getByRole("button", { name: "Answer it now" }).click();
  await theirs.getByText("Choose it", { exact: true }).click();
  await expect.poll(async () => (await send("GET", `${own}/joint-choice`)).answers).toEqual({ taxpayer: "choose", spouse: "choose" });
  await expect(page.getByText("TaxFill cannot work out this return")).toHaveCount(0);
  for (const person of ["taxpayer", "spouse"]) {
    const { revision, questions } = await send("GET", `${own}/return-questions`);
    expect(questions.find((q: { id: string; person: string }) => q.id === "first_year_choice" && q.person === person)).toMatchObject({ needed: true, value: null });
    await send("PUT", `${own}/return-answers`, { question: "first_year_choice", person, revision, state: "answered", value: "make" });
  }
  await answerRest();
  const { computed } = await send("GET", `${own}/calculation`);
  expect(computed).toMatchObject({ form: "1040", filing_status: "married_filing_jointly", outcome: { kind: "refund", amount: "2894.00" } });

  await page.goto(`${app.origin}/#${own}/calculation`);
  await page.reload();
  await expect(page.locator("main")).toContainText("$2,894");
  // Beside the due date stands what comes before it: the first day to send it, and Form 4868.
  const headline = page.locator("main section").filter({ hasText: "The return is due on" }).first();
  await expect(headline).toContainText("can be sent on Jun 2, 2026 at the earliest");
  await expect(headline).toContainText("Form 4868, sent by the due date, gives more time for the return.");
  await page.setViewportSize({ width: 1280, height: 900 });
  await look(page, "calculation of the couple's way");
  expect(problems).toEqual([]);
});
