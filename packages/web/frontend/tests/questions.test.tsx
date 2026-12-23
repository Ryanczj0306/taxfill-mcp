import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { sayQuestion } from "../src/components/return-questions/card";
import { translate, type MessageKey, type Params } from "../src/i18n";
import { makeWords } from "../src/components/checkup/words";
import type { Language, ReturnQuestion } from "../src/lib/api";
import { forgetReturnQuestions, toDraft, toValue } from "../src/lib/return-questions";
import { openSession } from "../src/lib/session";
import codeList from "./checkup.fixture.json";
import { ROUTES } from "./fake-filed";
import { studentReturn, type FakeReturn } from "./fake-return";

const LANGUAGES: Language[] = ["en", "zh"];
let language: Language;
const say = (key: MessageKey, params?: Params) => translate(language, key, params);
let fake: FakeReturn;
let sent: { state: string; question: string; value?: unknown }[];

beforeEach(() => {
  fake = studentReturn();
  language = "en";
  sent = [];
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const body = init.body ? JSON.parse(init.body as string) : undefined;
    if (init.method === "PUT") sent.push(body);
    const plain: Record<string, unknown> = {
      "/api/app": { version: "0", workspace: "~/w", years: [{ year: 2025, status: "filing", checkup: true }] },
      "/api/settings": { language },
      "/api/returns": [{ id: "r_1", year: 2025, return_id: "checkup-1", kind: "checkup", stage: "empty", documents: 1, updated: null }],
    };
    if (path in plain) return new Response(JSON.stringify(plain[path]));
    const reply = fake.handle(init.method!, path.replace("/api/returns/r_1", ""), body) ?? { status: 404, body: { error: { code: "not_found", params: {} } } };
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  });
});
const open = async () => {
  window.history.replaceState(null, "", "/#/returns/r_1/questions");
  render(<App opening={openSession()} />);
  await screen.findByText(say("questions.intro"));
};
const card = (key: MessageKey, params: Params = { year: 2025 }) => screen.findByRole("region", { name: say(key, params) });
const RAW = /\{\w+\}|\b[a-z]+_[a-z_]+\b|undefined|\bnull\b|NaN|\[object/;
const VERDICT = /\b(correct|correctly|right|ready to file)\b|正确|可以提交/i;
const clean = async () => {
  const text = document.querySelector("main")!.textContent!;
  expect(text).not.toMatch(RAW);
  expect(text).not.toMatch(VERDICT);
  const { violations } = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
};
const question = (over: Partial<ReturnQuestion>): ReturnQuestion => ({
  id: "worked_outside_us", person: "taxpayer", control: "yes_no", options: [], state: "open", value: null, needed: true, optional: false, documents: [], ...over,
});

const STORIES = ["questions_round", "questions_elsewhere", "questions_first_year_choice", "questions_answered", "questions_two_nonresidents",
  "questions_without_w2"] as const;
test.each(LANGUAGES.flatMap((lang) => STORIES.map((story) => [lang, story] as const)))("in %s, %s has words, names and structure", async (lang, story) => {
  language = lang;
  fake.checkup.sheet = structuredClone(ROUTES[story]);
  await open();
  // The answers given before are folded, and their headings count too.
  for (const folded of document.querySelectorAll("main details")) folded.setAttribute("open", "");
  await clean();
  if (story === "questions_answered") expect(screen.getAllByRole("heading", { level: 2 }).at(-1)).toHaveTextContent(/\d/);
  else for (const q of ROUTES[story].questions.filter(({ state }) => state === "open"))
    expect(within(document.getElementById(`question-${q.person}.${q.id}`)!).queryByRole("radio", { checked: true })).toBeNull();
});

test("a joint return is not offered to two nonresidents, and the page says why", async () => {
  for (language of LANGUAGES) {
    fake.checkup.sheet = structuredClone(ROUTES.questions_two_nonresidents);
    await open();
    const status = within(await card("q.filing_status.prompt"));
    expect(status.getByText(say("questions.note.joint_return_not_open"))).toBeVisible();
    const option = (id: "jointly" | "separately") => ({ name: new RegExp(`^${say(`q.filing_status.option.married_filing_${id}`)}`) });
    expect(status.queryByRole("radio", option("jointly"))).toBeNull();
    expect(status.getByRole("radio", option("separately"))).not.toBeChecked();
    cleanup();
    forgetReturnQuestions();
  }
});

test("without a W-2 the page asks whether there was one, and does not claim that one is missing", async () => {
  fake.checkup.sheet = structuredClone(ROUTES.questions_without_w2);
  await open();
  expect(within(await card("q.any_w2.prompt")).getAllByRole("radio")).toHaveLength(2);
  expect(document.querySelector("main")).not.toHaveTextContent(/seems to be missing/);
});

test("the focus stays with the question when its buttons change", async () => {
  await open();
  const region = await card("q.worked_outside_us.prompt");
  await userEvent.click(within(region).getByRole("button", { name: say("interview.dont_know") }));
  await within(region).findByText(say("interview.unknown_saved"));
  await waitFor(() => expect(region).toHaveFocus());
  await userEvent.click(within(region).getByRole("button", { name: say("interview.answer_now") }));
  await within(region).findAllByRole("radio");
  await waitFor(() => expect(region).toHaveFocus());

  const list = await card("q.other_items.prompt");
  await userEvent.click(within(list).getByRole("checkbox", { name: say("q.other_items.none") }));
  await userEvent.click(within(list).getByRole("button", { name: say("questions.save_list") }));
  await waitFor(() => expect(within(list).getByRole("button", { name: say("questions.save_list") })).toBeDisabled());
  await waitFor(() => expect(list).toHaveFocus());

  // Somebody who has gone on meanwhile is left where they are.
  const blind = await card("q.treaty_exemption.prompt").catch(() => undefined);
  expect(blind ?? list).toBeVisible();
});

test("an answer taken back among those given before moves, and the focus goes with it", async () => {
  fake.checkup.sheet = structuredClone(ROUTES.questions_answered);
  await open();
  const [first] = ROUTES.questions_answered.questions;
  const at = () => document.getElementById(`question-${first!.person}.${first!.id}`)!;
  expect(at().closest("details")).not.toBeNull();
  await userEvent.click(within(at()).getByText(say("interview.dont_know")));
  await waitFor(() => expect(at().closest("details")).toBeNull());
  await waitFor(() => expect(at()).toHaveFocus());
});

test("yes or no is saved at once; a list only with its button; what comes next is added below", async () => {
  fake.checkup.round = (sheet) => {
    if (!sheet.questions.some((q) => q.id === "blind")) sheet.questions.splice(0, 0, question({ id: "blind" }));
  };
  await open();
  await userEvent.click(within(await card("q.worked_outside_us.prompt")).getByRole("radio", { name: say("no") }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({ question: "worked_outside_us", state: "answered", value: false });
  const added = await card("q.blind.prompt");
  const all = screen.getAllByRole("region").filter((el) => el.id);
  expect(all.at(-1)).toBe(added);
  expect(all).toHaveLength(4);

  const items = within(await card("q.other_items.prompt"));
  await userEvent.click(items.getByRole("checkbox", { name: say("q.other_items.none") }));
  expect(sent).toHaveLength(1);
  await userEvent.click(items.getByRole("button", { name: say("questions.save_list") }));
  await waitFor(() => expect(sent.at(-1)).toMatchObject({ question: "other_items", state: "answered", value: [] }));
});

test("a treaty claim is not chosen in advance and explains both sides", async () => {
  await open();
  const treaty = within(screen.getByRole("radiogroup", { name: new RegExp(say("q.treaty_exemption.prompt", { year: 2025 }).slice(0, 20)) }).closest("section")!);
  for (const radio of treaty.getAllByRole("radio")) expect(radio).not.toBeChecked();
  expect(treaty.getByText(say("questions.your_choice"))).toBeVisible();
  await userEvent.click(treaty.getByRole("button", { name: say("interview.dont_know") }));
  await treaty.findByText(say("interview.unknown_saved"));
  expect(sent.at(-1)).toMatchObject({ question: "treaty_exemption", state: "unknown" });
});

test("an answer changed in another window is shown, and the person says which one stays", async () => {
  await open();
  const region = await card("q.worked_outside_us.prompt");
  fake.checkup.answerElsewhere("worked_outside_us", true);
  await userEvent.click(within(region).getByRole("radio", { name: say("no") }));
  await within(region).findByText(say("interview.conflict.title"));
  await userEvent.click(within(region).getByRole("button", { name: say("interview.conflict.mine") }));
  await waitFor(() => expect(sent.at(-1)).toMatchObject({ question: "worked_outside_us", value: false }));
  await waitFor(() => expect(within(region).queryByText(say("interview.conflict.title"))).toBeNull());
});

test("going on with an unsaved list says so first", async () => {
  await open();
  await userEvent.click(within(await card("q.other_items.prompt")).getByRole("checkbox", { name: say("q.other_items.option.gambling_or_prizes") }));
  const next = screen.getByRole("button", { name: say("interview.next", { title: say("checkup.part.results") }) });
  await userEvent.click(next);
  expect(await screen.findByText(say("interview.not_saved.title"))).toBeVisible();
  expect(window.location.hash).toBe("#/returns/r_1/questions");
  await userEvent.click(screen.getByRole("button", { name: say("interview.go_anyway") }));
  await waitFor(() => expect(window.location.hash).toBe("#/returns/r_1/checkup"));
  act(() => void (window.location.hash = "/returns/r_1/questions"));
  await waitFor(async () => expect(within(await card("q.other_items.prompt")).getByRole("checkbox", { name: say("q.other_items.option.gambling_or_prizes") })).toBeChecked());
});

test("what belongs to another page links to its question, once, with the years", async () => {
  fake.checkup.sheet = structuredClone(ROUTES.questions_elsewhere);
  await open();
  const links = await screen.findAllByRole("link", { name: say("questions.place.questionnaire") });
  expect(links.map((a) => a.getAttribute("href"))).toEqual([
    "#/returns/r_1/identity/status/taxpayer.visa_periods",
    "#/returns/r_1/identity/presence/taxpayer.presence",
  ]);
  expect(screen.getByText(/2023, 2024, 2025/)).toBeVisible();
});

test("a problem outside this version is said, and does not hide the questions", async () => {
  fake.checkup.sheet.problems.push({ code: "spouse_is_dependent", params: {}, kind: "out_of_scope" });
  await open();
  expect(await screen.findByText(say("results.not_covered.title"))).toBeVisible();
  expect(await card("q.worked_outside_us.prompt")).toBeVisible();
});

test("what the documents settle links to the paper, and a contradiction is told in a sentence", async () => {
  const paper = fake.documents[0]!.id;
  fake.checkup.sheet = {
    revision: "",
    questions: [question({ id: "worked_outside_us", state: "answered", value: true, needed: true, problem: "facts_contradict" })],
    elsewhere: [
      { place: "documents", code: "document_box_missing", document_id: paper, box: "2" },
      { place: "documents", code: "same_document_entered_twice", documents: [paper, "d_gone"] },
      { place: "questionnaire", code: "question_unknown", step: "household", question: "marital_status", person: "taxpayer" },
      { place: "questionnaire", code: "question_open", step: "status", question: "us_status", person: "spouse" },
      { place: "questionnaire", code: "facts_contradict", step: "presence", question: "first_entry", person: "taxpayer" },
      { place: "questionnaire", code: "facts_contradict", step: "presence", question: "presence", person: "taxpayer" },
    ],
    problems: [
      { code: "document_box_missing", params: { document_id: paper, box: "2" }, kind: "missing" },
      { code: "same_document_entered_twice", params: { documents: [paper, "d_gone"] }, kind: "missing" },
      { code: "question_unknown", params: { question: "marital_status", person: "taxpayer" }, kind: "unknown" },
      { code: "question_open", params: { question: "us_status", person: "spouse" }, kind: "missing" },
      { code: "facts_contradict", params: { questions: ["worked_outside_us"] }, kind: "missing" },
      { code: "facts_contradict", params: { questions: ["first_entry", "presence"] }, kind: "missing" },
      // Neither asked here nor named as settled elsewhere: it still has to be said.
      { code: "question_open", params: { question: "worked_outside_us", person: "spouse" }, kind: "missing" },
    ],
  };
  await open();
  const other = within((await screen.findByRole("heading", { name: say("questions.elsewhere") })).parentElement!);
  expect(other.getByText(/Box 2 of W-2 from Example LLC is empty here/)).toBeVisible();
  expect(other.getByRole("link", { name: say("questions.place.document") })).toHaveAttribute("href", `#/returns/r_1/documents/${paper}`);
  expect(other.getByRole("link", { name: say("questions.place.documents") })).toHaveAttribute("href", "#/returns/r_1/documents");
  expect(other.getByText(/You answered “I don’t know” to/)).toBeVisible();
  expect(other.getByText(/^Your spouse: /)).toBeVisible();
  // One sentence is about two answers: each link names its own.
  for (const name of ["first_entry", "presence"] as const)
    expect(other.getByRole("link", { name: say("questions.place.named", { question: say(`q.${name}.name`) }) })).toHaveAttribute("href", `#/returns/r_1/identity/presence/taxpayer.${name}`);
  expect(other.getByText(/^“Your spouse: .*outside the US.*” is not answered yet/i)).toBeVisible();
  expect(other.queryByRole("link", { name: /A few more questions/ })).toBeNull();
  const contradicted = await card("q.worked_outside_us.prompt");
  expect(contradicted).toHaveTextContent(say("questions.contradicts"));
  expect(screen.queryByText(say("questions.none"))).toBeNull();
  await clean();
});

test("“I don’t know” leaves no question open, and the page says what that means for the figures", async () => {
  fake.checkup.sheet = {
    revision: "", elsewhere: [],
    questions: [question({ id: "blind", state: "unknown", needed: false }), question({ id: "first_year_choice", control: "choice", options: ["make", "do_not_make"], state: "unknown", needed: false, optional: true })],
    problems: [{ code: "question_unknown", params: { question: "blind", person: "taxpayer" }, kind: "unknown" }],
  };
  await open();
  expect(await screen.findByRole("heading", { level: 2, name: say("questions.with_unknown") })).toBeVisible();
  expect(screen.getByText(say("questions.unknown_help"))).toBeVisible();
  expect(screen.queryByText(say("questions.all_answered"))).toBeNull();
  await clean();
  act(() => void (window.location.hash = "/returns/r_1"));
  await screen.findByRole("heading", { name: say("return.progress") });
  expect(screen.getByText(say("questions.with_unknown"))).toBeVisible();
});

test("an answer refused at the last moment keeps the person on the page", async () => {
  fake.checkup.sheet = { revision: "", questions: [question({ id: "charity_not_cash", control: "money" })], elsewhere: [], problems: [] };
  await open();
  const answer = fake.checkup.handle.bind(fake.checkup);
  fake.checkup.handle = (method, rest, body) =>
    rest === "/return-answers" ? { status: 422, body: { error: { code: "invalid_request", params: { fields: ["body.value"] } } } } : answer(method, rest, body);
  await userEvent.type(screen.getByRole("textbox"), "12");
  await userEvent.click(screen.getByRole("button", { name: say("interview.next", { title: say("checkup.part.results") }) }));
  expect(await screen.findByText(say("interview.not_saved.title"))).toBeVisible();
  expect(window.location.hash).toBe("#/returns/r_1/questions");
  expect(screen.getByRole("textbox")).toBeInvalid();
});

test("values are read back as they were sent", () => {
  const amounts = question({ control: "amounts", options: ["a", "b"], state: "answered", value: { a: "10.00" } });
  expect(toValue(amounts, toDraft(amounts))).toEqual({ a: "10.00" });
  expect(toValue(amounts, { typed: { a: "1", b: "" }, done: false })).toBeUndefined();
  expect(toValue(amounts, { typed: { a: "", b: "" }, done: true })).toEqual({});
  const none = question({ control: "items", options: ["a"], state: "answered", value: [] });
  expect(toValue(none, toDraft(none))).toEqual([]);
  expect(toValue(question({ control: "money" }), "-5")).toBeUndefined();
  expect(toValue(question({ control: "money" }), "")).toBeNull();
});

test("every question the calculator can ask has complete words for each kind of person", () => {
  const ids = codeList.questions.filter((q) => q.stored).map((q) => q.id);
  for (const lang of LANGUAGES) {
    const t = (key: MessageKey, params?: Params) => translate(lang, key, params);
    const words = makeWords(t as never, lang, { id: "r_1", year: 2025, documents: [{ id: "d_1", kind: "W-2", payer: "Example LLC", owner: "taxpayer" }, { id: "d_2", kind: "W-2", payer: "Sample Inc", owner: "taxpayer" }] });
    for (const id of ids)
      for (const person of ["taxpayer", "spouse", "dependent_1", "d_1"]) {
        const { prompt, say: part } = sayQuestion(t as never, words, question({ id, person, year: 2025, documents: ["d_1", "d_2"] }));
        for (const text of [prompt, part("help"), part("why")]) expect(text ?? "", `${lang} ${id} ${person}`).not.toMatch(/\{\w+\}/);
        expect(prompt).not.toBe(t("q.other.prompt", { id }));
      }
  }
  expect(ids.length).toBeGreaterThan(10);
});
