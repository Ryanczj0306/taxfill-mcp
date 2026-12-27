import { render, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { en } from "../src/i18n/en";
import { ApiError, type ReturnKind, type ReturnRow } from "../src/lib/api";
import {
  formsApi, isItem, isLeft, STEP_PARTS, wrongDetails, type ByHand, type CalculationView, type FilingSteps, type FormsView, type HistoryRow, type PaperQuestions,
} from "../src/lib/forms";
import {
  backPath, backTo, exportPath, figuresPath, formsPath, paperPath, parseRoute, questionsPath, reportPath, stepsPath, withBack, type Route,
} from "../src/lib/router";
import { openSession } from "../src/lib/session";
import fixture from "./forms-routes.fixture.json";

const ROUTES = fixture as unknown as Record<string, unknown>;
const forms = (name: string) => ROUTES[name] as FormsView;

// ── addresses ────────────────────────────────────────────────────────────────
test("every address of the forms is read as it is written", () => {
  const all: [string, Route][] = [
    [figuresPath("r_1"), { page: "figures", id: "r_1" }],
    [formsPath("r_1"), { page: "forms", id: "r_1" }],
    [formsPath("r_1", "f8949_2.short_term.1.row01.d", "compare"), { page: "forms", id: "r_1", cell: "f8949_2.short_term.1.row01.d", goal: "compare" }],
    [paperPath("r_1", "taxpayer.visits"), { page: "paper", id: "r_1", question: "taxpayer.visits" }],
    [withBack(paperPath("r_1", undefined, "amend"), "export"), { page: "paper", id: "r_1", goal: "amend", back: "export" }],
    [withBack(questionsPath("r_1", "taxpayer.other_items"), "export"), { page: "questions", id: "r_1", question: "taxpayer.other_items", back: "export" }],
    [exportPath("r_1", "amend"), { page: "export", id: "r_1", goal: "amend" }],
    [stepsPath("r_1"), { page: "steps", id: "r_1" }],
    [reportPath("r_1"), { page: "report", id: "r_1" }],
    ["/history", { page: "history" }],
  ];
  for (const [path, route] of all) expect(parseRoute(`#${path}`), path).toEqual(route);
  for (const path of ["calculation/x", "export/x", "export/steps/x", "report/x", "forms/a/b"])
    expect(parseRoute(`#/returns/r_1/${path}`), path).toEqual({ page: "missing" });
  expect(parseRoute("#/returns/r_1/forms?goal=all")).toEqual({ page: "forms", id: "r_1" });
  expect([backPath("r_1", "forms"), backPath("r_1", "calculation"), backPath("r_1", "export")]).toEqual([
    formsPath("r_1"), figuresPath("r_1"), exportPath("r_1")]);
  // From the amended forms of a checkup to a document, and back to the amended forms.
  const away = parseRoute(`#${withBack("/returns/r_1/documents/d_1", backTo("forms", "amend"))}`);
  expect(away).toEqual({ page: "papers", id: "r_1", doc: "d_1", back: "forms.amend" });
  expect([backPath("r_1", "forms.amend"), backPath("r_1", "export.compare")]).toEqual([formsPath("r_1", undefined, "amend"), exportPath("r_1", "compare")]);
  expect(parseRoute("#/returns/r_1/documents/d_1?back=forms.all")).toEqual({ page: "papers", id: "r_1", doc: "d_1" });
});

// ── the calls ────────────────────────────────────────────────────────────────
type Call = { method: string; path: string; body: unknown; headers: Record<string, string> };
let calls: Call[];
let reply: (call: Call) => Response;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const call = { method: init.method!, path, body: init.body ? JSON.parse(init.body as string) : undefined, headers: init.headers as Record<string, string> };
    calls.push(call);
    return reply(call);
  });
});

test("each call has the address and the body of the contract", async () => {
  const view = forms("forms_new");
  reply = () => json(view);
  await formsApi.forms("r_1");
  await formsApi.forms("r_1", "amend");
  await formsApi.check("r_1", view, [{ sheet: "f1040", line: "1a" }]);
  await formsApi.saveExplanation("r_1", "rev", null);
  await formsApi.paperQuestions("r_1", "amend");
  await formsApi.savePaperAnswer("r_1", { question: "visits", person: "taxpayer", state: "by_hand", revision: "rev" });
  await formsApi.steps("r_1", { goal: "file", state: null, foreign: true, paid_online: false, deposit: false });
  await formsApi.calculation("r_1");
  await formsApi.history();
  expect(calls.map(({ method, path, body }) => [method, path, body])).toEqual([
    ["GET", "/api/returns/r_1/forms", undefined],
    ["GET", "/api/returns/r_1/forms?goal=amend", undefined],
    ["PUT", "/api/returns/r_1/forms/checked", { goal: "file", items: [{ sheet: "f1040", line: "1a" }], checked: true, revision: view.revision }],
    ["PUT", "/api/returns/r_1/forms/explanation", { text: null, revision: "rev" }],
    ["GET", "/api/returns/r_1/paper-questions?goal=amend", undefined],
    ["PUT", "/api/returns/r_1/paper-answers", { question: "visits", person: "taxpayer", state: "by_hand", revision: "rev" }],
    ["POST", "/api/returns/r_1/filing-steps", { goal: "file", state: null, foreign: true, paid_online: false, deposit: false }],
    ["GET", "/api/returns/r_1/calculation", undefined],
    ["GET", "/api/history", undefined],
  ]);
  for (const call of calls.filter(({ method }) => method !== "GET")) expect(call.headers["X-TaxFill"], call.path).toBe("1");
  reply = () => new Response(null, { status: 204 });
  await expect(formsApi.forgetChecked("r_1")).resolves.toBeUndefined();
});

test("a picture is asked for by the figures it shows", async () => {
  reply = () => new Response(new Uint8Array([137, 80, 78, 71]), { headers: { "Content-Type": "image/png" } });
  const picture = await formsApi.picture("r_1", { goal: "file", figures: "f" }, "f8949_2", 1, 1200);
  expect([picture.size, picture.type]).toEqual([4, "image/png"]);
  expect(calls[0]!.path).toBe("/api/returns/r_1/forms/f8949_2/1?goal=file&figures=f&width=1200");
});

test("a file comes with its name, its stamp and the page's next revision, and a refusal is an error", async () => {
  const headers = { "X-TaxFill-Stamp": "not_checked,by_hand_open", "X-TaxFill-Revision": "next", "Content-Disposition": 'attachment; filename="TaxFill-2025-Form-1040-2026-03-01-0912.pdf"' };
  reply = () => new Response("%PDF", { headers });
  const personal = { people: { taxpayer: { first: "Quillon" } } };
  const entry: ByHand = { code: "signature", params: { page: 2 }, needed: true, at: [], acknowledged: false };
  const made = await formsApi.exportFile("r_1", { goal: "file", revision: "rev" }, personal, [entry]);
  expect(made).toMatchObject({ name: "TaxFill-2025-Form-1040-2026-03-01-0912.pdf", stamp: ["not_checked", "by_hand_open"], revision: "next" });
  expect(calls[0]!.body).toEqual({ goal: "file", personal, acknowledged: [{ code: "signature", params: { page: 2 } }], revision: "rev" });
  expect(calls[0]!.path).toBe("/api/returns/r_1/export"); // nothing personal in an address
  reply = () => new Response("%PDF", { headers: { "X-TaxFill-Stamp": "none" } });
  expect((await formsApi.exportFile("r_1", { goal: "file", revision: "rev" }, {}, [])).stamp).toEqual([]);
  reply = () => json({ error: { code: "invalid_request", params: { fields: ["body.personal.taxpayer.tax_id", "body.goal"] } } }, 422);
  const refused = await formsApi.exportFile("r_1", { goal: "file", revision: "rev" }, {}, []).catch((error: unknown) => error);
  expect(refused).toBeInstanceOf(ApiError);
  expect(wrongDetails((refused as ApiError).code, (refused as ApiError).params)).toEqual(["taxpayer.tax_id"]);
  expect(wrongDetails("does_not_fit", { form: "f1040", line: "occupation", field: "taxpayer.occupation" })).toEqual(["taxpayer.occupation"]);
  expect(wrongDetails("changed_elsewhere", {})).toEqual([]);
});

// ── the shapes, on real answers ──────────────────────────────────────────────
test("the types say what the server sends", () => {
  for (const name of Object.keys(ROUTES).filter((n) => n.startsWith("forms_"))) {
    const view = forms(name);
    const cells = Object.values(view.cells).flat();
    const pages = new Map(view.statements.map((page) => [page.code, page]));
    // One item each, and all pages of one code together are one.
    expect(cells.filter(isItem).length + [...pages.values()].filter(isItem).length, name).toBe(view.progress.items);
    expect(cells.filter(isLeft).length === 0 && [...pages.values()].every((page) => !isLeft(page)), name).toBe(
      view.progress.checked === view.progress.items);
    for (const cell of cells) {
      expect(typeof cell.value, `${name} ${cell.line}`).toBe({ amount: "string", count: "number", box: "boolean", text: "string" }[cell.kind]);
      expect(cell.page === null, `${name} ${cell.line}`).toBe(cell.rects.length === 0);
    }
    expect(Object.keys(view.cells)).toEqual(view.sheets.map((sheet) => sheet.key));
  }
  expect((ROUTES.calculation as CalculationView).computed!.outcome.kind).toBe("owed");
  expect((ROUTES.paper_questions as PaperQuestions).questions.length).toBeGreaterThan(10);
  for (const part of STEP_PARTS.filter((one) => one !== "beside")) expect((ROUTES.steps_refund as FilingSteps)[part].length, part).toBeGreaterThan(0);
  expect((ROUTES.steps_savings as FilingSteps).beside).toHaveLength(1);
  expect((ROUTES.history as HistoryRow[]).map((row) => row.return.kind)).toContain("amend");
});

// ── the menu ─────────────────────────────────────────────────────────────────
const open = async (kind: ReturnKind, year: number, path: string) => {
  const row: ReturnRow = { id: "r_1", year, return_id: "default", kind, stage: "documents", exported: null, outdated: false, documents: 1, updated: null };
  const years = [{ year: 2026, status: "planning_only", checkup: false, goal: null }, { year: 2025, status: "filing", checkup: true, goal: "file" }];
  reply = ({ path: to }) =>
    to === "/api/app" ? json({ version: "0.1.0", workspace: "~/w", years })
    : to === "/api/settings" ? json({ language: "en" })
    : to === "/api/returns" ? json([row])
    : json({ error: { code: "not_found", params: {} } }, 404);
  window.history.replaceState(null, "", `/#${path}`);
  render(<App opening={openSession()} />);
  await screen.findByRole("heading", { level: 1 });
  return within((await screen.findAllByRole("navigation", { name: en["nav.label"] }))[0]!);
};
const hrefs = (menu: Awaited<ReturnType<typeof open>>) => menu.getAllByRole("link").map((link) => link.getAttribute("href"));

test("a new return has its questions, figures and forms in the menu, a checkup its parts and the forms", async () => {
  const menu = await open("new", 2025, "/returns/r_1/forms/f1040.1a");
  await menu.findByRole("link", { name: en["nav.calculation"] });
  expect(hrefs(menu)).toEqual(
    expect.arrayContaining([`#${questionsPath("r_1")}`, `#${figuresPath("r_1")}`, `#${formsPath("r_1")}`, `#${exportPath("r_1")}`]));
});
test.each(["checkup", "amend"] as const)("the menu of a return of the kind %s", async (kind) => {
  const menu = await open(kind, 2025, "/returns/r_1/export/steps");
  await menu.findByRole("link", { name: en["checkup.part.results"] });
  expect(hrefs(menu)).toEqual(expect.arrayContaining([`#${formsPath("r_1")}`, `#${exportPath("r_1")}`]));
  expect(hrefs(menu)).not.toContain(`#${figuresPath("r_1")}`);
  expect(menu.getByRole("link", { name: en["nav.export"] })).toHaveAttribute("aria-current", "true");
});
test.each([["new", 2026, "forms", "figures.not_here.body"], ["checkup", 2025, "calculation", "figures.not_here.new"], ["new", 2025, "report", "checkup.not_here.body"]] as const)(
  "a %s return of %i has no %s page, and it says so", async (kind, year, page, words) => {
    await open(kind, year, `/returns/r_1/${page}`);
    await screen.findByText(en[words]);
  });
