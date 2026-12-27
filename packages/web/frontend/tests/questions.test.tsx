import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { describe, sayQuestion } from "../src/components/return-questions/card";
import { translate, type MessageKey, type Params } from "../src/i18n";
import { makeWords } from "../src/components/checkup/words";
import type { Language, ReturnQuestion } from "../src/lib/api";
import { groupItems, ITEM_GROUPS } from "../src/lib/item-groups";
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
      "/api/returns": [{ id: "r_1", year: 2025, return_id: "checkup-1", kind: "checkup", stage: "empty", exported: null, outdated: false, documents: 1, updated: null }],
    };
    if (path in plain) return new Response(JSON.stringify(plain[path]));
    const reply = fake.handle(init.method!, path.replace("/api/returns/r_1", ""), body) ?? { status: 404, body: { error: { code: "not_found", params: {} } } };
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  });
});
const open = async (at = "/returns/r_1/questions") => {
  window.history.replaceState(null, "", `/#${at}`);
  render(<App opening={openSession()} />);
  await screen.findByText(new RegExp(say("questions.intro").slice(0, 20)));
};
const go = (path: string) => act(() => void (window.location.hash = path));
const next = () => screen.getByRole("button", { name: say("interview.next", { title: say("checkup.part.results") }) });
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

const STORIES = ["questions_round", "questions_elsewhere", "questions_first_year_choice", "questions_answered", "questions_filing_status",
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
  // One status is left to them, so the question comes only where it was answered before the days were.
  const answered = question({ id: "filing_status", control: "choice", options: ["married_filing_separately"], state: "answered", value: "married_filing_separately", needed: false, note: "joint_return_not_open" });
  for (language of LANGUAGES) {
    fake.checkup.sheet = { revision: "", questions: [structuredClone(answered)], elsewhere: [], problems: [] };
    await open();
    await userEvent.click(screen.getByText(say("questions.before_one")));
    const status = within(await card("q.filing_status.prompt"));
    expect(status.getByText(say("questions.note.joint_return_not_open"))).toBeVisible();
    const option = (id: "jointly" | "separately") => ({ name: new RegExp(`^${say(`q.filing_status.option.married_filing_${id}`)}`) });
    expect(status.queryByRole("radio", option("jointly"))).toBeNull();
    expect(status.getByRole("radio", option("separately"))).toBeChecked();
    cleanup();
    forgetReturnQuestions();
  }
});

test("a joint return with a spouse who was never here is offered, with what it takes", async () => {
  for (language of LANGUAGES) {
    fake.checkup.sheet = structuredClone(ROUTES.questions_filing_status);
    await open();
    const status = within(await card("q.filing_status.prompt"));
    expect(status.getByText(say("questions.note.joint_return_needs_choice"))).toBeVisible();
    expect(status.getAllByRole("radio")).toHaveLength(2);
    expect(status.queryByRole("radio", { checked: true })).toBeNull();
    cleanup();
    forgetReturnQuestions();
  }
});

test("the page counts what is needed, and what is optional apart from it", async () => {
  // Three cards: two that the figures need, and the claim of a treaty.
  await open();
  expect(screen.getByRole("heading", { level: 2, name: say("questions.open", { count: 2 }) })).toBeVisible();
  expect(screen.getByText(say("questions.optional_more_one"))).toBeVisible();
  const skip = screen.getAllByText(say("questions.can_skip"));
  expect(skip).toHaveLength(1);
  expect(skip[0]!.closest("section")).toBe(await card("q.treaty_exemption.prompt"));
  expect(screen.getByText(/^About \d+ questions, a few minutes/)).toBeVisible();
  await userEvent.click(within(await card("q.worked_outside_us.prompt")).getByRole("radio", { name: say("no") }));
  await userEvent.click(within(await card("q.other_items.prompt")).getByRole("checkbox", { name: say("q.other_items.none") }));
  await userEvent.click(within(await card("q.other_items.prompt")).getByRole("button", { name: say("questions.save_list") }));
  // Nothing needed is left: no size any more, and the claim is still optional.
  expect(await screen.findByRole("heading", { level: 2, name: say("questions.optional_left") })).toBeVisible();
  expect(screen.queryByText(/^About/)).toBeNull();
});

test("a claim that the return uses is one of the open questions, and says why", async () => {
  // As the core gives it for a return that has the claim on it: needed is false, because there are figures without it.
  const claim = question({ id: "treaty_exemption", control: "choice", options: ["claim", "do_not_claim"], needed: false, note: "used_on_return", treaty: { country: "CN", citations: [] } });
  for (language of LANGUAGES) {
    fake.checkup.sheet = { revision: "", questions: [structuredClone(claim)], elsewhere: [], problems: [] };
    await open();
    expect(screen.getByRole("heading", { level: 2, name: say("questions.open_one") })).toBeVisible();
    const region = await card("q.treaty_exemption.prompt");
    expect(region).toHaveTextContent(say("questions.note.used_on_return"));
    for (const key of ["questions.can_skip", "questions.optional"] as const) expect(region).not.toHaveTextContent(say(key));
    // The next step says that something is open here.
    expect(screen.queryByText(say("questions.none"))).toBeNull();
    await clean();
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
  const first = ROUTES.questions_answered.questions.find((q) => q.state === "answered");
  const at = () => document.getElementById(`question-${first!.person}.${first!.id}`)!;
  expect(at().closest("details")).not.toBeNull();
  await userEvent.click(within(at()).getByText(say("interview.dont_know")));
  await waitFor(() => expect(at().closest("details")).toBeNull());
  await waitFor(() => expect(at()).toHaveFocus());
});

const only = (over: Partial<ReturnQuestion>) =>
  void (fake.checkup.sheet = { revision: "", elsewhere: [], problems: [], questions: [question({ id: "nonresident_period_wages", control: "money", ...over })] });
/** Longer than the page waits for somebody to go on typing. */
const pause = () => act(() => new Promise((done) => setTimeout(done, 900)));

test("an amount stays as it is typed through a pause, and is written out once the person leaves it", async () => {
  only({});
  await open();
  const field = screen.getByRole<HTMLInputElement>("textbox");
  await userEvent.type(field, "15");
  await pause();
  expect(sent).toMatchObject([{ value: "15.00" }]);
  expect(field).toHaveValue("15");
  expect(screen.getByText(say("interview.save.saved"))).toBeVisible();
  await userEvent.keyboard("000");
  expect(field).toHaveValue("15000");
  await pause();
  expect(sent.slice(1)).toMatchObject([{ value: "15000.00" }]);
  expect(field).toHaveValue("15000");
  // Another window in front takes the focus for a while and is no reason to touch the field.
  act(() => void field.dispatchEvent(new FocusEvent("focusout", { bubbles: true })));
  expect(field).toHaveValue("15000");
  await userEvent.tab();
  expect(field).toHaveValue("15,000.00");
  await pause();
  expect(sent).toHaveLength(2);
});

test("a day is saved once it is whole, and shown as a date where another window has it", async () => {
  const day = question({ id: "job_last_day", person: fake.documents[0]!.id, documents: [fake.documents[0]!.id], control: "date" });
  fake.checkup.sheet = { revision: "", questions: [day], elsewhere: [], problems: [] };
  await open();
  const field = screen.getByLabelText<HTMLInputElement>(/what is your last day in this job/, { selector: "input[type=date]" });
  expect(field.type).toBe("date");
  await userEvent.type(field, "2026-11-20");
  await pause();
  expect(sent).toMatchObject([{ question: "job_last_day", value: "2026-11-20" }]);
  await clean();
  expect(describe((key, params) => say(key, params), "en", { ...day, state: "answered", value: "2026-11-20" }, String)).toBe("Nov 20, 2026");
  expect(toValue(day, "")).toBeNull();
  for (const unfinished of ["half", "0002-11-20", "2026-02-30"]) expect(toValue(day, unfinished)).toBeUndefined();
});

test("an earlier answer that is emptied to be typed again stays where it is, with the focus in it", async () => {
  only({ state: "answered", value: "45000.00", needed: false });
  await open();
  await userEvent.click(screen.getByText(say("questions.before_one")));
  const field = () => screen.getByRole("textbox");
  await userEvent.clear(field());
  await pause();
  expect(sent).toEqual([]);
  expect(screen.queryByText(say("interview.save.saved"))).toBeNull();
  expect(field()).toHaveFocus();
  await userEvent.keyboard("30000");
  await pause();
  expect(sent).toMatchObject([{ state: "answered", value: "30000.00" }]);
  expect(field().closest("details")).not.toBeNull();
  // Emptied and left so, it is taken back and stands with the open questions.
  await userEvent.clear(field());
  await userEvent.tab();
  await waitFor(() => expect(sent.at(-1)).toMatchObject({ state: "clear" }), { timeout: 2000 });
  await waitFor(() => expect(field().closest("details")).toBeNull());
  // The focus was on the next button of the same card, and went along with it.
  await waitFor(() => expect(document.activeElement).toBe(document.getElementById("question-taxpayer.nonresident_period_wages")));
});

test("a card that somebody types in changes lists only when they leave the field", async () => {
  only({ state: "answered", value: "45000.00", needed: false });
  fake.checkup.round = (sheet) => void (sheet.questions[0]!.problem = "facts_contradict");
  await open();
  await userEvent.click(screen.getByText(say("questions.before_one")));
  const field = () => screen.getByRole("textbox");
  await userEvent.clear(field());
  await userEvent.type(field(), "15");
  await pause();
  expect(sent).toHaveLength(1);
  expect(field()).toHaveFocus();
  await userEvent.keyboard("000");
  expect(field()).toHaveValue("15000");
  await userEvent.click(next());
  await waitFor(() => expect(sent.at(-1)).toMatchObject({ value: "15000.00" }));
});

test("a changed answer that brings a question says so on its card, leads there, and the question stands under a heading", async () => {
  for (language of LANGUAGES) {
    fake.checkup.sheet = { revision: "", elsewhere: [], problems: [],
      questions: [question({ id: "worked_outside_us", state: "answered", value: false, needed: false })] };
    fake.checkup.round = (sheet) => {
      if (!sheet.questions.some((q) => q.id === "blind")) sheet.questions.push(question({ id: "blind" }));
    };
    await open();
    await userEvent.click(screen.getByText(say("questions.before_one")));
    const changed = await card("q.worked_outside_us.prompt");
    await userEvent.click(within(changed).getByRole("radio", { name: say("yes") }));
    const added = await card("q.blind.prompt");
    expect(screen.getByRole("heading", { level: 2, name: say("questions.added_one") })).toBeVisible();
    const said = within(changed.parentElement!);
    expect(said.getByText(say("questions.new"))).toBeVisible();
    await userEvent.click(said.getByRole("button", { name: say("q.blind.prompt", { year: 2025 }) }));
    expect(added).toHaveFocus();
    await clean();
    await userEvent.click(within(added).getByRole("radio", { name: say("no") }));
    await waitFor(() => expect(screen.queryByText(say("questions.new"), { selector: "p:not([aria-live])" })).toBeNull());
    cleanup();
    forgetReturnQuestions();
  }
});

test("the help of a question with choices is read out with it", async () => {
  only({ id: "claimed_as_dependent", control: "yes_no" });
  await open();
  const help = say("q.claimed_as_dependent.help");
  expect(within(await card("q.claimed_as_dependent.prompt")).getByRole("radiogroup")).toHaveAccessibleDescription(help);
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

test("the button that leads on saves complete lists itself, and stays for a question they bring", async () => {
  const amounts = question({ id: "itemized_amounts", control: "amounts", options: ["charity", "medical"] });
  fake.checkup.sheet = { revision: "", elsewhere: [], problems: [], questions: [amounts, structuredClone(ROUTES.questions_round.questions[0]!)] };
  fake.checkup.round = (sheet) => {
    if (sent.at(-1)?.question === "other_items" && !sheet.questions.some((q) => q.id === "blind")) sheet.questions.splice(0, 0, question({ id: "blind" }));
  };
  await open();
  await userEvent.type(within(await card("q.itemized_amounts.prompt")).getByLabelText(say("q.itemized_amounts.option.charity")), "300");
  const list = within(await card("q.other_items.prompt"));
  await userEvent.click(list.getByRole("checkbox", { name: say("q.other_items.option.unemployment") }));
  expect(list.getByText(say("questions.list_unsaved"))).toBeVisible();
  expect(sent).toEqual([]);
  await userEvent.click(next());
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent).toMatchObject([
    { question: "itemized_amounts", state: "answered", value: { charity: "300.00" } },
    { question: "other_items", state: "answered", value: ["unemployment"] },
  ]);
  await waitFor(async () => expect(await card("q.blind.prompt")).toHaveFocus());
  expect(screen.queryByText(say("interview.not_saved.title"))).toBeNull();
  expect(window.location.hash).toBe("#/returns/r_1/questions");
  // The second time it leads on, whether that question is answered or not.
  await userEvent.click(next());
  await waitFor(() => expect(window.location.hash).toBe("#/returns/r_1/checkup"));
});

test("only an amount that cannot be read holds the person back; a list with nothing ticked any more does not", async () => {
  const amounts = question({ id: "itemized_amounts", control: "amounts", options: ["charity", "medical"] });
  fake.checkup.sheet = { revision: "", elsewhere: [], problems: [], questions: [amounts, structuredClone(ROUTES.questions_round.questions[0]!)] };
  await open();
  const [charity, medical] = ["charity", "medical"].map((o) => screen.getByLabelText(say(`q.itemized_amounts.option.${o}` as MessageKey)));
  await userEvent.type(charity!, "300");
  await userEvent.type(medical!, "some");
  const tick = screen.getByRole("checkbox", { name: say("q.other_items.option.unemployment") });
  await userEvent.click(tick);
  await userEvent.click(tick);
  await userEvent.click(next());
  const summary = await screen.findByRole("alert");
  await waitFor(() => expect(summary).toHaveFocus());
  expect(within(summary).getAllByRole("listitem")).toHaveLength(1);
  expect(within(summary).getByRole("button")).toHaveTextContent(say("q.itemized_amounts.prompt", { year: 2025 }));
  expect(window.location.hash).toBe("#/returns/r_1/questions");
  await userEvent.clear(medical!);
  await userEvent.type(medical!, "12");
  await userEvent.click(next());
  await waitFor(() => expect(window.location.hash).toBe("#/returns/r_1/checkup"));
  expect(sent.at(-1)).toMatchObject({ question: "itemized_amounts", value: { charity: "300.00", medical: "12.00" } });
});

test("someone who goes on without an unreadable amount finds it again as it was typed", async () => {
  fake.checkup.sheet = { revision: "", elsewhere: [], problems: [], questions: [question({ id: "charity_not_cash", control: "money" })] };
  await open();
  await userEvent.type(screen.getByRole("textbox"), "about ten");
  await userEvent.click(next());
  await screen.findByText(say("interview.not_saved.title"));
  await userEvent.click(screen.getByRole("button", { name: say("interview.go_anyway") }));
  await waitFor(() => expect(window.location.hash).toBe("#/returns/r_1/checkup"));
  act(() => void (window.location.hash = "/returns/r_1/questions"));
  expect(await screen.findByRole("textbox")).toHaveValue("about ten");
});

test("“Did any of these happen”: none of these first, then what is common, the rest folded with a count", async () => {
  // Every item the calculator knows is in exactly one place, so none can go missing and none is asked twice.
  expect(Object.values(ITEM_GROUPS).flat().sort()).toEqual([...codeList.other_items].sort());
  const { common, less } = groupItems([...codeList.other_items, "something_new"]);
  expect([...common, ...less.flatMap(({ items }) => items)].sort()).toEqual([...codeList.other_items, "something_new"].sort());
  expect(common).toContain("something_new");
  for (const list of [common, ...less.map(({ items }) => items)])
    expect(list.filter((item) => item !== "something_new")).toEqual(codeList.other_items.filter((item) => list.includes(item)));

  await open();
  const list = within(await card("q.other_items.prompt"));
  const [first, second] = list.getAllByRole("checkbox");
  expect(first).toHaveAccessibleName(say("q.other_items.none"));
  expect(second).toHaveAccessibleName(say("q.other_items.option.self_employment"));
  const folded = list.getByText(say("items.group.work")).closest("details")!;
  expect(folded.open).toBe(false);
  await userEvent.click(list.getByText(say("items.group.work")));
  await userEvent.click(within(folded).getByRole("checkbox", { name: say("q.other_items.option.inmate_wages") }));
  await userEvent.click(within(folded).getByRole("checkbox", { name: say("q.other_items.option.unreported_tips") }));
  expect(within(folded).getByText(say("items.ticked", { count: 2 }))).toBeVisible();
  await userEvent.click(second!);
  await userEvent.click(list.getByRole("button", { name: say("questions.save_list") }));
  // As the server lists them, wherever they stand on the page.
  await waitFor(() => expect(sent.at(-1)).toMatchObject({ value: ["self_employment", "unreported_tips", "inmate_wages"] }));
  await userEvent.click(first!);
  for (const box of list.getAllByRole("checkbox").slice(1)) expect(box).not.toBeChecked();
  expect(list.queryByText(/ticked/)).toBeNull();
});

test("the page says its size first, and that of a family is larger", async () => {
  const size = (count: number) => new RegExp(`^${say("questions.size", { count })}`);
  for (const [marital, children, count] of [["single", [], 5], ["married", [], 8], ["married", ["Ada Example", "Bo Example"], 14]] as const) {
    fake.write("taxpayer.marital_status", marital);
    fake.write("taxpayer.dependents", children.map((name) => ({ name })));
    await open();
    expect(screen.getByText(size(count))).toBeVisible();
    cleanup();
    forgetReturnQuestions();
  }
});

test("the filing status on the return is named among the options, and not picked", async () => {
  fake.checkup.sheet = structuredClone(ROUTES.questions_filing_status);
  fake.checkup.filed = { ...ROUTES.filed.filed!, filing_status: "married_filing_separately" };
  for (language of LANGUAGES) {
    await open();
    const status = within(await card("q.filing_status.prompt"));
    const options = status.getAllByRole("radio");
    const same = say("questions.same_as_filed", { name: say("q.filing_status.option.married_filing_separately") });
    expect(options.map((radio) => radio.closest("label")!.textContent!.startsWith(same))).toEqual([false, true]);
    for (const radio of options) expect(radio).not.toBeChecked();
    cleanup();
    forgetReturnQuestions();
  }
});

test("in a checkup the First-Year Choice is a question about the return that was sent, not a choice to make", async () => {
  const choice = question({ id: "first_year_choice", needed: false, optional: true });
  fake.checkup.sheet = { revision: "", questions: [choice], elsewhere: [], problems: [] };
  for (language of LANGUAGES) {
    await open();
    const region = await card("q.first_year_choice.prompt.sent");
    expect(region).toHaveTextContent(say("q.first_year_choice.help.sent", { year: 2025, next: 2026 }));
    expect(region).toHaveTextContent(say("q.first_year_choice.why.sent", { year: 2025 }));
    expect(within(region).getAllByRole("radio").map((radio) => radio.closest("label")!.textContent)).toEqual([say("yes"), say("no")]);
    // Nothing here is offered by the law any more, and nothing is there to weigh.
    for (const key of ["questions.optional", "questions.your_choice"] as const) expect(region).not.toHaveTextContent(say(key));
    expect(screen.getByRole("heading", { level: 2, name: say("questions.optional_left") })).toBeVisible();
    await clean();
    cleanup();
    forgetReturnQuestions();
  }
});

test("the treaty question says when it usually applies, for the country and for students and teachers apart", async () => {
  const treaty = (country: string): ReturnQuestion =>
    question({ id: "treaty_exemption", control: "choice", options: ["claim", "do_not_claim"], needed: false, optional: true, treaty: { country, citations: [] } });
  const J1 = [{ status: "J-1", activity: "research_scholar", start: "2024-08-01", end: null }];
  const F1 = [{ status: "F-1", activity: "student", start: "2022-08-01", end: null }];
  for (language of LANGUAGES)
    for (const [country, visas, says] of [
      ["CN", F1, ["CN.student"]], ["KR", F1, ["KR.student"]], ["CA", F1, ["CA.pay"]], ["CN", J1, ["CN.student", "CN.teacher"]],
      ["IN", J1, ["IN.teacher"]], ["KR", J1, ["KR.student", "KR.teacher"]], ["FR", F1, []],
    ] as const) {
      fake.write("taxpayer.visa_periods", visas);
      fake.checkup.sheet = { revision: "", questions: [treaty(country)], elsewhere: [], problems: [] };
      await open();
      const region = await card("q.treaty_exemption.prompt");
      const all = ["CN.student", "KR.student", "CA.pay", "CN.teacher", "IN.teacher", "KR.teacher"];
      expect(all.filter((key) => region.textContent!.includes(say(`treaty_when.${key}` as MessageKey))), `${language} ${country}`).toEqual(says);
      expect(region).toHaveTextContent(say("questions.optional"));
      expect(region).toHaveTextContent(say("q.treaty_exemption.option.claim.hint"));
      cleanup();
      forgetReturnQuestions();
    }
  // A resident shows the claim on other lines than Form 1040-NR has (Pub. 519, chapter 9).
  language = "en";
  fake.conclusion = { status: "resident", return_form: "1040" };
  await open();
  const region = await card("q.treaty_exemption.prompt");
  expect(region).toHaveTextContent(/line 1a of Form 1040, .* Schedule 1, line 8z, as “Exempt income”/);
  expect(region).not.toHaveTextContent(/Schedule OI/);
});

test("a link to a question goes to it, also among those answered before", async () => {
  fake.checkup.sheet = structuredClone(ROUTES.questions_answered);
  const { id, person } = ROUTES.questions_answered.questions[1]!;
  await open(`/returns/r_1/questions/${person}.${id}`);
  const target = document.getElementById(`question-${person}.${id}`)!;
  await waitFor(() => expect(target).toHaveFocus());
  expect(target.closest("details")!.open).toBe(true);
});

test("what belongs to another page links to its question, once, with the years", async () => {
  fake.checkup.sheet = structuredClone(ROUTES.questions_elsewhere);
  await open();
  const links = await screen.findAllByRole("link", { name: say("questions.place.questionnaire") });
  expect(links.map((a) => a.getAttribute("href"))).toEqual([
    "#/returns/r_1/identity/status/taxpayer.visa_periods?back=questions",
    "#/returns/r_1/identity/presence/taxpayer.presence?back=questions",
  ]);
  expect(screen.getByText(/2023, 2024, 2025/)).toBeVisible();
  // The way back stands at the top and in place of the way to the next step. The question is the last on its page, so that
  // one button is right under it.
  await userEvent.click(links[1]!);
  const back = say("way.back", { place: say("checkup.part.questions") });
  await waitFor(() => expect(document.getElementById("question-taxpayer.presence")).toHaveFocus());
  expect(screen.getByRole("link", { name: back })).toHaveAttribute("href", "#/returns/r_1/questions");
  expect(screen.getAllByRole("button", { name: back })).toHaveLength(1);
  expect(screen.queryByRole("link", { name: say("interview.back") })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: back }));
  await waitFor(() => expect(window.location.hash).toBe("#/returns/r_1/questions"));
  // A question with others below it has the way back under itself as well.
  go("/returns/r_1/identity/status/taxpayer.us_status?back=questions");
  const asked = await waitFor(() => {
    const found = document.getElementById("question-taxpayer.us_status")!;
    expect(found).toHaveFocus();
    return found;
  });
  const buttons = screen.getAllByRole("button", { name: back });
  expect(buttons).toHaveLength(2);
  expect(asked.nextElementSibling).toBe(buttons[0]);
});

test("a question opened from another page leads back there, at the top and at the end", async () => {
  fake.checkup.sheet = structuredClone(ROUTES.questions_answered);
  const { id, person } = ROUTES.questions_answered.questions[1]!;
  await open(`/returns/r_1/questions/${person}.${id}?back=results`);
  const back = say("way.back", { place: say("checkup.part.results") });
  await waitFor(() => expect(document.getElementById(`question-${person}.${id}`)).toHaveFocus());
  expect(screen.getByRole("link", { name: back })).toHaveAttribute("href", "#/returns/r_1/checkup");
  await userEvent.click(screen.getByRole("button", { name: back }));
  await waitFor(() => expect(window.location.hash).toBe("#/returns/r_1/checkup"));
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
  expect(other.getByRole("link", { name: say("questions.place.document") })).toHaveAttribute("href", `#/returns/r_1/documents/${paper}?back=questions`);
  expect(other.getByRole("link", { name: say("questions.place.documents") })).toHaveAttribute("href", "#/returns/r_1/documents?back=questions");
  expect(other.getByText(/You answered “I don’t know” to/)).toBeVisible();
  expect(other.getByText(/^Your spouse: /)).toBeVisible();
  // One sentence is about two answers: each link names its own.
  for (const name of ["first_entry", "presence"] as const)
    expect(other.getByRole("link", { name: say("questions.place.named", { question: say(`q.${name}.name`) }) })).toHaveAttribute("href", `#/returns/r_1/identity/presence/taxpayer.${name}?back=questions`);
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
  await userEvent.click(next());
  expect(await screen.findByText(say("interview.not_saved.title"))).toBeVisible();
  expect(window.location.hash).toBe("#/returns/r_1/questions");
  expect(screen.getByRole("textbox")).toBeInvalid();
});

test("a number of shares takes parts of a share and no dollar sign of its own", async () => {
  only({ id: "share_count", control: "number", documents: [] });
  await open();
  await userEvent.type(screen.getByRole("textbox", { name: /How many shares/ }), "1,250.5");
  await pause();
  expect(sent).toMatchObject([{ value: "1250.5" }]);
  const shares = question({ control: "number", state: "answered", value: "0.123456" });
  expect(toValue(shares, toDraft(shares))).toBe("0.123456");
  expect(toValue(shares, "")).toBeNull();
  for (const wrong of ["-3", "12,5", "ten", "0.1234567", "999888777"]) expect(toValue(shares, wrong), wrong).toBeUndefined();
});

const AROUND = { id: "replacement_shares", control: "lots" as const, documents: [], first: "2025-05-04", last: "2025-07-03" };

test("other shares are entered day by day, beside what the papers show", async () => {
  only({ ...AROUND, person: fake.documents[0]!.id, documents: [fake.documents[0]!.id], on_papers: [{ day: "2025-05-20", shares: "40" }] });
  await open();
  expect(screen.getByText(say("lots.on_papers"))).toBeVisible();
  expect(screen.getByText(say("lots.lot", { day: "May 20, 2025", shares: "40" }))).toBeVisible();
  await userEvent.click(screen.getByRole("radio", { name: say("lots.some") }));
  await userEvent.type(screen.getByLabelText(say("lots.day")), "2025-06-10");
  await userEvent.type(screen.getByRole("textbox", { name: say("lots.shares") }), "0");
  expect(screen.getByText(say("lots.zero"))).toBeVisible();
  expect(screen.getByRole("button", { name: say("questions.save_list") })).toBeDisabled();
  await userEvent.type(screen.getByRole("textbox", { name: say("lots.shares") }), "20");
  await userEvent.click(screen.getByRole("button", { name: say("questions.save_list") }));
  await pause();
  expect(sent).toMatchObject([{ value: [{ day: "2025-06-10", shares: "20" }] }]);
  await clean();
});

test("that no other shares came is one click", async () => {
  only(AROUND);
  await open();
  await userEvent.click(screen.getByRole("radio", { name: say("lots.none") }));
  await pause();
  expect(sent).toMatchObject([{ value: [] }]);
});

test("which new shares took over a loss of the year before is asked in words of its own", async () => {
  only({ ...AROUND, id: "taken_last_year", person: fake.documents[0]!.id, documents: [fake.documents[0]!.id], first: "2024-12-11", last: "2025-01-30" });
  await open();
  expect(screen.getByRole("radio", { name: say("lots.none_taken") })).toBeVisible();
  await userEvent.click(screen.getByRole("radio", { name: say("lots.some") }));
  await userEvent.type(screen.getByLabelText(say("lots.day")), "2024-12-31");
  await userEvent.type(screen.getByRole("textbox", { name: say("lots.shares_taken") }), "50");
  await userEvent.click(screen.getByRole("button", { name: say("questions.save_list") }));
  await pause();
  expect(sent).toMatchObject([{ value: [{ day: "2024-12-31", shares: "50" }] }]);
  await clean();
});

test("a day of other shares is one of the 61 days, once, with a number", () => {
  const asked = question(AROUND);
  const rows = (...lots: [string, string][]) => ({ none: false, rows: lots.map(([day, shares]) => ({ day, shares })), done: true });
  expect(toValue(asked, rows(["2025-05-04", "10"], ["2025-07-03", "1,000.5"]))).toEqual([
    { day: "2025-05-04", shares: "10" }, { day: "2025-07-03", shares: "1000.5" }]);
  for (const wrong of [rows(["2025-05-03", "10"]), rows(["2025-07-04", "10"]), rows(["2025-06-01", "0"]), rows(["2025-06-01", ""]), rows(["", "5"]),
    rows(["2025-06-01", "5"], ["2025-06-01", "6"]), rows()]) expect(toValue(asked, wrong)).toBeUndefined();
  const stored = question({ ...AROUND, state: "answered", value: [{ day: "2025-06-10", shares: "20" }] });
  expect(toValue(stored, toDraft(stored))).toEqual(stored.value);
  expect(toDraft(question({ ...AROUND, state: "answered", value: [] }))).toMatchObject({ none: true });
});

const CREDITS = { id: "interest_credits", control: "credits" as const, documents: [], first: "2025-01-01", last: "2025-12-31", currency: "CNY", total: "25050.00" };

test("interest abroad is entered day by day in its own currency, and the sum stands beside that of the entry", async () => {
  only({ ...CREDITS, person: fake.documents[0]!.id, documents: [fake.documents[0]!.id] });
  await open();
  const amount = () => screen.getAllByRole("textbox", { name: say("credits.amount", { currency: "CNY" }) });
  expect(screen.getByRole("region", { name: new RegExp("on which days of 2025") })).not.toHaveTextContent("$");
  await userEvent.type(screen.getByLabelText(say("credits.day")), "2025-06-18");
  await userEvent.type(amount()[0]!, "12,450");
  expect(screen.getByText(say("credits.sum", { sum: "12,450.00", total: "25,050.00", currency: "CNY" }))).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: say("lots.add") }));
  await userEvent.type(screen.getAllByLabelText(say("credits.day"))[1]!, "2025-12-18");
  await userEvent.type(amount()[1]!, "12600");
  expect(screen.getByText(say("credits.sum_same", { sum: "25,050.00", total: "25,050.00", currency: "CNY" }))).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: say("questions.save_list") }));
  await pause();
  expect(sent).toMatchObject([{ value: [{ day: "2025-06-18", amount: "12450.00" }, { day: "2025-12-18", amount: "12600.00" }] }]);
  await clean();
});

test("a day of interest is in the year and has an amount above 0", () => {
  const asked = question(CREDITS);
  const rows = (day: string, amount: string) => ({ rows: [{ day, amount }], done: true });
  // Two credits can come on one day.
  expect(toValue(asked, { rows: [{ day: "2025-06-18", amount: "5" }, { day: "2025-06-18", amount: "5" }], done: true })).toHaveLength(2);
  for (const [day, amount] of [["2024-12-31", "5"], ["2026-01-01", "5"], ["", "5"], ["2025-06-18", ""], ["2025-06-18", "0"], ["2025-06-18", "-5"], ["2025-06-18", "12,5"]])
    expect(toValue(asked, rows(day!, amount!)), `${day} ${amount}`).toBeUndefined();
  const stored = question({ ...CREDITS, state: "answered", value: [{ day: "2025-06-18", amount: "25050.00" }] });
  expect(toValue(stored, toDraft(stored))).toEqual(stored.value);
});

test("0 where it is not possible is refused in words", async () => {
  only({ id: "share_split", control: "number", documents: [] });
  await open();
  const answer = fake.checkup.handle.bind(fake.checkup);
  fake.checkup.handle = (method, rest, body) =>
    rest === "/return-answers" ? { status: 422, body: { error: { code: "invalid_request", params: { fields: ["body.value"] } } } } : answer(method, rest, body);
  await userEvent.type(screen.getByRole("textbox"), "0");
  await pause();
  expect(await screen.findByText(say("q.share_split.refused"))).toBeVisible();
});

test("values are read back as they were sent", () => {
  const amounts = question({ control: "amounts", options: ["a", "b"], state: "answered", value: { a: "10.00" } });
  expect(toValue(amounts, toDraft(amounts))).toEqual({ a: "10.00" });
  expect(toValue(amounts, { typed: { a: "1", b: "" }, done: false })).toBeUndefined();
  expect(toValue(amounts, { typed: { a: "", b: "" }, done: true })).toEqual({});
  const none = question({ control: "items", options: ["a"], state: "answered", value: [] });
  expect(toValue(none, toDraft(none))).toEqual([]);
  // Ticked and unticked again is no answer, and not "none of these".
  expect(toValue(none, { picked: [], none: false, done: true })).toBeNull();
  expect(toValue(question({ control: "money" }), "-5")).toBeUndefined();
  expect(toValue(question({ control: "money" }), "")).toBeNull();
});

test("the questions about a grown son show with the limit that the server sends", async () => {
  fake.checkup.sheet = structuredClone(ROUTES.questions_family);
  await open();
  const cards = screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent);
  expect(cards.filter((text) => text?.includes("less than $5,200"))).toHaveLength(2);
  await clean();
});

test("two sales of one broker have two names, as long as it takes to tell them apart", () => {
  const sale = (id: string, what: string, came: string, gone: string, price: string) => ({
    id, kind: "1099-B", payer: "Example Broker", owner: "taxpayer" as const, boxes: { "1a": what, "1b": came, "1c": gone, "1d": price } });
  const en = (key: MessageKey, params?: Params) => translate("en", key, params);
  const zh = (key: MessageKey, params?: Params) => translate("zh", key, params);
  const a = sale("a", "100 sh Example Corp", "03/14/2025", "06/03/2025", "12000.00");
  const named = (t: typeof en, locale: string, ...documents: ReturnType<typeof sale>[]) => {
    const { paper } = makeWords(t as never, locale, { id: "r_1", year: 2025, documents });
    return documents.map((d) => paper(d.id));
  };
  expect(named(en, "en", a)).toEqual(["1099-B from Example Broker"]);
  expect(named(en, "en", a, sale("b", "50 sh Example Corp", "02/14/2025", "06/03/2025", "6000.00"))).toEqual([
    "1099-B from Example Broker (100 sh Example Corp, sold Jun 3, 2025)", "1099-B from Example Broker (50 sh Example Corp, sold Jun 3, 2025)"]);
  const twins = named(en, "en", a, sale("b", "100 sh Example Corp", "02/14/2025", "06/03/2025", "12000.00"));
  expect(twins[0]).toMatch(/received Mar 14, 2025/);
  expect(new Set(twins).size).toBe(2);
  expect(named(zh, "zh-CN", a, sale("b", "50 sh Example Corp", "02/14/2025", "06/03/2025", "6000.00"))[0]).toMatch(/^1099-B（Example Broker：100 sh Example Corp、2025年6月3日 卖出）$/);
  // The other pages get the same from the server.
  const { paper } = makeWords(en as never, "en", { id: "r_1", year: 2025, documents: ["b", "c"].map((id, i) => ({ id, kind: "1099-B", payer: "", owner: "taxpayer",
    sale: { what: "Example Corp", came: null, gone: `2025-06-0${i + 1}`, price: "10.00" } })) });
  expect(paper("c")).toBe("1099-B (Example Corp, sold Jun 2, 2025)");
});

test("every question the calculator can ask has complete words for each kind of person", () => {
  const ids = codeList.questions.filter((q) => q.stored).map((q) => q.id);
  for (const lang of LANGUAGES) {
    const t = (key: MessageKey, params?: Params) => translate(lang, key, params);
    const words = makeWords(t as never, lang, { id: "r_1", year: 2025, documents: [{ id: "d_1", kind: "W-2", payer: "Example LLC", owner: "taxpayer" }, { id: "d_2", kind: "W-2", payer: "Sample Inc", owner: "taxpayer" }] });
    for (const id of ids)
      for (const person of ["taxpayer", "spouse", "dependent_1", "d_1"]) {
        const { prompt, say: part } = sayQuestion(t as never, words, question({ id, person, year: 2025, documents: ["d_1", "d_2"], amount: "5200.00", first: "2025-05-04", last: "2025-07-03",
          companies: ["Example Air", "Example Airlines"] }));
        for (const text of [prompt, part("help"), part("why")]) expect(text ?? "", `${lang} ${id} ${person}`).not.toMatch(/\{\w+\}/);
        expect(prompt).not.toBe(t("q.other.prompt", { id }));
      }
  }
  expect(ids.length).toBeGreaterThan(10);
});
