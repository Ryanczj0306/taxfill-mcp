import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { makeWords } from "../src/components/checkup/words";
import { translate, type MessageKey, type Params } from "../src/i18n";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import type { JointChoiceView, JointWay, Language, ReturnKind, ReturnQuestions } from "../src/lib/api";
import { formatDate } from "../src/lib/format";
import { forgetReturnQuestions, isUndecided } from "../src/lib/return-questions";
import { openSession } from "../src/lib/session";
import CHECKUPS from "./checkup-routes.fixture.json";
import { studentReturn, type FakeReturn } from "./fake-return";

const LANGUAGES: Language[] = ["en", "zh"];
const [OPEN, WAITS, CLOSED, SENT] = [
  CHECKUPS.joint_choice_open, CHECKUPS.joint_choice_waits, CHECKUPS.joint_choice_not_open, CHECKUPS.joint_choice_sent,
] as unknown as JointChoiceView[] as [JointChoiceView, JointChoiceView, JointChoiceView, JointChoiceView];
const CARDS = CHECKUPS.questions_joint_choice as unknown as ReturnQuestions;
let language: Language;
let fake: FakeReturn;
let kind: ReturnKind;
let view: JointChoiceView;
let asked: string[];
let sent: { question: string; person: string; state: string }[];
const say = (key: MessageKey, params: Params = { year: 2025, next: 2026 }) => translate(language, key, params);

beforeEach(() => {
  forgetReturnQuestions();
  fake = studentReturn();
  language = "en";
  kind = "new";
  asked = [];
  sent = [];
  show(OPEN);
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const body = init.body ? JSON.parse(init.body as string) : undefined;
    if (init.method === "PUT") sent.push(body);
    const rest = path.replace("/api/returns/r_1", "");
    asked.push(rest);
    const plain: Record<string, unknown> = {
      "/api/app": { version: "0", workspace: "~/w", years: [{ year: 2025, status: "filing", checkup: true, goal: "file" }] },
      "/api/settings": { language },
      "/api/returns": [{ id: "r_1", year: 2025, return_id: "default", kind, stage: "empty", exported: null, outdated: false, documents: 1, updated: null }],
    };
    if (path in plain) return new Response(JSON.stringify(plain[path]));
    if (rest === "/joint-choice") return new Response(JSON.stringify(view));
    const reply = fake.handle(init.method!, rest, body) ?? { status: 404, body: { error: { code: "not_found", params: {} } } };
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  });
});
const show = (next: JointChoiceView) => {
  view = structuredClone(next);
  fake.conclusion = { joint: view.joint };
};
const open = async (at: string, title: MessageKey) => {
  window.history.replaceState(null, "", `/#/returns/r_1${at}`);
  render(<App opening={openSession()} />);
  await screen.findByRole("heading", { level: 1, name: say(title) });
};
const main = () => screen.getByRole("main");
const RAW = /\{\w+\}|\b[a-z]+_[a-z_]+\b|undefined|\bnull\b|NaN|\[object/;
const clean = async () => {
  expect(main().textContent).not.toMatch(RAW);
  const { violations } = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
};
const MEANS = ["income", "liable", "treaty", "statement", "final"] as const;

test.each(LANGUAGES)("in %s, the figures of both ways stand beside each other under what the choice means", async (lang) => {
  language = lang;
  await open("/calculation", "nav.calculation");
  const section = await screen.findByRole("region", { name: say("joint.title") });
  for (const what of MEANS) expect(section).toHaveTextContent(say(`joint.means.${what}`));
  expect(section).toHaveTextContent(say("joint.means.g"));
  expect(section).not.toHaveTextContent(say("joint.means.h"));
  const table = within(section).getByRole("table");
  expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(
    [say("joint.row"), say("joint.way.joint_by_choice"), say("joint.way.without_choice")]);
  const row = (name: MessageKey) => within(within(table).getByRole("row", { name: new RegExp(`^${say(name)}`) })).getAllByRole("cell").map((cell) => cell.textContent);
  expect(row("joint.row.total_tax")).toEqual(["$3,906", "$6,415"]);
  expect(row("joint.row.back")).toEqual([say("joint.refund", { amount: "$2,894" }), say("joint.refund", { amount: "$385" })]);
  expect(section).toHaveTextContent(say("joint.returns.no_income"));
  expect(section).toHaveTextContent(say("joint.undecided"));
  expect(within(section).getByRole("link", { name: say("joint.answer") })).toHaveAttribute("href", expect.stringContaining("/questions/taxpayer.joint_choice"));
  expect(within(section).queryAllByRole("radio")).toEqual([]);
  await clean();
});

test.each(LANGUAGES)("in %s, a couple who has to wait reads until when, and what Form 4868 takes", async (lang) => {
  language = lang;
  show(WAITS);
  await open("/calculation", "nav.calculation");
  const section = await screen.findByRole("region", { name: say("joint.title") });
  for (const key of ["joint.wait.extension", "joint.means.g", "joint.means.h", "joint.first.both", "joint.extension.title"] as const) expect(section).toHaveTextContent(say(key));
  expect(section).toHaveTextContent(say("joint.wait.day", { day: formatDate("2026-06-02", lang) }));
  expect(section).toHaveTextContent("$3,080");
  expect(section).toHaveTextContent(say("joint.wait.not_before"));
  await clean();
  cleanup();
  // Once the return is due, Form 4868 gives nothing any more.
  show({ ...WAITS, joint: { ...WAITS.joint!, extend_by: null }, extension: null });
  await open("/calculation", "nav.calculation");
  const later = await screen.findByRole("region", { name: say("joint.title") });
  expect(later).toHaveTextContent(say("joint.wait.not_before"));
  expect(later).not.toHaveTextContent("Form 4868");
});

test.each(LANGUAGES)("in %s, while nobody knows of the statement that is all the section asks", async (lang) => {
  language = lang;
  show({ ...SENT, joint: { ...SENT.joint!, statement_open: true }, ways: [], question: null });
  await open("/calculation", "nav.calculation");
  const section = await screen.findByRole("region", { name: say("joint.title") });
  expect(section).toHaveTextContent(say("joint.statement_open"));
  expect(within(section).getByRole("link")).toHaveAttribute("href", expect.stringContaining("/filed/history"));
  for (const key of ["joint.open", "joint.undecided", "joint.answers", "joint.compare", "joint.means"] as const) expect(section).not.toHaveTextContent(say(key));
  await clean();
});

test.each(LANGUAGES)("in %s, waiting without a day or without Form 4868 has words of its own", (lang) => {
  language = lang;
  const words = makeWords((key, params) => translate(lang, key, params), lang, { id: "r_1", year: 2025, documents: [] });
  const said = (day: string | null, by: string | null) => words.say("problem", { code: "first_year_choice_waits", params: { day, by } });
  for (const day of ["2026-06-02", null]) {
    expect(said(day, "2026-04-15")).toMatch(lang === "en" ? /Form 4868.*Pay the tax/ : /Form 4868.*付清/);
    expect(said(day, null)).not.toContain("4868");
    expect(said(day, null).includes(formatDate("2026-06-02", lang))).toBe(day !== null);
  }
});

test("a couple to whom the choice is not open reads why, and no figures are compared", async () => {
  show(CLOSED);
  await open("/calculation", "nav.calculation");
  const section = await screen.findByRole("region", { name: say("joint.not_open.title") });
  expect(section).toHaveTextContent(say("joint.reason.nobody_a_resident"));
  expect(within(section).queryByRole("table")).toBeNull();
  await clean();
});

test.each(["not_open", "in_force"] as const)("after the last day for a joint return the page says that the time is over (%s)", async (state) => {
  show({ ...CLOSED, joint: { ...CLOSED.joint!, state, reasons: ["too_late_after_separate"] } });
  await open("/calculation", "nav.calculation");
  const section = await screen.findByRole("region", { name: say(`joint.${state}.title`) });
  expect(section).toHaveTextContent(say("joint.reason.too_late_after_separate"));
  expect(within(section).queryByRole("table")).toBeNull();
});

test("a way without figures says what is missing for it", async () => {
  view.ways[0] = { ...view.ways[0]!, amounts: null, back: null, returns: [], problems: [
    { code: "question_open", kind: "missing", params: { question: "foreign_pay", person: "spouse" } }] };
  await open("/calculation", "nav.calculation");
  const section = await screen.findByRole("region", { name: say("joint.title") });
  expect(section).toHaveTextContent(say("joint.no_figure"));
  expect(section).toHaveTextContent(say("joint.missing", { way: say("joint.way.joint_by_choice") }));
  expect(within(section).getByRole("link", { name: /Pay for work abroad/ })).toHaveAttribute("href", expect.stringContaining("/questions/spouse.foreign_pay"));
  await clean();
});

test.each(LANGUAGES)("in %s, after a return was sent, what is left stands under each way", async (lang) => {
  language = lang;
  show(SENT);
  await open("/calculation", "nav.calculation");
  const section = await screen.findByRole("region", { name: say("joint.title") });
  const row = within(section).getByRole("row", { name: new RegExp(`^${say("joint.row.still")}`) });
  expect(within(row).getAllByRole("cell").map((cell) => cell.textContent)).toEqual([say("joint.refund", { amount: "$2,509" }), say("joint.even")]);
  await clean();
});

test.each(LANGUAGES)("in %s, a choice that was made with the return is neither offered nor asked for again", async (lang) => {
  language = lang;
  const [together, apart] = SENT.ways as [JointWay, JointWay];
  const note = { code: "joint_return_can_be_changed_until", params: { date: "2026-04-15", extended: null } };
  show({ ...SENT, joint: { ...SENT.joint!, made: true }, ways: [together, { ...apart, notes: [note] }] });
  await open("/calculation", "nav.calculation");
  const section = await screen.findByRole("region", { name: say("joint.title") });
  expect(section).toHaveTextContent(say("joint.made"));
  expect(section).not.toHaveTextContent(say("joint.undecided"));
  expect(within(section).queryByText(say("joint.answers"))).toBeNull();
  expect(section).not.toHaveTextContent(say("joint.open"));
  expect(section).not.toHaveTextContent(say("joint.means.statement"));
  expect(section).toHaveTextContent(say("joint.means.final"));
  expect(section).toHaveTextContent(say("note.joint_return_can_be_changed_until.date", { date: formatDate("2026-04-15", lang) }));
  await clean();
  cleanup();
  // Once it can no longer be changed, the way without the choice is gone, and nothing is left to compare.
  show({ ...SENT, joint: { ...SENT.joint!, made: true }, ways: [together] });
  await open("/calculation", "nav.calculation");
  const alone = await screen.findByRole("region", { name: say("joint.title") });
  expect(alone).toHaveTextContent(say("joint.made"));
  expect(within(alone).queryByRole("table")).toBeNull();
  expect(alone).not.toHaveTextContent(say("joint.way.without_choice"));
});

test("a doubt about the days of a family is said", async () => {
  show({ ...OPEN, joint: { ...OPEN.joint!, family_alone: ["spouse"] } });
  await open("/calculation", "nav.calculation");
  expect(await screen.findByRole("region", { name: say("joint.title") })).toHaveTextContent(say("joint.family_alone.spouse"));
});

test("nobody else is asked about it or loads it", async () => {
  fake.conclusion = {};
  await open("/calculation", "nav.calculation");
  await waitFor(() => expect(asked).toContain("/calculation"));
  await screen.findByRole("heading", { name: say("calc.steps.title") });
  expect(asked).not.toContain("/joint-choice");
});

test.each(LANGUAGES)("in %s, both are asked with nothing picked, below what it means", async (lang) => {
  language = lang;
  fake.checkup.sheet = structuredClone(CARDS);
  await open("/questions", "checkup.part.questions");
  expect(await screen.findByRole("heading", { name: say("joint.title") })).toBeVisible();
  for (const what of MEANS) expect(main()).toHaveTextContent(say(`joint.means.${what}`));
  for (const prompt of ["q.joint_choice.prompt", "q.joint_choice.prompt.spouse"] as const) {
    const card = screen.getByRole("region", { name: say(prompt) });
    expect(within(card).getAllByRole("radio")).toHaveLength(2);
    expect(within(card).queryByRole("radio", { checked: true })).toBeNull();
    expect(card).toHaveTextContent(say("questions.your_choice"));
  }
  await clean();
  await userEvent.click(within(screen.getByRole("region", { name: say("q.joint_choice.prompt.spouse") })).getByRole("button", { name: say("interview.dont_know") }));
  await waitFor(() => expect(sent.at(-1)).toMatchObject({ question: "joint_choice", person: "spouse", state: "unknown" }));
  expect(await screen.findByText(say("q.joint_choice.unknown"))).toBeVisible();
});

test("the overview says that the choice is open until one says no or both have decided", async () => {
  const sheet = (mine: string | null, theirs: string | null) => {
    const found = structuredClone(CARDS);
    for (const q of found.questions.filter(({ id }) => id === "joint_choice")) {
      q.value = q.person === "spouse" ? theirs : mine;
      q.state = q.value === null ? "open" : "answered";
    }
    return found;
  };
  expect([[null, null], ["choose", null], ["choose", "choose"], [null, "do_not_choose"]].map(([a, b]) => isUndecided(sheet(a!, b!)))).toEqual([true, true, false, false]);
  fake.checkup.sheet = structuredClone(CARDS);
  window.history.replaceState(null, "", "/#/returns/r_1");
  render(<App opening={openSession()} />);
  expect(await screen.findByText(say("return.joint.open"))).toBeVisible();
  cleanup();
  forgetReturnQuestions();
  fake.checkup.sheet = sheet("choose", "choose");
  render(<App opening={openSession()} />);
  expect(await screen.findByText(say("return.joint.chosen"))).toBeVisible();
  expect(screen.queryByText(say("return.joint.open"))).toBeNull();
  cleanup();
});

test("what a code leaves open has a sentence of its own", () => {
  for (language of LANGUAGES) {
    const words = makeWords((key, params) => translate(language, key, params), language, { id: "r_1", year: 2025, documents: [] });
    const said = (code: string, params: Record<string, unknown>) => words.say("note", { code, params });
    expect(said("joint_return_not_before", { day: null })).toBe(say("note.joint_return_not_before.open"));
    expect(said("joint_return_not_before", { day: "2026-06-02" })).toContain(formatDate("2026-06-02", language));
    const early = (day: string | null) => words.say("problem", { code: "first_year_choice_waits", params: { day } });
    expect(early(null)).toBe(say("problem.first_year_choice_waits.open"));
    expect(early("2026-06-02")).toContain(formatDate("2026-06-02", language));
    const until = (extended: string | null) => said("joint_return_can_be_changed_until", { date: "2026-04-15", extended });
    expect(until("2026-10-15")).toContain(formatDate("2026-10-15", language));
    expect(until(null)).toBe(say("note.joint_return_can_be_changed_until.date", { date: formatDate("2026-04-15", language) }));
    expect(said("joint_return_not_open", { reasons: [] })).toBe(say("note.joint_return_not_open.declined"));
    expect(said("joint_return_not_open", { reasons: ["choice_used"] })).toContain(say("joint.reason.choice_used"));
  }
});

test("no text about the choice recommends a way or calls one better", () => {
  const about = /^joint\.|joint_choice|joint_return|^return\.joint|section_6013|by_choice/;
  for (const catalog of [en, zh] as Record<string, string>[])
    for (const [key, text] of Object.entries(catalog).filter(([key]) => about.test(key)))
      expect(text, key).not.toMatch(/recommend|\bshould\b|\bbetter|\bbest\b|worth|建议|最好|应该选|推荐|更划算|更好|省税|省钱/i);
});
