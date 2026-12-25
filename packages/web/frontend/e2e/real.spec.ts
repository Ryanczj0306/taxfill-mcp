import { existsSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { expect, type Page } from "@playwright/test";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import { h1, test } from "./real-server";

test("a return is created on disk, survives a reload, and is deleted", async ({ page, app }) => {
  await page.goto(app.address);
  await expect(h1(page)).toHaveText(en["home.title"]);
  expect(page.url()).toBe(`${app.origin}/#/`);
  await page.getByRole("button", { name: "Start: 2025 checkup" }).click();
  await expect(h1(page)).toHaveText("2025 checkup");
  expect(existsSync(join(app.workspace, "2025/returns/checkup-1"))).toBe(true);
  await page.reload();
  await expect(h1(page)).toHaveText("2025 checkup");
  // Each part of the overview is a request of its own, and one still on its way would find nothing after the deletion.
  await expect(page.getByText(en["common.loading"])).toHaveCount(0);
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: en["delete.confirm"] }).click();
  await expect(page.getByText(en["returns.empty.title"])).toBeVisible();
  expect(existsSync(join(app.workspace, "2025/returns/checkup-1"))).toBe(false);
});

test("the practice run shows the engine's figures and writes nothing", async ({ page, app }) => {
  await page.goto(app.address);
  await page.getByRole("link", { name: en["home.practice.action"] }).click();
  for (const step of [2, 3, 4] as const) {
    await expect(page.getByText(en["practice.banner"])).toBeVisible();
    await page.getByRole("link", { name: `Next: ${en[`practice.step${step}`]}` }).click();
    await expect(h1(page)).toHaveText(en[`practice.step${step}`]);
  }
  for (const amount of ["$215", "$385", "$600"]) await expect(page.locator("main")).toContainText(amount);
  expect(existsSync(app.workspace)).toBe(false);
});

test("the language is saved in the workspace, and the address works once", async ({ browser, page, app }) => {
  await page.goto(app.address);
  await page.getByRole("button", { name: "中文", exact: true }).click();
  await expect(h1(page)).toHaveText(zh["home.title"]);
  await expect.poll(() => existsSync(join(app.workspace, ".web-settings.json"))).toBe(true);
  await page.reload();
  await expect(h1(page)).toHaveText(zh["home.title"]);
  const context = await browser.newContext({ locale: "en-US" });
  const other = await context.newPage();
  await other.goto(app.address);
  await expect(h1(other)).toHaveText(en["start.no_session.title"]);
  await context.close();
});

test("another server on this computer gets the cookie, but it opens nothing", async ({ page, app }) => {
  await page.goto(app.address);
  await expect(h1(page)).toHaveText(en["home.title"]);
  let cookie = "";
  const other = createServer((request, response) => {
    cookie = request.headers.cookie ?? cookie;
    response.end("<title>other</title>");
  });
  await new Promise<void>((resolve) => other.listen(0, "127.0.0.1", resolve));
  page.removeAllListeners("request"); // this test leaves the app's origin on purpose
  page.removeAllListeners("console");
  await page.goto(`http://127.0.0.1:${(other.address() as AddressInfo).port}/`);
  expect(cookie).toContain("taxfill_session_");
  expect(await page.evaluate(() => sessionStorage.length)).toBe(0);
  const stolen = await fetch(`${app.origin}/api/returns`, { headers: { Cookie: cookie } });
  expect(stolen.status).toBe(401);
  await page.goto(app.origin);
  await expect(h1(page)).toHaveText(en["home.title"]); // this tab still has its key
  other.closeAllConnections();
  other.close();
});

/** The page's own request, as a second window would send it. */
const elsewhere = (page: Page, change: { question: string; value: unknown }) =>
  page.evaluate(async (sent) => {
    const id = decodeURIComponent(location.hash.split("/")[2]!);
    const headers = { "X-TaxFill-Key": sessionStorage.getItem("taxfill_key")!, "X-TaxFill": "1", "Content-Type": "application/json" };
    const { revision } = await (await fetch(`/api/returns/${id}/interview`, { headers })).json();
    const body = JSON.stringify({ ...sent, person: "taxpayer", state: "answered", revision });
    return (await fetch(`/api/returns/${id}/answers`, { method: "PUT", headers, body })).status;
  }, change);
/** The browser logs each refused request; the ones a test asks for are not problems. */
const forgiveRefusals = (problems: string[]) => {
  const others = problems.filter((text) => !/status of (409|422) /.test(text));
  expect(others.length).toBeLessThan(problems.length);
  problems.splice(0, problems.length, ...others);
};
const question = (page: Page, prompt: string) => page.getByRole("region", { name: prompt });
const next = (page: Page, step: "presence" | "household" | "states") =>
  page.getByRole("button", { name: `Next: ${en[`step.${step}`]}` }).click();

test("a student answers, gets a form with reasons, and comes back to it", async ({ page, app, problems }) => {
  await page.goto(app.address);
  await page.getByRole("button", { name: "Start: 2025 checkup" }).click();
  await page.getByRole("link", { name: en["return.next.identity.action"] }).click();
  await expect(h1(page)).toHaveText(en["step.status"]);
  const panel = page.getByRole("complementary", { name: en["conclusion.so_far"] });
  await expect(panel).toContainText(en["conclusion.undetermined.title"]);
  await page.getByRole("radio", { name: /Neither/ }).check();

  const visas = question(page, en["q.visa_periods.prompt"]);
  await visas.getByRole("button", { name: en["visa.path.f1_opt"], exact: true }).click();
  const [study, opt] = [1, 2].map((n) => visas.getByRole("group", { name: `Period ${n}` }));
  await study!.getByLabel(en["visa.start_date"]).fill("2022-08-15");
  await study!.getByLabel(en["visa.end_date"]).fill("2025-06-30");
  await opt!.getByRole("button", { name: /Use .*July 1, 2025|Use .*Jul 1, 2025/ }).click();
  await expect(page.getByText(en["interview.save.saved"])).toBeVisible();
  await expect(panel).toContainText(en["q.first_entry.name"]);

  await next(page, "presence");
  await page.getByRole("textbox", { name: en["q.first_entry.prompt"] }).fill("2022-08-15");
  const days = question(page, en["q.presence.prompt"]);
  await days.getByRole("radio", { name: new RegExp(en["presence.stayed"]) }).check();
  await expect(days).toContainText("365 days");
  await expect(panel).toContainText(en["conclusion.nonresident.title"]);
  // A trip before the first entry is refused beside it, and stays there to be corrected.
  await days.getByRole("radio", { name: new RegExp(en["presence.left"]) }).check();
  await days.getByLabel(en["presence.left_on"]).fill("2021-06-01");
  await days.getByLabel(en["presence.returned_on"]).fill("2021-06-20");
  await expect(days).toContainText(en["code.trip_before_first_entry"].replace("{trip}", "1"));
  await days.getByLabel(en["presence.left_on"]).fill("2025-06-01");
  await days.getByLabel(en["presence.returned_on"]).fill("2025-06-20");
  await expect(days).toContainText("347 days");

  await page.reload();
  await expect(days.getByLabel(en["presence.left_on"])).toHaveValue("2025-06-01");
  await page.getByRole("link", { name: en["conclusion.see_full"] }).click();
  await expect(h1(page)).toHaveText(en["step.result"]);
  // June 2 to 19 are the 18 days away between the two travel days: 365 - 18.
  await expect(page.locator("main")).toContainText("2025: 347 days here, 0 counted because of student or scholar status");
  // A checkup fills no form, so there is nothing that a form would ask for later.
  await expect(page.getByText(en["later.title"])).toHaveCount(0);
  for (const link of await page.locator("main a[target=_blank]").all())
    expect(await link.getAttribute("href")).toMatch(/^https:\/\/www\.(irs|uscis)\.gov\//);
  await page.getByRole("link", { name: "2025 checkup" }).click();
  await expect(page.getByText(en["conclusion.nonresident.title"])).toBeVisible();
  await expect(page.getByRole("heading", { name: en["return.next.go_on.title"] })).toBeVisible();
  forgiveRefusals(problems);
});

test("an answer changed in another window keeps what is typed here", async ({ page, app, problems }) => {
  await page.goto(app.address);
  await page.getByRole("button", { name: "Start: 2025 checkup" }).click();
  await expect(h1(page)).toHaveText("2025 checkup");
  await page.getByRole("link", { name: en["return.next.identity.action"] }).click();
  await page.getByRole("radio", { name: /Neither/ }).check();
  await expect(page.getByText(en["interview.save.saved"])).toBeVisible();
  await next(page, "presence");
  // The answer that moved is another one: this one is sent again by itself.
  expect(await elsewhere(page, { question: "marital_status", value: "unmarried" })).toBe(200);
  await page.getByRole("textbox", { name: en["q.first_entry.prompt"] }).fill("2022-08-15");
  await expect(page.getByText(en["interview.save.saved"])).toBeVisible();
  await expect(page.getByText(en["interview.conflict.title"])).toBeHidden();
  // The same answer: the person decides.
  expect(await elsewhere(page, { question: "first_entry", value: "2020-01-05" })).toBe(200);
  await page.getByRole("textbox", { name: en["q.first_entry.prompt"] }).fill("2022-08-16");
  await expect(page.getByText(en["interview.conflict.title"])).toBeVisible();
  await expect(page.getByRole("textbox", { name: en["q.first_entry.prompt"] })).toHaveValue("2022-08-16");
  await page.getByRole("button", { name: en["interview.conflict.mine"] }).click();
  await expect(page.getByText(en["interview.conflict.title"])).toBeHidden();
  await page.reload();
  await expect(page.getByRole("textbox", { name: en["q.first_entry.prompt"] })).toHaveValue("2022-08-16");
  forgiveRefusals(problems);
});

test("a W-2 is typed in, looked at again, changed and deleted", async ({ page, app, problems }) => {
  await page.goto(app.address);
  const box = (number: string) => page.getByRole("textbox", { name: new RegExp(`^Box ${number} `) });
  await page.getByRole("button", { name: "Start: 2025 checkup" }).click();
  await expect(h1(page)).toHaveText("2025 checkup");
  await page.getByRole("link", { name: en["return.documents.open"] }).click();
  await page.getByRole("link", { name: en["doc.add"] }).click();
  await page.getByRole("link", { name: /^W-2/ }).first().click();
  await page.getByLabel(en["doc.payer.W-2"]).fill("Example LLC");
  await box("1").fill("$ 68 000");
  await box("2").fill("6800,00");
  await box("3").fill("68,000.00");
  await box("4").fill("6,800");
  await page.getByRole("textbox", { name: en["doc.code_of"].replace("{name}", "12a Code/amount") }).fill("d");
  await page.getByRole("textbox", { name: en["doc.amount_of"].replace("{name}", "12a Code/amount") }).fill("5000");
  await page.getByRole("button", { name: en["doc.save"] }).click();
  await expect(page.getByRole("alert")).toContainText(en["doc.fix.title"]);
  await expect(box("2")).toHaveAttribute("aria-invalid", "true");
  await box("2").fill("6,800.00");
  await page.getByRole("button", { name: en["doc.save"] }).click();
  await expect(page.getByText(en["doc.saved"], { exact: true }).last()).toBeVisible();
  await expect(page.getByText(/usually 6\.2% of boxes 3 and 7 together, which would be \$4,216/)).toBeVisible();
  await expect(box("1")).toHaveValue("68,000.00");
  await box("4").fill("4,216.00");
  await page.getByRole("button", { name: en["doc.save"] }).click();
  await expect(page.getByText(en["doc.saved.none"])).toBeVisible();

  await box("14").fill("999-88-6789");
  await box("20").fill("999-88-4321");
  await page.getByRole("button", { name: en["doc.save"] }).click();
  await expect(page.getByText(en["code.looks_like_tax_id"])).toHaveCount(2); // each box has its own
  await expect(box("14")).toHaveValue("999-88-6789");
  await box("14").fill("CA SDI 480");
  await box("20").fill("");
  await page.getByRole("button", { name: en["doc.save"] }).click();
  await expect(page.getByText(en["doc.saved.none"])).toBeVisible();

  await page.getByRole("link", { name: en["doc.back_to_list"] }).click();
  await expect(page.getByRole("link", { name: "W-2 from Example LLC", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Delete W-2 from Example LLC" }).click();
  await page.getByRole("button", { name: en["doc.delete.confirm"] }).click();
  await expect(page.getByText(en["doc.empty.title"])).toBeVisible();
  forgiveRefusals(problems);
});
