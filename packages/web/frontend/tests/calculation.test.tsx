import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { stepsOf } from "../src/components/calculation/steps";
import { makeWords } from "../src/components/checkup/words";
import { translate, type MessageKey, type Params } from "../src/i18n";
import type { Language, ReturnKind, ReturnQuestions } from "../src/lib/api";
import type { PaperQuestion } from "../src/lib/forms";
import { emptyRow, forgetPaper, rowProblem, toDraft, toValue, type PaperItem } from "../src/lib/paper-questions";
import { openSession } from "../src/lib/session";
import BACKEND from "./backend.fixture.json";
import CHECKUPS from "./checkup-routes.fixture.json";
import { PAPER } from "./fake-paper";
import { FakeReturn, studentReturn } from "./fake-return";

const LANGUAGES: Language[] = ["en", "zh"];
let language: Language;
let fake: FakeReturn;
let kind: ReturnKind;
let goal: "file" | "estimate";
let asked: string[];
let exported: string | null;
let sent: Record<string, unknown>[];
const say = (key: MessageKey, params?: Params) => translate(language, key, params);

beforeEach(() => {
  forgetPaper();
  fake = studentReturn();
  language = "en";
  kind = "new";
  goal = "file";
  asked = [];
  exported = null;
  sent = [];
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const body = init.body ? JSON.parse(init.body as string) : undefined;
    if (init.method === "PUT") sent.push(body);
    asked.push(path.replace("/api/returns/r_1", ""));
    const plain: Record<string, unknown> = {
      "/api/app": { version: "0", workspace: "~/w", years: [{ year: 2025, status: "filing", checkup: true, goal }] },
      "/api/settings": { language },
      "/api/document-kinds": BACKEND.document_kinds,
      "/api/returns": [{ id: "r_1", year: 2025, return_id: "default", kind, stage: "empty", exported, outdated: false, documents: 1, updated: null }],
    };
    if (path in plain) return new Response(JSON.stringify(plain[path]));
    const reply = fake.handle(init.method!, path.replace("/api/returns/r_1", ""), body) ?? { status: 404, body: { error: { code: "not_found", params: {} } } };
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  });
});
const open = async (at: string, title: MessageKey) => {
  window.history.replaceState(null, "", `/#/returns/r_1${at}`);
  const page = render(<App opening={openSession()} />);
  await screen.findByRole("heading", { level: 1, name: say(title) });
  return page;
};
const RAW = /\{\w+\}|\b[a-z]+_[a-z_]+\b|undefined|\bnull\b|NaN|\[object/;
const VERDICT = /\b(correct|correctly|right|complete|ready to file)\b|正确|可以提交/i;
const clean = async () => {
  const text = document.querySelector("main")!.textContent!;
  expect(text).not.toMatch(RAW);
  expect(text).not.toMatch(VERDICT);
  const { violations } = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
};

// ── the figures ──────────────────────────────────────────────────────────────
test("the figures of a return in both languages: the result, the day it is due, the steps and the way to the forms", async () => {
  for (language of LANGUAGES) {
    const page = await open("/calculation", "nav.calculation");
    await screen.findByText(say("calc.head.owed", { amount: "$2,580" }));
    expect(document.querySelector("main")!.textContent).toContain(language === "en" ? "were due on Apr 15, 2026" : "2026年4月15日");
    expect(screen.getByRole("link", { name: say("calc.to_forms") })).toHaveAttribute("href", "#/returns/r_1/forms");
    expect(screen.getByRole("link", { name: say("calc.paper_go") })).toHaveAttribute("href", "#/returns/r_1/paper?back=calculation");
    for (const closed of screen.getAllByRole("button").filter((b) => b.getAttribute("aria-expanded") === "false" && b.closest("li")).slice(0, 3)) await userEvent.click(closed);
    await clean();
    page.unmount();
  }
});

test("beside the due date stands the first day a return with a First-Year Choice can be sent, and Form 4868 while there is time", async () => {
  for (const [day, passed] of [["2026-06-02", false], [null, false], ["2026-06-02", true]] as const) {
    fake.paper.figures = { ...structuredClone(PAPER.calculation), due: { date: "2026-04-15", passed }, wait: { day } };
    const page = await open("/calculation", "nav.calculation");
    expect(await screen.findByText(new RegExp(`^${say(...(day ? ["joint.wait.day", { day: "Jun 2, 2026" }] : ["joint.wait.open", { next: 2026 }]) as [MessageKey, Params])}`))).toBeVisible();
    expect(screen.queryAllByText(new RegExp(say("calc.wait_extension")))).toHaveLength(passed ? 0 : 1);
    await clean();
    page.unmount();
  }
});

test("the steps are lines of the form, and lead to the result", () => {
  for (const { computed } of [PAPER.calculation, PAPER.calculation_nonresident]) {
    const main = computed!.form === "1040-NR" ? "f1040nr" : "f1040";
    const amount = (line: string) => computed!.forms[main]!.find((l) => l.line === line)?.amount;
    const steps = Object.fromEntries(stepsOf(computed!).map((step) => [step.id, step.amount]));
    expect(steps).toMatchObject({ income: amount("9"), deduction: amount("14"), taxable: amount("15"), tax: amount("18"), paid: amount("33") });
    for (const step of stepsOf(computed!)) expect(step.lines.length, step.id).toBeGreaterThan(0);
  }
  // At 0 there is nothing to take off, so the step is left out; the income stays.
  const none = structuredClone(PAPER.calculation.computed!);
  for (const line of none.forms.f1040!) line.amount = "0.00";
  expect(stepsOf(none).map((step) => step.id)).toEqual(["income", "taxable", "tax"]);
});

test("an estimate says so, and a refund is never called certain", async () => {
  goal = "estimate";
  fake.paper.figures = { ...structuredClone(PAPER.calculation_nonresident), goal: "estimate", due: { date: "2027-04-15", passed: false } };
  fake.paper.figures.computed!.outcome = { kind: "refund", amount: "300.00" } as never;
  await open("/calculation", "nav.calculation");
  expect(await screen.findByText(say("calc.head.refund.estimate", { year: 2025, amount: "$300" }))).toBeVisible();
  expect(screen.getByText(say("badge.estimate"))).toBeVisible();
  expect(screen.getByText("The return is due on Apr 15, 2027.")).toBeVisible();
  await clean();
});

test("without figures the page names what is missing, with the way to it, and what it does not work out comes first", async () => {
  fake.paper.figures = structuredClone(PAPER.calculation_without_figures);
  for (language of LANGUAGES) {
    const page = await open("/calculation", "nav.calculation");
    await screen.findByRole("heading", { name: say("results.open.title") });
    expect(screen.getByRole("link", { name: say("calc.open.start") }).getAttribute("href")).toMatch(/identity\/status\/taxpayer\.us_status\?back=calculation$/);
    expect(screen.queryByRole("link", { name: say("calc.to_forms") })).toBeNull();
    await clean();
    page.unmount();
  }
  language = "en";
  fake.paper.figures.problems.push({ kind: "out_of_scope", code: "answer_not_covered", params: { question: "other_items", person: "taxpayer" } } as never);
  await open("/calculation", "nav.calculation");
  const headings = async () => (await screen.findAllByRole("heading", { level: 2 })).map((h) => h.textContent);
  await screen.findByRole("heading", { name: say("results.not_covered.title") });
  expect(await headings()).toEqual([say("results.not_covered.title"), say("calc.open.also")]);
  expect(screen.getByRole("region", { name: say("results.not_covered.title") })).toHaveTextContent(say("calc.outside.help"));
  expect(screen.queryByRole("link", { name: say("calc.open.start") })).toBeNull();
  // A tick can be a slip: from what TaxFill cannot work out to the list that has it.
  for (const [item, list] of [["self_employment", "other_items"], ["charity", "itemized_amounts"]] as const) {
    fake.paper.figures.problems = [{ kind: "out_of_scope", code: "item_not_covered", params: { item } } as never];
    act(() => void (window.location.hash = "/"));
    await screen.findByRole("heading", { level: 1, name: say("home.title") });
    act(() => void (window.location.hash = "/returns/r_1/calculation"));
    const way = await screen.findByRole("link", { name: say("questions.place.named", { question: say(`q.${list}.prompt`, { year: 2025 }) }) });
    expect(way).toHaveAttribute("href", `#/returns/r_1/questions/taxpayer.${list}?back=calculation`);
  }
});

test("a checkup has no such page", async () => {
  kind = "checkup";
  await open("/calculation", "checkup.not_here.title");
  expect(asked).not.toContain("/calculation");
});

// ── the way on the page of the return ────────────────────────────────────────
test("the overview of a new return leads from the figures to the forms to the paper", async () => {
  fake.handle = ((handle) => (method: string, rest: string, body: unknown) =>
    rest === "/return-questions" ? { status: 200, body: { revision: "r", year: 2025, questions: [], documents: [], problems: [], elsewhere: [] } } : handle(method, rest, body))(fake.handle.bind(fake));
  for (const q of fake.interview().questions) if (q.state === "open") fake.answers.set(`${q.person}.${q.id}`, { state: "unknown", value: null });
  const { items } = fake.paper.forms.progress;
  for (const [checked, key, changed, when, old = false] of [
    [0, "return.next.calculation.title", 0, null], [1, "return.next.forms.title", 0, null], [items, "return.next.export.title", 0, null],
    // Once the file to sign is there the way goes on to signing and mailing, and back when something changed since.
    [items, "return.next.mail.title", 0, "2026-04-01T10:00:00Z"], [items - 2, "return.next.changed.title", 2, "2026-04-01T10:00:00Z"],
    // The new figures were looked at too, and the file on the desk still has the old ones.
    [items, "return.next.again.title", 0, "2026-04-01T10:00:00Z", true],
  ] as const) {
    Object.assign(fake.paper.forms.progress, { checked, changed });
    fake.paper.forms.stamp = checked === items ? [] : ["unchecked"] as never;
    exported = when;
    fake.paper.forms.exported = when && { at: when, outdated: old };
    window.history.replaceState(null, "", "/#/returns/r_1");
    const page = render(<App opening={openSession()} />);
    expect(await screen.findByRole("heading", { level: 2, name: say(key) })).toBeVisible();
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(
      (["nav.identity", "nav.documents", "checkup.part.questions", "nav.calculation", "nav.forms", "nav.export", "nav.states"] as const).map((name) => say(name)),
    );
    if (old) {
      expect(screen.getByText(say("return.next.again.body", { date: "Apr 1, 2026" }))).toBeVisible();
      expect(screen.getByText(say("return.export.old", { date: "Apr 1, 2026" }))).toBeVisible();
      expect(screen.queryByText(say("return.export.made", { date: "Apr 1, 2026" }))).toBeNull();
    }
    page.unmount();
  }
});

/** A student who said that there was no pay and no paper, as test_a_student_without_income_normally_files_no_return has it. */
const withoutIncome = () => {
  fake.paper.figures = structuredClone(PAPER.calculation_without_figures);
  Object.assign(fake.paper.figures, {
    elsewhere: [],
    problems: [{ kind: "out_of_scope", code: "pay_without_w2_not_covered", params: {} }],
    form_8843: { people: ["taxpayer"], alone_by: "2020-06-15", address: "Austin, TX 73301-0215", form: "https://www.irs.gov/f8843", citations: [],
      no_return: [{ title: "Instructions for Form 1040-NR (2025), Exceptions, p. 7", url: "https://www.irs.gov/i1040nr" }] },
  });
};

test("without any income the page says first that no return may be needed, and what to do with Form 8843 after its day", async () => {
  withoutIncome();
  for (const now of LANGUAGES) {
    language = now;
    await open("/calculation", "nav.calculation");
    expect((await screen.findAllByRole("heading", { level: 2 }))[0]).toHaveTextContent(say("calc.no_return.title"));
    expect(screen.queryByRole("heading", { name: say("results.not_covered.title") })).toBeNull();
    expect(screen.getByRole("link", { name: /Instructions for Form 1040-NR \(2025\), Exceptions, p\. 7/ })).toBeVisible();
    expect(screen.getByText(say("f8843.passed"))).toBeVisible();
    expect(screen.getByText("73301-0215")).toHaveClass("whitespace-nowrap"); // never half of it on a line
    expect(screen.queryByText(say("steps.passed"))).toBeNull();
    await clean();
    cleanup();
  }
});

test("the overview of a return without any income leads to Form 8843", async () => {
  for (const q of fake.interview().questions) if (q.state === "open") fake.answers.set(`${q.person}.${q.id}`, { state: "unknown", value: null });
  withoutIncome();
  window.history.replaceState(null, "", "/#/returns/r_1");
  render(<App opening={openSession()} />);
  expect(await screen.findByRole("heading", { level: 2, name: say("return.next.only_8843.title") })).toBeVisible();
});

test("somebody without a Form W-2 is led to the questions, and is not asked for one again", async () => {
  for (const q of fake.interview().questions) if (q.state === "open") fake.answers.set(`${q.person}.${q.id}`, { state: "unknown", value: null });
  fake.documents = [];
  fake.paper.figures = { ...structuredClone(PAPER.calculation_without_figures), problems: [] };
  fake.checkup.sheet = structuredClone(CHECKUPS.questions_without_w2) as unknown as ReturnQuestions;
  const nothing = say("return.next.documents.none");
  const suggested = () => /Your answers suggest: .*W-2/.test(document.querySelector("main")!.textContent!);
  const home = () => {
    window.history.replaceState(null, "", "/#/returns/r_1");
    return render(<App opening={openSession()} />);
  };
  const overview = home();
  expect(await screen.findByRole("heading", { level: 2, name: say("return.next.documents.title") })).toBeVisible();
  expect(screen.getByRole("link", { name: nothing })).toHaveAttribute("href", "#/returns/r_1/questions");
  expect(suggested()).toBe(true);
  overview.unmount();
  const list = await open("/documents", "nav.documents");
  expect(await screen.findByRole("link", { name: nothing })).toHaveAttribute("href", "#/returns/r_1/questions");
  list.unmount();

  // "No" to the form, and the question about the job is still open.
  Object.assign(fake.checkup.sheet.questions.find((q) => q.id === "any_w2")!, { state: "answered", value: false });
  const after = home();
  expect(await screen.findByRole("heading", { level: 2, name: say("return.next.questions.title") })).toBeVisible();
  expect(suggested()).toBe(false);
  after.unmount();
  await open("/documents", "nav.documents");
  expect(await screen.findByText(say("doc.empty.idle"))).toBeVisible();
  expect(screen.queryByRole("link", { name: nothing })).toBeNull();
});

test("what TaxFill does not work out is the first thing the overview says", async () => {
  for (const q of fake.interview().questions) if (q.state === "open") fake.answers.set(`${q.person}.${q.id}`, { state: "unknown", value: null });
  fake.paper.figures = structuredClone(PAPER.calculation_without_figures);
  fake.paper.figures.problems = [{ kind: "out_of_scope", code: "item_not_covered", params: { item: "self_employment" } } as never];
  window.history.replaceState(null, "", "/#/returns/r_1");
  render(<App opening={openSession()} />);
  expect(await screen.findByRole("heading", { level: 2, name: say("return.next.outside.title") })).toBeVisible();
});

test("a pay stub says which pay days are added", () => {
  const words = (locale: Language) => makeWords((key, params) => translate(locale, key, params), locale, { id: "r_1", year: 2026, documents: [{ id: "a", kind: "paystub", payer: "Example LLC" } as never], back: "calculation" });
  const note = { code: "projected_from_paystub", params: { documents: ["a"], pay_days: { a: ["2026-12-15", "2026-12-31"] } } };
  expect(words("en").packetNote(note)).toMatch(/Pay days added: 2 \(.*15.*31.*\)\.$/);
  expect(words("zh").packetNote(note)).toMatch(/加上了 2 个发薪日（.*）。$/);
  // The dates stand in the note before; here only how many of them are over.
  const over = { ...note, code: "newer_paystub_exists" };
  expect(words("en").packetNote(over)).toMatch(/Of the pay days added here, 2 have passed\.$/);
  expect(words("zh").packetNote(over)).toMatch(/加上的发薪日里，已经过了 2 个。$/);
  expect(words("en").packetNote(over)).not.toMatch(/Dec 15/);
});

test("the income a treaty leaves untaxed has a sentence beside the income, also when all steps are 0", async () => {
  fake.paper.figures = structuredClone(PAPER.calculation_nonresident);
  const lines = fake.paper.figures.computed!.forms.f1040nr!;
  const at = lines.find((l) => l.line === "1k");
  if (at) at.amount = "5000";
  else lines.push({ ...structuredClone(lines[0]!), line: "1k", amount: "5000" });
  const page = await open("/calculation", "nav.calculation");
  expect(await screen.findByText(say("calc.step.income.exempt", { amount: "$5,000" }))).toBeVisible();
  page.unmount();
  // A student with nothing but an exempt scholarship has no line 9, and so no step for the income.
  fake.paper.figures.computed!.forms = { f1040nr: lines.filter((l) => ["1k", "24c", "33"].includes(l.line)) };
  await open("/calculation", "nav.calculation");
  expect(await screen.findByText(say("calc.step.income.exempt", { amount: "$5,000" }))).toBeVisible();
  expect(screen.queryByText(say("calc.step.income"))).toBeNull();
});

// ── the paper's questions ────────────────────────────────────────────────────
const item = (over: Partial<PaperItem>): PaperItem => ({
  id: "x", person: "taxpayer", control: "text", options: [], columns: [], params: {}, state: "open", value: null, optional: false, at: [], most: null, ...over,
} as PaperItem);

test("every question of a student's paper has its words in both languages", async () => {
  fake.paper.sheet = structuredClone(PAPER.paper_questions_answered);
  for (language of LANGUAGES) {
    const page = await open("/paper", "paper.title");
    await screen.findByText(say("paper.group.sched_oi.title"));
    expect(screen.getAllByRole("region").filter((r) => r.querySelector("h3") && !r.querySelector("h2"))).toHaveLength(fake.paper.sheet.questions.length);
    await clean();
    page.unmount();
  }
});

test("an answer is saved at once, one for the pen as such, and the page leads on to the forms", async () => {
  await open("/paper", "paper.title");
  const card = async (key: MessageKey) => within(await screen.findByRole("region", { name: say(key, { year: 2025 }) }));
  await userEvent.click((await card("pq.digital_assets.prompt")).getByRole("radio", { name: say("no") }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({ question: "digital_assets", person: "taxpayer", state: "answered", value: false });
  await userEvent.click((await card("pq.main_home_in_us.prompt")).getByRole("button", { name: say("paper.write_by_hand") }));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1]).toMatchObject({ question: "main_home_in_us", state: "by_hand" });
  expect((await card("pq.main_home_in_us.prompt")).getByText(say("paper.by_hand_noted"))).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: say("interview.next", { title: say("nav.forms") }) }));
  await waitFor(() => expect(window.location.hash).toBe("#/returns/r_1/forms"));
});

test("an answer that does not go with the others stays in its field, with the reason beside it", async () => {
  fake.paper.sheet = structuredClone(PAPER.paper_questions);
  fake.paper.unfit = ["days_excluded"];
  await open("/paper/taxpayer.days_excluded", "paper.title");
  const asks = PAPER.paper_questions.questions.find((q) => q.id === "days_excluded")!;
  const field = await screen.findByRole("textbox", { name: new RegExp(say("pq.days_excluded.prompt").split("{")[0]!) }).catch(() => undefined);
  expect(asks.params).toHaveProperty("between");
  const region = screen.getAllByRole("region").find((r) => r.textContent!.startsWith(say("pq.days_excluded.prompt").split("{")[0]!))!;
  const box = field ?? within(region).getByRole("textbox");
  await userEvent.type(box, "3");
  act(() => box.blur());
  await waitFor(() => expect(region.textContent).toContain(say("pq.days_excluded.unfit").split("{")[0]!));
  expect(box).toHaveValue("3");
  expect(JSON.stringify(sent)).toContain('"value":3');
});

test("Chinese letters are refused at their own field, and the hint says English beforehand", async () => {
  const names = ["name", "address", "phone"].map((id) => ({ id, control: "text", options: [], optional: id === "phone", most: null }));
  fake.paper.sheet.questions = [item({ id: "school", control: "rows", most: 1, columns: names as never, value: null, state: "open" }) as never];
  const handle = fake.paper.handle.bind(fake.paper);
  fake.paper.handle = (method, rest, body) => (method === "PUT" ? { status: 422, body: { error: { code: "invalid_request", params: {} } } } : handle(method, rest, body));
  await open("/paper", "paper.title");
  const field = await screen.findByLabelText(say("pq.school.column.name"));
  expect(field).toHaveAccessibleDescription(say("pq.school.hint.name"));
  await userEvent.type(field, "示例大学");
  await userEvent.type(screen.getByLabelText(say("pq.school.column.address")), "1 Example Road");
  await userEvent.tab();
  await waitFor(() => expect(field).toHaveAccessibleDescription(expect.stringContaining(say("paper.not_taken"))), { timeout: 4000 });
  expect(screen.getAllByText(say("paper.not_taken"))).toHaveLength(1);
  // What a Chinese keyboard types in full width is taken, and a letter that the forms' font lacks is not.
  await userEvent.clear(field);
  await userEvent.type(field, "Ｅｘａｍｐｌｅ　Ｃｏｌｌｅｇｅ");
  const address = screen.getByLabelText(say("pq.school.column.address"));
  await userEvent.clear(address);
  await userEvent.type(address, "Škoda Road");
  await userEvent.tab();
  await waitFor(() => expect(address).toHaveAccessibleDescription(expect.stringContaining(say("paper.not_taken"))), { timeout: 4000 });
  expect(field).not.toHaveAccessibleDescription(expect.stringContaining(say("paper.not_taken")));
});

test("rows are read back as they were sent, and what is wrong with one is named", () => {
  const columns = PAPER.paper_questions.questions.find((q) => q.id === "visits")!.columns as PaperQuestion["columns"];
  const visits = item({ id: "visits", control: "rows", columns, state: "answered", value: [{ entered: "2025-01-02", departed: "2025-03-04" }, { entered: "2025-05-06" }] as never });
  expect(toValue(visits, toDraft(visits))).toEqual(visits.value);
  const rows = (...all: [string, string][]) => all.map(([entered, departed]) => ({ ...emptyRow(visits), entered, departed }));
  expect(rowProblem(visits, rows(["", ""]), 0)).toEqual({ column: "entered", what: "empty" });
  expect(rowProblem(visits, rows(["2025-13-01", ""]), 0)?.what).toBe("unreadable");
  expect(rowProblem(visits, rows(["2025-05-01", "2025-04-01"]), 0)).toEqual({ column: "departed", what: "reversed" });
  expect(rowProblem(visits, rows(["2025-01-01", "2025-06-01"], ["2025-05-01", ""]), 1)).toEqual({ column: "entered", what: "overlap" });
  expect(rowProblem(visits, rows(["2025-01-01", "2025-06-01"], ["2025-06-01", ""]), 1)).toBeUndefined();
  // An unfinished row is no answer, and nothing typed at all is none either.
  expect(toValue(visits, { none: false, rows: rows(["2025-05-01", "2025-04-01"]) })).toBeUndefined();
  expect(toValue(visits, { none: false, rows: [emptyRow(visits)] })).toBeNull();
  expect(toValue(item({ control: "rows", options: ["none"], columns }), { none: true, rows: [] })).toEqual([]);
});

test("without figures the paper has no questions, and the page says what comes first", async () => {
  fake.paper.sheet = { ...structuredClone(PAPER.paper_questions_new), questions: [], problems: PAPER.calculation_without_figures.problems };
  await open("/paper", "paper.title");
  expect(await screen.findByRole("heading", { name: say("results.open.title") })).toBeVisible();
  expect(screen.queryByText(say("paper.none"))).toBeNull();
});
