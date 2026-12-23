import { execFile, spawn, type ChildProcess } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { promisify } from "node:util";
import { expect, test as base, type Page } from "@playwright/test";

const REPO = join(import.meta.dirname, "../../../..");
const PYTHON =
  process.env.TAXFILL_PYTHON ??
  [join(REPO, ".venv/bin/python"), join(REPO, ".venv/Scripts/python.exe")].find(existsSync) ??
  "python3";

export type App = { address: string; origin: string; workspace: string; stop: () => Promise<void>; kill: () => Promise<void> };
export const newFolder = () => mkdtempSync(join(tmpdir(), "taxfill-e2e-"));
export const removeFolder = (folder: string) => rmSync(folder, { recursive: true, force: true });

/** `taxfill web --no-browser` on the workspace in this folder. */
export async function start(folder: string): Promise<App> {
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
  return { address, origin: new URL(address).origin, workspace, stop, kill };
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
    const problems: string[] = [];
    page.on("console", (m) => ["error", "warning"].includes(m.type()) && problems.push(m.text()));
    page.on("pageerror", (e) => problems.push(String(e)));
    page.on("request", (r) => /^http:\/\/127\.0\.0\.1:/.test(r.url()) || problems.push(`left this computer: ${r.url()}`));
    await use(problems);
  },
});
export const h1 = (page: Page) => page.getByRole("heading", { level: 1 });
