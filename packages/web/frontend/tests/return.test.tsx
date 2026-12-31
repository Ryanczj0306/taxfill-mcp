import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { translate } from "../src/i18n";
import { en } from "../src/i18n/en";
import { EXCEPTIONS } from "../src/components/interview/presence-editor";
import { zh } from "../src/i18n/zh";
import type { DocumentList, JointChoice, ReturnRow } from "../src/lib/api";
import { percentAYear } from "../src/lib/days";
import { checklist, type Expected } from "../src/lib/paper";
import { openSession } from "../src/lib/session";
import backend from "./backend.fixture.json";
import { ROUTES } from "./fake-filed";
import { FakeReturn, studentReturn } from "./fake-return";

let fake: FakeReturn;
let rows: ReturnRow[];
let language: "en" | "zh";
/** Whether a filed return of 2025 can be compared. */
let checkup: boolean;
let sent: { method: string; path: string; body: { state?: string; value?: unknown } }[];

beforeEach(() => {
  fake = new FakeReturn();
  rows = [{ id: "r_1", year: 2025, return_id: "checkup-1", kind: "checkup", stage: "empty", exported: null, outdated: false, documents: 0, updated: null }];
  language = "en";
  checkup = false;
  sent = [];
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const body = init.body ? JSON.parse(init.body as string) : undefined;
    if (init.method !== "GET") sent.push({ method: init.method!, path, body });
    const plain: Record<string, unknown> = {
      "/api/app": { version: "0.1.0", workspace: "~/w", years: [{ year: 2025, status: "filing", checkup }] },
      "/api/settings": { language },
      "/api/returns": rows,
      "/api/document-kinds": backend.document_kinds,
    };
    if (path in plain) return new Response(JSON.stringify(plain[path]));
    const reply = fake.handle(init.method!, path.replace("/api/returns/r_1", ""), body) ?? { status: 404, body: { error: { code: "not_found" } } };
    return new Response(reply.status === 204 ? null : JSON.stringify(reply.body), { status: reply.status });
  });
});

const open = async (path: string) => {
  window.history.replaceState(null, "", `/#${path}`);
  render(<App opening={openSession()} />);
  await screen.findByRole("heading", { level: 1 });
};
const go = (path: string) => act(() => void (window.location.hash = path));
const heading = (name: string | RegExp) => screen.findByRole("heading", { level: 1, name });
const card = (prompt: string) => screen.findByRole("region", { name: prompt });

test("the overview names one next step, which moves on with the work", async () => {
  await open("/returns/r_1");
  const action = async (name: string) => expect((await screen.findAllByRole("link", { name }))[0]).toBeVisible();
  await action(en["return.next.identity.action"]);
  expect(screen.getByText(en["return.identity.todo"])).toBeVisible();
  expect(screen.getByText("TaxFill has no figures for 2025 in this version. No amount on this page is a result.")).toBeVisible();

  fake.write("taxpayer.us_status", "citizen");
  go("/returns");
  await heading(en["returns.title"]);
  go("/returns/r_1");
  await screen.findByText("Next up: Household. Everything you answered so far is saved.");
  expect(screen.getByText(en["conclusion.resident.title"])).toBeVisible();

  fake.write("taxpayer.marital_status", "married");
  for (const { id, person } of backend.questions) fake.answers.set(`${person}.${id}`, fake.answers.get(`${person}.${id}`) ?? { state: "unknown", value: null });
  go("/returns");
  await heading(en["returns.title"]);
  go("/returns/r_1");
  await action(en["return.next.documents.action"]);

  fake.handle("POST", "/documents", { kind: "W-2", owner: "taxpayer", payer: "Example LLC", boxes: { "1": "1.00" } });
  go("/returns");
  await heading(en["returns.title"]);
  go("/returns/r_1");
  await action(en["return.next.look.action"]);
});

test("Identity and Documents in the menu open the only return, or ask which", async () => {
  await open("/identity");
  await heading(en["step.status"]);
  const menu = within(screen.getAllByRole("navigation", { name: en["nav.label"] })[0]!);
  expect(menu.getByRole("link", { name: en["nav.documents"] })).toHaveAttribute("href", "#/returns/r_1/documents");
  expect(menu.getByRole("link", { name: en["nav.identity"] })).toHaveAttribute("aria-current", "true");
  rows = [...rows, { ...rows[0]!, id: "r_2", year: 2024 }];
  go("/documents");
  await heading(en["pick.documents.title"]);
  expect(screen.getByRole("link", { name: /2024 checkup/ })).toHaveAttribute("href", "#/returns/r_2/documents");
  rows = [];
  go("/identity");
  await screen.findByText(en["pick.none.title"]);
});

test("while something is missing the panel names it, links to it, and shows no form", async () => {
  await open("/returns/r_1/identity/status");
  const panel = await screen.findByRole("complementary", { name: en["conclusion.so_far"] });
  expect(panel).toHaveTextContent(en["conclusion.undetermined.title"]);
  await userEvent.click(within(await card(en["q.us_status.prompt"])).getByRole("radio", { name: /Neither/ }));
  await waitFor(() => expect(panel).toHaveTextContent(en["q.visa_periods.name"]));
  expect(panel).not.toHaveTextContent(/1040/);
  await userEvent.click(within(panel).getByRole("link", { name: en["q.first_entry.name"] }));
  await heading(en["step.presence"]);
  await waitFor(async () => expect(await card(en["q.first_entry.prompt"])).toHaveFocus());
});

test("I don't know is kept, and can be taken back", async () => {
  await open("/returns/r_1/identity/status");
  const question = await card(en["q.us_status.prompt"]);
  await userEvent.click(within(question).getByRole("button", { name: en["interview.dont_know"] }));
  await within(question).findByText(en["interview.unknown_saved"]);
  await waitFor(() => expect(question).toHaveFocus());
  expect(sent.at(-1)!.body.state).toBe("unknown");
  await userEvent.click(within(question).getByRole("button", { name: en["interview.answer_now"] }));
  await within(question).findByRole("radio", { name: /Neither/ });
  await waitFor(() => expect(question).toHaveFocus());
  expect(sent.at(-1)!.body.state).toBe("clear");
});

test("choosing that there were trips leaves the focus on the choice", async () => {
  fake = studentReturn();
  fake.write("taxpayer.presence", { trips: [], no_trips: true, day_counts: {} });
  await open("/returns/r_1/identity/presence");
  const days = within(await card(en["q.presence.prompt"].replace("{year}", "2025")));
  const left = days.getByRole("radio", { name: new RegExp(`^${en["presence.left"]}`) });
  await userEvent.click(left);
  expect(await days.findByLabelText(en["presence.left_on"])).toBeVisible();
  expect(left).toHaveFocus();
});

test("removing a row leaves the focus where its editor puts it", async () => {
  fake = studentReturn();
  await open("/returns/r_1/identity/status");
  const question = await card(en["q.visa_periods.prompt"]);
  await userEvent.click(within(question).getAllByRole("button", { name: /^Remove/ })[0]!);
  await act(async () => new Promise((done) => setTimeout(done, 20)));
  expect(question).toContainElement(document.activeElement as HTMLElement);
  expect(document.activeElement).not.toBe(question);
});

test("going on with half a visa period says so first, and keeps it", async () => {
  fake.write("taxpayer.us_status", "neither");
  await open("/returns/r_1/identity/status");
  const visas = await card(en["q.visa_periods.prompt"]);
  await userEvent.click(within(visas).getByRole("button", { name: en["visa.path.f1_h1b"] }));
  expect(within(visas).getAllByRole("group", { name: /^Period/ })).toHaveLength(3);
  expect(within(visas).getByText(en["visa.h1b_start"])).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: /^Next/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent(en["interview.not_saved.title"]);
  expect(within(visas).getAllByText(en["row.problem.date"]).length).toBeGreaterThan(2);
  expect(sent).toEqual([]);
  await userEvent.click(screen.getByRole("button", { name: en["interview.go_anyway"] }));
  await heading(en["step.presence"]);
  go("/returns/r_1/identity/status");
  expect(within(await card(en["q.visa_periods.prompt"])).getAllByRole("group", { name: /^Period/ })).toHaveLength(3);
});

test("a gap between periods is pointed out where it is", async () => {
  fake = studentReturn();
  await open("/returns/r_1/identity/status");
  const visas = await card(en["q.visa_periods.prompt"]);
  expect(within(visas).getByRole("note")).toHaveTextContent(/Jun 1, 2025 to Jun 30, 2025 is not covered/);
});

test("the days per year come from the server, with a place for one's own count", async () => {
  fake = studentReturn();
  await open("/returns/r_1/identity/presence");
  const days = await card(en["q.presence.prompt"]);
  expect(days).toHaveTextContent("344 days");
  expect(days).toHaveTextContent(en["presence.source.stated"]);
  await userEvent.type(within(days).getByLabelText("Or your own count for 2025"), "340");
  await waitFor(() => expect(days).toHaveTextContent("340 days"));
  expect(within(days).getByRole("link", { name: /I-94/ })).toHaveAttribute("href", "https://i94.cbp.dhs.gov/home");
  expect(days).not.toHaveTextContent(/[{}]|exception/);
});

test("days the count does not know about are named from the start, all that there are", async () => {
  expect([...EXCEPTIONS].sort()).toEqual([...backend.presence_exceptions].sort());
  fake = studentReturn();
  await open("/returns/r_1/identity/presence");
  const days = await card(en["q.presence.prompt"]);
  await userEvent.click(within(days).getByText(en["presence.not_counted"]));
  for (const name of EXCEPTIONS) expect(within(days).getByText(en[`code.exception.${name}`])).toBeVisible();
});

test.each(["en", "zh"] as const)("someone who was here all year does not read “0 days”, in %s", async (lang) => {
  language = lang;
  const words = lang === "en" ? en : zh;
  const say = (key: "none" | "part" | "third" | "sixth", params: Record<string, string | number>) =>
    words[`conclusion.count.${key}`].replace(/\{(\w+)\}/g, (_, name: string) => String(params[name]));
  fake = studentReturn();
  // F-1 all through 2025; in 2024 the student's time began on September 28, after 271 days as a visitor; nothing before.
  // 271 / 3 = 90 1/3.
  fake.conclusion = { facts: { year: 2025, counted: 0, days: 365, counted_last: 271, days_last: 366, counted_before_last: 0, days_before_last: 0, weighted_days: "90 1/3" } };
  await open("/returns/r_1/identity/result");
  const [first, second, third] = within((await screen.findByText(words["conclusion.count.title"])).parentElement!).getAllByRole("listitem");
  expect(first).toHaveTextContent(say("none", { year: 2025, days: 365 }));
  expect(second).toHaveTextContent(say("part", { row: say("third", { year: 2024, days: 271 }), days: 366 }));
  expect(third).toHaveTextContent(say("sixth", { year: 2023, days: 0 }));
});

test("once married is said, the way to the spouse's visa stands right there", async () => {
  fake = studentReturn();
  await open("/returns/r_1/identity/household");
  const next = { name: en["q.marital_status.spouse_next"] };
  await userEvent.click(within(await card(en["q.marital_status.prompt"].replace("{year}", "2025"))).getByRole("radio", { name: /^Not married/ }));
  await waitFor(() => expect(sent.at(-1)?.body.value).toBe("unmarried"));
  expect(screen.queryByRole("link", next)).toBeNull();
  await userEvent.click(within(await card(en["q.marital_status.prompt"].replace("{year}", "2025"))).getByRole("radio", { name: /^Married/ }));
  expect(await screen.findByRole("link", next)).toHaveAttribute("href", "#/returns/r_1/identity/status/spouse.us_status");
});

test("the W-2 is the first paper to look for, whoever it is", () => {
  const list = (required: DocumentList["required"], kinds: string[] = []) =>
    checklist({ documents: kinds.map((kind) => ({ ...studentReturn().documents[0]!, kind })), required, replaced: [], not_covered: [] }).map((r) => `${r.kind} ${r.status}`);
  const student = (["passport_id_page", "I-94", "W-2", "1098-T"] as const).map((kind) => ({ kind, status: "missing" as const }));
  expect(list(student)).toEqual(["W-2 missing", "passport_id_page missing", "I-94 missing", "1098-T missing"]);
  expect(list([])).toEqual(["W-2 missing"]);
  // A school reports a scholarship, and pay that a treaty exempts, on a form of its own.
  const papers = (expected: Expected) => checklist({ documents: [], required: student, replaced: [], not_covered: [] }, expected).map((r) => r.kind);
  expect(papers({ student: true })).toEqual(["W-2", "1042-S", "passport_id_page", "I-94", "1098-T"]);
  expect(papers({ student: true, idle: true })).toEqual(["1042-S", "passport_id_page", "I-94", "1098-T"]);
  expect(list([{ kind: "1095-A", status: "not_applicable" }], ["W-2"])).toEqual(["W-2 have"]);
});

/** Two residents at the end of the year, one of them only since July. */
const joint: JointChoice = {
  state: "open", reasons: [], earlier: false, made: false, statement_open: false, extend_by: "2026-04-15", family_alone: [],
  options: [{ section: "h", first_year_choices: [], names: ["taxpayer"], met: true, day: null }],
};
const dual = {
  status: "dual_status", return_form: "dual_status", definitive: true, supported: false,
  reason_codes: ["dual_status_year", "first_year_choice_waits", "a_new_reason"],
  facts: { year: 2025, residency_starting_date: "2025-07-01" },
  limits: { tax_year: 2025, within: false, outside: ["documents", "a_new_limit"], inputs_open: 0 },
  joint,
};

test("a split year, its limits and the choices are explained, and nothing is chosen", async () => {
  fake = studentReturn();
  fake.conclusion = dual;
  await open("/returns/r_1/identity/result");
  const main = await screen.findByRole("main");
  await heading(en["step.result"]);
  for (const text of [
    "2025 splits into two parts", "Tax residency would start on Jul 1, 2025", en["limits.documents"], en["limits.other"],
    en["joint.title"], en["joint.means.liable"], en["joint.means.h"].replace("{year}", "2025"), en["choice.first_year_choice.title"], en["choice.yours"], "depends on the days in 2026",
    "Code: a_new_reason",
  ]) expect(main).toHaveTextContent(text);
  expect(within(main).queryAllByRole("radio")).toEqual([]);
  expect(within(main).queryAllByRole("checkbox")).toEqual([]);
});

test("the spouse's own conclusion and what it lacks are shown apart", async () => {
  fake = studentReturn();
  fake.conclusion = { spouse: { ...dual, status: "undetermined", return_form: "undetermined", definitive: false,
    reason_codes: ["us_status_missing"], missing: [{ question: "us_status", person: "spouse" }], citations: [], limits: null } };
  await open("/returns/r_1/identity/result");
  expect(await screen.findByText(en["conclusion.spouse.undetermined"])).toBeVisible();
  expect(screen.getByRole("link", { name: "Your spouse: Citizenship or visa status" })).toHaveAttribute(
    "href", "#/returns/r_1/identity/status/spouse.us_status");
});

test("a new W-2: whose it is, unclear amounts and refused text are said before and after saving", async () => {
  fake.write("taxpayer.marital_status", "married");
  await open("/returns/r_1/documents/new/W-2");
  await heading("New W-2");
  const box = (n: string) => screen.getByRole("textbox", { name: new RegExp(`^Box ${n} `) });
  await userEvent.type(box("1"), "6800,00");
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(en["doc.owner"]);
  expect(alert).toHaveTextContent("Box 1 Wages, tips, other compensation");
  expect(box("1")).toHaveAccessibleDescription(expect.stringContaining(en["doc.bad_money"]));
  expect(sent).toEqual([]);
  await userEvent.click(screen.getByRole("radio", { name: en["doc.owner.spouse"] }));
  await userEvent.clear(box("1"));
  await userEvent.type(box("1"), "$ 68,000");
  await userEvent.type(box("14"), "999-88-6789");
  await userEvent.type(box("20"), "999-88-4321");
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  await waitFor(() => expect(screen.getAllByText(en["code.looks_like_tax_id"])).toHaveLength(2));
  expect(box("1")).toHaveValue("68,000.00");
  await userEvent.clear(box("14"));
  await userEvent.clear(box("20"));
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  await heading("Edit W-2");
  expect(sent.at(-1)!.body).toMatchObject({ kind: "W-2", owner: "spouse", boxes: { "1": "68000.00" } });
  expect(await screen.findByText(en["doc.box_missing"])).toBeVisible(); // box 2
});

test("the days of a pay stub are picked as days, and one of another year is pointed out", async () => {
  fake.handle("POST", "/documents", { kind: "paystub", owner: "taxpayer", payer: "Example LLC", boxes: { pay_date: "2024-12-27" } });
  fake.documents[0]!.checks = [{ code: "year_unusual", boxes: ["pay_date"], params: {} } as never];
  await open(`/returns/r_1/documents/${fake.documents[0]!.id}`);
  const day = await screen.findByLabelText(new RegExp(`^${en["paystub.pay_date"]}`));
  expect(day).toHaveAttribute("type", "date");
  expect(day).toHaveValue("2024-12-27");
  expect(screen.getByText(en["doc.other_year"])).toBeVisible();
  fireEvent.change(day, { target: { value: "2025-12-27" } });
  expect(screen.queryByText(en["doc.other_year"])).toBeNull();
});

test("interest from a bank abroad is typed in its own currency, with a country outside the US", async () => {
  await open("/returns/r_1/documents/new/Foreign%20bank%20interest");
  await screen.findByRole("button", { name: en["doc.save"] });
  const form = window.document.querySelector("form")!;
  expect(form).not.toHaveTextContent("$ ");
  await userEvent.type(screen.getByRole("textbox", { name: en["doc.payer.Foreign bank interest"] }), "Example Bank");
  const country = screen.getByRole("combobox", { name: /Country or region/ });
  await userEvent.click(country);
  expect(screen.getAllByRole("option").length).toBeGreaterThan(200);
  for (const name of ["United States", "Puerto Rico"]) expect(screen.queryByRole("option", { name })).toBeNull();
  await userEvent.type(country, "chin{Enter}");
  await userEvent.type(screen.getByRole("combobox", { name: /Currency/ }), "cny{Enter}");
  // 100,000 yuan are 14,027 dollars of interest, but 14,290 dollars of a balance.
  const interest = screen.getByRole("textbox", { name: /Interest credited/ });
  await userEvent.type(interest, "100000");
  await userEvent.type(screen.getByRole("textbox", { name: /Highest balance/ }), "100,000");
  expect(interest).toHaveAccessibleDescription(/14,027/);
  expect(form).toHaveTextContent(translate("en", "doc.in_dollars", { amount: "$14,290" }));
  expect(form).toHaveTextContent(translate("en", "doc.limit_in_currency", { currency: "CNY", single: "349,900", joint: "699,800" }));
  await userEvent.clear(interest);
  await userEvent.type(interest, "271.45");
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]!.body).toMatchObject({ kind: "Foreign bank interest", payer: "Example Bank", boxes: { country: "CN", currency: "CNY", interest: "271.45" } });
  await waitFor(() => expect(screen.getByRole("combobox", { name: /Country or region/ })).toHaveValue("China"));
});

test("beside the interest of a long deposit stands what it pays a year, so the interest of one year is seen to be too little", async () => {
  await open("/returns/r_1/documents/new/Foreign%20bank%20deposit");
  await screen.findByRole("button", { name: en["doc.save"] });
  const interest = screen.getByRole("textbox", { name: /Interest paid at the end/ });
  await userEvent.type(screen.getByRole("textbox", { name: /Amount paid in/ }), "60,000");
  await userEvent.type(interest, "1560");
  expect(interest).not.toHaveAccessibleDescription(/% a year/);
  for (const [name, day] of [["First day", "2022-06-18"], ["Last day", "2025-06-18"]] as const)
    fireEvent.change(screen.getByLabelText(new RegExp(`^${name}`)), { target: { value: day } });
  // (61,560 / 60,000) ^ (1/3) = 1.00859, and with the interest of all three years (64,680 / 60,000) ^ (1/3) = 1.02535.
  expect(interest).toHaveAccessibleDescription(/0\.86% a year/);
  await userEvent.clear(interest);
  await userEvent.type(interest, "4680");
  expect(interest).toHaveAccessibleDescription(/2\.54% a year/);
  expect(percentAYear(100, 5, "2024-02-29", "2025-03-01")).toBe("5.00"); // a leap day has its anniversary on March 1
  expect(percentAYear(100, 5, "2025-06-18", "2025-06-18")).toBeUndefined();
});

test("the row about statements of accounts abroad leads to an entry, and is settled with one", async () => {
  const kind = "foreign account statement";
  const handle = fake.handle.bind(fake);
  fake.handle = (method, rest, body) => {
    const reply = handle(method, rest, body);
    return reply && method === "GET" && rest === "/documents" ? { ...reply, body: { ...(reply.body as DocumentList), required: [{ kind, status: "missing" }] } } : reply;
  };
  await open("/returns/r_1/documents");
  const name = en["doc.enter_label"].replace("{kind}", en["kindname.Foreign bank interest"]);
  expect(await screen.findByRole("link", { name })).toHaveAttribute("href", expect.stringContaining("/documents/new/Foreign%20bank%20interest"));
  const entry = { ...studentReturn().documents[0]!, kind: "Foreign bank interest" };
  const rows = checklist({ documents: [entry], required: [{ kind, status: "missing" }], replaced: [], not_covered: [] });
  expect(rows).toContainEqual({ kind, status: "have" });
});

test("a pay stub that the W-2 has taken the place of says so in the list", async () => {
  fake.handle("POST", "/documents", { kind: "paystub", owner: "taxpayer", payer: "Example LLC", boxes: { pay_date: "2025-11-28" } });
  const handle = fake.handle.bind(fake);
  fake.handle = (method, rest, body) => {
    const reply = handle(method, rest, body);
    if (method === "GET" && rest === "/documents") {
      const list = reply!.body as { documents: { id: string }[]; replaced: string[] };
      return { status: 200, body: { ...list, replaced: list.documents.slice(0, 1).map((d) => d.id) } };
    }
    return reply;
  };
  await open("/returns/r_1/documents");
  expect(await screen.findByText(en["doc.replaced"])).toBeVisible();
});

test("a check stands beside its box until the box changes; a conflict keeps what is typed", async () => {
  fake = studentReturn();
  const [w2] = fake.documents;
  await open(`/returns/r_1/documents/${w2!.id}`);
  const box = await screen.findByRole("textbox", { name: /^Box 4 / });
  expect(box).toHaveAccessibleDescription(expect.stringContaining("would be $4,216. Here it is $6,800."));
  expect(screen.getByRole("textbox", { name: "Box 12a Code/amount: amount" })).toHaveValue("5,000.00");
  await userEvent.clear(box);
  await userEvent.type(box, "4216");
  expect(box).not.toHaveAccessibleDescription(expect.stringContaining("$4,216"));
  fake.documents = [{ ...w2!, revision: "someone-else", payer: "Other LLC" }];
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  await screen.findByText(en["doc.conflict.title"]);
  expect(box).toHaveValue("4,216.00");
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  await screen.findByText(en["doc.saved.none"]);
  expect(fake.documents[0]!.boxes["4"]).toBe("4216.00");
});

test("a price per share is no amount of money: it keeps its decimals and gets no dollar sign", async () => {
  await open("/returns/r_1/documents/new/3922");
  const price = await screen.findByRole("textbox", { name: /^Box 5 Exercise price paid per share/ });
  expect(price.closest("div")).not.toHaveTextContent("$");
  await userEvent.type(price, "18.5404");
  await userEvent.type(screen.getByRole("textbox", { name: /^Box 6 No\. of shares transferred/ }), "5.3937");
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  await waitFor(() => expect(sent.at(-1)!.body).toMatchObject({ kind: "3922", boxes: { "5": "18.5404", "6": "5.3937" } }));
  expect(await screen.findByRole("textbox", { name: /^Box 6 / })).toHaveValue("5.3937");
});

test("the paper's words stand beside the Chinese ones", async () => {
  language = "zh";
  await open("/returns/r_1/documents/new/1099-INT");
  const box = await screen.findByRole("textbox", { name: /^第 1 格 利息收入/ });
  expect(box).toHaveAccessibleName(expect.stringContaining("Interest income"));
  go("/returns/r_1/documents/new");
  await heading(zh["doc.pick.title"]);
  expect(screen.getByRole("link", { name: /工资单/ })).toHaveAttribute("href", "#/returns/r_1/documents/new/paystub");
});

test("while an answer is being changed no page shows a form, and its step is open", async () => {
  fake = studentReturn();
  for (const { id, person } of backend.questions)
    if (!fake.answers.has(`${person}.${id}`)) fake.answers.set(`${person}.${id}`, { state: "unknown", value: null });
  await open("/returns/r_1/identity/presence");
  const days = await card(en["q.presence.prompt"]);
  const panel = screen.getByRole("complementary", { name: en["conclusion.so_far"] });
  expect(panel).toHaveTextContent(en["conclusion.nonresident.title"]);
  await userEvent.click(within(days).getByRole("button", { name: en["presence.add_trip"] }));
  expect(panel).toHaveTextContent(en["conclusion.undetermined.title"]);
  expect(panel).not.toHaveTextContent(/1040/);
  expect(within(panel).getByRole("link", { name: en["q.presence.name"] })).toBeVisible();
  const step = () => within(screen.getByRole("navigation", { name: en["interview.steps"] })).getAllByRole("link", { name: /Days in the US/ })[0]!;
  expect(step()).toHaveTextContent(en["step.state.started"]);
  go("/returns/r_1/identity/result");
  await heading(en["step.result"]);
  const main = screen.getByRole("main");
  expect(main).toHaveTextContent(en["conclusion.undetermined.title"]);
  expect(main).not.toHaveTextContent(/1040|exempt|183/);
  expect(within(main).getAllByRole("link", { name: en["step.presence"] }).length).toBeGreaterThan(1); // the path, and the open steps
  go("/returns/r_1");
  await heading("2025 checkup");
  expect(await screen.findByRole("heading", { name: en["return.next.finish.title"] })).toBeVisible();
  expect(screen.getByRole("main")).not.toHaveTextContent(/1040/);
});

test("the First-Year Choice leads to the next year's days, which can be entered", async () => {
  fake = studentReturn();
  fake.later = 355;
  fake.conclusion = {
    reason_codes: ["substantial_presence_not_met", "first_year_choice_waits"], facts: { year: 2025, next_year_met: true },
  };
  await open("/returns/r_1/identity/result");
  expect(await screen.findByText(/already pass that year/)).toBeVisible();
  await userEvent.click(screen.getByRole("link", { name: "See or enter the days in 2026" }));
  const days = await card(en["q.presence.prompt"]);
  expect(days).toHaveTextContent("2026355 days");
  expect(days).toHaveTextContent("Only the First-Year Choice for 2025");
  // A link to a question moves the focus to its card a moment after the page is there.
  await waitFor(() => expect(days).toHaveFocus());
  await userEvent.type(within(days).getByLabelText("Or your own count for 2026"), "365");
  await waitFor(() => expect(sent.at(-1)?.body.value).toMatchObject({ day_counts: { 2026: 365 } }));
});

test("a checkup whose Form 1040-NR was sent does not offer the First-Year Choice any more", async () => {
  fake = studentReturn();
  fake.later = 355;
  fake.conclusion = dual;
  checkup = true;
  const main = () => screen.getByRole("main");
  const closed = en["choice.first_year_choice.closed"].replace(/\{year\}/g, "2025");
  // The choice is made on Form 1040: that return can have made it.
  const sent = (form: "1040" | "1040-NR") => fake.checkup.change({ filed: { ...structuredClone(ROUTES.filed.filed!), form } });
  sent("1040");
  await open("/returns/r_1/identity/result");
  expect(await screen.findByText(en["choice.first_year_choice.title"])).toBeVisible();
  expect(main()).not.toHaveTextContent(closed);
  sent("1040-NR");
  go("/returns");
  await heading(en["returns.title"]);
  go("/returns/r_1/identity/result");
  expect(await screen.findByText(closed)).toBeVisible();
  expect(screen.queryByText(en["choice.first_year_choice.title"])).toBeNull();
  expect(screen.queryByRole("link", { name: "See or enter the days in 2026" })).toBeNull();
  // What the two could choose together is another matter.
  expect(main()).toHaveTextContent(en["joint.title"]);
});

test("a page done for oneself is left for what it asks about the spouse, further down", async () => {
  fake = studentReturn();
  fake.write("spouse.us_status", "neither");
  await open("/returns/r_1/identity/status");
  // One's own days are in, the spouse's are not.
  await userEvent.click(await screen.findByRole("button", { name: /^Next: Days in the US/ }));
  await heading(en["step.presence"]);
  expect(window.location.hash).toBe("#/returns/r_1/identity/presence/spouse.first_entry");
  await waitFor(() => expect(document.activeElement).toHaveAttribute("id", expect.stringContaining("spouse")));
});

test("a document that is not saved says so on its form and in the list, until it is saved or discarded", async () => {
  fake = studentReturn();
  const id = fake.documents[0]!.id;
  await open(`/returns/r_1/documents/${id}`);
  const box = () => screen.findByRole("textbox", { name: /^Box 1 / });
  expect(screen.queryByText(en["doc.unsaved"])).toBeNull();
  await userEvent.clear(await box());
  await userEvent.type(await box(), "99999");
  expect(screen.getByText(en["doc.unsaved"])).toBeVisible();
  await userEvent.click(screen.getByRole("link", { name: en["doc.back_to_list"] }));
  expect(await screen.findByText(en["doc.changes_unsaved"])).toBeVisible();
  go(`/returns/r_1/documents/${id}`);
  expect(await screen.findByText(en["doc.restored"])).toBeVisible();
  expect(await box()).toHaveValue("99,999.00");
  await userEvent.click(screen.getAllByRole("button", { name: en["doc.discard"] })[0]!);
  expect(await box()).toHaveValue("68,000.00");
  expect(screen.queryByText(en["doc.unsaved"])).toBeNull();

  go("/returns/r_1/documents/new/1099-INT");
  await heading("New 1099-INT");
  await userEvent.type(await box(), "12");
  expect(screen.getByText(en["doc.more_boxes"])).toBeVisible();
  go("/returns/r_1/documents");
  expect(await screen.findByText("1099-INT, not saved yet")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Discard the unsaved 1099-INT" }));
  expect(screen.queryByText("1099-INT, not saved yet")).toBeNull();
  expect(sent).toEqual([]);

  // Once saved, a new document leaves nothing behind in the form for the next one.
  go("/returns/r_1/documents/new/1099-INT");
  await heading("New 1099-INT");
  await userEvent.type(await box(), "12");
  await userEvent.click(screen.getByRole("radio", { name: en["doc.owner.taxpayer"] }));
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  await heading("Edit 1099-INT");
  expect(screen.queryByText(en["doc.unsaved"])).toBeNull();
  go("/returns/r_1/documents/new/1099-INT");
  await heading("New 1099-INT");
  expect(await box()).toHaveValue("");
});

test("a paper with more boxes than this page says so, and a void one is not to be used", async () => {
  fake = studentReturn();
  // What the engine says of the kind decides, not a list of names on the page.
  const more = backend.document_kinds.filter((kind) => kind.more_boxes).map((kind) => kind.kind);
  expect(more).toEqual(expect.arrayContaining(["1099-B", "1099-DIV", "1099-G", "1099-INT", "1099-MISC"]));
  await open("/returns/r_1/documents/new/1099-B");
  await heading("New 1099-B");
  expect(screen.getByText(en["doc.more_boxes"])).toBeVisible();
  go("/returns/r_1/documents/new/1095-A");
  await heading("New 1095-A");
  expect(screen.queryByText(en["doc.more_boxes"])).toBeNull();
  expect(screen.getByRole("checkbox", { name: /VOID/ })).toHaveAccessibleDescription(en["box.1095-A.void.hint"]);
  expect(screen.getByRole("checkbox", { name: /CORRECTED/ })).toHaveAccessibleDescription(en["box.1095-A.corrected.hint"]);
  // A nonresident's form has the same title and another box 6.
  go("/returns/r_1/documents/new/SSA-1099");
  await heading("New SSA-1099");
  expect(screen.getByRole("textbox", { name: /^Box 6 / })).toHaveAccessibleDescription(en["box.SSA-1099.6.hint"]);
  // The boxes around it ask for the code and the amount, this one for the amount only.
  go("/returns/r_1/documents/new/K-1");
  await heading("New K-1");
  expect(screen.getByRole("textbox", { name: /^Box 14 / })).toHaveAccessibleDescription(en["box.K-1.14.hint"]);
});

test("what is typed while a document is being saved stays, and is not called saved", async () => {
  fake = studentReturn();
  const answer = globalThis.fetch;
  let go_on: () => void;
  let wait: Promise<void>;
  const slowly = () => void (wait = new Promise((done) => (go_on = done)));
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    if (init.method !== "GET") await wait;
    return answer(path, init);
  });
  const box = (n: number) => screen.findByRole("textbox", { name: new RegExp(`^Box ${n} `) });
  const save = () => userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  const bar = () => document.querySelector("[data-save-bar]")!;
  const saves = () => sent.map(({ method, path, body }) => [method, path.split("/").at(-1), (body as unknown as { boxes: object }).boxes]);

  // A new one moves to its own address meanwhile. The field stays the same one, with the focus in it.
  await open("/returns/r_1/documents/new/1099-INT");
  await userEvent.type(await box(1), "12");
  await userEvent.click(screen.getByRole("radio", { name: en["doc.owner.taxpayer"] }));
  slowly();
  await save();
  const field = await box(4);
  await userEvent.type(field, "3");
  go_on!();
  await heading("Edit 1099-INT");
  await waitFor(() => expect(window.location.hash).toBe(`#/returns/r_1/documents/${fake.documents.at(-1)!.id}`));
  await userEvent.type(field, "4");
  expect(await box(4)).toBe(field);
  expect(field).toHaveFocus();
  expect(field).toHaveValue("34");
  expect(bar()).toHaveTextContent(en["doc.unsaved"]);
  expect(bar()).not.toHaveTextContent(en["doc.saved"]);
  slowly();
  await save();
  await userEvent.type(await box(3), "5");
  go_on!();
  await waitFor(() => expect(fake.documents.at(-1)!.boxes).toEqual({ "1": "12.00", "4": "34.00" }));
  await waitFor(() => expect(screen.getByRole("button", { name: en["doc.save"] })).toBeEnabled());
  expect(await box(3)).toHaveValue("5");
  expect(screen.queryByRole("alert")).toBeNull();
  await save();
  await screen.findByText(en["doc.saved"]);
  const { id } = fake.documents.at(-1)!;
  expect(saves()).toEqual([
    ["POST", "documents", { "1": "12.00" }], ["PUT", id, { "1": "12.00", "4": "34.00" }], ["PUT", id, { "1": "12.00", "3": "5.00", "4": "34.00" }],
  ]);
  // The next new one begins empty.
  go("/returns/r_1/documents/new/1099-INT");
  await heading("New 1099-INT");
  expect(await box(1)).toHaveValue("");
});

test("whoever goes on once a document is saved or deleted is not called back when the list has been read", async () => {
  fake = studentReturn();
  const answer = globalThis.fetch;
  let read: () => void = () => undefined;
  // After a change the list is read again, and that answer takes its time.
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const reply = await answer(path, init);
    if (sent.length > 0 && init.method === "GET" && path.endsWith("/documents")) await new Promise<void>((done) => (read = done));
    return reply;
  });
  const isRead = () => act(async () => {
    read();
    await new Promise((done) => setTimeout(done, 20));
  });

  await open("/returns/r_1/documents/new/1099-INT");
  await userEvent.type(await screen.findByRole("textbox", { name: /^Box 1 / }), "12");
  await userEvent.click(screen.getByRole("radio", { name: en["doc.owner.taxpayer"] }));
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  await userEvent.click(await screen.findByRole("link", { name: en["doc.add_another"] }));
  await heading(en["doc.pick.title"]);
  await isRead();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(en["doc.pick.title"]);

  go(`/returns/r_1/documents/${fake.documents.at(-1)!.id}`);
  await heading("Edit 1099-INT");
  await userEvent.click(screen.getByRole("button", { name: en["returns.delete"] }));
  await userEvent.click(screen.getByRole("button", { name: en["doc.delete.confirm"] }));
  await heading(en["nav.documents"]);
  await userEvent.click(screen.getByRole("link", { name: en["doc.add"] }));
  await heading(en["doc.pick.title"]);
  await isRead();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(en["doc.pick.title"]);
  go("/returns/r_1/documents");
  await heading(en["nav.documents"]);
  expect(screen.queryByText("1099-INT")).toBeNull();
});

test("whose document it is stands in nobody's way once it is not asked any more", async () => {
  fake = studentReturn();
  fake.write("taxpayer.marital_status", "married");
  await open("/returns/r_1/documents/new/W-2");
  await userEvent.type(await screen.findByRole("textbox", { name: /^Box 1 / }), "68000");
  const save = () => userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  await save();
  expect(await screen.findByText(en["doc.owner_missing"])).toBeVisible();
  expect(sent).toEqual([]);
  fake.write("taxpayer.marital_status", "unmarried");
  go("/returns/r_1");
  await heading("2025 checkup");
  go("/returns/r_1/documents/new/W-2");
  await screen.findByText(en["doc.restored"]);
  expect(screen.queryByText(en["doc.owner"])).toBeNull();
  await save();
  await heading("Edit W-2");
  expect(sent).toMatchObject([{ method: "POST", body: { owner: "taxpayer", boxes: { "1": "68000.00" } } }]);
});

test("the W-2 says that a second state line does not go into a second W-2", async () => {
  await open("/returns/r_1/documents/new/W-2");
  expect(await screen.findByRole("textbox", { name: /^Box 15 / })).toHaveAccessibleDescription(en["box.W-2.15_state.hint"]);
});

test("two versions of one answer or document are shown side by side", async () => {
  fake = studentReturn();
  await open("/returns/r_1/identity/household");
  const name = await card(en["q.name.prompt"]);
  fake.write("taxpayer.name", "Ming B. Li");
  await userEvent.type(within(name).getByRole("textbox"), "Ming A. Li");
  expect(await within(name).findByText("The other version: Ming B. Li")).toBeVisible();
  const [w2] = fake.documents;
  go(`/returns/r_1/documents/${w2!.id}`);
  const box = await screen.findByRole("textbox", { name: /^Box 2 / });
  await userEvent.clear(box);
  await userEvent.type(box, "7000");
  fake.documents = [{ ...w2!, revision: "someone-else", payer: "Other LLC" }];
  await userEvent.click(screen.getByRole("button", { name: en["doc.save"] }));
  const alert = await screen.findByRole("alert");
  expect(within(alert).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
    "Employer (box c): Other LLC", "Box 2 Federal income tax withheld: 6,800.00",
  ]);
});

test("a suggested date leaves the focus in its row", async () => {
  fake.write("taxpayer.marital_status", "unmarried");
  await open("/returns/r_1/identity/states");
  const lived = await screen.findByRole("region", { name: en["states.lived"] });
  await userEvent.click(within(lived).getByRole("button", { name: en["states.add"] }));
  await userEvent.click(within(lived).getByRole("button", { name: "Use all of 2025" }));
  await waitFor(() => expect(within(lived).getByLabelText(en["states.from"])).toHaveFocus());
  expect(within(lived).getByRole("button", { name: "Remove Place 1 where you lived" })).toBeVisible();
});

test("the longest name of an earlier form is also written out below its list", async () => {
  await open("/returns/r_1/identity/earlier");
  const list = await screen.findByLabelText("For tax year 2024");
  const name = en["q.filed_forms.option.1040_with_6013_election"];
  await userEvent.selectOptions(list, name);
  expect(list).toHaveAccessibleDescription(name);
  await userEvent.selectOptions(list, en["q.filed_forms.option.1040"]);
  expect(list).not.toHaveAccessibleDescription();
});

test("an old answer about a dependent that was split in two is asked again, and the choice is written out below its list", async () => {
  fake.write("taxpayer.dependents", [{ name: "Ana Example", us_status: null }, { name: "Leo Example", us_status: null }]);
  const real = fake.interview.bind(fake);
  fake.interview = () => {
    const now = real();
    now.questions.find((q) => q.id === "dependents")!.notes = [{ code: "us_status_split", params: { row: 1 } }];
    return now;
  };
  await open("/returns/r_1/identity/household");
  const [ana, leo] = await screen.findAllByLabelText(en["dependents.us_status"]);
  expect(ana).not.toHaveAccessibleDescription(new RegExp(en["code.us_status_split"]));
  expect(leo).toHaveAccessibleDescription(new RegExp(en["code.us_status_split"]));
  const name = en["dependents.us_status.us"];
  await userEvent.selectOptions(leo!, name);
  expect(leo).toHaveAccessibleDescription(new RegExp(`^Chosen: ${name}`));
  expect(leo).not.toHaveAccessibleDescription(new RegExp(en["code.us_status_split"]));
});

test("a question can come in other words, in a year that is still running", async () => {
  const real = fake.interview.bind(fake);
  fake.interview = () => {
    const now = real();
    now.conclusion.facts.year_running = true;
    return now;
  };
  await open("/returns/r_1/identity/household");
  expect(await card("What do you expect your marital status to be on December 31, 2025?")).toBeVisible();
});
