import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import type { ReturnRow } from "../src/lib/api";
import { openSession } from "../src/lib/session";
import backend from "./backend.fixture.json";
import { FakeReturn, studentReturn } from "./fake-return";

let fake: FakeReturn;
let rows: ReturnRow[];
let language: "en" | "zh";
let sent: { method: string; path: string; body: { state?: string; value?: unknown } }[];

beforeEach(() => {
  fake = new FakeReturn();
  rows = [{ id: "r_1", year: 2025, return_id: "checkup-1", kind: "checkup", stage: "empty", documents: 0, updated: null }];
  language = "en";
  sent = [];
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const body = init.body ? JSON.parse(init.body as string) : undefined;
    if (init.method !== "GET") sent.push({ method: init.method!, path, body });
    const plain: Record<string, unknown> = {
      "/api/app": { version: "0.1.0", workspace: "~/w", years: [{ year: 2025, status: "filing" }] },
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
  expect(screen.getByText(en["return.calculation.body"])).toBeVisible();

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

const dual = {
  status: "dual_status", return_form: "dual_status", definitive: true, supported: false,
  reason_codes: ["dual_status_year", "first_year_choice_waits", "election_6013h_possible", "a_new_reason"],
  facts: { year: 2025, residency_starting_date: "2025-07-01" },
  limits: { tax_year: 2025, within: false, outside: ["documents", "a_new_limit"], inputs_open: 0 },
};

test("a split year, its limits and the choices are explained, and nothing is chosen", async () => {
  fake = studentReturn();
  fake.conclusion = dual;
  await open("/returns/r_1/identity/result");
  const main = await screen.findByRole("main");
  await heading(en["step.result"]);
  for (const text of [
    "2025 splits into two parts", "Tax residency would start on Jul 1, 2025", en["limits.documents"], en["limits.other"],
    en["choice.section_6013.title"], en["choice.first_year_choice.title"], en["choice.yours"], "depends on the days in 2026",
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

test("a document that is not saved says so on its form and in the list, until it is saved or discarded", async () => {
  fake = studentReturn();
  const id = fake.documents[0]!.id;
  await open(`/returns/r_1/documents/${id}`);
  const box = () => screen.findByRole("textbox", { name: /^Box 1 / });
  expect(screen.queryByText(en["doc.unsaved"])).toBeNull();
  await userEvent.clear(await box());
  await userEvent.type(await box(), "99999");
  expect(screen.getByText(en["doc.unsaved"])).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: en["doc.back_to_list"] }));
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

test("a question can come in other words: code W on an entered W-2, a year that is still running", async () => {
  const asked = { step: "documents", control: "text", state: "open", value: null, needed: true, options: ["none"], person: "taxpayer" };
  const real = fake.interview.bind(fake);
  fake.interview = () => {
    const now = real();
    now.conclusion.facts.year_running = true;
    return { ...now, questions: [...now.questions, { ...asked, id: "hsa_coverage", variant: "code_w" } as (typeof now.questions)[number]] };
  };
  await open("/returns/r_1/identity/documents");
  const hsa = await card(en["q.hsa_coverage.prompt.code_w"]);
  expect(within(hsa).getByRole("checkbox", { name: "No such plan in 2025" })).toBeVisible();
  go("/returns/r_1/identity/household");
  expect(await card("What do you expect your marital status to be on December 31, 2025?")).toBeVisible();
});
