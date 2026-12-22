import { spawn, type ChildProcess } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { expect, test as base, type Page } from "@playwright/test";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";

const REPO = join(import.meta.dirname, "../../../..");
const PYTHON =
  process.env.TAXFILL_PYTHON ??
  [join(REPO, ".venv/bin/python"), join(REPO, ".venv/Scripts/python.exe")].find(existsSync) ??
  "python3";

type App = { address: string; origin: string; workspace: string; stop: () => Promise<void> };

/** `taxfill web --no-browser` on an empty temporary workspace, stopped and deleted afterwards. */
async function start(): Promise<App> {
  const folder = mkdtempSync(join(tmpdir(), "taxfill-e2e-"));
  const workspace = join(folder, "workspace");
  const env = { ...process.env, HOME: folder, USERPROFILE: folder };
  const server: ChildProcess = spawn(PYTHON, ["-m", "taxfill_mcp.cli", "--root", workspace, "web", "--no-browser"], {
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  const ended = new Promise<void>((resolve) => {
    server.once("exit", () => resolve());
    server.once("error", () => resolve());
  });
  let errors = "";
  server.stderr!.on("data", (chunk) => (errors += chunk));
  const stop = async () => {
    server.kill();
    await ended;
    rmSync(folder, { recursive: true, force: true });
  };
  const address = await new Promise<string>((resolve, reject) => {
    createInterface({ input: server.stdout! }).on("line", (line) => {
      const found = /http:\/\/127\.0\.0\.1:\d+\/#t=\S+/.exec(line);
      if (found) resolve(found[0]);
    });
    void ended.then(() => reject(new Error(`taxfill web did not start (${PYTHON}): ${errors.slice(-800)}`)));
  }).catch(async (error: unknown) => {
    await stop();
    throw error;
  });
  return { address, origin: new URL(address).origin, workspace, stop };
}

const test = base.extend<{ app: App; problems: string[] }>({
  app: async ({}, use) => {
    const app = await start();
    await use(app);
    await app.stop();
  },
  // As in app.spec.ts: a console error, a CSP refusal, an exception or a request to anywhere else fails the test.
  problems: [
    async ({ page, app }, use) => {
      const problems: string[] = [];
      page.on("console", (m) => ["error", "warning"].includes(m.type()) && problems.push(m.text()));
      page.on("pageerror", (e) => problems.push(String(e)));
      page.on("request", (r) => r.url().startsWith(app.origin) || problems.push(`left this origin: ${r.url()}`));
      await use(problems);
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});
const h1 = (page: Page) => page.getByRole("heading", { level: 1 });

test("a return is created on disk, survives a reload, and is deleted", async ({ page, app }) => {
  await page.goto(app.address);
  await expect(h1(page)).toHaveText(en["home.title"]);
  expect(page.url()).toBe(`${app.origin}/#/`);
  await page.getByRole("button", { name: "Start: 2025 checkup" }).click();
  await expect(h1(page)).toHaveText("2025 checkup");
  expect(existsSync(join(app.workspace, "2025/returns/checkup-1"))).toBe(true);
  await page.reload();
  await expect(h1(page)).toHaveText("2025 checkup");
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
