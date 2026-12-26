import { expect, type Page } from "@playwright/test";
import { h1, test } from "./real-server";

/** The questions about the people on the list, on the real server: what it sends has to be what the page can show. */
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

test("a mother with a grown son who earns answers what is asked about him", async ({ page, app }) => {
  const crashes: string[] = [];
  page.on("pageerror", (error) => crashes.push(error.message));
  await page.goto(app.address);
  await page.getByRole("button", { name: "Start: 2025 checkup" }).click();
  await expect(h1(page)).toHaveText("2025 checkup");
  const marco = { name: "Marco", relationship: "child", born: "2003-05-05", has_ssn: true, us_status: "us" };
  const said = { us_status: "citizen", birth_date: "1975-03-01", marital_status: "unmarried", dependents: [marco], child_care: false,
    marketplace_insurance: false, foreign_accounts: false, itemizable_items: "none", estimated_payments: "none", extension: "none",
    prior_year_overpayment_applied: "none" };
  for (const [question, value] of Object.entries(said)) {
    const { revision } = await send(page, "GET", "/interview");
    await send(page, "PUT", "/answers", { question, person: "taxpayer", revision, state: "answered", value });
  }
  await send(page, "POST", "/documents", { kind: "W-2", owner: "taxpayer", payer: "Example Systems", boxes: { "1": "64000", "2": "6000" } });

  await page.goto(`${page.url().replace(/\/?$/, "")}/questions`);
  const pick = async (prompt: string, answer: "Yes" | "No") => page.getByRole("region", { name: prompt }).getByText(answer, { exact: true }).click();
  await pick("Did Marco live with you for more than half of 2025?", "Yes");
  await pick("Was Marco a full-time student during some part of at least five months of 2025?", "No");
  await pick("Was Marco permanently and totally disabled in 2025?", "No");
  await pick("Was Marco’s own income in 2025 less than $5,200?", "No");
  await expect(page.getByRole("region", { name: "Was Marco’s own income in 2025 less than $5,200?" })).toBeVisible();
  expect(crashes).toEqual([]);
  await page.reload(); // and it comes back
  await expect(h1(page)).toBeVisible();
  const { questions } = await send(page, "GET", "/return-questions");
  expect(questions.find((q: { id: string }) => q.id === "income_under_limit")).toMatchObject({ amount: "5200.00", value: false });
});
