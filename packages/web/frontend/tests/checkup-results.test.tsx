import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { AppProvider } from "../src/app-context";
import { byCause, cardId } from "../src/components/checkup/difference";
import type { AmendmentView, CheckupView } from "../src/components/checkup/types";
import { makeWords, placeOf, rulesOut } from "../src/components/checkup/words";
import { LanguageProvider, translate, type MessageKey, type Params } from "../src/i18n";
import { en as texts } from "../src/i18n/en";
import type { Language } from "../src/lib/api";
import { DRAFT, filedDrafts, type FiledDraft } from "../src/lib/filed";
import { interviewStore } from "../src/lib/interview-store";
import { AmendmentPage } from "../src/pages/checkup-amend";
import { CheckupPage } from "../src/pages/checkup";
import codeList from "./checkup.fixture.json";
import routes from "./checkup-routes.fixture.json";
import { studentReturn } from "./fake-return";

const fixture = routes as unknown as Record<string, CheckupView>;
const drafts = routes as unknown as Record<string, AmendmentView>;
const VIEWS = Object.keys(routes).filter((name) => name.startsWith("checkup_"));
const DRAFTS = Object.keys(routes).filter((name) => name.startsWith("amendment"));
const LANGUAGES: Language[] = ["en", "zh"];
const say = (language: Language) => (key: MessageKey, params?: Params) => translate(language, key, params);
const en = say("en");

type Answer = { status: number; body?: unknown };
let checkup: Answer;
let amendment: Answer;
/** What the server says to a saved answer. */
let onSave: (body: unknown) => Promise<Answer>;
let calls: string[];
let student: ReturnType<typeof studentReturn>;
beforeEach(() => {
  calls = [];
  amendment = { status: 200, body: drafts.amendment };
  student = studentReturn();
  onSave = async (body) => student.handle("PUT", "/answers", body)!;
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    calls.push(`${init.method} ${path}`);
    const replies: Record<string, () => Answer | Promise<Answer>> = {
      "/api/returns": () => ({ status: 200, body: [{ id: "r_1", year: 2025, return_id: "checkup-1", kind: "checkup", stage: "filed", documents: 1, updated: null }] }),
      "/api/returns/r_1/interview": () => ({ status: 200, body: student.interview() }),
      "/api/returns/r_1/answers": () => onSave(JSON.parse(String(init.body))),
      "/api/returns/r_1/checkup": () => checkup,
      "/api/returns/r_1/checkup/amendment": () => amendment,
    };
    const { status, body } = (await replies[path]?.()) ?? { status: 404, body: { error: { code: "not_found" } } };
    return new Response(JSON.stringify(body), { status });
  });
});

const shown = (page: React.ReactNode, language: Language) =>
  render(
    <LanguageProvider language={language}>
      <AppProvider app={{ version: "0", years: [], workspace: "~" }} choice={language} setChoice={async () => {}}>
        <main>{page}</main>
      </AppProvider>
    </LanguageProvider>,
  );
const results = async (view: CheckupView, language: Language = "en", line?: string) => {
  checkup = { status: 200, body: view };
  const page = shown(<CheckupPage id="r_1" line={line} />, language);
  await screen.findByRole("heading", { level: 2, name: say(language)(`results.summary.${view.summary.income_tax}`) });
  return page;
};
const draft = async (view: AmendmentView, language: Language = "en") => {
  amendment = { status: 200, body: view };
  const page = shown(<AmendmentPage id="r_1" />, language);
  await userEvent.click(screen.getByRole("button", { name: say(language)("amendment.action") }));
  await waitFor(() => expect(document.getElementById("amendment-draft")).not.toBeNull());
  return page;
};
/** Everything folded is opened, so the text of all of it is looked at. */
const openAll = () => {
  const closed = () => document.querySelector<HTMLElement>("main button[aria-expanded=false]");
  for (let i = 0; i < 60 && closed(); i++) fireEvent.click(closed()!);
  expect(closed()).toBeNull();
};
const section = (name: MessageKey, language: Language = "en", params?: Params) =>
  screen.getByRole("region", { name: say(language)(name, params) });
// Codes, ids, placeholders and words of the engine have no place on the page.
const RAW = /\{\w+\}|\bd_[0-9a-f]{6,}|\b[a-z]+_[a-z_]+\b|undefined|\bnull\b|NaN|\[object|Code:|代码：|==/;
const VERDICT = { en: /\b(correct|correctly|right|ready to file)\b/i, zh: /正确|可以提交/ };
const text = () => {
  const copy = document.querySelector("main")!.cloneNode(true) as HTMLElement;
  // Titles of official sources and the draft for the English form are quoted.
  for (const quoted of copy.querySelectorAll("[lang=en]")) quoted.remove();
  return copy.textContent ?? "";
};
const accessible = async () => {
  // jsdom draws nothing; the contrast is checked in a real browser (e2e/checkup-results.spec.ts).
  const { violations } = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
};

for (const language of LANGUAGES) {
  // A return with children has over ten thousand elements once every step is open.
  test.each(VIEWS)(`${language}: %s shows no code, no verdict and no fault for a screen reader`, { timeout: 30_000 }, async (name) => {
    await results(fixture[name]!, language);
    openAll();
    expect(text()).not.toMatch(RAW);
    expect(text()).not.toMatch(VERDICT[language]);
    // Always there and never folded.
    expect(section("results.unable.title", language)).toBeVisible();
    expect(screen.getAllByText(say(language)("checkup.federal_only")).length).toBeGreaterThan(1);
    await accessible();
  });
  test.each(DRAFTS)(`${language}: %s shows no code, no verdict and no fault for a screen reader`, async (name) => {
    await draft(drafts[name]!, language);
    expect(text()).not.toMatch(RAW);
    expect(text()).not.toMatch(VERDICT[language]);
    await accessible();
  });
}

test("the first screen says the form, the direction and what is open, before anything else", async () => {
  await results(fixture.checkup_differences!);
  const first = section("results.summary.differences_found");
  expect(document.querySelector("main section")).toBe(first);
  expect(within(first).getByText("You used Form 1040. By your answers, that is the form to expect.")).toBeVisible();
  expect(within(first).getByText(/^\$600 in your favor/)).toBeVisible();
  expect(within(first).getByText("It starts at one line: Form 1040, line 25a.")).toBeVisible();
  expect(within(first).getByText(en("results.answer.unable_one"))).toBeVisible();
  expect(within(first).getByText(en("checkup.federal_only"))).toBeVisible();
});

test("each amount stands under its own name", async () => {
  await results(fixture.checkup_differences!);
  const money = within(section("results.money.title"));
  const card = (name: MessageKey) => within(money.getByRole("heading", { name: new RegExp(`^${en(name)}`) }).parentElement!);
  expect(card("results.money.as_filed").getByText(en("results.money.owed")).nextSibling).toHaveTextContent("$215");
  expect(card("results.money.recomputed").getByText(en("results.money.refund")).nextSibling).toHaveTextContent("$385");
  expect(card("results.money.settled").getByText(en("results.money.paid")).nextSibling).toHaveTextContent("$215");
  // Tax was due, so nobody is asked for a refund.
  expect(card("results.money.settled").queryByText(en("results.money.refunded"))).toBeNull();
  expect(card("results.money.settled").queryByRole("link")).toBeNull();
  expect(money.getByText("Still open after what was paid and refunded: Refund $600")).toBeVisible();
  expect(money.queryByRole("heading", { name: en("results.money.irs_adjusted") })).toBeNull();
});

test("what is not known about paid and received money is asked for where it happened", async () => {
  const view = structuredClone(fixture.checkup_none!);
  Object.assign(view.totals, { refund_received: null, paid: null, still_open: null });
  view.totals.as_filed!.outcome = { kind: "refund", amount: "385.00" };
  await results(view);
  const moved = within(screen.getByRole("heading", { name: en("results.money.settled") }).parentElement!);
  expect(moved.getByText(en("results.money.refunded")).nextSibling).toHaveTextContent(en("history.not_answered"));
  expect(moved.queryByText(en("results.money.paid"))).toBeNull();
  expect(moved.getByRole("link")).toHaveAttribute("href", "#/returns/r_1/filed/history");
});

test("the changed figures get a column of their own", async () => {
  const view = structuredClone(fixture.checkup_differences!);
  view.totals.irs_adjusted = { ...view.totals.as_filed!, total_tax: "6000.00", outcome: { kind: "refund", amount: "200.00" } };
  await results(view);
  expect(screen.getByRole("heading", { name: en("results.money.irs_adjusted") })).toBeVisible();
  expect(screen.getByText(en("results.money.against_adjusted"))).toBeVisible();
});

test("the cause comes first and the lines that follow are folded under it", async () => {
  await results(fixture.checkup_differences!);
  const lines = within(section("results.lines.title"));
  expect(lines.getByText("Form 1040, line 25a")).toBeVisible();
  expect(lines.queryByText("Form 1040, line 37")).toBeNull();
  await userEvent.click(lines.getByRole("button", { name: "5 more lines differ only because of this" }));
  expect(lines.getByText("Form 1040, line 37")).toBeVisible();
});

test("a difference opens to its document, its steps and the official source", async () => {
  await results(fixture.checkup_differences!);
  const lines = within(section("results.lines.title"));
  await userEvent.click(lines.getByRole("button", { name: /^Documents, steps and source: Form 1040, line 25a/ }));
  expect(lines.getByRole("link", { name: "W-2 from Example Systems, box 2" })).toHaveAttribute(
    "href", "#/returns/r_1/documents/d_0000000000000001");
  expect(lines.getByText(en("op.sum_boxes"))).toBeVisible();
  expect(lines.getByRole("link", { name: /Line 25a, p\. 39/ })).toHaveAttribute("href", "https://www.irs.gov/pub/irs-prior/i1040gi--2025.pdf");
});

test("a link to one line opens it where it is folded, and leads back to the cause", async () => {
  await results(fixture.checkup_differences!, "en", "f1040.34");
  const heading = await screen.findByRole("heading", { name: /Form 1040, line 34/ });
  await waitFor(() => expect(heading).toHaveFocus());
  await userEvent.click(within(heading.closest("article")!).getByRole("button", { name: "See where it starts: Form 1040, line 25a" }));
  const lines = within(section("results.lines.title"));
  await waitFor(() => expect(lines.getByRole("heading", { name: /Form 1040, line 25a/ })).toHaveFocus());
});

test("a line that no shown cause explains is still listed", () => {
  const diffs = structuredClone(fixture.checkup_differences!.line_diffs).slice(1);
  expect(byCause(diffs)).toMatchObject({ roots: [], others: diffs });
});

test("nothing found says so with the list of what was checked, and offers no draft", async () => {
  await results(fixture.checkup_none!);
  expect(screen.getByRole("heading", { name: "No differences found in what was checked" })).toBeVisible();
  const checked = within(section("results.checked.title"));
  expect(checked.getByText("The sums on the return itself: 16 checked")).toBeVisible();
  expect(checked.getByText(/Pay; Tax held back, on Forms W-2/)).toBeVisible();
  expect(section("results.unable.title")).toHaveTextContent(/special cases/);
  expect(screen.queryByRole("link", { name: en("results.amend.action") })).toBeNull();
});

test("while residency is open there is no new figure, and each missing answer is a link", async () => {
  await results(fixture.checkup_residency_open!);
  expect(screen.getByText(en("results.answer.open"))).toBeVisible();
  expect(screen.getByText(en("results.money.no_figure"))).toBeVisible();
  const open = within(section("results.open.title"));
  expect(open.getAllByText(/is not answered yet/)).toHaveLength(2);
  expect(open.getByText(/2025, 2024, 2023/)).toBeVisible();
  expect(open.getAllByRole("link")[0]).toHaveAttribute("href", expect.stringMatching(/^#\/returns\/r_1\/identity\/\w+\/taxpayer\.visa_periods$/));
  expect(document.querySelector("main")!.textContent).not.toContain("$385");
  // The W-2 differs from the return, but without new figures there is nothing to put into a draft.
  expect(screen.queryByRole("link", { name: en("results.amend.action") })).toBeNull();
});

test("what this version does not cover is said as that", async () => {
  const view = structuredClone(fixture.checkup_residency_open!);
  view.problems = [{ code: "treaty_status_changed", params: {}, kind: "out_of_scope" }];
  await results(view);
  expect(section("results.not_covered.title")).toHaveTextContent(en("problem.treaty_status_changed"));
});

test("lines that wait or could not be read are named, with the way to them", async () => {
  await results(fixture.checkup_to_confirm!);
  const unable = within(section("results.unable.title"));
  expect(unable.getByText("Not confirmed yet, so left out of the comparison: Form 1040, line 1a.")).toBeVisible();
  expect(unable.getByText("Could not be read from the PDF, so left out of the comparison: Form 1040, line 25a.")).toBeVisible();
  expect(unable.getAllByRole("link").map((a) => a.getAttribute("href"))).toContain("#/returns/r_1/filed/lines");
});

test("the other form is named with what it is", async () => {
  await results(fixture.checkup_wrong_form!);
  const form = within(section("results.form.title"));
  expect(form.getByText(en("form.f1040"))).toBeVisible();
  expect(form.getByText(en("form.f1040nr"))).toBeVisible();
  expect(screen.getAllByText(/^\$2,865 in favor of the IRS/).length).toBeGreaterThan(0);
});

test("Social Security and Medicare tax is separate money with its own total", async () => {
  await results(fixture.checkup_fica_found!);
  const fica = within(section("results.fica.title"));
  expect(fica.getByText(en("results.fica.total")).nextSibling).toHaveTextContent("$5,202");
  expect(fica.getAllByRole("listitem").map((li) => li.textContent)).toContain(en("fica.route.ask_employer_first"));
  expect(section("results.money.title")).not.toHaveTextContent("5,202");
  expect(within(section("results.summary.differences_found")).getByText(/^\$5,202 of Social Security/)).toBeVisible();
});

test("a total that is still open gets no amount", async () => {
  const view = structuredClone(fixture.checkup_fica_found!);
  view.fica.findings.push({ ...view.fica.findings[0]!, document_id: "d_0000000000000009", code: "split_needed", amount: null,
    params: { periods: [{ start: "2025-01-01", end: "2025-05-31" }] } });
  view.fica.amount = null;
  await results(view);
  expect(within(section("results.summary.differences_found")).getByText(en("results.answer.fica_found_open"))).toBeVisible();
  expect(within(section("results.fica.title")).queryByText(en("results.fica.total"))).toBeNull();
});

test("tax that was paid back is said to be settled", async () => {
  const view = structuredClone(fixture.checkup_fica_found!);
  Object.assign(view.fica, { amount: "0.00", route: [] });
  Object.assign(view.fica.findings[0]!, { repaid: "5202.00", amount: "0.00" });
  view.summary.fica = "none_found";
  await results(view);
  const fica = section("results.fica.title");
  expect(fica).toHaveTextContent(en("results.fica.settled"));
  expect(fica).not.toHaveTextContent(en("results.fica.none_found"));
  expect(within(fica).getByText(en("history.fica_repaid")).nextSibling).toHaveTextContent("$5,202");
});

test("the first screen names two open points and leads to the rest", async () => {
  await results(fixture.checkup_wrong_form!);
  const first = within(section("results.summary.differences_found"));
  expect(first.getByText("4 things could not be checked. The first ones:")).toBeVisible();
  await userEvent.click(first.getByRole("button", { name: en("results.answer.see_unable") }));
  await waitFor(() => expect(screen.getByRole("heading", { name: en("results.unable.title") })).toHaveFocus());
});

test("a return that is not entered is asked for", async () => {
  const view = structuredClone(fixture.checkup_none!);
  Object.assign(view, { filed: null, line_diffs: [], unable: [{ code: "filed_return_not_read", params: {} }] });
  Object.assign(view.summary, { income_tax: "not_finished" });
  Object.assign(view.form_check, { code: "filed_form_unknown", filed: null });
  Object.assign(view.totals, { as_filed: null, code: null, difference: null, still_open: null });
  await results(view);
  expect(screen.getAllByRole("link", { name: "Go to “The return you filed”" })[0]).toHaveAttribute("href", "#/returns/r_1/filed");
});

/** What leaving the questionnaire does with a name typed there. */
const typeName = async (name: string) => {
  const store = interviewStore("r_1");
  await store.load();
  store.edit(store.get().sheet!.questions.find((q) => q.id === "name" && q.person === "taxpayer")!, name);
  store.flush();
};

test("an answer typed a moment before is saved before the results are asked for", async () => {
  let release = () => {};
  const save = onSave;
  onSave = async (body) => {
    await new Promise<void>((resolve) => (release = resolve));
    return save(body);
  };
  await typeName("Testa Person");
  checkup = { status: 200, body: fixture.checkup_none };
  shown(<CheckupPage id="r_1" />, "en");
  await act(async () => {});
  expect(calls).toContain("PUT /api/returns/r_1/answers");
  expect(calls).not.toContain("GET /api/returns/r_1/checkup");
  release();
  await screen.findByRole("heading", { name: en("results.summary.none_found") });
  expect(screen.queryByText(en("results.unsaved"))).toBeNull();
});

test("what is typed and not saved is said, with the way to it", async () => {
  onSave = async () => ({ status: 500, body: { error: { code: "internal" } } });
  await typeName("Testa Person");
  filedDrafts.keep("r_1", DRAFT, {} as FiledDraft);
  await results(fixture.checkup_none!);
  const note = within(screen.getByText(en("results.unsaved")).parentElement!);
  expect(note.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual([
    "#/returns/r_1/identity/household/taxpayer.name", "#/returns/r_1/filed/lines"]);
});

test("a failure can be tried again", async () => {
  checkup = { status: 409, body: { error: { code: "filed_damaged", params: {} } } };
  shown(<CheckupPage id="r_1" />, "en");
  expect(await screen.findByRole("alert")).toHaveTextContent(en("code.filed_damaged"));
  checkup = { status: 200, body: fixture.checkup_none };
  await userEvent.click(screen.getByRole("button", { name: en("common.retry") }));
  await screen.findByRole("heading", { name: en("results.summary.none_found") });
});

test("the draft is made only when asked, and first says what it is", async () => {
  amendment = { status: 200, body: drafts.amendment };
  shown(<AmendmentPage id="r_1" />, "en");
  await act(async () => {});
  expect(screen.getByText(en("amendment.intro"))).toBeVisible();
  expect(calls).not.toContain("POST /api/returns/r_1/checkup/amendment");
  await userEvent.click(screen.getByRole("button", { name: en("amendment.action") }));
  await waitFor(() => expect(screen.getByRole("heading", { name: "A further refund of $600 would be claimed" })).toHaveFocus());
  const table = within(screen.getByRole("table"));
  expect(table.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(
    (["original", "change", "corrected"] as const).map((c) => en(`amendment.column.${c}`)));
  expect(table.getByRole("rowheader", { name: /^12: / }).closest("tbody")).toHaveTextContent("$6,200+$600$6,800");
  expect(screen.getByText(en("amendment.state"))).toBeVisible();
  expect(screen.getByText(en("amendment.fica"))).toBeVisible();
});

test("what the draft still needs has its link", async () => {
  await draft(drafts.amendment_missing!);
  const missing = within(section("amendment.missing"));
  expect(missing.getByText(en("amend.amended_before_unknown"))).toBeVisible();
  expect(missing.getByRole("link")).toHaveAttribute("href", "#/returns/r_1/filed/history");
});

test("lines of one form that need the same are one sentence, with one link", async () => {
  const at = (code: string, form: string, line: string) => ({ code, params: { form, line } });
  const view: AmendmentView = {
    op: "form_1040x", form: "1040", switch: false, result: null, direction: null, notes: [],
    missing: [
      at("line_not_given", "f1040", "13a"), at("line_not_confirmed", "f1040", "25a"), at("line_not_given", "f1040", "18"),
      at("line_not_given", "sched_3", "8"), at("line_not_confirmed", "f1040", "33"),
    ],
  };
  const page = await draft(view);
  const missing = section("amendment.missing");
  expect(missing).toHaveTextContent("These lines of Form 1040 are needed: 13a, 18. Look them up");
  expect(missing).toHaveTextContent("compare these lines of Form 1040 with your copy and confirm them: 25a, 33.");
  // One line alone keeps the sentence of its code.
  expect(missing).toHaveTextContent(/Line 8 of Schedule 3.* is needed\./);
  expect(within(missing).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["#/returns/r_1/filed/lines"]);
  expect(within(missing).getByRole("link")).toHaveTextContent("Go to “The lines of the return you filed”");
  page.unmount();
  await draft(view, "zh");
  expect(section("amendment.missing", "zh")).toHaveTextContent("还需要 Form 1040 的这些行：13a、18。");
  expect(section("amendment.missing", "zh")).toHaveTextContent("对照，并确认：25a、33。");
});

test("where a draft is ruled out, nobody is sent to look up the rest", async () => {
  const missing = ["refund_received_unknown", "dual_status_not_covered"].map((code) => ({ code, params: {} }));
  await draft({ op: "form_1040x", form: "1040", switch: false, result: null, missing, direction: null, notes: [] });
  const reasons = within(section("amendment.none"));
  expect(reasons.getByText(en("amend.dual_status_not_covered"))).toBeVisible();
  expect(reasons.queryByText(en("amend.refund_received_unknown"))).toBeNull();
});

test("every reason against a draft has a page that settles it, or rules the draft out", () => {
  for (const code of Object.keys(codeList.codes.amend)) expect(placeOf(code) === undefined, code).toBe(rulesOut(code));
});

test("a change of form shows the new return and what would have to be paid", async () => {
  await draft(drafts.amendment_other_form!);
  expect(screen.getByText("Here the form itself changes, from Form 1040 to Form 1040-NR.")).toBeVisible();
  expect(screen.getByRole("heading", { name: "$2,865 would have to be paid, plus interest" })).toBeVisible();
  expect(section("amendment.settlement.title")).toHaveTextContent("Tax to pay now$2,865");
  // Form 1040 has no line for the tax of Schedule NEC: that is not a blank line of the filed return.
  expect(section("amendment.comparison")).toHaveTextContent(`${en("amendment.role.nec_tax")}No such line–$0`);
  expect(screen.getByRole("region", { name: "All amounts on the new Form 1040-NR" })).toHaveTextContent("a whole new Form 1040-NR behind it");
});

test("a change of form can go the other way", async () => {
  await draft(drafts.amendment_back_to_1040!);
  expect(screen.getByText("Here the form itself changes, from Form 1040-NR to Form 1040.")).toBeVisible();
  expect(screen.getByRole("heading", { name: "A further refund of $3,025 would be claimed" })).toBeVisible();
  const whole = screen.getByRole("region", { name: "All amounts on the new Form 1040" });
  expect(whole).toHaveTextContent("a whole new Form 1040 behind it");
  // A line's name is that of the new form: 12e is on Form 1040 only.
  expect(whole).toHaveTextContent(`12e: ${en("line.f1040.12e")}$15,750`);
});

test("every code the engine can send becomes a sentence in both languages", () => {
  const params: Record<string, unknown> = {
    question: "visa_periods", questions: ["taxpayer.birth_date", "spouse.blind", "other_items"], person: "dependent_2", owner: "joint",
    document_id: "d_1", documents: ["d_1", "d_2"], document_kind: "1099-INT", box: "14", boxes: ["2_short_term", "applicable_8949_checkbox"],
    lines: [{ form: "f1040", line: "1a" }], line: "7a", form: "sched_d", filed: "single", expected: "100.00", relation: "15 == max(0, 11b - 14)",
    items: ["b", "d1", "k.alt_method", "treaty_1.months_claimed"], item: "gambling_or_prizes", income: "dividends", residency: "dual_status",
    filing_status: "single", periods: [{ start: "2025-02-01", end: "2025-12-31" }], about: "student_loan_interest", refund: "3.00", paid: "4.00",
    paid_on: "2027-01-05", filed_on: "2026-04-16", due: "2026-04-15",
    amount: "1.00", short_term: "1.00", long_term: "2.00", last_day: "2025-05-01", counted_from: "2026-04-15",
    income_code: "18", w2_code: "Q", year: 2025, op: "copy", places: "", limit: "40000.00",
  };
  const documents: CheckupView["documents"] = [
    { id: "d_1", kind: "1099-B", payer: "Example Broker", owner: "taxpayer" },
    { id: "d_2", kind: "W-2", payer: "", owner: "spouse" },
  ];
  const beside = { filed: "1040", expected: "1040-NR", filed_status: "single", expected_status: "married_filing_jointly",
    test_met_on: "2026-06-03", difference: "-5.00", document_id: "d_1", amount_limit: "10.00" };
  for (const language of LANGUAGES) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents });
    for (const [area, codes] of Object.entries(codeList.codes as Record<string, Record<string, string[]>>)) {
      if (area === "read") continue;
      for (const [code, names] of Object.entries(codes)) {
        for (const name of names) expect(params, `${area}.${code}`).toHaveProperty(name);
        const sent = Object.fromEntries(names.map((name) => [name, params[name]]));
        if (code === "filing_status_differs") sent.expected = "head_of_household";
        if (code === "facts_contradict") sent.questions = params.questions;
        const said = words.say(area, { code, params: sent }, beside);
        expect(said, `${area}.${code}`).not.toMatch(RAW);
      }
    }
  }
});

test("no line of any form goes by its id", () => {
  for (const language of LANGUAGES) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents: [] });
    for (const [form, lines] of Object.entries(codeList.lines))
      for (const line of lines)
        for (const said of [words.place({ form, line }), words.spot({ form, line }), words.name({ form, line }), words.number(line, form)]) {
          expect(said, `${form}.${line}`).toBeTruthy();
          expect(said, `${form}.${line}`).not.toMatch(/_|\.[a-z]/);
        }
  }
  const { place, number, places } = makeWords(en, "en", { id: "r_1", year: 2025, documents: [] });
  expect(place({ form: "f8949", line: "short_term.1.row03.h" })).toBe("Form 8949, line 1(h), row 3");
  expect(place({ form: "sched_1a", line: "22a.ii" })).toBe("Schedule 1-A, line 22a(ii)");
  expect(place({ form: "sched_b", line: "interest_3.amount" })).toBe("Schedule B: Interest from payer 3 on the list (line 1)");
  expect(number("interest_3.amount", "sched_b")).toBe("Interest from payer 3 on the list (line 1)");
  expect(places([{ form: "f1040", line: "filing_status.single" }])).toBe(en("results.unable.status_box"));
});

test("a printed calculation reads as one", () => {
  const { relation } = makeWords(en, "en", { id: "r_1", year: 2025, documents: [] });
  expect(relation("9 == 1z + 2b")).toBe("9 = 1z + 2b");
  expect(relation("15 == max(0, 11b - 14)")).toBe("15 = 11b − 14, but not below 0");
  expect(relation("1z == sum(1a..1h)")).toBe("1z = lines 1a to 1h added up");
  expect(relation("6 == max(0, min(3, 4, 5))")).toBe("6 = the smallest of (3, 4, 5), but not below 0");
  expect(relation("7 == 1a.h + 5 - max(6, -6)", "sched_d")).toBe("7 = 1a(h) + 5 − 6");
  expect(relation("2.d == short_term.1.row01.d + short_term.1.row02.d", "f8949")).toBe("2(d) = 1(d) row 1 + 1(d) row 2");
  // Dollars and rates are not mistaken for line numbers.
  expect(relation("30 == min(27, 2000) + 29")).toBe("30 = the smallest of (27, $2,000) + 29");
  expect(relation("21 == 20 * 0.0145")).toBe("21 = 20 × 1.45%");
  expect(relation("1e == treaty_1.exempt_amount", "sched_oi")).toBe("1e = Income exempt under a treaty, row 1 (item L)");
});

test("a step without a formula leaves no empty brackets", () => {
  const { reason } = makeWords(en, "en", { id: "r_1", year: 2025, documents: [] });
  const params = { expected: "1700.00", relation: "" };
  expect(reason({ code: "arithmetic", params, caused_by: [] }, { form: "sched_8812", line: "14" })).toBe(
    "By the form’s own instructions, the filed lines give $1,700 here.");
});

const first = (view: CheckupView, language: Language = "en") =>
  screen.getByRole("region", { name: say(language)(`results.summary.${view.summary.income_tax}`) });
const lineCard = (key: string) => within(document.getElementById(cardId(key))!.closest("article")!);
/** The card about amending. */
const amend = () => screen.getByText(en("results.amend.title")).parentElement!;

test("a bill that also took back the refund leaves nothing open, and is explained", async () => {
  const view = fixture.checkup_changed_by_irs!;
  const page = await results(view);
  expect(first(view)).toHaveTextContent(en("total.no_difference"));
  expect(first(view)).toHaveTextContent(en("total.note.already_changed_by_irs"));
  expect(first(view)).toHaveTextContent(en("results.answer.first_sent"));
  expect(first(view)).not.toHaveTextContent(/in your favor|It starts at/);
  const money = section("results.money.title");
  expect(money).toHaveTextContent("also settles the earlier refund of $2,105.");
  expect(money).toHaveTextContent("Still open after what was paid and refunded: $0Interest");
  expect(screen.queryByRole("link", { name: en("results.amend.action") })).toBeNull();
  page.unmount();
  await results(view, "zh");
  expect(first(view, "zh")).toHaveTextContent("联邦税的总数没有差别。");
  expect(first(view, "zh")).toHaveTextContent(say("zh")("results.answer.first_sent"));
  expect(document.querySelector("main")!.textContent).not.toMatch(/对你有利/);
});

test("a refund that is on its way is not taken for one that arrived", async () => {
  const view = structuredClone(fixture.checkup_none!);
  view.totals.notes = [{ code: "refund_not_arrived", params: { amount: "1019.00" } }];
  await results(view);
  expect(first(view)).toHaveTextContent("The refund of $1,019 has not arrived yet.");
  expect(section("results.money.title")).toHaveTextContent("The refund of $1,019 has not arrived yet.");
});

test("a draft after a change that already gave these totals says that nothing is left to amend", async () => {
  await draft(drafts.amendment_already_changed!);
  expect(section("amendment.none")).toHaveTextContent(en("amend.already_changed"));
  expect(screen.queryByRole("link", { name: /What happened afterwards/ })).toBeNull();
});

test("a joint return that needed a statement leads to that question, without a word on the form", async () => {
  const view = fixture.checkup_statement_unknown!;
  await results(view);
  for (const place of [first(view), section("results.form.title")]) {
    expect(place).toHaveTextContent(/You used Form 1040 as a joint return.+signed by both.+Did your return have (that statement|it)\?/);
    expect(place).not.toHaveTextContent(/would be expected|the form to expect\. |other form/);
    expect(within(place).getAllByRole("link")[0]).toHaveAttribute("href", "#/returns/r_1/filed/history");
  }
  expect(section("results.form.title")).toHaveTextContent(/the income of both from the whole world belongs on the return/);
  expect(section("results.open.title")).toHaveTextContent(/statement/);
});

test("the first card says the weightiest two about the form in few words, and the section below says all in full", async () => {
  const view = fixture.checkup_two_nonresidents!;
  const { conditions, filed_status, expected_status } = view.form_check;
  expect(conditions).toEqual(["joint_return_of_two_nonresidents", "no_standard_deduction_nonresident", "other_filing_status"]);
  await results(view);
  const statuses = { filed_status: en(`q.filing_status.option.${filed_status}` as MessageKey), expected_status: en(`q.filing_status.option.${expected_status}` as MessageKey) };
  const form = section("results.form.title");
  conditions.forEach((code, i) => {
    const brief = en(`results.form.brief.${code}` as MessageKey, statuses);
    if (i < 2) expect(first(view)).toHaveTextContent(brief);
    else expect(first(view)).not.toHaveTextContent(brief);
    expect(form).toHaveTextContent(en(`formcheck.condition.${code}` as MessageKey, statuses));
  });
  expect(form).toHaveTextContent(en("results.form.other_rules"));
});

test("every sentence about the form has its short one for the first card", () => {
  const codes = Object.keys(texts).filter((key) => key.startsWith("formcheck.condition.")).map((key) => key.split(".")[2]!);
  expect(codes.length).toBeGreaterThan(4);
  const brief = Object.keys(texts).filter((key) => key.startsWith("results.form.brief.")).map((key) => key.split(".")[3]!);
  expect(brief.sort()).toEqual([...codes, "joint_statement_unknown"].sort());
});

test("two nonresidents are not sent to look for a statement, nor told that the law forbids the change", async () => {
  const view = fixture.checkup_two_nonresidents!;
  const page = await results(view);
  expect(first(view)).toHaveTextContent("A joint return was generally not open to you");
  expect(section("results.form.title")).toHaveTextContent("A joint return was generally not open to you then, with or without a statement.");
  for (const place of [first(view), section("results.form.title")])
    expect(place).not.toHaveTextContent(/Look for that statement|Did your return have/);
  page.unmount();
  await draft(drafts.amendment_two_nonresidents!);
  expect(section("amendment.none")).toHaveTextContent(en("amend.joint_return_not_open"));
  expect(section("amendment.none")).not.toHaveTextContent(/law usually does not allow/);
  expect(screen.queryByRole("link", { name: /lines of the return/ })).toBeNull();
});

test("an amount from a schedule that was not sent names its paper or its cause", async () => {
  const page = await results(fixture.checkup_nonresident_investments!);
  expect(lineCard("f1040nr.23a").getByText(/^By your documents and answers, this line should have an amount from Schedule NEC/)).toHaveTextContent(
    /That form was not with the return you entered\. The amount comes from: 1099-DIV from .+, box 1a\.$/);
  expect(lineCard("f1040nr.2b").getByText(/a nonresident pays no US tax on it/)).toHaveTextContent(/1099-INT from .+, box 1/);
  expect(lineCard("f1040nr.3b").getByText(/on this return it belongs on Schedule NEC/)).toHaveTextContent(/line 1a\(a\)/);
  page.unmount();
  const again = await results(fixture.checkup_children!);
  expect(lineCard("f1040.10").getByText(/an amount from Schedule 1\b/)).toHaveTextContent(/comes from: student loan interest; 1098-E from .+, box 1\.$/);
  again.unmount();
  await results(fixture.checkup_children!, "zh");
  expect(lineCard("f1040.10").getByText(/Schedule 1/, { selector: "p" })).toHaveTextContent(/没有这张表。金额来自：学生贷款利息/);
});

test("children are counted without a dollar sign, and the one who does not count is named", async () => {
  student.write("taxpayer.dependents", [{ name: "Tara Example" }, { name: "Dev Example" }]);
  await results(fixture.checkup_children!);
  const card = lineCard("sched_8812.4");
  for (const [name, value] of [["results.lines.filed", "2"], ["results.lines.computed", "1"], ["results.lines.difference", "−1"]] as const)
    expect(card.getByText(en(name)).nextSibling).toHaveTextContent(new RegExp(`^${value}$`));
  expect(card.getByText(/The return counts more people here than your answers do/)).toHaveTextContent(
    "Not counted, because of the answer to: Dev Example: Social Security number of a dependent.");
  openAll();
  // In the steps of another line too: 2,200 for each of the children on line 4.
  const step = lineCard("sched_8812.5");
  expect(step.getByText("$2,200", { selector: "dd" })).toBeVisible();
  expect(step.getByText(/^Schedule 8812, line 4 · /)).toHaveTextContent(/: 1$/);
});

test("the lost standard deduction is said where it decides", async () => {
  const page = await results(fixture.checkup_split_year!);
  expect(lineCard("f1040.12e").getByText(en("diff.no_standard_deduction_split_year"))).toBeVisible();
  const form = section("results.form.title");
  expect(form).toHaveTextContent("TaxFill compares the lines of Form 1040 only, not those of the Form 1040-NR that goes behind it.");
  page.unmount();
  await results(fixture.checkup_wrong_form!);
  expect(section("results.form.title")).toHaveTextContent("A nonresident has no standard deduction, except some students and trainees from India");
});

test("the statement of a split year is not asked for and keeps nothing open", async () => {
  const view = fixture.checkup_first_year_choice!;
  expect(view.summary.income_tax).toBe("none_found");
  await results(view);
  const unable = within(section("results.unable.title"));
  const said = unable.getByText(en("unable.statement_not_compared"));
  expect(within(said.closest("li")!).queryByRole("link")).toBeNull();
});

test("tax still due is not put as a decision, and its interest has a date", async () => {
  const page = await results(fixture.checkup_owed!);
  expect(amend()).toHaveTextContent(en("amendment.decision.owed"));
  expect(amend()).not.toHaveTextContent(/your decision/);
  const dates = section("results.dates.title");
  expect(dates).toHaveTextContent(en("deadline.interest_from"));
  expect(dates).toHaveTextContent(en("deadline.interest_from.passed"));
  page.unmount();
  const other = await results(fixture.checkup_differences!);
  expect(amend()).toHaveTextContent(en("amendment.decision.refund"));
  expect(section("results.dates.title")).not.toHaveTextContent(en("deadline.interest_from"));
  other.unmount();
  const owed = await draft(drafts.amendment_owed!);
  expect(section("amendment.owed", "en", { amount: "$4,050" })).toHaveTextContent(en("amendment.decision.owed"));
  expect(screen.queryByText(en("amendment.decision"))).toBeNull();
  owed.unmount();
  await draft(drafts.amendment!);
  expect(screen.getByText(en("amendment.decision.refund"))).toBeVisible();
});

test("too large a refund that has not come yet is no tax to pay now, and the draft says why it counts it", async () => {
  const notes = [{ code: "refund_not_arrived", params: { amount: "4100.00" } }];
  const view = structuredClone(fixture.checkup_owed!);
  Object.assign(view.totals, { still_open: "50.00", direction: null, notes });
  const page = await results(view);
  expect(first(view)).toHaveTextContent(en("total.note.refund_not_arrived", { amount: "$4,100" }));
  expect(amend()).toHaveTextContent(en("amendment.decision"));
  expect(amend()).not.toHaveTextContent(/[Ii]nterest/);
  page.unmount();
  await draft({ ...drafts.amendment_owed!, direction: null, notes });
  const bottom = section("amendment.owed.later", "en", { amount: "$4,050" });
  expect(bottom).toHaveTextContent("The refund of $4,100 has not arrived yet. The draft counts it as paid out");
  expect(bottom).toHaveTextContent(en("amendment.decision"));
  expect(screen.queryByText(/plus interest/)).toBeNull();
});

test("once the time to claim has passed, the first card and the draft say so beside the amount", async () => {
  const view = fixture.checkup_claim_over!;
  const page = await results(view);
  expect(first(view)).toHaveTextContent(en("total.note.claim_time_passed"));
  expect(amend()).toHaveTextContent(en("amendment.decision"));
  page.unmount();
  const over = await draft(drafts.amendment_claim_over!);
  expect(screen.getByRole("heading", { name: "These figures give a further refund of $600" })).toBeVisible();
  expect(screen.getByText(en("total.note.claim_time_passed"))).toBeVisible();
  expect(screen.queryByText(/would be claimed/)).toBeNull();
  over.unmount();
  const some = structuredClone(view);
  some.totals.notes = [{ code: "claim_limited", params: { limit: "215.00" } }];
  await results(some);
  expect(first(some)).toHaveTextContent("at most $215 of this can still be claimed back");
});

test("the exempt time is named with both its ends", async () => {
  await results(fixture.checkup_split_year!);
  expect(section("results.fica.title")).toHaveTextContent("only this time was free of these taxes: Jan 1, 2025 to Mar 31, 2025.");
});

test("empty boxes 3 to 6 of a student raise no alarm", async () => {
  const view = fixture.checkup_wrong_form!;
  await results(view);
  expect(first(view)).not.toHaveTextContent(/Social Security/);
  expect(section("results.fica.title")).toHaveTextContent("shows no Social Security or Medicare tax held back (boxes 4 and 6)");
});

test("tax the employer repaid in full leaves only the letter and the corrected W-2", async () => {
  await results(fixture.checkup_fica_repaid!);
  const fica = section("results.fica.title");
  expect(fica).toHaveTextContent(en("results.fica.settled"));
  expect(fica).toHaveTextContent(`${en("results.fica.route_done")}${en("fica.route.keep_the_letter")}`);
  expect(fica).not.toHaveTextContent(/Form 843|Ask the employer to pay it back/);
  expect(section("results.dates.title")).not.toHaveTextContent(en("deadline.fica_claim"));
});

test("open items of Schedule OI go by the words of the form, never by their names in the program", async () => {
  for (const language of LANGUAGES) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents: [] });
    for (const item of codeList.oi_items) {
      const said = words.say("note", { code: "schedule_oi_open", params: { items: [`treaty_1.${item}`.replace(/^treaty_1\.(?!months_claimed)/, "")] } });
      expect(said, item).not.toMatch(RAW);
      expect(said, item).not.toMatch(/[A-Z]\d?\.[A-Z]|_/);
      expect(said, item).not.toContain(say(language)("oi_item.other"));
    }
  }
  const view = structuredClone(fixture.checkup_wrong_form!);
  view.computed!.notes = [{ code: "schedule_oi_open", params: { items: ["b", "j", "treaty_1.months_claimed", "l3"] } }];
  await results(view, "zh");
  const page = document.querySelector("main")!.textContent!;
  for (const item of ["b", "j", "months_claimed", "l3"] as const) expect(page).toContain(say("zh")(`oi_item.${item}`));
  expect(page).not.toMatch(/MONTHS_CLAIMED|TREATY_1/i);
});

test("a long source is named by its title and page, not by its quotation", async () => {
  await results(fixture.checkup_differences!);
  const names = within(section("results.money.title")).getAllByRole("link").map((a) => a.textContent);
  expect(names.join()).toMatch(/IRS Pub\. 17 \(2025\), Amended Returns and Claims for Refund, p\. 18/);
  expect(names.join()).not.toMatch(/You should correct your return/);
});
