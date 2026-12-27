import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { AppProvider } from "../src/app-context";
import { byCause, cardId } from "../src/components/checkup/difference";
import { cause, headline } from "../src/components/checkup/headline";
import type { AmendmentView, CheckupView, LineDiff } from "../src/components/checkup/types";
import { makeWords, placeOf, problemList, rulesOut } from "../src/components/checkup/words";
import { LanguageProvider, translate, type MessageKey, type Params } from "../src/i18n";
import { en as texts } from "../src/i18n/en";
import { zh as zhTexts } from "../src/i18n/zh";
import type { DocumentKind, Interview, Language } from "../src/lib/api";
import { DRAFT, filedDrafts, type FiledDraft } from "../src/lib/filed";
import { formatDate } from "../src/lib/format";
import { interviewStore } from "../src/lib/interview-store";
import { boxNumber, kindForYear, splitLabel } from "../src/lib/paper";
import { AmendmentPage } from "../src/pages/checkup-amend";
import { CheckupPage } from "../src/pages/checkup";
import backend from "./backend.fixture.json";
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
/** Told what was saved about the lines of the filed return. */
let onBlank: (body: unknown) => void;
let calls: string[];
let student: ReturnType<typeof studentReturn>;
beforeEach(() => {
  calls = [];
  onBlank = () => {};
  amendment = { status: 200, body: drafts.amendment };
  student = studentReturn();
  onSave = async (body) => student.handle("PUT", "/answers", body)!;
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    calls.push(`${init.method} ${path}`);
    const replies: Record<string, () => Answer | Promise<Answer>> = {
      "/api/returns": () => ({ status: 200, body: [{ id: "r_1", year: 2025, return_id: "checkup-1", kind: "checkup", stage: "filed", exported: null, outdated: false, documents: 1, updated: null }] }),
      "/api/returns/r_1/interview": () => ({ status: 200, body: student.interview() }),
      "/api/returns/r_1/answers": () => onSave(JSON.parse(String(init.body))),
      "/api/returns/r_1/filed": () => {
        if (init.method === "PUT") onBlank(JSON.parse(String(init.body)));
        return { status: 200, body: { filed: { form: "1040", filing_status: "single", lines: { f1040: {} }, confirmed: {}, to_confirm: [], unread: [], boxes: {}, copies: [] }, revision: "1" } };
      },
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
  await waitFor(() => expect(document.getElementById("checkup-summary")).not.toBeNull());
  return page;
};
const draft = async (view: AmendmentView, language: Language = "en") => {
  amendment = { status: 200, body: view };
  const page = shown(<AmendmentPage id="r_1" />, language);
  await waitFor(() => expect(document.getElementById("amendment-draft")).not.toBeNull());
  return page;
};
/** Everything folded is opened, so the text of all of it is looked at. */
const openAll = () => {
  const closed = () => document.querySelector<HTMLElement>("main button[aria-expanded=false]");
  for (let i = 0; i < 60 && closed(); i++) fireEvent.click(closed()!);
  expect(closed()).toBeNull();
};
/** A part of the page by its name; where it is folded, it is opened. */
const section = (name: MessageKey, language: Language = "en", params?: Params) => {
  const region = screen.getByRole("region", { name: say(language)(name, params) });
  const fold = region.querySelector<HTMLElement>("h2 button[aria-expanded=false]");
  if (fold) fireEvent.click(fold);
  return region;
};
/** The first card: what came out. */
const first = () => document.getElementById("checkup-summary")!.closest("section")!;
const came = () => document.getElementById("checkup-summary")!.textContent;
/** The next steps, by their link or button. */
const next = (language: Language = "en") => within(section("results.next.title", language)).getAllByRole("listitem");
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
  test.each(VIEWS)(`${language}: %s shows no code, no verdict and no fault for a screen reader`, { timeout: 120_000 }, async (name) => {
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

test("the first card says what came out, the amounts, what is open and how much was not checked, in this order", async () => {
  await results(fixture.checkup_differences!);
  expect(document.querySelector("main section")).toBe(first());
  expect(came()).toBe("Tax withheld on Forms W-2 (line 25a): $6,200 on your return, $6,800 on your documents.");
  // Filed: 6,415 tax less 6,200 withheld is 215 to pay, and that was paid. New: 6,800 less 6,415 is 385 back. 215 + 385 = 600.
  const said = [
    "As filed$215to pay", "Worked out again$385refund", "Where it stands now",
    "You already paid $215. The new figures give a refund of $385, so $600 would come to you.",
    "You used Form 1040. By your answers, that is the form to expect.", en("checkup.federal_only"),
  ];
  const all = first().textContent!;
  const at = said.map((sentence) => all.indexOf(sentence));
  expect(at).not.toContain(-1);
  expect(at).toEqual([...at].sort((a, b) => a - b));
  // Both amounts are shown. A bare difference beside them would be a third one without a name.
  expect(first()).not.toHaveTextContent(/in your favor|starts? at/);
  // What is not there needs no sentence, and that TaxFill files nothing stands under the steps.
  expect(first()).not.toHaveTextContent(/could not be checked/);
  expect(first()).not.toHaveTextContent(en("checkup.draft"));
  expect(section("results.next.title")).toHaveTextContent(new RegExp(`${en("checkup.draft")}$`));
});

test("what to do now is numbered, starts with the server's first step, and has the way there", async () => {
  await results(fixture.checkup_differences!);
  expect(next().map((step) => step.querySelector("p")!.textContent)).toEqual([en("next.check_entries"), en("next.read_draft")]);
  expect(within(next()[1]!).getByRole("link")).toHaveAttribute("href", "#/returns/r_1/checkup/amend");
  await userEvent.click(within(next()[0]!).getByRole("button"));
  await waitFor(() => expect(document.getElementById("checkup-lines")).toHaveFocus());
  expect(screen.getByRole("heading", { name: /Form 1040, line 25a/ })).toBeVisible();
});

test("every next step has words, and those with a page of TaxFill lead to it", async () => {
  const view = structuredClone(fixture.checkup_residency_open!);
  view.next = Object.keys(codeList.codes.next).map((code) => ({ code, params: { year: 2026, amount: "765.00", bill: "900.00", on_return: "0.00", expected: "765.00" } }));
  await results(view);
  const way = Object.fromEntries(view.next.map(({ code }, i) => [code, within(next()[i]!).queryByRole("link")?.getAttribute("href") ?? null]));
  expect(way).toMatchObject({
    enter_return: "#/returns/r_1/filed?back=results",
    add_history: "#/returns/r_1/filed/history?back=results",
    read_draft: "#/returns/r_1/checkup/amend",
    check_payments: "#/returns/r_1/filed/history?back=results",
    check_repayment: "#/returns/r_1/filed/history?back=results",
    check_extension_payment: "#/returns/r_1/questions/taxpayer.extension_paid?back=results",
    check_residency: "#/returns/r_1/identity?back=results",
    check_fbar: "#/returns/r_1/questions/taxpayer.foreign_accounts_over_10000?back=results",
    answer_irs: null, file_fbar: null, pay_balance: null, wait_for_refund: null, ask_professional: null, keep_papers: null,
  });
  expect(way.confirm_lines).toMatch(/filed\/lines/);
  expect(way.answer_questions).toMatch(/visa_periods/);
  expect(way.enter_trips).toMatch(/presence/);
});

test("nothing to do is said in one step without a number", async () => {
  await results(fixture.checkup_none!);
  expect(next()).toHaveLength(1);
  expect(next()[0]).toHaveTextContent(new RegExp(`^${en("next.keep_papers")}`));
  expect(first()).toHaveTextContent(en("results.now.settled"));
});

test("the details are folded, each with what it came to; what could not be checked never is", async () => {
  await results(fixture.checkup_differences!);
  const folds = [...document.querySelectorAll("main h2 button[aria-expanded]")];
  expect(folds.map((b) => b.getAttribute("aria-expanded"))).toEqual(folds.map(() => "false"));
  expect(folds.length).toBeGreaterThan(4);
  for (const fold of folds) expect(document.getElementById(fold.getAttribute("aria-describedby")!)!.textContent).toBeTruthy();
  expect(document.getElementById("checkup-unable")!.querySelector("[aria-expanded]")).toBeNull();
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
  expect(money.queryByRole("heading", { name: en("results.money.irs_adjusted") })).toBeNull();
});

test("what is not known about paid and received money is asked for where it happened", async () => {
  const view = structuredClone(fixture.checkup_none!);
  Object.assign(view.totals, { refund_received: null, paid: null, still_open: null });
  view.totals.as_filed!.outcome = { kind: "refund", amount: "385.00" };
  await results(view);
  section("results.money.title");
  const moved = within(screen.getByRole("heading", { name: en("results.money.settled") }).parentElement!);
  expect(moved.getByText(en("results.money.refunded")).nextSibling).toHaveTextContent(en("history.not_answered"));
  expect(moved.queryByText(en("results.money.paid"))).toBeNull();
  expect(moved.getByRole("link")).toHaveAttribute("href", "#/returns/r_1/filed/history?back=results");
});

test("the changed figures get a column of their own", async () => {
  const view = structuredClone(fixture.checkup_differences!);
  view.totals.irs_adjusted = { ...view.totals.as_filed!, total_tax: "6000.00", outcome: { kind: "refund", amount: "200.00" } };
  await results(view);
  section("results.money.title");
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
    "href", "#/returns/r_1/documents/d_0000000000000001?back=results");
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
  expect(came()).toBe("No differences found in what was checked");
  const checked = within(section("results.checked.title"));
  expect(checked.getByText("The sums on the return itself: 16 checked")).toBeVisible();
  expect(checked.getByText(/Pay; Tax withheld on Forms W-2/)).toBeVisible();
  expect(section("results.unable.title")).not.toHaveTextContent(/special cases/);
  expect(screen.queryByRole("link", { name: en("results.next.draft") })).toBeNull();
});

test("while residency is open there is no new figure, and each missing answer is a link", async () => {
  await results(fixture.checkup_residency_open!);
  // The paper says something by itself; the rest waits, and the card names what for.
  expect(came()).toBe("Tax withheld on Forms W-2: $6,200 on your return, $6,800 on your documents.");
  expect(first()).toHaveTextContent("There are no new figures yet. Still open: Visa history, Days in the US.");
  expect(first()).toHaveTextContent(en("results.first.none"));
  const open = within(section("results.open.title"));
  expect(open.getAllByText(/is not answered yet/)).toHaveLength(2);
  expect(open.getByText(/2025, 2024, 2023/)).toBeVisible();
  expect(open.getAllByRole("link")[0]).toHaveAttribute("href", expect.stringMatching(/^#\/returns\/r_1\/identity\/\w+\/taxpayer\.visa_periods\?back=results$/));
  expect(document.querySelector("main")!.textContent).not.toContain("$385");
  // The W-2 differs from the return, but without new figures there is nothing to put into a draft.
  expect(screen.queryByRole("link", { name: en("results.next.draft") })).toBeNull();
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
  expect(unable.getAllByRole("link").map((a) => a.getAttribute("href"))).toContainEqual(expect.stringMatching(/^#\/returns\/r_1\/filed\/lines/));
});

test("the other form is named with what it is", async () => {
  await results(fixture.checkup_wrong_form!);
  const form = within(section("results.form.title"));
  expect(form.getByText(en("form.f1040"))).toBeVisible();
  expect(form.getByText(en("form.f1040nr"))).toBeVisible();
  expect(screen.getAllByText(/^\$2,865 in favor of the IRS/).length).toBeGreaterThan(0);
});

test("Social Security and Medicare tax is separate money with a card of its own", async () => {
  await results(fixture.checkup_fica_found!);
  const card = section("results.fica.title");
  // 68,000 x 6.2% = 4,216 and 68,000 x 1.45% = 986.
  expect(within(card).getByText(en("results.fica.withheld")).nextSibling).toHaveTextContent("$5,202");
  expect(within(card).getAllByRole("listitem").map((li) => li.querySelector("p")?.textContent)).toContain(en("fica.route.ask_employer_first"));
  expect(card.querySelector("h2 button")).toBeNull();
  expect(section("results.next.title").compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(card.compareDocumentPosition(section("results.unable.title")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(section("results.money.title")).not.toHaveTextContent("5,202");
  await userEvent.click(within(first()).getByRole("button", { name: /\$5,202 of Social Security/ }));
  await waitFor(() => expect(document.getElementById("checkup-fica")).toHaveFocus());
});

test("a part that was paid back is taken off what is still open", async () => {
  const view = structuredClone(fixture.checkup_fica_found!);
  // 5,202 withheld, 2,000 repaid: 3,202 is open.
  Object.assign(view.fica.findings[0]!, { withheld: "5202.00", repaid: "2000.00", amount: "3202.00" });
  Object.assign(view.fica, { withheld: "5202.00", repaid: "2000.00", amount: "3202.00" });
  await results(view);
  const card = within(section("results.fica.title"));
  for (const [name, amount] of [["results.fica.withheld", "$5,202"], ["history.fica_repaid", "$2,000"], ["results.fica.amount", "$3,202"]] as const)
    expect(card.getByText(en(name)).nextSibling).toHaveTextContent(amount);
  expect(first()).toHaveTextContent("$3,202 of Social Security and Medicare tax");
});

test("whom these taxes do not concern reads one sentence, without steps and without anything to open", async () => {
  await results(fixture.checkup_none!);
  const region = section("results.fica.title");
  expect(region).toHaveTextContent(en("fica.not_checked.no_such_visa"));
  expect(region.querySelector("button, ol")).toBeNull();
});

test("a total that is still open gets no amount", async () => {
  const view = structuredClone(fixture.checkup_fica_found!);
  view.fica.findings.push({ ...view.fica.findings[0]!, document_id: "d_0000000000000009", code: "split_needed", amount: null,
    params: { periods: [{ start: "2025-01-01", end: "2025-05-31" }] } });
  view.fica.amount = null;
  await results(view);
  expect(within(first()).getByText(en("results.first.fica_open"))).toBeVisible();
  expect(within(section("results.fica.title")).queryByText(en("results.fica.together"))).toBeNull();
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

test("the first card counts what could not be checked and leads to it", async () => {
  await results(fixture.checkup_wrong_form!);
  await userEvent.click(within(first()).getByRole("button", { name: "3 things could not be checked" }));
  await waitFor(() => expect(screen.getByRole("heading", { name: en("results.unable.title") })).toHaveFocus());
  const list = section("results.unable.title");
  expect(list.querySelectorAll("p").length).toBeGreaterThanOrEqual(3);
});

test("what nobody can work out here is one quiet sentence, and not counted", async () => {
  await results(fixture.checkup_kept_for_next_year!);
  expect(first()).not.toHaveTextContent(/could not be checked/);
  expect(section("results.unable.title")).toHaveTextContent(/line 36.+your own choice/);
});

test("a return that is not entered is asked for", async () => {
  const view = structuredClone(fixture.checkup_none!);
  Object.assign(view, { filed: null, line_diffs: [], unable: [{ code: "filed_return_not_read", params: {} }] });
  Object.assign(view.summary, { income_tax: "not_finished" });
  Object.assign(view.form_check, { code: "filed_form_unknown", filed: null });
  Object.assign(view.totals, { as_filed: null, code: null, difference: null, still_open: null });
  await results(view);
  expect(screen.getAllByRole("link", { name: "Go to “The return you filed”" })[0]).toHaveAttribute("href", "#/returns/r_1/filed?back=results");
  expect(came()).toBe(en("head.no_return"));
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
    "#/returns/r_1/identity/household/taxpayer.name?back=results", "#/returns/r_1/filed/lines?back=results"]);
});

test("a failure can be tried again", async () => {
  checkup = { status: 409, body: { error: { code: "filed_damaged", params: {} } } };
  shown(<CheckupPage id="r_1" />, "en");
  expect(await screen.findByRole("alert")).toHaveTextContent(en("code.filed_damaged"));
  checkup = { status: 200, body: fixture.checkup_none };
  await userEvent.click(screen.getByRole("button", { name: en("common.retry") }));
  await screen.findByRole("heading", { name: en("results.summary.none_found") });
});

test("the draft stands there at once, and first says what it is", async () => {
  amendment = { status: 200, body: drafts.amendment };
  shown(<AmendmentPage id="r_1" />, "en");
  expect(screen.getByText(en("amendment.intro"))).toBeVisible();
  expect(await screen.findByRole("heading", { name: "A refund of $600 would be claimed" })).toBeVisible();
  // The forms are the way on, at the top and at the end.
  expect(screen.getAllByRole("link", { name: en("amendment.to_forms") })).toHaveLength(2);
  const table = within(screen.getByRole("table"));
  expect(table.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(
    (["original", "change", "corrected"] as const).map((c) => en(`amendment.column.${c}`)));
  expect(table.getByRole("rowheader", { name: /^12: / }).closest("tbody")).toHaveTextContent("$6,200+$600$6,800");
  // The state return is one of the steps, and said there alone.
  expect(screen.getAllByText(/state return/)).toHaveLength(1);
  expect(section("amendment.steps")).toHaveTextContent(en("amendment.step.state"));
  expect(screen.getByText(en("amendment.fica"))).toBeVisible();
});

test("what the draft still needs has its link", async () => {
  await draft(drafts.amendment_missing!);
  const missing = within(section("amendment.missing"));
  expect(missing.getByText(en("amend.amended_before_unknown"))).toBeVisible();
  expect(missing.getByRole("link")).toHaveAttribute("href", "#/returns/r_1/filed/history?back=draft");
});

test("lines nobody has looked at are one question, and all blank answers it", async () => {
  const lines: unknown[] = [];
  const page = await draft(drafts.amendment_open_lines!);
  const open = section("amendment.open.title", "en", { count: 3 });
  expect(open).toHaveTextContent("Are they all blank on your return? Additions to tax (line 17), Credits on lines 19 and 20 together (line 21), Other taxes (line 23).");
  expect(within(open).getByRole("link", { name: en("amendment.open.fill") })).toHaveAttribute("href", expect.stringMatching(/filed\/lines.*f1040\.17.*back=draft/));
  // What is open is said here too, without a draft.
  expect(open).toHaveTextContent("so $600 would come to you.");
  onBlank = (body) => void lines.push(body);
  amendment = { status: 200, body: drafts.amendment };
  await userEvent.click(within(open).getByRole("button", { name: en("amendment.open.blank") }));
  await waitFor(() => expect(screen.getByRole("heading", { name: "A refund of $600 would be claimed" })).toBeVisible());
  expect(JSON.stringify(lines)).toMatch(/"17"/);
  page.unmount();
});

test("lines that cannot all be blank get no such button, and read ones are to be compared", async () => {
  const view = structuredClone(drafts.amendment_open_lines!);
  view.blank_fits = false;
  view.open_lines.push({ form: "f1040", line: "25a", state: "to_confirm" });
  await draft(view);
  const open = section("amendment.open.title", "en", { count: 4 });
  expect(within(open).queryByRole("button")).toBeNull();
  expect(open).toHaveTextContent("They cannot all be blank");
  expect(open).toHaveTextContent("compare these lines with your copy: Tax withheld on Forms W-2 (line 25a).");
});

test("where a draft is ruled out, nobody is sent to look up the rest", async () => {
  const missing = ["refund_received_unknown", "dual_status_not_covered"].map((code) => ({ code, params: {} }));
  await draft({ ...drafts.amendment_open_lines!, missing });
  const reasons = within(section("amendment.none"));
  expect(reasons.queryByRole("button")).toBeNull();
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
  const steps = within(section("amendment.steps")).getAllByRole("listitem");
  expect(steps[1]).toHaveTextContent("TaxFill fills in page 1 of Form 1040-X, without amounts, and a whole new Form 1040-NR");
  expect(steps[3]).toHaveTextContent("Pay the $2,865 with it");
  expect(section("amendment.settlement.title")).toHaveTextContent("Tax to pay now$2,865");
  // Form 1040 has no line for the tax of Schedule NEC: that is not a blank line of the filed return.
  expect(section("amendment.comparison")).toHaveTextContent(`${en("amendment.role.nec_tax")}No such line–$0`);
  expect(screen.getByRole("region", { name: "All amounts on the new Form 1040-NR" })).toHaveTextContent("a whole new Form 1040-NR behind it");
});

test("a change of form can go the other way", async () => {
  await draft(drafts.amendment_back_to_1040!);
  expect(screen.getByText("Here the form itself changes, from Form 1040-NR to Form 1040.")).toBeVisible();
  expect(screen.getByRole("heading", { name: "A refund of $3,025 would be claimed" })).toBeVisible();
  const whole = screen.getByRole("region", { name: "All amounts on the new Form 1040" });
  expect(whole).toHaveTextContent("a whole new Form 1040 behind it");
  // A line's name is that of the new form: 12e is on Form 1040 only.
  expect(whole).toHaveTextContent(`12e: ${en("line.f1040.12e")}$15,750`);
});

test("every code the engine can send becomes a sentence in both languages", () => {
  const params: Record<string, unknown> = {
    question: "visa_periods", questions: ["taxpayer.birth_date", "spouse.blind", "other_items"], person: "dependent_2", owner: "joint",
    document_id: "d_1", documents: ["d_1", "d_2"], document_kind: "1099-INT", box: "14", boxes: ["2_short_term", "applicable_8949_checkbox"],
    date: "2026-04-15", by: "2026-04-15", extended: "2026-10-15", lines: [{ form: "f1040", line: "1a" }], line: "7a", form: "sched_d", forms: ["f1040", "sched_3a"], filed: "single", expected: "100.00", relation: "15 == max(0, 11b - 14)",
    items: ["b", "d1", "k.alt_method", "treaty_1.months_claimed"], item: "gambling_or_prizes", income: "dividends", residency: "dual_status",
    filing_status: "single", periods: [{ start: "2025-02-01", end: "2025-12-31" }], about: "student_loan_interest", refund: "3.00", paid: "4.00",
    paid_on: "2027-01-05", filed_on: "2026-04-16", due: "2026-04-15", until: "2026-12-31",
    amount: "1.00", short_term: "1.00", long_term: "2.00", last_day: "2025-05-01", counted_from: "2026-04-15",
    children: 2, others: 1, people: ["taxpayer", "spouse"], names: ["spouse"], day: "2026-06-02", reasons: ["choice_used"], percent: 30, persons: ["dependent_1"], because: "resident_not_exempt", why: "article",
    statuses: ["H-1B"], kinds: ["qualified_dividends", "long_term_gain"], seems: true, answered: true, half: true,
    ...Object.fromEntries(["on_return", "child_amount", "other_amount", "used", "cut", "old", "full", "income", "over", "threshold", "lowest", "exemption", "standard",
      "itemized", "each", "before", "after", "owed", "bill", "state_tax", "wages", "state_wages", "added", "adjusted", "cost", "pay", "price",
      "printed", "room", "value", "worked"].map((name) => [name, "1.00"])),
    income_code: "18", w2_code: "Q", year: 2025, op: "copy", places: "", limit: "40000.00",
    check: "1a", kind: "dividends", usual: 30, days: 86, needed: 90, window: 120, pay_days: 2,
    first: "2025-02-01", last: "2025-04-02", other: "d_2", shares: "10", came: "40", sold: "6",
    said: "not_sure", word: "NAV", currency: "CNY", country: "China", rate: "7.129", foreign: "4562.56", foreign_left: "1.00", average: "treasury", time: "late", at_least: true, short: true, which: "ended", deposits: true, provisional: false, since: "2025-10-01",
    counted: [{ day: "2025-12-18", amount: "12600.00" }], not_counted: [{ day: "2025-06-18", amount: "12450.00" }], accounts: [{ document_id: "d_1", amount: 28580 }],
    ...Object.fromEntries(["dollars", "taken_off", "at_most", "total", "highest", "year_end", "limit_year_end", "limit_any_day", "interest", "listed"].map((name) => [name, 1000])),
  };
  const documents: CheckupView["documents"] = [
    { id: "d_1", kind: "1099-B", payer: "Example Broker", owner: "taxpayer" },
    { id: "d_2", kind: "W-2", payer: "", owner: "spouse" },
  ];
  const beside = { filed: "1040", expected: "1040-NR", filed_status: "single", expected_status: "married_filing_jointly",
    test_met_on: "2026-06-03", difference: "-5.00", document_id: "d_1", amount_limit: "10.00",
    education_credit: "700.00", last_day: "2025-05-01", joint_reasons: ["spouse_died"] };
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

test("a box that the paper may leave blank has a sentence that never says to enter 0", () => {
  // Instructions for Form 1099-B (2025), box 5: "you may ... leave boxes 1b, 1e, 1f, 1g, and 2 blank". A cost of 0 would make
  // all of the price a gain, and a 0 is no date.
  const documents: CheckupView["documents"] = [
    { id: "d_1", kind: "1099-B", payer: "Example Broker", owner: "taxpayer" },
    { id: "d_2", kind: "W-2", payer: "Example LLC", owner: "taxpayer" },
    { id: "d_3", kind: "1042-S", payer: "Example University", owner: "taxpayer" },
  ];
  const zero = { en: /If it is blank there too, enter 0/, zh: /就填 0/ };
  for (const language of ["en", "zh"] as const) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents });
    const asks = (document_id: string, box: string) => words.say("problem", { code: "document_box_missing", params: { document_id, box } });
    const payer = { d_1: /Example Broker/, d_2: /Example LLC/, d_3: /Example University/ };
    for (const [paper, box] of [["d_1", "1b"], ["d_1", "1e"], ["d_1", "2_long_term"], ["d_1", "12"], ["d_2", "15_state"], ["d_2", "20"], ["d_3", "10"]] as const) {
      expect(asks(paper, box), box).not.toMatch(zero[language]);
      expect(asks(paper, box), box).toMatch(payer[paper]);
    }
    // Every other box, and the same number on another form, keeps the general sentence.
    for (const [paper, box] of [["d_1", "1d"], ["d_2", "12"], ["d_2", "2"], ["d_3", "2"]] as const) expect(asks(paper, box), box).toMatch(zero[language]);
  }
});

test("the papers of banks abroad and their boxes go by the names that stand on their pages", () => {
  const entry = (id: string, kind: string) => ({ id, kind, payer: "Example Bank", owner: "taxpayer" as const, boxes: {} });
  const documents = [entry("d_1", "Foreign bank interest"), entry("d_2", "Foreign bank deposit")] as CheckupView["documents"];
  const boxes = { d_1: ["interest", "highest_balance"], d_2: ["interest_at_end", "tax_withheld"] };
  const zhNames = { d_1: ["利息", "最高余额"], d_2: ["到期利息", "银行扣下的税"] };
  const words = makeWords(say("zh"), "zh", { id: "r_1", year: 2025, documents });
  for (const { id, kind } of documents) {
    const contradict = words.say("problem", { code: "facts_contradict", params: { document_id: id, boxes: boxes[id as "d_1"] } });
    for (const name of zhNames[id as "d_1"]) expect(contradict).toContain(name);
    expect(contradict).not.toMatch(/interest|balance|withheld/);
    const compared = words.say("unable", { code: "document_kind_not_compared", params: { document_id: id, document_kind: kind } });
    expect(compared).not.toContain("Foreign bank");
  }
  // The highest value of each account is added, although one sum of money was in both.
  const accounts = (ids: string[]) => words.say("note", { code: "fbar_accounts", params: { person: "taxpayer", total: "17868.00", accounts: ids.map((document_id) => ({ document_id, amount: "8934.00" })) } });
  expect(accounts(["d_1", "d_2"])).toContain("各算一次");
  expect(accounts(["d_1", "d_1"])).not.toContain("各算一次");
});

test("a form that TaxFill has a rule for is not said to have none", () => {
  const documents = [{ id: "d_1", kind: "1099-B", payer: "Example Broker", owner: "taxpayer" as const, boxes: {} }] as CheckupView["documents"];
  const params = { document_id: "d_1", document_kind: "1099-B" };
  for (const [language, rule, split] of [["en", /no rule/, /split year/], ["zh", /对比规则/, /分成两段/]] as const) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents });
    expect(words.say("unable", { code: "document_kind_not_compared", params })).toMatch(rule);
    expect(words.say("unable", { code: "document_kind_not_compared", params: { ...params, waits: true } })).not.toMatch(rule);
    expect(words.say("problem", { code: "document_kind_not_covered", params })).not.toMatch(split);
    expect(words.say("problem", { code: "document_kind_not_covered", params: { ...params, split_year: true } })).toMatch(split);
  }
});

test("two deposits at one bank are told apart by their last days, and a rate says where it is from", () => {
  const deposit = (id: string, last_day: string) => ({ id, kind: "Foreign bank deposit", payer: "Example Bank", owner: "taxpayer" as const, boxes: { last_day } });
  const documents = [deposit("d_1", "2025-03-01"), deposit("d_2", "2028-03-01")] as CheckupView["documents"];
  const accounts = [{ document_id: "d_1", amount: "61875.00" }, { document_id: "d_2", amount: "61875.00" }];
  for (const language of ["en", "zh"] as const) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents });
    const both = words.say("note", { code: "fbar_accounts", params: { person: "taxpayer", total: "123750.00", accounts } });
    for (const day of ["2025-03-01", "2028-03-01"]) expect(both).toContain(formatDate(day, language));
    // Two accounts at one bank with the same amount are two.
    const same = words.say("note", { code: "fbar_accounts", params: { person: "taxpayer", total: "2.00", accounts: [accounts[0], accounts[0]] } });
    expect(same.match(/\$61,875/g)).toHaveLength(2);
    const due = { highest: "71878.00", year_end: "61875.00", limit_year_end: "50000.00", limit_any_day: "75000.00", at_least: true };
    expect(words.say("note", { code: "form_8938_due", params: due })).not.toContain("$75,000"); // the limit it is not over
    expect(words.paper("d_1")).not.toBe(words.paper("d_2"));
    const counted = (average: string) => words.say("note", { code: "foreign_interest_counted",
      params: { document_id: "d_1", country: "VN", foreign: "9500000.00", currency: "VND", rate: "26100.75", dollars: "364.00", average } });
    expect(counted("treasury")).toContain("26100.75");
    expect(new Set(["irs", "treasury", "so_far"].map(counted)).size).toBe(3);
    // The sum of the highest balances is over the limit, and by the answer no day was. The page does not say "at most" of the sum.
    const under = (highest: string, provisional: boolean) => words.say("note", { code: "form_8938_under_limits", params: { ...due, highest, provisional } });
    expect(new Set([under("74000.00", false), under("74000.00", true), under("89241.00", false), under("89241.00", true)]).size).toBe(4);
    expect(under("89241.00", false)).toContain("$89,241");
    const late = (short: boolean) => words.say("note", { code: "deposit_taxed_at_the_end", params: { document_id: "d_1", year: 2026, short } });
    expect(late(true)).not.toBe(late(false));
    const gone = (said: string) => words.say("problem", { code: "deposit_money_not_entered", params: { document_id: "d_1", said, foreign: "64680.00", currency: "CNY" } });
    expect(gone("account")).not.toBe(gone("long_deposit"));
    expect(gone("account")).toContain("64,680");
    const twice = ["running", "ended", "both"].map((which) => words.say("problem", { code: "deposit_counted_twice", params: { document_id: "d_1", which } }));
    expect(new Set(twice).size).toBe(3);
    const low = (deposits: boolean) => words.say("note", { code: "foreign_interest_stays_low", params: { interest: "5.00", highest: "31024.00", deposits } });
    expect(low(true)).not.toBe(low(false));
    // By the last known rate it is not over: the page does not say that no report is due.
    const near = (provisional: boolean) => words.say("note", { code: "fbar_not_due", params: { total: "9918.00", provisional } });
    expect(near(true)).not.toBe(near(false));
  }
});

test("the headline names interest from abroad and from US forms where both are missing", () => {
  const reason = (code: string, amount: string) => ({ code, params: { amount, documents: ["d_1"] }, caused_by: [] });
  const [abroad, us] = [reason("foreign_interest_left_out", "1262.00"), reason("other_interest_left_out", "500.00")];
  for (const language of ["en", "zh"] as const) {
    const words = inWords(fixture.checkup_differences!, language);
    const said = (reasons: unknown[], difference: string) =>
      cause(words, { form: "f1040", line: "2b", as_filed: "0.00", recomputed: difference, difference, root: true, reasons } as unknown as LineDiff);
    for (const amount of ["1,762", "1,262", "500"]) expect(said([abroad, us], "1762.00")).toContain(amount);
    expect(said([abroad], "1262.00")).not.toBe(said([abroad, us], "1262.00"));
    // The row of another bank went down by $42: the line moved by less than what is missing.
    expect(said([abroad, us], "1720.00")).toContain("1,762");
  }
});

test("a row of Schedule B goes by its payer, and by its number where no paper is behind it", () => {
  const view = structuredClone(fixture.checkup_differences!);
  const row = (n: number, id?: string) => ({ form: "sched_b", line: `interest_${n}.amount`, as_filed: "100.00", recomputed: "1000.00", difference: "900.00", root: true,
    reasons: [{ code: "documents_differ", params: { documents: ["d_a"], boxes: ["interest"] }, caused_by: [] }],
    source: id ? { kind: "document", op: "sum_boxes", inputs: [{ document_id: id, box: "interest" }], citations: [] } : null }) as unknown as LineDiff;
  const documents: CheckupView["documents"] = [
    { id: "d_a", kind: "Foreign bank interest", payer: "Example Bank of Pune", owner: "taxpayer", country: "IN" }, { id: "d_b", kind: "1099-INT", payer: "Example Savings", owner: "taxpayer" }];
  view.line_diffs = [row(3, "d_a"), row(1, "d_b"), row(2)];
  const names = { en: ["Example Bank of Pune (India)", "Example Savings", "payer 2"], zh: ["Example Bank of Pune（印度）的利息（第 1 行）", "Example Savings 的利息", "第 2 个付款方"] };
  for (const language of LANGUAGES) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents, rows: view.line_diffs });
    view.line_diffs.forEach((diff, i) => {
      expect(cause(words, diff)).toContain(names[language][i]);
      if (i === 0) expect(cause(words, diff)).not.toMatch(/payer 3|第 3 个/);
      // The interest of an account abroad stands in no numbered box.
      if (i === 0) expect(words.reason(diff.reasons[0]!, diff)).not.toMatch(/box|格/);
    });
  }
});

test("where another exchange rate can explain the interest, the page says so and names the one question", () => {
  const view = structuredClone(fixture.checkup_differences!);
  const line = (form: string, name: string, was: string, now: string) =>
    ({ form, line: name, as_filed: was, recomputed: now, difference: "44.00", root: true, reasons: [{ code: "amount_differs", params: {}, caused_by: [] }] }) as unknown as LineDiff;
  view.line_diffs = [line("sched_b", "2", "2707.00", "2744.00"), line("f1040", "2b", "2707.00", "2744.00")];
  view.form_check.conditions = [];
  view.unable = [];
  for (const language of ["en", "zh"] as const) {
    const said = (other_rate: CheckupView["other_rate"]) => { const { first, more } = headline(inWords(view, language), { ...view, other_rate }); return [first, ...more]; };
    expect(said("asked")).toEqual([say(language)("head.interest_open", { was: "$2,707", now: "$2,744" })]);
    expect(said(null)).not.toContain(said("asked")[0]);
  }
});

test("what is no state income tax is named with its paper, its box and what it is", () => {
  const documents: CheckupView["documents"] = [{ id: "d_1", kind: "W-2", payer: "Example LLC", owner: "taxpayer" }];
  const at = { document_id: "d_1", box: "14a" };
  const deducted = { code: "not_state_tax", params: { amount: "532", documents: ["d_1"], boxes: ["14a", "19"], kinds: ["voluntary_plan", "flat_local_tax"] }, caused_by: [] };
  const expected = {
    en: [/^Box 14 of W-2 from Example LLC shows \$480 for a voluntary or private insurance plan/, /^Box 15 of W-2 from Example LLC is empty here\. The state decides/,
      /includes \$532 .+: a voluntary or private insurance plan, a flat local tax for having a job there\. It is in box 14, 19 of W-2 from Example LLC/,
      // What it hangs on, who can tell, and what to do then.
      /^Box 14 of W-2 from Example LLC shows \$386 for New York’s .+ only if the insurer is .+\(NYSIF\)\. .+ your employer can tell you\. .+ add “; NYSIF” at the end of that box here\.$/],
    zh: [/^W-2（Example LLC）的第 14 格有 \$480 交给了自愿或私人的保险计划/, /^W-2（Example LLC）的第 15 格在这里是空的。.+要看是哪个州/,
      /有 \$532 不算州所得税：自愿或私人的保险计划、在当地工作就要交的固定金额的地方税。它写在 ?W-2（Example LLC）的第 14、19 格/,
      /^W-2（Example LLC）的第 14 格有 \$386 是纽约州.+只有由.+（NYSIF）承保时.+也可以问雇主。如果是 NYSIF，请在这里那一格的末尾加上“; NYSIF”。$/],
  };
  for (const language of ["en", "zh"] as const) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents });
    const said = [
      words.say("note", { code: "voluntary_plan_not_deducted", params: { ...at, amount: "480" } }),
      words.say("problem", { code: "document_box_missing", params: { ...at, box: "15_state" } }),
      words.reason(deducted, { form: "sched_a", line: "5a" }),
      words.say("note", { code: "new_york_insurance_not_deducted", params: { ...at, amount: "386" } }),
    ];
    expect(said).toHaveLength(expected[language].length);
    said.forEach((text, i) => expect(text).toMatch(expected[language][i]!));
    expect(said[1]).not.toMatch(/enter 0|填 0/);
    // The form of 2026 calls the box 14a, and no sentence has the old number.
    const later = makeWords(say(language), language, { id: "r_1", year: 2026, documents });
    const box = { en: /^Box 14a of W-2/, zh: /的第 14a 格有/ }[language];
    for (const code of ["voluntary_plan_not_deducted", "flat_local_tax_not_deducted", "wa_cares_not_deducted", "new_york_insurance_not_deducted"]) {
      const text = later.say("note", { code, params: { ...at, amount: "386" } });
      expect(text, code).toMatch(box);
      expect(text, code).not.toMatch(/box 14\b(?!a)|第 14 格/i);
    }
    expect(later.say("problem", { code: "document_box_missing", params: { ...at, box: "15_state" } })).not.toMatch(/box 14\b|第 14 格/i);
  }
});

test("a sentence names a box by the number that the paper of the return's year prints", () => {
  // The list has today's numbers: box 14 of a 2025 Form W-2 is 14a from 2026 on.
  let compared = 0;
  for (const year of [...codeList.years, 2026]) {
    for (const name of codeList.documents) {
      const kind = kindForYear((backend.document_kinds as DocumentKind[]).find((k) => k.kind === name)!, year, new Set());
      const words = makeWords(en, "en", { id: "r_1", year, documents: [{ id: "d_1", kind: name, payer: "", owner: "taxpayer" }] });
      for (const { key, label } of kind.boxes) {
        const number = boxNumber(splitLabel(label).place);
        if (!number || !/^\d/.test(number) || !/^\d/.test(key)) continue;
        expect(words.paperBox({ document_id: "d_1", box: key }), `${year} ${name} ${key}`).toBe(`${name}, box ${number}`);
        compared += 1;
      }
    }
  }
  expect(compared).toBeGreaterThan(100);
  const asked = makeWords(en, "en", { id: "r_1", year: 2025, documents: [{ id: "d_1", kind: "W-2", payer: "", owner: "taxpayer" }] });
  expect(asked.say("problem", { code: "document_box_missing", params: { document_id: "d_1", box: "14a" } })).toMatch(/^Box 14 of W-2 is empty/);
});

test("a box of a pay stub goes by its name", () => {
  const told = (language: Language) => {
    const words = makeWords(say(language), language, { id: "r_1", year: 2026, documents: [{ id: "d_1", kind: "paystub", payer: "Example LLC", owner: "taxpayer" }] });
    const problem = (code: string, params: Record<string, unknown>) => words.say("problem", { code, params: { document_id: "d_1", ...params } });
    return [
      problem("document_box_missing", { box: "federal_withholding_ytd" }), problem("paystub_does_not_show", { box: "16" }),
      problem("facts_contradict", { boxes: ["gross_current", "gross_ytd"] }), problem("facts_contradict", { questions: ["last_pay_day"], person: "d_1", document_id: undefined }),
      words.paperBox({ kind: "document", document_id: "d_1", box: "pay_date" } as never),
    ];
  };
  const [empty, unseen, boxes, days, source] = told("en");
  expect(empty).toMatch(/^“Federal income tax — year to date” is empty here on Pay stub from Example LLC\./);
  expect(empty).toContain("add up all the pay stubs of the year");
  const noDay = makeWords(en, "en", { id: "r_1", year: 2026, documents: [] }).say("problem", { code: "document_box_missing", params: { document_id: "d_1", box: "pay_date" } });
  expect(noDay).toContain("“Pay date” is empty");
  expect(noDay).not.toContain("enter 0");
  expect(unseen).toMatch(/needs box 16 of the W-2/);
  expect(boxes).toContain("“Gross pay — this period, Gross pay — year to date” on Pay stub from Example LLC");
  expect(days).toContain("Pay stub from Example LLC: Last pay day of the year");
  expect(source).toBe("Pay stub from Example LLC, “Pay date”");
  expect(told("zh")[0]).toMatch(/^工资单（Example LLC）的“联邦所得税（今年累计）”在这里是空的/);
});

test("no line of any form goes by its id", () => {
  for (const language of LANGUAGES) {
    for (const [year, all] of [[2025, codeList.lines], [2026, codeList.lines_2026]] as const)
      for (const [form, lines] of Object.entries(all)) for (const line of lines) {
        const words = makeWords(say(language), language, { id: "r_1", year, documents: [] });
        for (const said of [words.place({ form, line }), words.spot({ form, line }), words.name({ form, line }), words.number(line, form)]) {
          expect(said, `${form}.${line}`).toBeTruthy();
          expect(said, `${form}.${line}`).not.toMatch(/_|\.[a-z]/);
        }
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

const lineCard = (key: string, language: Language = "en") => {
  section("results.lines.title", language);
  return within(document.getElementById(cardId(key))!.closest("article")!);
};

test("a bill that also took back the refund leaves nothing open, and is explained", async () => {
  const view = fixture.checkup_changed_by_irs!;
  const page = await results(view);
  expect(came()).toBe(en("total.note.already_changed_by_irs"));
  // Nothing is "to pay" where all of it is paid, and one sentence says what the $4,050 were.
  expect(first()).toHaveTextContent("As filed$2,105refundAfter the change$1,945paidWorked out again$1,945paid");
  expect(first()).toHaveTextContent("Paid in full: the $4,050 you paid covered $1,945 of tax and the earlier refund of $2,105, which had to go back.");
  expect(first()).not.toHaveTextContent(/also settles the earlier refund/);
  expect(first()).not.toHaveTextContent(/in your favor|leave out/);
  expect(screen.queryByRole("link", { name: en("results.next.draft") })).toBeNull();
  page.unmount();
  await results(view, "zh");
  expect(first()).toHaveTextContent(say("zh")("results.now.paid_in_full", { paid: "$4,050", tax: "$1,945", refund: "$2,105" }));
  expect(document.querySelector("main")!.textContent).not.toMatch(/对你有利/);
});

test("tax that was assessed and never paid is the headline, once", async () => {
  // 2,105 came back and 1,945 is owed: 4,050 in all, and nothing of it was paid.
  await results(fixture.checkup_unpaid!);
  expect(came()).toBe("Tax of $4,050 is still unpaid. Interest is running.");
  expect(first().textContent!.match(/\$4,050/g)).toHaveLength(1);
  expect(first()).not.toHaveTextContent(en("results.now.settled"));
  expect(next()[0]).toHaveTextContent("Pay the $4,050 that is still open");
});

test("a smaller tax that is not paid either says both", async () => {
  const view = structuredClone(fixture.checkup_differences!);
  // 947 was due and never paid, and the correction makes it 547.
  Object.assign(view.totals, { still_open: "-547.00", connection: [{ code: "lowers_what_is_owed", params: { before: "947.00", after: "547.00" } }] });
  view.deadlines = [{ ...view.deadlines[0]!, code: "interest_from", params: {}, date: "2026-04-15", passed: true }];
  await results(view);
  expect(first()).toHaveTextContent("The correction lowers what you owe from $947 to $547. That is still unpaid, and interest is running.");
});

test("what is not known is said to be not known, never taken for settled", async () => {
  const view = structuredClone(fixture.checkup_none!);
  view.totals.still_open = null;
  view.totals.connection = [];
  const page = await results(view);
  expect(first()).toHaveTextContent(en("results.now.unknown"));
  expect(first()).not.toHaveTextContent(en("results.now.settled"));
  page.unmount();
  await results(fixture.checkup_interest_untold!);
  expect(first()).toHaveTextContent("You paid about $63 more than the tax. That may have been interest or a penalty.");
  expect(first()).not.toHaveTextContent(en("results.now.settled"));
});

test("a refund that is on its way is not taken for one that arrived", async () => {
  const view = structuredClone(fixture.checkup_none!);
  view.totals.still_open = "1019.00";
  view.totals.notes = [{ code: "refund_not_arrived", params: { amount: "1019.00" } }];
  await results(view);
  expect(first()).toHaveTextContent("The refund of $1,019 has not arrived yet.");
  expect(first().textContent!.match(/1,019/g)).toHaveLength(1);
});

test("a draft after a change that already gave these totals says that nothing is left to amend", async () => {
  await draft(drafts.amendment_already_changed!);
  expect(section("amendment.nothing")).toHaveTextContent(en("amend.already_changed"));
  expect(screen.queryByRole("link", { name: /What happened afterwards/ })).toBeNull();
});

test("a joint return whose statement is not known asks for it, without a word on the form", async () => {
  const view = fixture.checkup_statement_unknown!;
  await results(view);
  expect(came()).toMatch(/^Did this joint return, or one of an earlier year, have the statement signed by both of you\?/);
  expect(within(next()[0]!).getByRole("link")).toHaveAttribute("href", "#/returns/r_1/filed/history?back=results");
  for (const place of [first(), section("results.form.title")])
    expect(place).not.toHaveTextContent(/would be expected|the form to expect\. |other form/);
  expect(section("results.form.title")).toHaveTextContent(/the income of both from the whole world belongs on the return/);
  expect(section("results.open.title")).toHaveTextContent(/statement/);
});

test("a joint return without the statement is never reassured, and has the time limit of that choice", async () => {
  const view = structuredClone(fixture.checkup_none!);
  view.form_check.conditions = ["joint_return_without_statement"];
  // Three years from April 15, 2026.
  view.form_check.joint_choice_until = "2029-04-16";
  await results(view);
  expect(came()).toBe(en("head.joint_return_without_statement"));
  expect(first()).not.toHaveTextContent(en("results.now.settled"));
  expect(section("results.form.title")).toHaveTextContent("can generally still send that statement, together with an amended return, until Apr 16, 2029");
});

test("two nonresidents who filed jointly read that first, and all about the form in the details", async () => {
  const view = fixture.checkup_two_nonresidents!;
  const { conditions, filed_status, expected_status } = view.form_check;
  expect(conditions).toEqual(["joint_return_of_two_nonresidents", "no_standard_deduction_nonresident", "other_filing_status"]);
  await results(view);
  expect(came()).toBe(en("head.joint_return_of_two_nonresidents"));
  expect(first()).toHaveTextContent("You sent Form 1040. By your answers, Form 1040-NR would be expected.");
  // Their joint return had the income and the withholding of one of them alone, so the figures are about the same person.
  expect(first()).not.toHaveTextContent(en("total.note.separate_beside_joint"));
  const statuses = { filed_status: en(`q.filing_status.option.${filed_status}` as MessageKey), expected_status: en(`q.filing_status.option.${expected_status}` as MessageKey) };
  const form = section("results.form.title");
  for (const code of conditions) expect(form).toHaveTextContent(en(`formcheck.condition.${code}` as MessageKey, statuses));
  expect(form).toHaveTextContent(en("results.form.other_rules"));
});

test("a joint return without its choice says why the choice cannot be counted on, and one with it whose rules the figures follow", async () => {
  const view = structuredClone(fixture.checkup_two_nonresidents!);
  Object.assign(view.form_check, { conditions: ["joint_choice_closed"], joint_reasons: ["choice_used"] });
  const page = await results(view);
  expect(first()).toHaveTextContent(en("head.joint_choice_closed"));
  expect(section("results.form.title")).toHaveTextContent(en("joint.reason.choice_used"));
  page.unmount();
  Object.assign(view.form_check, { conditions: [], joint_reasons: [], by_choice: "h" });
  await results(view);
  expect(section("results.form.title")).toHaveTextContent(en("results.form.by_choice", { by_choice: "h" }));
});

test("every sentence about the form has its short one for the first card", () => {
  const codes = Object.keys(texts).filter((key) => key.startsWith("formcheck.condition.")).map((key) => key.split(".")[2]!);
  expect(codes.length).toBeGreaterThan(4);
  const brief = Object.keys(texts).filter((key) => key.startsWith("results.form.brief.")).map((key) => key.split(".")[3]!);
  expect(codes.filter((code) => !brief.includes(code))).toEqual([]);
});

test("two nonresidents are not sent to look for a statement, nor told that the law forbids the change", async () => {
  const view = fixture.checkup_two_nonresidents!;
  const page = await results(view);
  expect(section("results.form.title")).toHaveTextContent("A joint return was generally not open to you then, with or without a statement.");
  for (const place of [first(), section("results.form.title")])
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
  expect(lineCard("f1040.10", "zh").getByText(/Schedule 1/, { selector: "p" })).toHaveTextContent(/没有这张表。金额来自：学生贷款利息/);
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
  // Already received 2,105 and now 1,945 owed.
  expect(first()).toHaveTextContent("so $4,050 is still to be paid. Interest is running on it.");
  expect(first()).not.toHaveTextContent(/your decision/);
  const dates = section("results.dates.title");
  expect(dates).toHaveTextContent(en("deadline.interest_from"));
  expect(dates).toHaveTextContent(en("deadline.interest_from.passed"));
  page.unmount();
  const other = await results(fixture.checkup_differences!);
  expect(section("results.dates.title")).not.toHaveTextContent(en("deadline.interest_from"));
  other.unmount();
  const owed = await draft(drafts.amendment_owed!);
  expect(section("amendment.owed", "en", { amount: "$4,050" })).toHaveTextContent(en("amendment.decision.owed"));
  expect(screen.queryByText(en("amendment.decision"))).toBeNull();
  owed.unmount();
  await draft(drafts.amendment!);
  expect(screen.getByText(en("amendment.decision.refund"))).toBeVisible();
});

/** The entry of one day. */
const dayOf = (code: string, language: Language = "en") =>
  within(section("results.dates.title", language)).getByRole("heading", { name: say(language)(`deadline.${code}` as MessageKey) }).closest("li")!;

test.each([
  ["en", "This day has passed, but see below", ["Jun 15, 2026: When the return was due, you were a US citizen", "Oct 15, 2026: You had asked for more time to file",
    "You were a US citizen or tax resident abroad, and the IRS approved your Form 2350", "The IRS gave the place where you live more time because of a disaster."]],
  ["zh", "已经过了，但请看下面", ["2026年6月15日：报税截止那天，你是美国公民", "2026年10月15日：在报税截止那天之前",
    "你是住在国外的美国公民或税务居民，而且国税局批准了你的 Form 2350", "国税局因为灾害给了你所在的地方更多时间。"]],
] as const)("a day that something open can still move names it with its own day, and is not called over, in %s", async (language, badge, points) => {
  await results(fixture.checkup_claim_may_be_late!, language);
  const due = dayOf("return_due", language);
  expect(due).toHaveTextContent(badge);
  expect(due).toHaveTextContent(say(language)("deadline.return_due.unsure"));
  expect(due).toHaveTextContent(say(language)("results.dates.later"));
  const listed = within(within(due).getByText(say(language)("results.dates.later")).nextElementSibling as HTMLElement).getAllByRole("listitem");
  expect(listed.map((li) => li.textContent)).toEqual(points.map((start) => expect.stringMatching(new RegExp(`^${start.replace(/[()]/g, "\\$&")}`))));
  expect(dayOf("refund_claim_prepaid", language)).toHaveTextContent(say(language)("deadline.refund_claim_prepaid.unsure"));
  // A day that nothing can move is over or it is not.
  const claim = within(section("results.dates.title", language)).getByText(say(language)("deadline.refund_claim.ahead")).closest("li")!;
  expect(claim).not.toHaveTextContent(badge);
  expect(claim).not.toHaveTextContent(say(language)("results.dates.later"));
  const badges = within(section("results.dates.title", language)).queryAllByText(say(language)("results.dates.passed"), { exact: true });
  expect(badges).toEqual([]);
});

test("while a claim can still be in time it is not called late, and its draft is offered", async () => {
  const page = await results(fixture.checkup_claim_may_be_late!);
  expect(first()).toHaveTextContent("so $600 would come to you.");
  expect(first()).toHaveTextContent(en("total.note.claim_may_be_late"));
  expect(first()).not.toHaveTextContent(en("total.note.claim_time_passed"));
  expect(section("results.unable.title")).toHaveTextContent(en("unable.extension_unknown"));
  expect(section("results.unable.title")).toHaveTextContent(en("unable.abroad_unknown"));
  expect(section("results.unable.title")).toHaveTextContent(en("unable.disaster_unknown"));
  page.unmount();
  await draft(drafts.amendment_claim_may_be_late!);
  expect(screen.getByText(en("total.note.claim_may_be_late"))).toBeVisible();
  expect(screen.getByText(en("amendment.step.wait"))).toBeVisible();
});

test.each(["en", "zh"] as const)("a disaster stands beside the interest only while nobody has answered about one, in %s", async (language) => {
  const view = structuredClone(fixture.checkup_unpaid!);
  const day = view.deadlines.find((d) => d.code === "interest_from")!;
  for (const [params, shown] of [[{ disaster: "unknown" }, true], [{}, false]] as const) {
    day.params = params;
    const page = await results(view, language);
    expect(dayOf("interest_from", language)).toHaveTextContent(say(language)("deadline.interest_from.passed"));
    const sentence = say(language)("deadline.interest_from.disaster");
    if (shown) expect(dayOf("interest_from", language)).toHaveTextContent(sentence);
    else expect(dayOf("interest_from", language)).not.toHaveTextContent(sentence);
    page.unmount();
  }
});

test("interest that may run already is not said to run, and paying is not put off to a day", async () => {
  const view = structuredClone(fixture.checkup_unpaid!);
  Object.assign(view.deadlines.find((d) => d.code === "interest_from")!, { passed: false, unsure: true, later: [{ why: "disaster", until: null }] });
  const page = await results(view);
  expect(came()).toBe("Tax of $4,050 is still unpaid. Interest may already be running.");
  expect(next()[0]).toHaveTextContent("Pay the $4,050 that is still open, for example at irs.gov/payments. Interest may already be running");
  expect(dayOf("interest_from")).toHaveTextContent(en("deadline.interest_from.unsure"));
  expect(document.querySelector("main")!.textContent).not.toMatch(/[Ii]nterest is running|by Apr 15/);
  page.unmount();
  const owed = structuredClone(fixture.checkup_owed!);
  Object.assign(owed.deadlines.find((d) => d.code === "interest_from")!, { passed: false, unsure: true });
  const other = await results(owed);
  expect(first()).toHaveTextContent("so $4,050 is still to be paid. Interest may already be running on it.");
  other.unmount();
  await draft({ ...drafts.amendment_owed!, interest_from: { date: "2026-04-15", passed: false, unsure: true } });
  const bottom = section("amendment.owed.ahead", "en", { amount: "$4,050" });
  expect(bottom).toHaveTextContent("Interest may already be running on it.");
  expect(section("amendment.steps")).toHaveTextContent("Pay the $4,050 with it, or before at irs.gov/payments.");
});

test("too large a refund that has not come yet is no tax to pay now, and the draft says why it counts it", async () => {
  const notes = [{ code: "refund_not_arrived", params: { amount: "4100.00" } }];
  const view = structuredClone(fixture.checkup_owed!);
  Object.assign(view.totals, { still_open: "50.00", direction: null, connection: [], notes });
  const page = await results(view);
  expect(first()).toHaveTextContent(en("total.note.refund_not_arrived", { amount: "$4,100" }));
  expect(first()).not.toHaveTextContent(/[Ii]nterest/);
  page.unmount();
  const totals = { ...drafts.amendment_owed!.totals, still_open: "50.00", connection: [] };
  await draft({ ...drafts.amendment_owed!, totals, interest_from: null, direction: null, notes });
  const bottom = section("amendment.owed.later", "en", { amount: "$4,050" });
  expect(bottom).toHaveTextContent("The refund of $4,100 has not arrived yet. The draft counts it as paid out");
  expect(bottom).toHaveTextContent(en("amendment.decision"));
  expect(screen.queryByText(/plus interest/)).toBeNull();
});

test("once the time to claim has passed, the first card and the draft say so beside the amount", async () => {
  const view = fixture.checkup_claim_over!;
  const page = await results(view);
  expect(first()).toHaveTextContent(en("total.note.claim_time_passed"));
  expect(first()).toHaveTextContent("By these figures, you paid $600 too much.");
  expect(first()).not.toHaveTextContent(/would come/);
  page.unmount();
  const over = await draft(drafts.amendment_claim_over!);
  expect(screen.getByRole("heading", { name: "These figures give a refund of $600" })).toBeVisible();
  expect(screen.getByText(en("total.note.claim_time_passed"))).toBeVisible();
  expect(screen.queryByText(/would be claimed/)).toBeNull();
  over.unmount();
  const some = structuredClone(view);
  some.totals.notes = [{ code: "claim_limited", params: { limit: "215.00" } }];
  await results(some);
  expect(first()).toHaveTextContent("at most $215 of this can still be claimed back");
});

test("the exempt time is named with both its ends", async () => {
  await results(fixture.checkup_split_year!);
  expect(section("results.fica.title")).toHaveTextContent("only this time was free of these taxes: Jan 1, 2025 to Mar 31, 2025.");
});

test("empty boxes 3 to 6 of a student raise no alarm", async () => {
  const view = fixture.checkup_wrong_form!;
  await results(view);
  expect(first()).not.toHaveTextContent(/Social Security/);
  expect(section("results.fica.title")).toHaveTextContent("shows no Social Security or Medicare tax withheld (boxes 4 and 6)");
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
  section("results.notes.title", "zh");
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

const inWords = (view: CheckupView, language: Language = "en") =>
  makeWords(say(language), language, { id: "r_1", year: 2025, documents: view.documents, counts: view.count_lines });

test("a fact in the list of dependents goes by its name there, and leads to the list", () => {
  const household = { step: "household", id: "dependents", person: "taxpayer" };
  const interview = { questions: [household], conclusion: {} } as unknown as Interview;
  for (const language of ["en", "zh"] as const) {
    const t = say(language);
    const words = makeWords(t, language, { id: "r_1", year: 2025, documents: [], interview });
    const asked = (question: string) => problemList(words, [{ code: "question_open", kind: "missing", params: { question, person: "dependent_1" } }])[0]!;
    const { text, go } = asked("us_status");
    expect(text).toContain(t("dependents.us_status"));
    expect(text).toContain(t("dependents.why.us_status"));
    expect(text).not.toContain(t("q.us_status.name"));
    expect(asked("birth_date").text).toContain(t("dependents.why.birth_date"));
    expect(go).toEqual({ to: "/returns/r_1/identity/household/taxpayer.dependents", text: t("questions.place.named", { question: t("q.dependents.name") }) });
    // The other questions about a person are on the page of the questions.
    expect(asked("lived_with_you").go!.to).toContain("/questions/dependent_1.lived_with_you");
  }
});

test("another filing status names the answers it rests on, each with the way to it", async () => {
  for (const language of ["en", "zh"] as const) {
    const t = say(language);
    const view = structuredClone(fixture.checkup_other_status!);
    expect(view.form_check.status_answers).toEqual(["taxpayer.marital_status"]);
    const page = await results(view, language);
    expect(screen.getByText(t("results.first.status_answer"))).toBeVisible();
    expect(screen.getAllByRole("link", { name: t("questions.place.named", { question: t("q.marital_status.name") }) }).length).toBeGreaterThan(0);
    page.unmount();
    view.form_check.status_answers = ["dependent_1.lived_with_you", "taxpayer.paid_home_cost"];
    const again = await results(view, language);
    expect(screen.getByText(t("results.first.status_answers"))).toBeVisible();
    again.unmount();
  }
});

test("the headline is the weightiest cause, in words, for every kind of result", () => {
  const said = (name: string, language: Language = "en") => headline(inWords(fixture[name]!, language), fixture[name]!).first;
  expect(said("checkup_owed")).toBe("Your return seems to leave out one paper: W-2 from Second Example.");
  expect(said("checkup_owed", "zh")).toBe("你的报税表好像漏了一份文件：W-2（Second Example）。");
  expect(said("checkup_split_year")).toBe(en("head.no_standard_deduction_split_year"));
  expect(said("checkup_wrong_form")).toBe("You sent Form 1040. By your answers, Form 1040-NR would be expected.");
  // One child too many is 2,200 of credit; the interest on a student loan only lowers income.
  expect(said("checkup_children")).toMatch(/^Your return counts more children or dependents/);
  // The dividends belong elsewhere and move hundreds of dollars; the Tax Table moves six.
  expect(said("checkup_nonresident_investments")).not.toMatch(/Tax Table/);
  expect(said("checkup_other_status")).toBe("Your return says “Single”. By your answers, you were married on December 31.");
  expect(said("checkup_first_year_choice")).toBe(en("head.first_year_choice_day_unknown"));
  expect(said("checkup_nothing_entered")).toBe(en("head.no_return"));
  expect(said("checkup_treaty_undecided")).toMatch(/^Your return leaves \$5,000 untaxed because of a tax treaty/);
  for (const name of VIEWS) for (const language of LANGUAGES) expect(said(name, language), name).not.toMatch(RAW);
});

test("one paper left out is one cause, though it moves several lines", () => {
  const { first: cause, more } = headline(inWords(fixture.checkup_owed!), fixture.checkup_owed!);
  expect([cause, ...more].filter((text) => /Second Example/.test(text))).toHaveLength(1);
});

test("a year of departure names the day and not the lack of a total", () => {
  const view = structuredClone(fixture.checkup_residency_open!);
  view.summary.income_tax = "not_finished";
  view.document_checks = [];
  view.problems = [{ code: "left_before_year_end", params: { last_day: "2025-06-10" }, kind: "out_of_scope" }];
  expect(headline(inWords(view), view).first).toBe("You seem to have left the US on Jun 10, 2025. TaxFill does not work out a year like this.");
});

test("every reason of a difference has a headline of its own, with nothing left to fill in", () => {
  const params: Record<string, unknown> = {
    lines: [{ form: "sched_nec", line: "1a.a" }], line: "2b", form: "sched_b", filed: "single", expected: "100.00", questions: ["taxpayer.birth_date"],
    documents: ["d_1"], boxes: ["2"], about: "student_loan_interest", kinds: ["qualified_dividends"], children: 2, others: 1, people: 1, persons: ["dependent_1"],
    percent: 30, op: "copy", why: "article", relation: "15 == max(0, 11b - 14)", answered: true, seems: true, half: true,
  };
  const reasons = Object.keys(codeList.codes.diff).filter((code) => !["follows", "amount_differs"].includes(code));
  expect(reasons.length).toBeGreaterThan(30);
  for (const language of LANGUAGES) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents: [{ id: "d_1", kind: "W-2", payer: "Example Systems", owner: "taxpayer" }] });
    for (const code of [...reasons, "one_document_left_out", "one_document_twice", "other_box_used", "no_document_entered"]) {
      const names = (codeList.codes.diff as Record<string, string[]>)[code] ?? ["documents", "boxes"];
      const sent = Object.fromEntries(names.map((name) => [name, name in params ? params[name] : "40.00"]));
      if (code === "filing_status_differs") Object.assign(sent, { filed: "single", expected: "head_of_household" });
      const diff = { form: "f1040", line: "12e", as_filed: "10.00", recomputed: "50.00", difference: "40.00", root: true, reasons: [{ code, params: sent, caused_by: [] }] };
      const said = cause(words, diff as unknown as LineDiff);
      expect(said, code).not.toMatch(RAW);
      expect(said, code).not.toMatch(VERDICT[language]);
      const bare = cause(words, { ...diff, reasons: [] } as unknown as LineDiff);
      expect(said, `${code} says no more than the two amounts`).not.toBe(bare);
    }
  }
});

test("the change of the filing status stands at the top of the draft", async () => {
  await draft(drafts.amendment_other_status!);
  expect(section("amendment.even")).toHaveTextContent("The filing status changes too, from “Single” to “Married filing separately”.");
});

test("a draft says in order what is to be done with it", async () => {
  await draft(drafts.amendment!);
  const steps = within(section("amendment.steps")).getAllByRole("listitem").map((li) => li.querySelector("p")!.textContent);
  expect(steps).toEqual([
    en("amendment.step.check"), en("amendment.step.fill"),
    // The withholding changes no schedule. What supports it is the Form W-2.
    `${en("amendment.step.attach", { form: "Form 1040" })} By these figures, that is: a copy of Form W-2.`,
    en("amendment.step.wait"), en("amendment.step.state")]);
});

test("where TaxFill writes the reason, nobody is told to find words for it", async () => {
  await draft({ ...drafts.amendment!, explained: true });
  expect(section("amendment.steps")).toHaveTextContent("writes the reason in Part II");
  expect(section("amendment.steps")).not.toHaveTextContent("in your own words");
});

test.each([
  // The figures of one of them beside their joint return.
  ["separate_beside_joint", { still_open: null }, "Ask a tax professional before you pay anything by it."],
  // The figures of both beside the return of one, and the other sent one too.
  ["spouse_return_left_out", { difference: null, code: null, still_open: null }, "What your spouse paid or got back with a return of their own is not counted."],
])("figures of other people than the return (%s) are a comparison, and nothing is open by them", async (code, totals, said) => {
  const view = structuredClone(fixture.checkup_two_nonresidents!);
  Object.assign(view.totals, { ...totals, notes: [{ code, params: {} }] });
  await results(view);
  expect(first()).toHaveTextContent(said);
  expect(first()).not.toHaveTextContent(/[Ii]nterest|still to be paid|come (back )?to you/);
  expect(screen.queryByText(en("results.now.title"))).toBeNull();
  expect(section("results.money.title")).toHaveTextContent(said);
  expect(section("results.money.title")).toHaveTextContent(en("results.detail.form_look"));
});

test("before the due date nobody is told that interest is running", async () => {
  // Asked on April 1, 2026: 765 is due on April 15.
  const view = structuredClone(fixture.checkup_unpaid!);
  view.deadlines.find((d) => d.code === "interest_from")!.passed = false;
  await results(view);
  expect(came()).toBe("Tax of $4,050 is still to be paid.");
  expect(next()[0]).toHaveTextContent("Pay the $4,050 by Apr 15, 2026, including that day");
  expect(document.querySelector("main")!.textContent).not.toMatch(/[Ii]nterest is running/);
});

test("a change that did not give these totals is said before the causes on the first return", () => {
  const view = structuredClone(fixture.checkup_owed!);
  view.totals.irs_adjusted = { ...view.totals.as_filed!, total_tax: "5000.00" };
  const said = headline(inWords(view), view);
  expect(said.first).toBe(en("head.changed_differs"));
  expect(said.more[0]).toMatch(/Second Example/);
});

test("a treaty that the person does not claim is said as the person's own answer", () => {
  const view = structuredClone(fixture.checkup_treaty_undecided!);
  for (const diff of view.line_diffs) for (const reason of diff.reasons) if (reason.code === "treaty_amount_not_claimed") reason.params.answered = true;
  // With an answer there is no other set of figures, and what is left is a difference.
  Object.assign(view, { with_treaty: null, next: [{ code: "check_entries", params: {} }] });
  view.summary.income_tax = "differences_found";
  expect(headline(inWords(view), view).first).toBe("Your return leaves $5,000 untaxed because of a tax treaty. By your answer here, you do not claim the treaty.");
});

test("an amount without a paper goes by the question it comes from, and counts once", () => {
  const view = structuredClone(fixture.checkup_owed!);
  const left = (form: string, line: string, code: string, params: object) => ({
    ...view.line_diffs[0]!, form, line, as_filed: "0.00", recomputed: "1560.00", difference: "1560.00", root: true,
    reasons: [{ code, params: { documents: [], boxes: [], questions: ["taxpayer.education_expenses"], about: null, ...params }, caused_by: [] }],
  });
  view.line_diffs = [left("f1040", "20", "schedule_not_on_return", { form: "sched_3", line: "8" }),
    left("sched_3", "3", "line_left_out", { form: "sched_3", line: "3", amount: "1560.00", seems: true })] as LineDiff[];
  const said = headline(inWords(view), view);
  expect(said.first).toMatch(/^Your return seems to leave out \$1,560: .+ It comes from your answer to “Tuition and fees”\.$/);
  expect(said.more).toEqual([]);
});

test("while a question can still change the figures, no interest is said to run on them", async () => {
  // A treaty question is open, and TaxFill has no figures with the claim yet: it takes more answers first.
  const view = structuredClone(fixture.checkup_fica_repaid!);
  view.with_treaty = null;
  await results(view);
  expect(first()).toHaveTextContent(en("results.now.may_change"));
  expect(first()).not.toHaveTextContent(/[Ii]nterest is running/);
});

test.each([
  ["en", "Without the treaty$3,080to payWith the treaty$1,980to pay", "Without the treaty: $3,080 still to pay. With the treaty, if you qualify: $1,980 still to pay.",
    "Then pay what is still open: $3,080 without the treaty, $1,980 with it"],
  ["zh", "不申请协定$3,080要补交申请协定$1,980要补交", "不申请协定：还要付 $3,080。符合条件并申请：还要付 $1,980。",
    "再补交还没有交的税：不申请协定是 $3,080，申请协定是 $1,980"],
] as const)("an open treaty question shows both amounts, the way to it, and settling it before paying, in %s", async (language, sides, now, pay) => {
  // By hand: 68,000 at the Tax Table 9,880 less 6,800 withheld, 3,080. With 5,000 exempt 8,780, so 1,980.
  await results(fixture.checkup_fica_repaid!, language);
  expect(first()).toHaveTextContent(sides);
  expect(first()).toHaveTextContent(now);
  expect(within(first()).getByRole("link").getAttribute("href")).toMatch(/^#\/returns\/r_1\/questions\/taxpayer\.treaty_exemption/);
  const steps = next(language);
  expect(steps[0]).toHaveTextContent(say(language)("next.settle_treaty"));
  expect(within(steps[0]!).getByRole("link").getAttribute("href")).toMatch(/questions\/taxpayer\.treaty_exemption/);
  expect(steps.at(-1)).toHaveTextContent(pay);
});

test("a line with a cause of its own is not said to differ only because of another one", () => {
  const { reason } = inWords(fixture.checkup_owed!);
  const follows = { code: "follows", params: {}, caused_by: [] };
  expect(reason(follows, { form: "f1040", line: "16" })).toBe(en("diff.follows"));
  expect(reason(follows, { form: "f1040", line: "16" }, false)).toBe(en("diff.follows.too"));
});

test("nothing withheld while it was due is said beside the folded part, not that all is in order", async () => {
  const view = structuredClone(fixture.checkup_fica_found!);
  Object.assign(view.fica, { amount: "0.00", withheld: "0.00", route: [], findings: [{ ...view.fica.findings[0]!, code: "nothing_withheld_while_due",
    params: { because: "resident_not_exempt" }, withheld: "0.00", amount: "0.00" }] });
  view.summary.fica = "none_found";
  await results(view);
  expect(document.getElementById("checkup-fica-result")).toHaveTextContent(en("results.detail.fica_due"));
});

/** An answer of the server with something changed by hand. */
const changed = (name: string, change: (view: CheckupView) => void): CheckupView => {
  const view = structuredClone(fixture[name]!);
  change(view);
  return view;
};
const step = (code: string, params: Record<string, unknown> = {}) => ({ code, params });
const linkIn = (place: HTMLElement) => decodeURIComponent(within(place).getByRole("link").getAttribute("href")!);
const open = (question: string, person = "taxpayer") => ({ code: "question_open", params: { question, person }, kind: "missing" as const });

test.each(LANGUAGES)("a return whose treaty claim nobody has decided about gets no new amount, only that question, in %s", async (language) => {
  const t = say(language);
  await results(fixture.checkup_treaty_undecided!, language);
  expect(came()).toBe(t("head.treaty_amount_not_claimed", { amount: "$5,000" }));
  expect(first()).toHaveTextContent(t("results.now.waiting"));
  // Without the claim 1,100 would be due. With it the return fits.
  expect(first()).not.toHaveTextContent(/1,100/);
  for (const side of ["recomputed", "without_treaty", "with_treaty"] as const) expect(first()).not.toHaveTextContent(t(`results.first.${side}`));
  expect(next(language).map((li) => li.querySelector("p")!.textContent)).toEqual([t("results.next.treaty_used")]);
  expect(linkIn(next(language)[0]!)).toBe("#/returns/r_1/questions/taxpayer.treaty_exemption?back=results");
});

test("each open question comes with what it decides, and only the first ones", async () => {
  const waiting = (problems: CheckupView["problems"]) =>
    changed("checkup_residency_open", (view) => {
      Object.assign(view, { document_checks: [], problems });
      view.summary.income_tax = "not_finished";
    });
  const page = await results(waiting([open("blind")]));
  expect(came()).toBe("There are no new figures yet. Still open: Blindness. It sets the size of the standard deduction.");
  page.unmount();
  await results(waiting([open("blind"), open("foreign_trust"), open("resident_all_year", "spouse"), open("other_items")]));
  const list = within(document.getElementById("checkup-summary")!.nextElementSibling as HTMLElement).getAllByRole("listitem").map((li) => li.textContent!);
  expect(list).toHaveLength(3);
  expect(list[0]).toBe("Blindness: It sets the size of the standard deduction.");
  expect(list[1]).toMatch(/: If there was one, other forms are due, and TaxFill cannot work out the return\.$/);
  expect(list[2]).toMatch(/spouse/i);
  expect(first()).not.toHaveTextContent(/which form fits/);
});

test("the step about open lines names them, and its button opens just these", async () => {
  const page = await results(fixture.checkup_to_confirm!);
  expect(next()[0]).toHaveTextContent("Fill in from your copy: Form 1040, line 25a. Compare with your copy and confirm: Form 1040, line 1a.");
  expect(linkIn(next()[0]!)).toBe("#/returns/r_1/filed/lines?lines=f1040.1a,f1040.25a&back=results");
  page.unmount();
  // A schedule by itself, and the two lines that say refund or tax.
  const missing = (unable: CheckupView["unable"]) => changed("checkup_none", (view) => Object.assign(view, { unable, next: [step("confirm_lines")] }));
  const other = await results(missing([step("form_not_given", { form: "sched_8812" })]));
  expect(next()[0]).toHaveTextContent("Add Schedule 8812 if it was part of your return.");
  expect(linkIn(next()[0]!)).toBe("#/returns/r_1/filed/lines?lines=sched_8812&back=results");
  other.unmount();
  await results(missing([{ code: "totals_not_read", params: { lines: ["34", "37"] } }]));
  expect(next()[0]).toHaveTextContent(/^Fill in from your copy: .*34.*37/);
  expect(linkIn(next()[0]!)).toBe("#/returns/r_1/filed/lines?lines=f1040.34,f1040.37&back=results");
});

test.each(LANGUAGES)("a bill of the IRS that is not owed is answered and not paid, in %s", async (language) => {
  // 11,255 of tax, 11,900 paid, 645 back. The IRS made the tax 11,695 and asks for 440.
  const t = say(language);
  const asked = (amount: string) => ({ bill: "440.00", amount });
  const view = (amount: string) =>
    changed("checkup_none", (v) => {
      v.totals.connection = [step("irs_bill_not_owed", asked(amount))];
      v.next = [step("answer_irs", asked(amount))];
    });
  const page = await results(view("440.00"), language);
  expect(first()).toHaveTextContent(t("results.now.bill_not_owed", { bill: "$440" }));
  expect(first()).not.toHaveTextContent(t("total.connection.nothing_moves"));
  expect(next(language)[0]).toHaveTextContent(t("results.next.answer_irs", { bill: "$440" }));
  page.unmount();
  // Where a part of the bill is owed, both amounts stand there.
  await results(view("140.00"), language);
  expect(first()).toHaveTextContent(t("total.connection.irs_bill_not_owed", { bill: "$440", amount: "$140" }));
  expect(next(language)[0]).toHaveTextContent(t("next.answer_irs", { bill: "$440", amount: "$140" }));
});

test.each(["nothing_withheld_student", "nothing_withheld_at_school"])("that nothing was withheld from a student is no alarm: %s", async (code) => {
  await results(
    changed("checkup_fica_found", (view) => {
      const finding = { ...view.fica.findings[0]!, code, params: { because: "resident_not_exempt" }, withheld: "0.00", amount: "0.00" };
      Object.assign(view.fica, { amount: "0.00", withheld: "0.00", route: [], findings: [finding] });
      Object.assign(view, { next: [step("keep_papers")] });
      view.summary.fica = "none_found";
    }),
  );
  expect(document.getElementById("checkup-fica-result")).toHaveTextContent(en("results.detail.fica_student"));
  expect(section("results.fica.title")).toHaveTextContent(/enrolled/);
  expect(document.querySelector("main")).not.toHaveTextContent(/it was due|although/);
});

test("a scholarship far above tuition stands on the first card, and nothing is called settled beside it", async () => {
  // 30,000 of scholarship and 12,000 of tuition.
  const amount = "18000.00";
  const more = (form: string) =>
    changed("checkup_none", (view) => {
      view.unable = [step("scholarship_above_tuition", { document_id: view.documents[0]!.id, amount })];
      view.next = [step("check_scholarship", { amount })];
      view.filed!.form = form as "1040";
    });
  const page = await results(more("1040"));
  expect(first()).toHaveTextContent("your scholarship was $18,000 more than your tuition. What paid for living costs is usually taxable");
  expect(first()).not.toHaveTextContent(en("results.now.settled"));
  expect(first()).toHaveTextContent(en("results.first.unable_one"));
  // A tax resident has it on line 8r of Schedule 1, a nonresident on a Form 1042-S.
  expect(next()[0]).toHaveTextContent("Compare line 8r of Schedule 1");
  expect(linkIn(next()[0]!)).toBe("#/returns/r_1/filed/lines?lines=sched_1.8r&back=results");
  page.unmount();
  await results(more("1040-NR"));
  expect(next()[0]).toHaveTextContent("Look for a Form 1042-S from your school");
  expect(linkIn(next()[0]!)).toBe("#/returns/r_1/documents?back=results");
});

test.each([
  [{ code: "days_in_a_row", params: { days: 24, needed: 31 } }, "at least 31 days in a row in the US. By your entries, it was 24 at most."],
  [{ code: "days_to_year_end", params: { days: 86, needed: 90, window: 120 } }, "you needed 90 of the 120 days from the start of that stay to the end of the year. By your entries it was 86"],
  [{ code: "next_year_test_not_met", params: {} }, "you also had to meet the day test for the following year. By your entries, you did not."],
])("why the First-Year Choice was not open is said with its numbers: %j", async (closed, said) => {
  await results(changed("checkup_wrong_form", (view) => void (view.form_check.choice_closed = closed)));
  expect(first()).toHaveTextContent(said);
  expect(section("results.form.title")).toHaveTextContent(said);
});

test("a choice that the return did not make is one short sentence, without a request", () => {
  for (const language of LANGUAGES) {
    const said = inWords(fixture.checkup_none!, language).say("formcheck.condition", { code: "first_year_choice_not_made", params: {} });
    expect(said).not.toMatch(/Look for|answer the question|找|回答/);
  }
});

test("without a date the choice waits for, nothing is said to agree", async () => {
  const wait = (view: CheckupView) => Object.assign(view, { computed: null, line_diffs: [], document_checks: [], arithmetic: [], problems: [] });
  const view = changed("checkup_first_year_choice", (v) => void (wait(v).summary.income_tax = "not_finished"));
  await results(view);
  expect(came()).toBe(en("head.first_year_choice_day_needed"));
  expect(first()).not.toHaveTextContent(/lines compared agree|Nothing/);
});

test("Social Security tax that was found is not followed by “nothing has stood out”", async () => {
  await results(
    changed("checkup_fica_found", (view) => {
      Object.assign(view, { line_diffs: [], document_checks: [], arithmetic: [], with_treaty: null, next: [step("ask_employer")] });
      view.form_check.code = "same_form";
      view.form_check.conditions = [];
      view.summary.income_tax = "not_finished";
    }),
  );
  expect(first()).toHaveTextContent(en("results.first.parts_missing"));
  expect(first()).not.toHaveTextContent(en("results.summary.not_finished.body"));
  // One employer, so the step names it and the amount.
  expect(next()[0]).toHaveTextContent("Ask Example Systems to pay back the $5,202 withheld (Social Security and Medicare tax).");
});

test("before anything was compared, the page does not say that nothing stood out", async () => {
  await results(fixture.checkup_nothing_entered!);
  expect(first()).not.toHaveTextContent(en("results.summary.not_finished.body"));
});

test("what the IRS sent too much is paid back, without interest that is running", async () => {
  // 1,725 came where 825 was asked for, by a change of the IRS.
  const view = changed("checkup_refund_too_large", (v) => {
    Object.assign(v.totals, { still_open: "-900.00", connection: [], notes: [step("irs_sent_too_much", { amount: "900.00" })] });
    v.deadlines = v.deadlines.filter(({ code }) => code !== "interest_from");
    v.next = [step("pay_balance", { amount: "900.00" })];
  });
  const page = await results(view);
  expect(first()).toHaveTextContent("The IRS sent you $900 more than your return asked for. Pay it back.");
  expect(first()).not.toHaveTextContent(/Interest (is running|runs on)/);
  expect(next()[0]).toHaveTextContent("Pay back the $900, for example at irs.gov/payments.");
  page.unmount();
  // Where the figures agree by now, it is what came out, said once, and no tax.
  view.summary.income_tax = "balance_unpaid";
  Object.assign(view.totals, { difference: "0.00", code: "no_difference" });
  Object.assign(view, { line_diffs: [], document_checks: [], arithmetic: [] });
  await results(view);
  expect(came()).toMatch(/^The IRS sent you \$900 more than your return asked for\. Pay it back\./);
  expect(within(first()).getAllByText(/^The IRS sent you/)).toHaveLength(1);
  expect(document.querySelector("main")).not.toHaveTextContent(/Tax of \$900/);
});

test.each([
  ["owed", "118.00", "The amount to pay includes a penalty of $118."],
  ["refund", "35.00", "A penalty of $35 is already taken off the refund."],
])("a penalty stands under the amount it is part of: %s", async (kind, penalty, said) => {
  await results(changed("checkup_none", (view) => Object.assign(view.totals.as_filed!, { penalty, outcome: { kind, amount: "3018.00" } })));
  const column = within(section("results.money.title")).getByRole("heading", { name: new RegExp(`^${en("results.money.as_filed")}`) }).parentElement!;
  expect(column.textContent!.endsWith(`$3,018${said}`)).toBe(true);
});

test("many lines of one form are one name, not a row of codes", () => {
  const { places } = inWords(fixture.checkup_none!);
  const cells = ["1a.a", "1a.c", "1b.c", "2a.c", "2b.c", "2c.c", "3.c", "4.c", "5.c", "6.c", "7.c", "8.c", "9.c", "10.c"].map((line) => ({ form: "sched_nec", line }));
  expect(places(cells)).toBe("14 lines of Schedule NEC");
});

test.each([[false, "results.lines.not_used_yet"], [true, "op.not_due"]] as const)(
  "a treaty claim that nobody has decided about is not used yet, and out of place only with an answer: %s", async (answered, said) => {
  // A resident with 5,000 on Schedule 1, line 8z. A line that stays 0 has its step on the difference alone.
  await results(
    changed("checkup_treaty_undecided", (view) => {
      const source = { kind: "calculation", op: "not_due", inputs: [{ question: "taxpayer.treaty_exemption" }], citations: [] };
      const reason = { code: "treaty_amount_not_claimed", params: { amount: "5000.00", answered }, caused_by: [] };
      const line = { form: "sched_1", line: "8z", as_filed: "-5000.00", recomputed: "0.00", difference: "5000.00", root: true, confirm: false };
      view.line_diffs.push({ ...line, source, reasons: [reason] } as unknown as LineDiff);
    }),
  );
  fireEvent.click(lineCard("sched_1.8z").getByRole("button", { name: new RegExp(en("results.lines.details")) }));
  const [is, not] = [said, said === "op.not_due" ? "results.lines.not_used_yet" : "op.not_due"] as const;
  expect(lineCard("sched_1.8z").getByText(en(is))).toBeVisible();
  expect(lineCard("sched_1.8z").queryByText(en(not))).toBeNull();
});

test.each([
  ["first_year_choice_not_recorded", {}, "#/returns/r_1/questions/taxpayer.first_year_choice?back=draft"],
  ["first_year_choice_day_unknown", {}, "#/returns/r_1/identity?back=draft"],
  ["treaty_not_claimed", { questions: ["taxpayer.treaty_exemption"] }, "#/returns/r_1/questions/taxpayer.treaty_exemption?back=draft"],
] as const)("an open answer that could make the draft void stands first, with the way to it: %s", async (code, params, to) => {
  await draft({ ...drafts.amendment!, open: [{ code, params: { ...params } }] });
  const said = screen.getByText(en(`amendment.still_open.${code}`));
  expect(linkIn(said.parentElement!)).toBe(to);
  expect(said.compareDocumentPosition(section("amendment.steps")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(document.getElementById("amendment-draft")!.closest("section")!.querySelector("p")).toBe(said);
});

test("the steps of a draft name the papers and the states, and its schedules have their amounts", async () => {
  const attach = [{ form: "sched_a_nr", lines: [{ line: "1b", amount: "3200.00" }, { line: "8", amount: "3400.00" }] }, { form: "f8843", lines: [] }];
  const page = await draft({ ...drafts.amendment!, attach, papers: ["W-2"], states: ["NY", "NJ"] });
  const steps = () => within(section("amendment.steps")).getAllByRole("listitem").map((li) => li.textContent!);
  expect(steps()[2]).toMatch(/By these figures, that is: Schedule A \(Form 1040-NR\), Form 8843, a copy of Form W-2\.$/);
  expect(steps().at(-1)).toMatch(/Look at your state return too \(New York, New Jersey\)\./);
  // Nobody else signs the return of one person.
  expect(steps().join()).not.toContain(en("amendment.step.both_sign"));
  expect(screen.getByRole("region", { name: "The amounts on Schedule A (Form 1040-NR)" })).toHaveTextContent("$3,400");
  expect(screen.queryByRole("region", { name: /The amounts on Form 8843/ })).toBeNull();
  page.unmount();
  // Somebody who lived and worked only where pay is not taxed has no state return.
  await draft({ ...drafts.amendment!, states: [] });
  expect(document.querySelector("main")).not.toHaveTextContent(/state return/);
});

test("no amount to copy stands behind a name of the program", async () => {
  // A row of Schedule OI has no number on the paper; the second sale on Form 8949 stands on the same line as the first.
  const attach = [
    { form: "sched_oi", lines: [{ line: "treaty_1.exempt_amount", amount: "5000.00" }, { line: "1e", amount: "5000.00" }] },
    { form: "f8949", lines: [{ line: "short_term.1.row1.d", amount: "900.00" }, { line: "short_term.1.row2.d", amount: "700.00" }] },
  ];
  await draft({ ...drafts.amendment!, attach });
  const labels = (form: string) =>
    [...screen.getByRole("region", { name: `The amounts on ${form}` }).querySelectorAll("dt")].map((dt) => dt.textContent);
  expect(labels("Schedule OI")).toEqual(["Income exempt under a treaty, row 1 (item L)", expect.stringMatching(/^1e: /)]);
  expect(labels("Form 8949")).toEqual([expect.stringMatching(/^1\(d\) row 1: /), expect.stringMatching(/^1\(d\) row 2: /)]);
});

test("the day the return was sent is not the last day for it", async () => {
  await results(fixture.checkup_none!);
  expect(document.getElementById("checkup-dates-result")).toHaveTextContent("Sent on Apr 10, 2026, in time. The last day was Apr 15, 2026.");
  section("results.dates.title");
  expect(document.querySelector("main")).not.toHaveTextContent(/on time: Apr 15/);
});

test("deductions that were left out go by what they are, not by a total", () => {
  // 3,200 of state tax and 200 of gifts; line 12 of the return is 0.
  const view = fixture.checkup_none!;
  const forms = { sched_a_nr: [["1a", "3200.00"], ["1b", "3200.00"], ["2", "200.00"], ["5", "200.00"], ["8", "3400.00"]].map(([line, amount]) => ({ line, amount })) };
  const diff = { form: "f1040nr", line: "12", as_filed: "0.00", recomputed: "3400.00", difference: "3400.00", root: true,
    reasons: [{ code: "schedule_not_on_return", params: { form: "sched_a_nr", line: "8", documents: ["d_1"], boxes: [], questions: [], about: null }, caused_by: [] }] };
  const said = (language: Language) => cause(inWords(view, language), diff as unknown as LineDiff, { ...view.computed!, forms } as unknown as CheckupView["computed"]);
  expect(said("en")).toBe("Your return does not deduct this: state and local income tax of $3,200, gifts of $200.");
  expect(said("zh")).toBe("你的报税表没有扣除这些：州和地方所得税 $3,200、捐赠 $200。");
});

test("accounts abroad: the report of their own is a step, and Schedule B is named outside the folds", async () => {
  for (const [code, note] of [["file_fbar", "fbar_due"], ["check_fbar", "fbar_not_decided"]] as const) {
    const page = await results(
      changed("checkup_none", (view) => {
        view.next = [step(code)];
        view.computed!.notes.push(step(note, note === "fbar_due" ? {} : { questions: ["taxpayer.foreign_accounts_over_10000"] }));
      }),
    );
    expect(next()[0]).toHaveTextContent(en(`next.${code}`));
    expect(document.getElementById("checkup-notes-result")).toHaveTextContent(/^Goes with the return: Schedule B\. Was it all in what you sent\?/);
    page.unmount();
  }
});

test("the first step that has a button has the filled one", async () => {
  await results(fixture.checkup_differences!);
  const [compare, draftOf] = [within(next()[0]!).getByRole("button"), within(next()[1]!).getByRole("link")];
  expect(compare.className).toMatch(/bg-accent text-on-accent/);
  expect(draftOf.className).not.toMatch(/bg-accent text-on-accent/);
});

test("in Chinese a refund is something to claim, never money that is due to come, and “again” needs a first one", async () => {
  // 215 was paid and nothing came back yet; 385 would be the refund.
  const page = await results(fixture.checkup_differences!, "zh");
  expect(first()).toHaveTextContent("可以申请退回 $600。最后由国税局决定。");
  expect(document.querySelector("main")).not.toHaveTextContent(/应该(再)?退给你|再退给你/);
  page.unmount();
  const catalog = Object.entries(zhTexts).filter(([key]) => /^(results|total|amendment|head|next)\./.test(key));
  expect(catalog.filter(([, value]) => /应该(再)?退给你|再退给你/.test(value))).toEqual([]);
});
