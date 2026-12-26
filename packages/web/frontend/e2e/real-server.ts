import { execFile, spawn, type ChildProcess } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { promisify } from "node:util";
import { expect, test as base, type Page } from "@playwright/test";
import { watch } from "./engines";

const REPO = join(import.meta.dirname, "../../../..");
const PYTHON =
  process.env.TAXFILL_PYTHON ??
  [join(REPO, ".venv/bin/python"), join(REPO, ".venv/Scripts/python.exe")].find(existsSync) ??
  "python3";

/** `wrote`: all that came out of the program so far. */
export type App = { address: string; origin: string; workspace: string; wrote: () => string; stop: () => Promise<void>; kill: () => Promise<void> };
export const newFolder = () => mkdtempSync(join(tmpdir(), "taxfill-e2e-"));
export const removeFolder = (folder: string) => rmSync(folder, { recursive: true, force: true });

/** The same command on another day, which is its third argument. */
const ON_A_DAY = `
import sys
from datetime import date
from functools import partial
from taxfill_web import launch
launch.create_app = partial(launch.create_app, today=lambda day=date.fromisoformat(sys.argv.pop(1)): day)
from taxfill_mcp.cli import main
sys.exit(main(sys.argv[1:]))`;

/** `taxfill web --no-browser` on the workspace in this folder. `day`: what the server takes for today. */
export async function start(folder: string, day?: string): Promise<App> {
  const workspace = join(folder, "workspace");
  const temporary = join(folder, "tmp");
  mkdirSync(temporary, { recursive: true });
  const env = { ...process.env, HOME: folder, USERPROFILE: folder, TMPDIR: temporary, TEMP: temporary };
  const program = day === undefined ? ["-m", "taxfill_mcp.cli"] : ["-c", ON_A_DAY, day];
  const server: ChildProcess = spawn(PYTHON, [...program, "--root", workspace, "web", "--no-browser"], {
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  const ended = new Promise<void>((resolve) => {
    server.once("exit", () => resolve());
    server.once("error", () => resolve());
  });
  let errors = "";
  let output = "";
  server.stderr!.on("data", (chunk) => (errors += chunk));
  server.stdout!.on("data", (chunk) => (output += chunk));
  const stop = async () => {
    server.kill();
    await ended;
  };
  /** Like a power cut: the server gets no chance to finish anything. */
  const kill = async () => {
    server.kill("SIGKILL");
    await ended;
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
  return { address, origin: new URL(address).origin, workspace, wrote: () => output + errors, stop, kill };
}

/** One command of the same installation, on the same workspace: what another program sees. */
export async function taxfill(workspace: string, ...args: string[]): Promise<string> {
  const folder = join(workspace, "..");
  const env = { ...process.env, HOME: folder, USERPROFILE: folder };
  const { stdout } = await promisify(execFile)(PYTHON, ["-m", "taxfill_mcp.cli", "--root", workspace, ...args], {
    env,
    maxBuffer: 1 << 26,
  });
  return stdout;
}

const PRINT = `
import sys
import pypdfium2 as pdfium, pypdfium2.raw as raw
pdf = pdfium.PdfDocument(sys.argv[1])
pdf.init_forms()
for page in pdf: raw.FPDFPage_Flatten(page.raw, raw.FLAT_PRINT)
pdf.save(sys.argv[2])`;
/** A filled form as a tax program prints it: the amounts are ink on the page, and no field is left. */
export async function printForm(filled: string, printed: string): Promise<void> {
  await promisify(execFile)(PYTHON, ["-I", "-c", PRINT, filled, printed]);
}

const READ = `
import sys
import pypdfium2 as pdfium
pdf = pdfium.PdfDocument(sys.argv[1])
pdf.init_forms()
print("\\f".join(page.get_textpage().get_text_range() for page in pdf))`;
/** The words on each page of a PDF. */
export async function readPages(file: string): Promise<string[]> {
  const { stdout } = await promisify(execFile)(PYTHON, ["-I", "-c", READ, file]);
  return stdout.split("\f");
}
/** Every file in this folder and below, as text, with its name. */
export const kept = (folder: string): string =>
  readdirSync(folder, { recursive: true, withFileTypes: true }).filter((entry) => entry.isFile())
    .map((entry) => join(entry.parentPath, entry.name)).map((path) => `${path}\n${readFileSync(path, "latin1")}`).join("\n");

export const test = base.extend<{ app: App; problems: string[] }>({
  app: async ({}, use) => {
    const folder = newFolder();
    try {
      const app = await start(folder);
      await use(app).finally(app.stop);
    } finally {
      removeFolder(folder);
    }
  },
  // As in app.spec.ts: a console error, a CSP refusal, an exception or a request to anywhere else fails the test.
  problems: [
    async ({ page, app }, use) => {
      const problems = watch(page, (url) => url.startsWith(app.origin));
      await use(problems);
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

/** For a story in which the server is stopped on the way: one folder, any number of servers on it one after the other. */
export const storyTest = base.extend<{ folder: string; servers: App[]; problems: string[] }>({
  folder: async ({}, use) => {
    const folder = newFolder();
    await use(folder);
    removeFolder(folder);
  },
  servers: async ({ folder }, use) => {
    void folder;
    const servers: App[] = [];
    await use(servers);
    for (const server of servers) await server.stop();
  },
  // For the test to look at and to empty: a server that was stopped leaves refused connections in the console.
  problems: async ({ page }, use) => {
    await use(watch(page, (url) => /^http:\/\/127\.0\.0\.1:/.test(url)));
  },
});
export const h1 = (page: Page) => page.getByRole("heading", { level: 1 });

/** Invented: a single US citizen with one Form W-2. */
const SAID = { us_status: "citizen", birth_date: "1995-03-01", marital_status: "unmarried", dependents: [],
  marketplace_insurance: false, foreign_accounts: false, itemizable_items: "none", estimated_payments: "none", extension: "none",
  prior_year_overpayment_applied: "none" };
const W2 = { kind: "W-2", owner: "taxpayer", payer: "Example Systems", boxes: { "1": "68000", "2": "6800" } };
const NO: Record<string, unknown> = { yes_no: false, items: [], amounts: {}, money: "0", choice: "none" };
/** A return that is ready for its forms, for a test that is about what comes after. `own`: its path. `send`: a request of the page. */
export async function readyReturn(page: Page, { address }: App) {
  await page.goto(address);
  await expect(h1(page)).toBeVisible();
  const send = async (method: string, path: string, body?: object) => {
    const { status, json } = await page.evaluate(
      async ([verb, at, text]) => {
        const headers = { "X-TaxFill-Key": sessionStorage.getItem("taxfill_key")!, "X-TaxFill": "1", "Content-Type": "application/json" };
        const response = await fetch(`/api${at}`, { method: verb as string, headers, body: text as string | undefined });
        return { status: response.status, json: response.status === 204 ? null : await response.json() };
      },
      [method, path, body && JSON.stringify(body)] as const,
    );
    expect(status, `${method} ${path} ${JSON.stringify(json)}`).toBeLessThan(300);
    return json;
  };
  const own = `/returns/${(await send("POST", "/returns", { year: 2025, kind: "new" })).id}`;
  const answer = async (list: string, to: string, question: string, person: string, value?: unknown) => {
    const { revision } = await send("GET", own + list);
    await send("PUT", own + to, { question, person, revision, ...(value === undefined ? { state: "unknown" } : { state: "answered", value }) });
  };
  for (const [question, value] of Object.entries(SAID)) await answer("/interview", "/answers", question, "taxpayer", value);
  for (const q of (await send("GET", `${own}/interview`)).questions) if (q.state === "open") await answer("/interview", "/answers", q.id, q.person);
  await send("POST", `${own}/documents`, W2);
  for (let round = 0; round < 40; round++) {
    const open = (await send("GET", `${own}/return-questions`)).questions.find((q: { needed: boolean; state: string }) => q.needed && q.state === "open");
    if (!open) break;
    await answer("/return-questions", "/return-answers", open.id, open.person, NO[open.control]);
  }
  return { own, send };
}
