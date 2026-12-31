import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { translate, type MessageKey, type Params } from "../src/i18n";
import type { FiledInput, FilingHistory, Language, Preview, ReturnRow } from "../src/lib/api";
import {
  daysAfter, DRAFT, draftFrom, EMPTY_PAYMENT, filedDrafts, historyDraft, historyDrafts, inOrder, lineNumber, replaced, saveBlank, ticksOf,
  toHistory, toInput, withPreview, type HistoryDraft,
} from "../src/lib/filed";
import { formatDate } from "../src/lib/format";
import { openSession } from "../src/lib/session";
import backend from "./backend.fixture.json";
import { FakeFiled, refuse, ROUTES } from "./fake-filed";
import { studentReturn, type FakeReturn } from "./fake-return";

const LANGUAGES: Language[] = ["en", "zh"];
let language: Language;
const say = (key: MessageKey, params?: Params) => translate(language, key, params);
let fake: FakeReturn;
let filed: FakeFiled;
let rows: ReturnRow[];
let sent: { method: string; path: string; body: Record<string, unknown> }[];
let blanks: { status: number; body?: unknown }[];
/** Paths that give no answer until the page gives up. */
let slow: string[];

beforeEach(() => {
  slow = [];
  fake = studentReturn();
  filed = fake.checkup;
  rows = [{ id: "r_1", year: 2025, return_id: "checkup-1", kind: "checkup", stage: "empty", exported: null, outdated: false, documents: 1, updated: null }];
  language = "en";
  sent = [];
  blanks = [];
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const body = typeof init.body === "string" ? JSON.parse(init.body) : init.body;
    if (init.method !== "GET") sent.push({ method: init.method!, path, body });
    if (slow.some((end) => path.endsWith(end)))
      return new Promise((_, reject) => init.signal!.addEventListener("abort", () => reject(new DOMException("", "AbortError"))));
    const plain: Record<string, unknown> = {
      "/api/app": { version: "0", workspace: "~/w", years: [{ year: 2026, status: "planning_only", checkup: false }, { year: 2025, status: "filing", checkup: true }] },
      "/api/settings": { language },
      "/api/returns": rows,
      "/api/document-kinds": backend.document_kinds,
    };
    if (path in plain) return new Response(JSON.stringify(plain[path]));
    const reply =
      path === "/api/blanks"
        ? (blanks.shift() ?? { status: 204 })
        : (fake.handle(init.method!, path.replace("/api/returns/r_1", ""), body) ?? { status: 404, body: { error: { code: "not_found", params: {} } } });
    return new Response(reply.status === 204 ? null : JSON.stringify(reply.body), { status: reply.status });
  });
});

const open = async (path: string) => {
  window.history.replaceState(null, "", `/#${path}`);
  render(<App opening={openSession()} />);
  await screen.findByRole("heading", { level: 1 });
};
const go = (path: string) => act(() => void (window.location.hash = path));
const heading = (key: MessageKey) => screen.findByRole("heading", { level: 1, name: say(key) });
const line = (name: string, form = "f1040") => document.getElementById(`line-${form}-${name}`) as HTMLInputElement;
const button = (key: MessageKey, params?: Params) => screen.getByRole("button", { name: say(key, params) });
const lastPut = () => sent.filter((s) => s.method === "PUT").at(-1)!;
const RAW = /\{\w+\}|\b[a-z]+_[a-z_]+\b|undefined|\bnull\b|NaN|\[object/;
const VERDICT = /\b(correct|correctly|right|ready to file)\b|正确|可以提交/i;
/** The structure of the page; colours need a browser and are looked at in e2e. */
const clean = async () => {
  const main = document.querySelector("main")!.cloneNode(true) as HTMLElement;
  // What a form itself prints is not said by the page: "the amounts in the far right column".
  for (const printed of main.querySelectorAll("[lang=en]")) printed.remove();
  const text = main.textContent!;
  expect(text).not.toMatch(RAW);
  expect(text).not.toMatch(VERDICT);
  const { violations } = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
};
const pdf = new File(["%PDF-1.7"], "return.pdf", { type: "application/pdf" });
const choose = async (file = pdf) => {
  fireEvent.change(await screen.findByTestId("pdf"), { target: { files: [file] } });
};
const startTyping = async () => {
  await open("/returns/r_1/filed/lines");
  await userEvent.click(await screen.findByRole("radio", { name: say("form.f1040") }));
  await userEvent.click(screen.getByRole("radio", { name: say("q.filing_status.option.single") }));
};

test.each(LANGUAGES)("every page about the filed return has words, names and structure, in %s", async (lang) => {
  language = lang;
  await open("/returns/r_1/filed");
  await screen.findByRole("link", { name: say("filed.typed.action") });
  await clean();
  go("/returns/r_1/filed/lines");
  await heading("filed.typed.title");
  expect(screen.queryByRole("radio", { checked: true })).toBeNull();
  await clean();
  await userEvent.click(screen.getByRole("radio", { name: say("form.f1040nr") }));
  await userEvent.click(button("filed.schedules.add"));
  await clean();
  go("/returns/r_1/filed/history");
  await heading("history.title");
  await userEvent.click(within(await screen.findByRole("radiogroup", { name: say("history.irs_changed") })).getByRole("radio", { name: say("yes") }));
  await userEvent.click(within(screen.getByRole("radiogroup", { name: say("history.paid") })).getByRole("radio", { name: say("yes") }));
  await userEvent.click(button("history.adjusted.columns"));
  await clean();
  go("/returns/r_1/filed");
  await screen.findByText(say("filed.begun.title"));
  await choose();
  await userEvent.click(await screen.findByRole("button", { name: say("filed.replace.action") }));
  await heading("filed.lines.title");
  await userEvent.click(button("filed.lines.read_blank_show"));
  await clean();
});

test("typed lines go down the column with Enter, and an empty line is not a blank one", async () => {
  await startTyping();
  line("1a").focus();
  await userEvent.keyboard("68000{Enter}");
  expect(line("1a")).toHaveValue("68,000.00");
  expect(document.activeElement).toBe(line("9"));
  await userEvent.keyboard("{Shift>}{Enter}{/Shift}");
  expect(document.activeElement).toBe(line("1a"));
  await userEvent.click(screen.getByRole("checkbox", { name: say("filed.lines.blank_label", { line: "9" }) }));
  expect(sent).toEqual([]);
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"), { selector: "p.font-semibold" });
  const { body } = lastPut() as unknown as { body: FiledInput };
  expect(Object.keys(body.lines.f1040!).sort()).toEqual(["1a", "9"]);
  expect(body.lines.f1040!["1a"]).toMatchObject({ state: "amount", amount: "68000.00", how: "typed" });
  expect(body.lines.f1040!["9"]).toMatchObject({ state: "blank", amount: null });
  expect(body).toMatchObject({ form: "1040", filing_status: "single" });
  expect(screen.queryByText(say("doc.unsaved"))).toBeNull();
});

test("from the last line Enter goes to Save and does not press it", async () => {
  await startTyping();
  const all = [...document.querySelectorAll<HTMLInputElement>("[data-col=amount]")];
  all.at(-1)!.focus();
  await userEvent.keyboard("5{Enter}");
  expect(document.activeElement).toBe(button("filed.save"));
  expect(sent).toEqual([]);
});

test.each(LANGUAGES)("after every save the answer and the way on stand in the bar, with the focus on it, in %s", async (lang) => {
  language = lang;
  const saves = async (save: MessageKey, saved: MessageKey, next: string, path: string) => {
    await userEvent.click(button(save));
    const way = await screen.findByRole("link", { name: next });
    await waitFor(() => expect(way).toHaveFocus());
    expect(way).toHaveAttribute("href", `#/returns/r_1/${path}`);
    expect(way.closest("[data-save-bar]")).toHaveTextContent(say(saved));
    expect(within(way.closest<HTMLElement>("[data-save-bar]")!).getByRole("status")).toHaveTextContent(say(saved));
    expect(screen.queryByRole("button", { name: say(save) })).toBeNull();
    await clean();
  };
  const on = (key: MessageKey) => say("interview.next", { title: say(key) });
  await startTyping();
  await userEvent.type(line("34"), "215");
  for (const amount of ["500", "600"]) {
    await userEvent.clear(line("1a"));
    await userEvent.type(line("1a"), amount);
    expect(screen.queryByRole("link", { name: on("history.title") })).toBeNull();
    await saves("filed.save", "filed.saved", on("history.title"), "filed/history");
  }
  go("/returns/r_1/filed/history");
  const extended = within(await screen.findByRole("radiogroup", { name: say("history.extended") }));
  for (const answer of ["no", "yes"] as const) {
    await userEvent.click(extended.getByRole("radio", { name: say(answer) }));
    await saves("history.save", "history.saved", on("checkup.part.results"), "checkup");
  }
  go(`/returns/r_1/documents/${fake.documents[0]!.id}`);
  const payer = await screen.findByRole("textbox", { name: say("doc.payer.W-2") });
  for (const name of ["One LLC", "Two LLC"]) {
    await userEvent.clear(payer);
    await userEvent.type(payer, name);
    await saves("doc.save", "doc.saved", on("nav.identity"), "identity");
  }
});

test.each(LANGUAGES)("a saved return without lines 34 and 37 leads to them first, with the way on beside it, in %s", async (lang) => {
  language = lang;
  await startTyping();
  await userEvent.type(line("1a"), "500");
  expect(screen.queryByRole("button", { name: say("filed.totals.go") })).toBeNull();
  await userEvent.click(button("filed.save"));
  const first = await screen.findByRole("button", { name: say("filed.totals.go") });
  await waitFor(() => expect(first).toHaveFocus());
  expect(first).toHaveAccessibleDescription(expect.stringContaining(say("filed.totals.missing")));
  expect(first.compareDocumentPosition(screen.getByRole("link", { name: say("interview.next", { title: say("history.title") }) }))).toBe(
    Node.DOCUMENT_POSITION_FOLLOWING);
  await clean();
  await userEvent.click(first);
  await waitFor(() => expect(line("34")).toHaveFocus());
  // Blank on the return is an answer too.
  for (const name of ["34", "37"]) await userEvent.click(screen.getByRole("checkbox", { name: say("filed.lines.blank_label", { line: name }) }));
  await userEvent.click(button("filed.save"));
  await waitFor(() => expect(screen.getByRole("link", { name: say("interview.next", { title: say("history.title") }) })).toHaveFocus());
  expect(screen.queryByRole("button", { name: say("filed.totals.go") })).toBeNull();
});

test("“the other lines are blank” says what it did, with the focus on it", async () => {
  await startTyping();
  await userEvent.type(line("1a"), "500");
  const empty = [...document.querySelectorAll<HTMLInputElement>("[data-col=amount]")].filter((field) => field.value === "").length;
  await userEvent.click(button("filed.lines.rest_blank"));
  const said = await screen.findByText(say("filed.lines.marked_blank", { count: empty }));
  await waitFor(() => expect(said).toHaveFocus());
  expect(screen.queryByRole("button", { name: say("filed.lines.rest_blank") })).toBeNull();
  await clean();
});

test.each(LANGUAGES)("line 12 of Form 1040-NR brings the lines of its Schedule A right under it, in %s", async (lang) => {
  language = lang;
  await open("/returns/r_1/filed/lines");
  await userEvent.click(await screen.findByRole("radio", { name: say("form.f1040nr") }));
  const title = { level: 3, name: new RegExp(say("form.short.sched_a_nr").replace(/[()]/g, "\\$&")) };
  expect(screen.queryByRole("heading", title)).toBeNull();
  await userEvent.type(line("12", "f1040nr"), "3900");
  const schedule = await screen.findByRole("heading", title);
  // Under line 12 and above line 15, and Enter goes through it on its way down.
  const [amount, first, after] = [line("12", "f1040nr"), line("1a", "sched_a_nr"), line("15", "f1040nr")];
  for (const [a, b] of [[amount, schedule], [schedule, first], [first, after]] as const)
    expect(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  // Three of its four lines are the ones that are always asked for: 1a, 1b and 8.
  expect(screen.getByText(say("filed.itemized", { count: 3 }))).toBeVisible();
  expect(screen.getByText(say("filed.itemized_none"))).toBeVisible();
  amount.focus();
  await userEvent.keyboard("{Enter}5200{Enter}5200{Enter}");
  expect(screen.getByText(say("filed.itemized_one"))).toBeVisible();
  await userEvent.keyboard("3900");
  expect(screen.queryByText(say("filed.itemized_one"))).toBeNull();
  await clean();
  await userEvent.click(screen.getByRole("radio", { name: say("q.filing_status.option.single") }));
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"));
  expect(filed.filed!.lines.sched_a_nr).toMatchObject({ "1a": { amount: "5200.00" }, "1b": { amount: "5200.00" }, "8": { amount: "3900.00" } });
  // Nothing itemized, nothing to ask for.
  await userEvent.clear(line("12", "f1040nr"));
  await userEvent.type(line("12", "f1040nr"), "0");
  expect(screen.queryByRole("heading", title)).toBeNull();
});

test.each(LANGUAGES)("an address with lines asks for exactly these, and leads back where the person came from, in %s", async (lang) => {
  language = lang;
  filed.change({ filed: ROUTES.filed.filed, history: ROUTES.filed.history });
  // A form nobody knows is neither shown nor counted.
  await open("/returns/r_1/filed/lines?lines=f1040.13a%2C1040.17%2Csched_2.21%2Cf9999.7&back=draft");
  await heading("filed.asked.title");
  const shown = () => [...document.querySelectorAll<HTMLInputElement>("[data-col=amount]")].map((field) => field.id);
  expect(shown()).toEqual(["line-f1040-13a", "line-f1040-17", "line-sched_2-21"]);
  expect(screen.getAllByText(say("filed.asked.mark"))).toHaveLength(3);
  expect(screen.getByText(say("filed.asked.left", { count: 3 }))).toBeVisible();
  await clean();
  const back = { name: say("way.back", { place: say("amendment.title") }) };
  expect(screen.getAllByRole("link", back)[0]).toHaveAttribute("href", "#/returns/r_1/checkup/amend");
  await userEvent.type(line("17"), "40");
  await userEvent.click(screen.getByRole("checkbox", { name: say("filed.lines.blank_label", { line: "13a" }) }));
  expect(screen.getByText(say("filed.asked.left_one"))).toBeVisible();
  await userEvent.click(button("filed.save"));
  await waitFor(() => expect(screen.getAllByRole("link", back).at(-1)).toHaveFocus());
  expect(filed.filed!.lines.f1040).toMatchObject({ "13a": { state: "blank" }, "17": { amount: "40.00" }, "1a": { amount: "68000.00" } });
  // The whole return is one press away.
  await userEvent.click(button("filed.asked.all"));
  await heading("filed.typed.title");
  expect(line("1a")).toHaveValue("68,000.00");
});

test("an address with a schedule alone asks for all lines of that schedule", async () => {
  filed.change({ filed: ROUTES.filed.filed });
  await open("/returns/r_1/filed/lines?lines=sched_8812%2Cf9999&back=results");
  await heading("filed.asked.title");
  // The two lines of Schedule 8812 that the checkup compares: 14 and 27.
  expect([...document.querySelectorAll<HTMLInputElement>("[data-col=amount]")].map((field) => field.id)).toEqual(["line-sched_8812-14", "line-sched_8812-27"]);
  expect(screen.getByText(say("filed.asked.left", { count: 2 }))).toBeVisible();
});

test("lines can be saved as blank in one go, and an amount is never overwritten", async () => {
  filed.change({ filed: ROUTES.filed.filed });
  await open("/returns/r_1/filed/lines");
  await userEvent.type(await screen.findByRole("textbox", { name: new RegExp(say("line.name", { line: "34" })) }), "7");
  go("/returns/r_1/filed");
  await screen.findByText(say("filed.begun.title"));
  // Something else in the file changed in the meantime: the lines are still the ones that were read.
  const read = filed.record.bind(filed);
  filed.record = () => {
    const record = read();
    filed.record = read;
    filed.change({ history: { ...filed.history, extended: true } });
    return record;
  };
  await saveBlank("r_1", [{ form: "1040", line: "13a" }, { form: "f1040", line: "17" }, { form: "f1040", line: "16" }]);
  expect(filed.filed!.lines.f1040).toMatchObject({ "13a": { state: "blank", amount: null }, "17": { state: "blank" }, "16": { amount: "6415.00" } });
  expect(filed.filed!.lines.f1040).not.toHaveProperty("34");
  expect(filed.history.extended).toBe(true);
  // What was typed and not saved is still there, and is no conflict.
  go("/returns/r_1/filed/lines");
  await screen.findByText(say("doc.restored"));
  expect(line("34")).toHaveValue("7");
  expect(screen.queryByText(say("filed.conflict.title"))).toBeNull();
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"));
  expect(filed.filed!.lines.f1040).toMatchObject({ "34": { amount: "7.00" }, "13a": { state: "blank" } });
});

test("an entry that is no amount is named and not sent; the server's refusals stand at their lines", async () => {
  await startTyping();
  await userEvent.type(line("1a"), "a lot");
  await userEvent.click(button("filed.save"));
  const list = await screen.findByRole("alert");
  await userEvent.click(within(list).getByRole("button"));
  expect(document.activeElement).toBe(line("1a"));
  expect(line("1a")).toBeInvalid();
  expect(sent).toEqual([]);
  await userEvent.clear(line("1a"));
  await userEvent.type(line("1a"), "5");
  filed.next = { status: 422, body: ROUTES.lines_refused };
  await userEvent.click(button("filed.save"));
  await waitFor(() => expect(line("24")).toBeInvalid());
  expect(line("1a")).toBeInvalid();
  expect(line("1a")).toHaveValue("5.00");
});

test("a PDF is a draft: each line waits for a tick, a changed one is typed, and blanks can be confirmed together", async () => {
  await open("/returns/r_1/filed");
  await choose();
  await heading("filed.lines.title");
  expect(sent.map((s) => s.path)).toEqual(["/api/returns/r_1/filed/import"]);
  expect(line("25a")).toHaveAttribute("placeholder", say("filed.lines.unread_short"));
  await userEvent.click(screen.getByRole("checkbox", { name: say("filed.lines.confirm_label", { line: "1a" }) }));
  await userEvent.clear(line("1z"));
  await userEvent.type(line("1z"), "67000");
  await userEvent.click(screen.getByRole("checkbox", { name: say("filed.lines.all_blank") }));
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"), { selector: "p.font-semibold" });
  const { body } = lastPut() as unknown as { body: FiledInput };
  expect(body).not.toHaveProperty("notices");
  expect(body.confirmed.f1040).toEqual(expect.arrayContaining(["1a", "1b"]));
  expect(body.confirmed.f1040).not.toContain("1z");
  expect(body.confirmed.f1040).not.toContain("filing_status.single");
  expect(body.lines.f1040!["1z"]).toMatchObject({ amount: "67000.00", how: "typed", confirm: false });
  expect(body.lines.f1040!["25a"]).toMatchObject({ state: "unread" });
  expect(filed.filed!.to_confirm).toContainEqual({ form: "f1040", line: "filing_status.single" });
});

/** By hand from the PDF of these tests: 15 lines with an amount and the filing status, each with a tick of its own, and 42
 *  blank lines on one form, which take one together. */
const TICKS = { count: 17, entries: 16, blank: 42 };
test("after a PDF the page counts the ticks to make, and its main button leads to the first one", async () => {
  await open("/returns/r_1/filed");
  await choose();
  await heading("filed.lines.title");
  expect(ticksOf(draftFrom(ROUTES.import_preview, "x"))).toEqual({ ...TICKS, begun: false });
  // One form, so one tick for all its blank lines, and no word of others.
  expect(screen.getByText(say("filed.ticks.both", { ...TICKS, how: say("filed.ticks.together") }))).toBeVisible();
  await userEvent.click(button("filed.ticks.go"));
  const status = screen.getByRole("checkbox", { name: say("filed.status.confirm_label") });
  await waitFor(() => expect(status).toHaveFocus());
  await userEvent.click(status);
  // From here on the main button saves.
  expect(screen.queryByRole("button", { name: say("filed.ticks.go") })).toBeNull();
  await userEvent.click(screen.getByRole("checkbox", { name: say("filed.lines.all_blank") }));
  expect(screen.getByText(say("filed.ticks.entries", { count: 15 }))).toBeVisible();
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"));
  expect(screen.getByText(say("filed.ticks.entries", { count: 15 }))).toBeVisible();
  go("/returns/r_1/filed");
  await waitFor(() => expect(screen.getByText(say("filed.ticks.entries", { count: 15 }))).toBeVisible());
});

test("amounts out of the fields of a filled form need no tick, and are not called typed", async () => {
  const fields = structuredClone(ROUTES.import_preview) as Preview;
  for (const rows of [...Object.values(fields.lines), ...Object.values(fields.boxes)])
    for (const [name, one] of Object.entries(rows)) {
      if ("state" in one && one.state === "unread") delete rows[name];
      else Object.assign(one, { how: "field", confirm: false });
    }
  filed.imports = [{ status: 200, body: { ...fields, to_confirm: [], notices: [] } }];
  await open("/returns/r_1/filed");
  await choose();
  await heading("filed.lines.title");
  expect(screen.getByText(say("filed.lines.intro_fields"))).toBeVisible();
  expect(screen.queryByText(say("doc.restored"))).toBeNull();
  expect(screen.queryByRole("checkbox", { name: say("filed.lines.confirm_label", { line: "1a" }) })).toBeNull();
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"), { selector: "p.font-semibold" });
  expect(filed.filed!.lines.f1040!["1a"]).toMatchObject({ how: "field" });
  await heading("filed.lines.title");
});

test("a missing blank form is fetched only after a yes, and then the same file is read", async () => {
  filed.imports = [refuse(422, "blank_needed", { forms: ["f1040"], reason: "blank_needed" })];
  await open("/returns/r_1/filed");
  await choose();
  await screen.findByText(say("filed.blanks.title"));
  expect(sent.map((s) => s.path)).not.toContain("/api/blanks");
  await userEvent.click(button("filed.blanks.action"));
  await heading("filed.lines.title");
  expect(sent.map((s) => s.path)).toEqual(["/api/returns/r_1/filed/import", "/api/blanks", "/api/returns/r_1/filed/import"]);
  expect(sent[1]!.body).toEqual({ forms: ["f1040"] });
});

test("a file the browser cannot open gets its own words, and the page stays", async () => {
  const locked = new File(["%PDF-1.7"], "return.pdf");
  locked.arrayBuffer = () => Promise.reject(new DOMException("", "NotReadableError"));
  await open("/returns/r_1/filed");
  await choose(locked);
  expect(await screen.findByRole("alert")).toHaveTextContent(say("read.file_missing"));
  expect(sent).toEqual([]);
  expect(screen.queryByText(say("start.stopped.title"))).toBeNull();
  await choose();
  await heading("filed.lines.title");
});

test("after the download the bytes read first are sent, even if the file is gone by then", async () => {
  filed.imports = [refuse(422, "blank_needed", { forms: ["f1040"], reason: "blank_needed" })];
  const once = new File(["%PDF-1.7"], "return.pdf");
  const bytes = await once.arrayBuffer();
  once.arrayBuffer = vi.fn<() => Promise<ArrayBuffer>>().mockResolvedValueOnce(bytes).mockRejectedValue(new DOMException("", "NotFoundError"));
  await open("/returns/r_1/filed");
  await choose(once);
  await userEvent.click(await screen.findByRole("button", { name: say("filed.blanks.action") }));
  await heading("filed.lines.title");
  const [first, , second] = sent.map((s) => (s.body as unknown as FormData).get?.("file") as File);
  expect(second!.size).toBe(first!.size);
  expect(second!.size).toBe(bytes.byteLength);
});

test("reading and downloading can be cancelled, and the focus is never lost", async () => {
  slow = ["/filed/import"];
  await open("/returns/r_1/filed");
  const start = await screen.findByRole("button", { name: say("filed.import.action") });
  await choose();
  const cancel = await screen.findByRole("button", { name: say("common.cancel") });
  await waitFor(() => expect(cancel).toHaveFocus());
  await userEvent.click(cancel);
  await waitFor(() => expect(start).toHaveFocus());
  expect(start).toBeEnabled();
  expect(screen.queryByRole("alert")).toBeNull();

  slow = ["/api/blanks"];
  filed.imports = [refuse(422, "blank_needed", { forms: ["f1040"], reason: "blank_needed" })];
  await choose();
  await userEvent.click(await screen.findByRole("button", { name: say("filed.blanks.action") }));
  expect(screen.getByText(say("filed.blanks.busy"))).toBeVisible();
  await waitFor(() => expect(screen.getByRole("button", { name: say("common.cancel") })).toHaveFocus());
  await userEvent.click(screen.getByRole("button", { name: say("common.cancel") }));
  await waitFor(() => expect(start).toHaveFocus());
  expect(sent.filter((s) => s.path.endsWith("/filed/import"))).toHaveLength(2);
});

test("a PDF that is still being read when the page is left is given up", async () => {
  slow = ["/filed/import"];
  const abort = vi.spyOn(AbortController.prototype, "abort");
  await open("/returns/r_1/filed");
  await choose();
  await screen.findByText(say("filed.import.wait"));
  go("/returns/r_1/filed/history");
  await heading("history.title");
  expect(abort).toHaveBeenCalled();
  abort.mockRestore();
});

test("too many files at once is said, and trying again is one press", async () => {
  filed.imports = [refuse(503, "too_busy")];
  await open("/returns/r_1/filed");
  await choose();
  expect(await screen.findByRole("alert")).toHaveTextContent(say("code.too_busy"));
  await userEvent.click(button("common.retry"));
  await heading("filed.lines.title");
});

test("a refused PDF says why; one over 20 MB is not sent", async () => {
  filed.imports = [refuse(422, "pdf_encrypted", { reason: "encrypted" })];
  await open("/returns/r_1/filed");
  await choose();
  await screen.findByText(say("filed.import.failed"));
  expect(sent).toHaveLength(1);
  const large = new File(["x"], "large.pdf");
  Object.defineProperty(large, "size", { value: 21 * 1024 * 1024 });
  await choose(large);
  expect(await screen.findByRole("alert")).toHaveTextContent("20 MB");
  expect(sent).toHaveLength(1);
});

test("another return takes the place of the old one only after a yes; schedules are added", async () => {
  filed.change({ filed: ROUTES.filed.filed });
  await open("/returns/r_1/filed");
  await choose();
  const question = await screen.findByRole("dialog", { name: say("filed.replace.title") });
  expect(filedDrafts.get("r_1", DRAFT)).toBeUndefined();
  fireEvent(question, new Event("cancel", { cancelable: true })); // Escape
  await waitFor(() => expect(button("filed.import.action")).toHaveFocus());
  expect(screen.queryByRole("dialog")).toBeNull();
  await choose();
  await screen.findByRole("dialog", { name: say("filed.replace.title") });
  await userEvent.click(button("filed.replace.action"));
  await heading("filed.lines.title");

  const main = draftFrom(ROUTES.filed.filed, "x");
  const schedule = {
    ...ROUTES.import_preview, form: null, filing_status: null, boxes: {}, to_confirm: [], notices: [],
    lines: { sched_1: { "3": { state: "amount", amount: "5.00", how: "field", page: 1, confirm: true } } },
  } as Preview;
  const both = toInput(withPreview(main, schedule, "x")).input;
  expect(both.form).toBe("1040");
  expect(Object.keys(both.lines).sort()).toEqual(["f1040", "sched_1"]);
  expect(Object.keys(toInput(withPreview(withPreview(undefined, schedule, "x"), ROUTES.import_preview, "x")).input.lines).sort()).toEqual(["f1040", "sched_1"]);
});

/** A PDF that has only these schedules. */
const schedulesOnly = (lines: Record<string, Record<string, string | null>>, notices: Preview["notices"] = []): Preview => ({
  ...ROUTES.import_preview, form: null, filing_status: null, boxes: {}, to_confirm: [], copies: [],
  notices: [...notices, { code: "main_form_missing", params: {} }],
  lines: Object.fromEntries(Object.entries(lines).map(([form, rows]) => [form, Object.fromEntries(Object.entries(rows).map(([line, amount]) =>
    [line, { state: amount === null ? "blank" : "amount", amount, how: "field", page: 1, confirm: false }]))])),
});
const lineOf = (amount: string) => ({ state: "amount" as const, amount, how: "typed" as const, page: null, confirm: false });

test.each(LANGUAGES)("a schedule that is there with other amounts is replaced only after a yes, in %s", async (lang) => {
  language = lang;
  const main = ROUTES.filed.filed!;
  filed.change({ filed: { ...main, lines: { ...main.lines, sched_b: { "4": lineOf("0.00"), "6": lineOf("1501.00") } } } });
  const preview = schedulesOnly({ sched_b: { "4": null, "6": "0.00" }, sched_1: { "3": "5.00" } });
  filed.imports = [{ status: 200, body: preview }, { status: 200, body: preview }];
  await open("/returns/r_1/filed");
  await choose();
  const name = { name: say("filed.replace.schedules.title", { forms: say("form.short.sched_b") }) };
  const question = await screen.findByRole("dialog", name);
  expect(question).toHaveTextContent(say("filed.replace.schedules.body"));
  await clean();
  await userEvent.click(within(question).getByRole("button", { name: say("common.cancel") }));
  expect(filedDrafts.get("r_1", DRAFT)).toBeUndefined();
  await choose();
  await screen.findByRole("dialog", name);
  await userEvent.click(button("filed.replace.action"));
  await heading("filed.lines.title");
  expect(line("6", "sched_b")).toHaveValue("0.00");
  expect(line("3", "sched_1")).toHaveValue("5.00");
  expect(line("1a")).toHaveValue("68,000.00");
  // The main form is here, whatever that file alone looked like.
  expect(document.querySelector("main")).not.toHaveTextContent(say("read.main_form_missing"));
});

test("two PDFs that belong together are joined without a question, and what the reader said of both is kept once", () => {
  const cents = { code: "cents", params: { form: "f1040", count: 3 } };
  const scripts = { code: "scripts_not_run", params: {} };
  const main: Preview = { ...ROUTES.import_preview, notices: [cents, scripts] };
  const schedule = schedulesOnly({ sched_b: { "6": "1501.00" } }, [scripts]);
  const said = (first: Preview, second: Preview) => withPreview(withPreview(undefined, first, "x"), second, "x").notices;
  expect(said(main, schedule)).toEqual([cents, scripts]);
  expect(said(schedule, main)).toEqual([cents, scripts]);
  expect(withPreview(undefined, schedule, "x").notices).toContainEqual({ code: "main_form_missing", params: {} });
  // What was typed and says the same stays as it is, blank for 0 too; what the PDF has besides comes along.
  const typed = draftFrom({ ...ROUTES.filed.filed!, lines: { ...ROUTES.filed.filed!.lines, sched_b: { "4": lineOf("0.00"), "6": lineOf("1501.00") } } }, "x");
  const same = schedulesOnly({ sched_b: { "4": null, "5": "7.00", "6": "1501.00" } });
  expect(replaced(typed, same)).toEqual([]);
  const { sched_b } = toInput(withPreview(typed, same, "x")).input.lines;
  expect(Object.entries(sched_b!).map(([name, { how }]) => [name, how])).toEqual([["4", "typed"], ["5", "field"], ["6", "typed"]]);
  // In either order of the files.
  const first = withPreview(undefined, schedulesOnly({ sched_b: { "6": "9.00" } }), "x");
  expect(replaced(first, { ...main, lines: { ...main.lines, sched_b: same.lines.sched_b! } })).toEqual(["sched_b"]);
});

test("a change in another window is shown beside the draft, and saving replaces it", async () => {
  await startTyping();
  await userEvent.type(line("1a"), "500");
  filed.change({ filed: ROUTES.filed.filed });
  await userEvent.click(button("filed.save"));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(say("filed.conflict.title"));
  expect(alert).toHaveTextContent("$68,000");
  expect(line("1a")).toHaveValue("500.00");
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"), { selector: "p.font-semibold" });
  expect(filed.filed!.lines.f1040!["1a"]!.amount).toBe("500.00");
});

test("a change of the history alone does not stop the lines from being saved", async () => {
  await startTyping();
  await userEvent.type(line("1a"), "500");
  filed.change({ history: { ...filed.history, extended: true } });
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"), { selector: "p.font-semibold" });
  expect(filed.history.extended).toBe(true);
});

/** The server takes its time over what is saved. */
const slowly = () => {
  const answer = globalThis.fetch;
  let go!: () => void;
  const wait = new Promise<void>((done) => (go = done));
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    if (init.method === "PUT") await wait;
    return answer(path, init);
  });
  return go;
};
test("what is typed while a save is on its way stays, and is not called saved", async () => {
  await startTyping();
  await userEvent.type(line("1a"), "69000");
  let answer = slowly();
  await userEvent.click(button("filed.save"));
  await userEvent.type(line("25a"), "6111");
  answer();
  const bar = () => document.querySelector("[data-save-bar]")!;
  await waitFor(() => expect(filed.filed?.lines.f1040?.["1a"]?.amount).toBe("69000.00"));
  await waitFor(() => expect(button("filed.save")).toBeEnabled());
  expect(line("25a")).toHaveValue("6111");
  // Somebody who types on stays where they are, and nothing changed under them.
  expect(line("25a")).toHaveFocus();
  expect(bar()).toHaveTextContent(say("doc.unsaved"));
  expect(bar()).not.toHaveTextContent(say("filed.saved"));
  expect(screen.queryByRole("alert")).toBeNull();
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"));
  expect(filed.filed!.lines.f1040).toMatchObject({ "1a": { amount: "69000.00" }, "25a": { amount: "6111.00" } });

  go("/returns/r_1/filed/history");
  const refund = await screen.findByRole("textbox", { name: say("history.refund") });
  answer = slowly();
  await userEvent.type(refund, "0{Enter}");
  const sentOn = screen.getByLabelText(say("history.filed_on"));
  fireEvent.change(sentOn, { target: { value: "2026-04-10" } });
  answer();
  await waitFor(() => expect(filed.history.refund_received).toBe("0.00"));
  await waitFor(() => expect(button("history.save")).toBeEnabled());
  expect(sentOn).toHaveValue("2026-04-10");
  expect(bar()).toHaveTextContent(say("doc.unsaved"));
  expect(screen.queryByRole("alert")).toBeNull();
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"));
  expect(filed.history).toMatchObject({ filed_on: "2026-04-10", refund_received: "0.00" });
});

const answerAll = () => {
  for (const q of fake.interview().questions)
    if (q.state === "open") fake.answers.set(`${q.person}.${q.id}`, { state: "unknown", value: null });
};
test("a draft is still there after another page, and can be discarded", async () => {
  answerAll();
  await startTyping();
  await userEvent.type(line("1a"), "500");
  go("/returns/r_1");
  await screen.findByRole("heading", { level: 2, name: say("return.next.finish_filed.title") });
  go("/returns/r_1/filed/lines");
  await screen.findByText(say("doc.restored"));
  expect(line("1a")).toHaveValue("500");
  await userEvent.click(button("doc.discard"));
  await waitFor(() => expect(line("1a")).toBeNull());
  expect(filedDrafts.get("r_1", DRAFT)).toBeUndefined();
});

const withLines = (lines: Record<string, string | null>) => {
  const rows = Object.entries(lines).map(([name, amount]) => [name, { state: amount === null ? "blank" : "amount", amount, how: "typed", page: null, confirm: false }]);
  filed.change({ filed: { ...ROUTES.filed.filed!, lines: { f1040: { ...ROUTES.filed.filed!.lines.f1040, ...Object.fromEntries(rows) } } } });
};
test("the page does not ask why a refund differs from one that is not known, and names the one that is", async () => {
  await open("/returns/r_1/filed/history");
  await userEvent.type(await screen.findByRole("textbox", { name: say("history.refund") }), "10");
  expect(screen.queryByText(say("history.refund_difference"))).toBeNull();
  await userEvent.click(button("doc.discard"));
  withLines({ "34": "500.00", "35a": "300.00" });
  go("/returns/r_1/filed");
  await screen.findByRole("link", { name: say("filed.lines.go") });
  go("/returns/r_1/filed/history");
  const refund = await screen.findByRole("textbox", { name: say("history.refund") });
  await userEvent.type(refund, "300");
  expect(screen.queryByText(say("history.refund_difference"))).toBeNull();
  await userEvent.type(refund, "{Backspace}");
  expect(screen.getByText(say("history.refund_on_return", { amount: "$300" }))).toBeVisible();
});

test("the history keeps no answer apart from no, and asks why the refund differs only when it does", async () => {
  withLines({ "34": null });
  await open("/returns/r_1/filed/history");
  await heading("history.title");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  const group = (key: MessageKey) => within(screen.getByRole("radiogroup", { name: say(key) }));
  expect(group("history.extended").getByRole("radio", { name: say("history.not_answered") })).toBeChecked();
  await userEvent.click(group("history.extended").getByRole("radio", { name: say("no") }));
  await userEvent.click(group("history.paid").getByRole("radio", { name: say("yes") }));
  await userEvent.click(button("history.save"));
  expect(sent).toEqual([]);
  await userEvent.click(screen.getByRole("radio", { name: say("history.payment.with_return") }));
  await userEvent.type(screen.getByRole("textbox", { name: say("history.payment.amount") }), "215");
  fireEvent.change(screen.getByLabelText(say("history.payment.date")), { target: { value: "2026-04-10" } });
  expect(screen.queryByText(say("history.refund_difference"))).toBeNull();
  // The return has $215 to pay, so no refund is asked about until the person says that one came.
  expect(screen.queryByRole("textbox", { name: say("history.refund") })).toBeNull();
  expect(screen.getByText(say("history.no_refund", { amount: "$215" }))).toBeVisible();
  await userEvent.click(button("history.no_refund_change"));
  const refund = screen.getByRole("textbox", { name: say("history.refund") });
  await waitFor(() => expect(refund).toHaveFocus());
  await userEvent.type(refund, "0");
  expect(screen.queryByText(say("history.refund_difference"))).toBeNull();
  await userEvent.clear(refund);
  await userEvent.type(refund, "12.34");
  expect(screen.getByText(say("history.refund_difference"))).toBeVisible();
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"), { selector: "p.font-semibold" });
  const { history } = lastPut().body as unknown as { history: FilingHistory };
  expect(history).toMatchObject({
    extended: false, irs_changed: null, refund_received: "12.34", refund_difference: null,
    payments: [{ kind: "with_return", amount: "215.00", paid_on: "2026-04-10" }],
  });
});

/** The questions about more time, as far as the page asks them. */
const moreTime = (lang: Language = "en", due = "2026-04-15") => {
  const keys: [MessageKey, Params][] = [["history.abroad", { due: formatDate(due, lang) }], ["history.disaster", { year: 2025 }]];
  return keys.flatMap(([key, params]) => (screen.queryByRole("radiogroup", { name: say(key, params) }) ? [key] : []));
};
const sentOn = (value: string) => fireEvent.change(screen.getByLabelText(say("history.filed_on")), { target: { value } });
const pick = async (key: MessageKey, answer: MessageKey, params?: Params) =>
  userEvent.click(within(await screen.findByRole("radiogroup", { name: say(key, params) })).getByRole("radio", { name: say(answer) }));

test.each(LANGUAGES)("more time is asked about only behind a return that was sent after its last day, in %s", async (lang) => {
  language = lang;
  await open("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  expect(moreTime(lang)).toEqual([]);
  sentOn("2026-04-15");
  expect(moreTime(lang)).toEqual([]);
  sentOn("2026-04-16");
  expect(moreTime(lang)).toEqual(["history.abroad", "history.disaster"]);
  expect(document.body).toHaveTextContent(say("history.disaster_help", { last: formatDate("2026-04-15", lang) }));
  expect(screen.getByRole("link", { name: /Tax relief in disaster situations/ })).toHaveAttribute(
    "href", "https://www.irs.gov/newsroom/tax-relief-in-disaster-situations");
  expect(screen.getByRole("link", { name: /Notice 2025-53/ })).toBeVisible();
  await clean();
  // With Form 4868 the last day is October 15. The two months add nothing to it, and what the IRS gives beyond it does.
  await pick("history.extended", "yes");
  expect(moreTime(lang)).toEqual([]);
  sentOn("2026-10-16");
  expect(moreTime(lang)).toEqual(["history.abroad", "history.disaster"]);
  expect(document.body).toHaveTextContent(say("history.disaster_help", { last: formatDate("2026-10-15", lang) }));
});

test("a yes to living abroad ends the questions where it makes the return one in time, and only there", async () => {
  filed.days = { due_abroad_sure: true };
  await open("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  sentOn("2026-06-15");
  expect(moreTime()).toEqual(["history.abroad", "history.disaster"]);
  await pick("history.abroad", "yes", { due: "Apr 15, 2026" });
  expect(moreTime()).toEqual(["history.abroad"]);
  sentOn("2026-06-16");
  expect(moreTime()).toEqual(["history.abroad", "history.disaster"]);
  await userEvent.click(button("doc.discard"));
  // For a resident by days June 15 is only possible, so a notice can still be what makes the return one in time.
  filed.days = { due_abroad_sure: false };
  filed.change({ history: { ...filed.history, filed_on: "2026-05-20", abroad: true } });
  go("/returns/r_1/filed");
  await screen.findByRole("link", { name: say("filed.typed.action") });
  go("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  expect(moreTime()).toEqual(["history.abroad", "history.disaster"]);
  expect(document.body).toHaveTextContent("the last day you had for this return (Apr 15, 2026)");
});

test("a nonresident is not asked about living abroad, and an earlier answer says that it does not count", async () => {
  filed.days = { due: "2026-06-15", due_abroad: null, due_extended: "2026-12-15" };
  await open("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  sentOn("2026-06-15");
  expect(moreTime("en", "2026-06-15")).toEqual([]);
  sentOn("2026-06-16");
  expect(moreTime("en", "2026-06-15")).toEqual(["history.disaster"]);
  expect(screen.queryByText(say("history.abroad_not_counted"))).toBeNull();
  await userEvent.click(button("doc.discard"));
  filed.change({ history: { ...filed.history, filed_on: "2026-05-20", abroad: true } });
  go("/returns/r_1/filed");
  await screen.findByRole("link", { name: say("filed.typed.action") });
  go("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  // It stays in sight, so it can be taken back.
  expect(moreTime("en", "2026-06-15")).toEqual(["history.abroad"]);
  expect(screen.getByText(say("history.abroad_not_counted"))).toBeVisible();
  await pick("history.abroad", "history.not_answered", { due: formatDate("2026-06-15", "en") });
  expect(moreTime("en", "2026-06-15")).toEqual([]);
  expect(screen.queryByText(say("history.abroad_not_counted"))).toBeNull();
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"));
  expect(lastPut().body).toMatchObject({ history: { filed_on: "2026-05-20", abroad: null } });
});

test("the day of a notice about a disaster is one that a notice can give, and goes with a yes alone", async () => {
  filed.days = { due_abroad_sure: true };
  await open("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  sentOn("2026-10-01");
  await pick("history.abroad", "yes", { due: "Apr 15, 2026" });
  expect(screen.queryByText(say("history.abroad_not_counted"))).toBeNull();
  // Somebody who lived abroad had until June 15, and the notice has to be about that day.
  expect(document.body).toHaveTextContent("the last day you had for this return (Jun 15, 2026)");
  expect(screen.queryByLabelText(say("history.disaster_until"))).toBeNull();
  await pick("history.disaster", "yes", { year: 2025 });
  const until = screen.getByLabelText(say("history.disaster_until"));
  const before = sent.length;
  for (const day of ["2026-04-15", "2028-01-01"]) {
    fireEvent.change(until, { target: { value: day } });
    await userEvent.click(button("history.save"));
    expect(screen.getByText("The date has to be between April 16, 2026 and December 31, 2027.")).toBeVisible();
  }
  expect(sent).toHaveLength(before);
  fireEvent.change(until, { target: { value: "2026-11-02" } });
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"));
  expect(lastPut().body).toMatchObject({ history: { abroad: true, disaster: true, disaster_until: "2026-11-02" } });
  await pick("history.disaster", "no", { year: 2025 });
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"));
  expect(lastPut().body).toMatchObject({ history: { disaster: false, disaster_until: null } });
});

test("another window's answers about more time stand beside the draft", async () => {
  await open("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  sentOn("2026-10-01");
  filed.change({ history: { ...filed.history, filed_on: "2026-10-01", abroad: false, disaster: true, disaster_until: "2026-11-02" } });
  await userEvent.click(button("history.save"));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(`${say("history.abroad", { due: "Apr 15, 2026" })}: ${say("no")}`);
  expect(alert).toHaveTextContent(`${say("history.disaster", { year: 2025 })}: ${say("yes")}`);
  expect(alert).toHaveTextContent(`${say("history.disaster_until")}: Nov 2, 2026`);
});

test("a payment that is taken back is no obstacle to saving, whatever its row says", async () => {
  await open("/returns/r_1/filed/history");
  const paid = within(await screen.findByRole("radiogroup", { name: say("history.paid") }));
  const pick = (key: MessageKey) => userEvent.click(paid.getByRole("radio", { name: say(key) }));
  for (const [answer, typed, day, payments] of [["history.paid_none", "", "2026-04-10", []], ["history.not_answered", "about 20", "2026-04-11", null]] as const) {
    await pick("yes");
    if (typed) await userEvent.type(screen.getByRole("textbox", { name: say("history.payment.amount") }), typed);
    await pick(answer);
    fireEvent.change(screen.getByLabelText(say("history.filed_on")), { target: { value: day } });
    await userEvent.click(button("history.save"));
    await screen.findByText(say("history.saved"));
    expect(lastPut().body).toMatchObject({ history: { filed_on: day, payments } });
  }
  expect(sent).toHaveLength(2);
});

test("whatever stands in the way of saving the history is on the page, with the focus on the first of it", async () => {
  // The results say which W-2 the Social Security rows are about. They can fail to load.
  slow = ["/checkup"];
  const wrong: Partial<HistoryDraft> = {
    filed_on: "2062-04-10", refund_received: "some",
    payments: [EMPTY_PAYMENT, { kind: "after_filing", amount: "5", paid_on: "2026-05-01", interest: "9" }],
    adjusted: { total_tax: "some", total_payments: "some", overpaid: "some", owed: "some" }, columns: { "1": "some" },
    fica: { [fake.documents[0]!.id]: { social_security: "12", medicare: "", repaid: "some" } },
  };
  for (language of LANGUAGES)
    for (const paid of [true, false, null])
      for (const irs_changed of [true, false]) {
        const draft = { ...historyDraft(filed.history), ...wrong, paid, irs_changed };
        historyDrafts.keep("r_1", DRAFT, draft);
        await open("/returns/r_1/filed/history");
        await userEvent.click(await screen.findByRole("button", { name: say("history.save") }));
        const bad = Object.keys(toHistory(draft, daysAfter(2025)).bad);
        expect(bad).toHaveLength(4 + (paid ? 4 : 0) + (irs_changed ? 5 : 0));
        for (const field of bad) expect(document.getElementById(`history-${field}`), `${paid} ${irs_changed} ${field}`).not.toBeNull();
        await waitFor(() => expect(document.activeElement).toBe(document.getElementById(`history-${bad[0]}`)));
        if (paid === null && !irs_changed) await clean();
        cleanup();
      }
  expect(sent).toEqual([]);
});

test("a date that is typed halfway is marked, and not dropped as if nothing were there", async () => {
  await open("/returns/r_1/filed/history");
  const sentOn = await screen.findByLabelText<HTMLInputElement>(say("history.filed_on"));
  // As a browser reports it: no value, and "bad input". React hears of no change then, only of the keys.
  const half = (now: boolean) => Object.defineProperty(sentOn, "validity", { configurable: true, value: { badInput: now } });
  half(true);
  fireEvent.keyUp(sentOn, { key: "0" });
  expect(document.querySelector("[data-save-bar]")).toHaveTextContent(say("doc.unsaved"));
  await userEvent.click(button("history.save"));
  expect(sent).toEqual([]);
  expect(sentOn).toBeInvalid();
  expect(sentOn).toHaveAccessibleDescription(expect.stringContaining(say("history.problem.date")));
  await waitFor(() => expect(sentOn).toHaveFocus());
  // Emptied again it is no answer, and nothing is wrong with that.
  half(false);
  fireEvent.keyUp(sentOn, { key: "Backspace" });
  expect(sentOn).toBeValid();
  expect(document.querySelector("[data-save-bar]")).not.toHaveTextContent(say("doc.unsaved"));
});

test.each(LANGUAGES)("how much of a later payment was interest is asked, and only of that one, in %s", async (lang) => {
  language = lang;
  await open("/returns/r_1/filed/history");
  await userEvent.click(within(await screen.findByRole("radiogroup", { name: say("history.paid") })).getByRole("radio", { name: say("yes") }));
  const interest = () => screen.queryByRole("textbox", { name: say("history.payment.interest") });
  await userEvent.type(screen.getByRole("textbox", { name: say("history.payment.amount") }), "1035");
  fireEvent.change(screen.getByLabelText(say("history.payment.date")), { target: { value: "2026-04-15" } });
  await userEvent.click(screen.getByRole("radio", { name: say("history.payment.with_return") }));
  expect(interest()).toBeNull();
  await userEvent.click(screen.getByRole("radio", { name: say("history.payment.after_filing") }));
  expect(interest()).toHaveAccessibleDescription(say("history.payment.interest_help"));
  await clean();
  await userEvent.type(interest()!, "1035.01");
  await userEvent.click(button("history.save"));
  expect(sent).toEqual([]);
  expect(interest()).toHaveAccessibleDescription(`${say("history.payment.interest_help")} ${say("history.problem.interest")}`);
  await userEvent.clear(interest()!);
  await userEvent.type(interest()!, "35");
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"));
  const paid = () => (lastPut().body as unknown as { history: FilingHistory }).history.payments;
  expect(paid()).toEqual([{ kind: "after_filing", amount: "1035.00", paid_on: "2026-04-15", interest: "35.00" }]);
  expect(interest()).toHaveValue("35.00");
  // Nothing entered is no answer. It is not "none": that is 0.
  for (const [typed, stored] of [["", null], ["0", "0.00"]] as const) {
    await userEvent.clear(interest()!);
    if (typed) await userEvent.type(interest()!, typed);
    await userEvent.click(button("history.save"));
    await screen.findByText(say("history.saved"));
    expect(paid()![0]!.interest).toBe(stored);
  }
  // What was typed stays in view, and is sent, when the payment is then said to have gone with the return.
  await userEvent.clear(interest()!);
  await userEvent.type(interest()!, "9");
  await userEvent.click(screen.getByRole("radio", { name: say("history.payment.with_return") }));
  expect(interest()).toHaveValue("9.00");
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"));
  expect(paid()).toMatchObject([{ kind: "with_return", interest: "9.00" }]);
});

test.each(LANGUAGES)("a payment with the return is asked about interest only where it can hold some, in %s", async (lang) => {
  language = lang;
  // $1,555 on line 37, of a return sent on 20 July without more time, with $1,702.14 beside it: 147.14 for paying late.
  withLines({ "34": null, "37": "1555.00" });
  await open("/returns/r_1/filed/history");
  await userEvent.click(within(await screen.findByRole("radiogroup", { name: say("history.paid") })).getByRole("radio", { name: say("yes") }));
  await userEvent.click(screen.getByRole("radio", { name: say("history.payment.with_return") }));
  const interest = () => screen.queryByRole("textbox", { name: say("history.payment.interest") });
  const amount = screen.getByRole("textbox", { name: say("history.payment.amount") });
  const day = (value: string) => fireEvent.change(screen.getByLabelText(say("history.payment.date")), { target: { value } });
  await userEvent.type(amount, "1555");
  day("2026-04-15");
  expect(interest()).toBeNull();
  // After the due date, whatever the amount.
  day("2026-07-20");
  expect(interest()).toHaveAccessibleDescription(say("history.payment.interest_help_with_return"));
  // By then, but more than line 37.
  day("2026-04-15");
  expect(interest()).toBeNull();
  await userEvent.clear(amount);
  await userEvent.type(amount, "1702.14");
  expect(interest()).not.toBeNull();
  day("2026-07-20");
  await userEvent.type(interest()!, "147.14");
  await clean();
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"));
  expect(filed.history.payments).toEqual([{ kind: "with_return", amount: "1702.14", paid_on: "2026-07-20", interest: "147.14" }]);
});

test.each(LANGUAGES)("the total of payments after a change names its lines on Form 1040-X, in %s", async (lang) => {
  language = lang;
  await open("/returns/r_1/filed/history");
  const changed = async (key: MessageKey) => userEvent.click(within(await screen.findByRole("radiogroup", { name: say(key) })).getByRole("radio", { name: say("yes") }));
  await changed("history.amended_before");
  const total = () => screen.getByRole("textbox", { name: say("history.adjusted.total_payments") });
  // Lines 12 to 15 are withholding, estimated tax and credits. Line 16 has the extension payment together with what was
  // paid with the return and later, which is asked for on its own (Instructions for Form 1040-X, lines 12 to 17).
  expect(total()).toHaveAccessibleDescription(expect.stringMatching(/12 .{1,3} ?15\D/));
  expect(total()).toHaveAccessibleDescription(expect.stringMatching(/16/));
  expect(total()).not.toHaveAccessibleDescription(expect.stringContaining("Total payments and credits"));
  await changed("history.irs_changed");
  expect(total()).toHaveAccessibleDescription(expect.stringContaining("Total payments and credits"));
});

test("a date on which nothing can have been sent or paid is marked, and not sent", async () => {
  await open("/returns/r_1/filed/history");
  await userEvent.click(within(await screen.findByRole("radiogroup", { name: say("history.paid") })).getByRole("radio", { name: say("yes") }));
  await userEvent.click(screen.getByRole("radio", { name: say("history.payment.after_filing") }));
  await userEvent.type(screen.getByRole("textbox", { name: say("history.payment.amount") }), "600");
  const [sentOn, paidOn] = [screen.getByLabelText(say("history.filed_on")), screen.getByLabelText(say("history.payment.date"))];
  for (const field of [sentOn, paidOn]) {
    expect(field).toHaveAttribute("min", "2026-01-01");
    expect(field.getAttribute("max")).toMatch(/^20\d\d-\d\d-\d\d$/);
    for (const day of ["2062-04-10", "2025-12-31"]) {
      fireEvent.change(field, { target: { value: day } });
      await userEvent.click(button("history.save"));
      expect(sent, day).toEqual([]);
      expect(field).toBeInvalid();
      expect(field).toHaveAccessibleDescription(expect.stringContaining(say("history.problem.impossible_date", { year: 2025 })));
    }
    fireEvent.change(field, { target: { value: "2026-04-10" } });
  }
  // A server with another clock can still refuse one.
  filed.next = refuse(422, "invalid_request", { fields: ["body.history.payments.0.paid_on"] });
  await userEvent.click(button("history.save"));
  await waitFor(() => expect(paidOn).toBeInvalid());
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"), { selector: "p.font-semibold" });
  expect(lastPut().body).toMatchObject({ history: { filed_on: "2026-04-10", payments: [{ paid_on: "2026-04-10" }] } });
});

test("why the refund differs is not asked where the changed figures explain it, and always where the results ask", async () => {
  withLines({ "34": "1109.00", "35a": "1109.00" });
  filed.change({ history: { ...filed.history, refund_received: "1109.00", irs_changed: true } });
  const refund = async () => screen.findByRole("textbox", { name: say("history.refund") });
  await open("/returns/r_1/filed/history");
  await refund();
  expect(screen.queryByText(say("history.refund_difference"))).toBeNull();
  await userEvent.clear(await refund());
  await userEvent.type(await refund(), "1019");
  expect(screen.getByText(say("history.refund_difference"))).toBeVisible();
  await userEvent.type(screen.getByRole("textbox", { name: say("history.adjusted.total_tax") }), "5000");
  await userEvent.type(screen.getByRole("textbox", { name: say("history.adjusted.total_payments") }), "6019");
  expect(screen.queryByText(say("history.refund_difference"))).toBeNull();
  expect(screen.getByRole("textbox", { name: say("history.adjusted.owed") })).toHaveAccessibleDescription(say("history.adjusted.owed_letter"));
  await userEvent.click(button("doc.discard"));

  filed.checkup = { ...ROUTES.checkup_differences, unable: [{ code: "refund_difference_unexplained", params: {} }] };
  go("/returns/r_1/filed");
  await screen.findByRole("link", { name: say("filed.lines.go") });
  go("/returns/r_1/filed/history");
  expect(await screen.findByText(say("history.refund_difference"))).toBeVisible();
});

test("the statement of a joint return is asked for only where one was needed", async () => {
  const name = { name: say("history.joint_statement") };
  await open("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  await act(async () => {});
  expect(screen.queryByRole("radiogroup", name)).toBeNull();
  const view = ROUTES.checkup_differences;
  filed.checkup = { ...view, form_check: { ...view.form_check, code: "joint_statement_unknown", statement: true } };
  go("/returns/r_1/filed");
  await screen.findByRole("link", { name: say("filed.typed.action") });
  go("/returns/r_1/filed/history");
  const group = within(await screen.findByRole("radiogroup", name));
  expect(group.getByRole("radio", { name: say("history.not_answered") })).toBeChecked();
  await userEvent.click(group.getByRole("radio", { name: say("yes") }));
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"), { selector: "p.font-semibold" });
  expect(lastPut().body).toMatchObject({ history: { joint_statement: true } });
});

test("earlier years are asked about only when interest from abroad was left out", async () => {
  const name = { name: say("history.abroad_before") };
  await open("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  await act(async () => {});
  expect(screen.queryByRole("radiogroup", name)).toBeNull();
  const view = structuredClone(ROUTES.checkup_differences);
  view.interest_abroad_in_doubt = true;
  filed.checkup = view;
  go("/returns/r_1/filed");
  await screen.findByRole("link", { name: say("filed.typed.action") });
  go("/returns/r_1/filed/history");
  const group = within(await screen.findByRole("radiogroup", name));
  await userEvent.click(group.getByRole("radio", { name: say("history.abroad_before.no") }));
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"), { selector: "p.font-semibold" });
  expect(lastPut().body).toMatchObject({ history: { abroad_before: "no" } });
});

test("whether all interest was there, and Form 8938 with it, is asked only where the checkup needs it", async () => {
  const [full, form] = [{ name: say("history.interest_in_full") }, { name: say("history.form_8938_sent") }];
  await open("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  await act(async () => {});
  for (const name of [full, form]) expect(screen.queryByRole("radiogroup", name)).toBeNull();
  const view = structuredClone(ROUTES.checkup_differences);
  Object.assign(view, { other_rate: "asked", interest_abroad_in_doubt: true });
  view.computed!.notes.push({ code: "form_8938_due", params: {} });
  filed.checkup = view;
  go("/returns/r_1/filed");
  await screen.findByRole("link", { name: say("filed.typed.action") });
  go("/returns/r_1/filed/history");
  await userEvent.click(within(await screen.findByRole("radiogroup", full)).getByRole("radio", { name: say("yes") }));
  await userEvent.click(within(await screen.findByRole("radiogroup", form)).getByRole("radio", { name: say("history.form_8938_sent.no") }));
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"), { selector: "p.font-semibold" });
  expect(lastPut().body).toMatchObject({ history: { interest_in_full: true, form_8938_sent: "no" } });
});

test("a question that follows from the answer about the interest is there once it is saved", async () => {
  const view = structuredClone(ROUTES.checkup_differences);
  filed.checkup = { ...view, other_rate: "asked", interest_abroad_in_doubt: false };
  await open("/returns/r_1/filed/history");
  const full = within(await screen.findByRole("radiogroup", { name: say("history.interest_in_full") }));
  const before = { name: say("history.abroad_before") };
  expect(screen.queryByRole("radiogroup", before)).toBeNull();
  await userEvent.click(full.getByRole("radio", { name: say("no") }));
  filed.checkup = { ...view, other_rate: null, interest_abroad_in_doubt: true };
  await userEvent.click(button("history.save"));
  const next = await screen.findByRole("button", { name: say("history.asked_now") });
  await userEvent.click(next);
  const asked = within(screen.getByRole("radiogroup", before));
  expect(asked.getAllByRole("radio")[0]).toHaveFocus();
  await userEvent.click(asked.getByRole("radio", { name: say("history.abroad_before.no") }));
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"), { selector: "p.font-semibold" });
  expect(screen.queryByRole("button", { name: say("history.asked_now") })).toBeNull();
});

test("what was typed about a W-2 that is gone is not sent, and cannot stand in the way", async () => {
  const gone = "d_00000000000000ff";
  historyDrafts.keep("r_1", DRAFT, {
    ...historyDraft(filed.history), extended: true, fica: { [gone]: { social_security: "12", medicare: "", repaid: "5" } },
  });
  await open("/returns/r_1/filed/history");
  await screen.findByRole("radiogroup", { name: say("history.extended") });
  await act(async () => {});
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"), { selector: "p.font-semibold" });
  expect(lastPut().body).toMatchObject({ history: { extended: true, fica_parts: {}, fica_repaid: {} } });
});

test("an amount about a W-2 that the server refuses is marked at its field", async () => {
  const [w2] = filed.checkup.documents;
  historyDrafts.keep("r_1", DRAFT, { ...historyDraft(filed.history), fica: { [w2!.id]: { social_security: "999884586", medicare: "5", repaid: "" } } });
  filed.next = refuse(422, "invalid_request", { fields: ["body.history.fica_parts.*.social_security"] });
  await open("/returns/r_1/filed/history");
  const field = await screen.findByRole("textbox", { name: say("history.fica_parts.social_security") });
  await userEvent.click(button("history.save"));
  await waitFor(() => expect(field).toBeInvalid());
  expect(field).toHaveAccessibleDescription(expect.stringContaining(say("history.problem.refused")));
  expect(screen.getByRole("textbox", { name: say("history.fica_parts.medicare") })).toBeValid();
  await userEvent.clear(field);
  await userEvent.type(field, "12");
  expect(field).toBeValid();
});

test("a line that counts children has no dollar sign and no cents, here and in another window's version", async () => {
  // As a PDF gives them: when a return is typed, these lines are not asked for.
  const from = (amount: string) => ({ state: "amount" as const, amount, how: "field" as const, page: 5, confirm: false });
  const read = (children: string) => ({ ...ROUTES.filed.filed!, lines: { ...ROUTES.filed.filed!.lines, sched_8812: { "4": from(children), "5": from("4400.00") } } });
  filed.change({ filed: read("2.00") });
  await open("/returns/r_1/filed/lines");
  await heading("filed.lines.title");
  const [count, amount] = [line("4", "sched_8812"), line("5", "sched_8812")];
  expect(count).toHaveValue("2");
  expect(count.parentElement).not.toHaveTextContent("$");
  expect(amount).toHaveValue("4,400.00");
  expect(amount.parentElement).toHaveTextContent("$");
  await userEvent.clear(count);
  await userEvent.type(count, "3{Enter}");
  expect(count).toHaveValue("3");
  await userEvent.click(button("filed.save"));
  await screen.findByText(say("filed.saved"), { selector: "p.font-semibold" });
  expect((lastPut().body as unknown as FiledInput).lines.sched_8812!["4"]).toMatchObject({ amount: "3.00", how: "typed" });

  await userEvent.clear(count);
  await userEvent.type(count, "4");
  filed.change({ filed: read("1.00") });
  await userEvent.click(button("filed.save"));
  expect(await screen.findByRole("alert")).toHaveTextContent(/line 4: 1(?!\d)/);
});

test.each(LANGUAGES)("a split year in a checkup says what comes next, and an earlier choice is not an open question, in %s", async (lang) => {
  language = lang;
  const limits = { tax_year: 2025, within: true, outside: [], inputs_open: 0 };
  fake.conclusion = { status: "dual_status", return_form: "dual_status", definitive: true, reason_codes: ["dual_status_year"], missing: [], limits };
  await open("/returns/r_1/identity/result");
  expect(await screen.findByText(say("limits.checkup.body"))).toBeVisible();
  expect(screen.queryByText(say("limits.title"))).toBeNull();
  await clean();
  fake.conclusion = { status: "undetermined", return_form: "undetermined", definitive: false, reason_codes: ["section_6013_election_continues"], missing: [], limits: null };
  go("/returns/r_1");
  await screen.findAllByRole("heading", { level: 2 });
  go("/returns/r_1/identity/result");
  expect(await screen.findByRole("heading", { level: 2, name: say("conclusion.choice_continues.title") })).toBeVisible();
  expect(screen.getByText(say("conclusion.choice_continues.body", { year: 2025 }))).toBeVisible();
  expect(screen.queryByText(say("conclusion.undetermined.title"))).toBeNull();
  await clean();
});

test("the share of a W-2 to look up has its dates, and saving it leads to where something is left to do", async () => {
  answerAll();
  const view = ROUTES.checkup_differences;
  const share = {
    code: "split_needed", params: { periods: [{ start: "2025-01-01", end: "2025-09-30" }] }, document_id: view.documents[0]!.id, at_most: "6426.00", repaid: "0.00",
    exempt: [{ status: "F-1", start: "2025-01-01", end: "2025-09-30" }], social_security: null, medicare: null, additional_medicare: null,
    due: [], withheld: null, amount: null, conditions: [],
  };
  for (const [computed, part, path] of [[null, "checkup.part.questions", "questions"], [view.computed, "checkup.part.results", "checkup"]] as const) {
    filed.checkup = { ...view, computed, fica: { ...view.fica, findings: [share] } };
    await (computed === null ? open("/returns/r_1/filed/history") : go("/returns/r_1/filed/history"));
    const parts = within(await screen.findByRole("group", { name: say("history.fica_parts_when", { time: "Jan 1, 2025 to Sep 30, 2025" }) }));
    const social = parts.getByRole("textbox", { name: say("history.fica_parts.social_security") });
    const medicare = parts.getByRole("textbox", { name: say("history.fica_parts.medicare") });
    for (const [field, amount] of [[social, computed === null ? "3906" : "3900"], [medicare, "913.50"]] as const) {
      await userEvent.clear(field);
      await userEvent.type(field, amount);
    }
    await userEvent.click(button("history.save"));
    const next = await screen.findByRole("link", { name: say("interview.next", { title: say(part) }) });
    expect(next).toHaveAttribute("href", `#/returns/r_1/${path}`);
    go("/returns/r_1/filed");
    await screen.findByRole("link", { name: say("history.change") });
  }
});

test("from the documents a checkup leads on to the filed return", async () => {
  const next = { name: say("interview.next", { title: say("checkup.part.filed") }) };
  await open("/returns/r_1/documents");
  expect(await screen.findByRole("link", next)).toHaveAttribute("href", "#/returns/r_1/filed");
  go("/returns/r_1/documents/new/1099-INT");
  await userEvent.type(await screen.findByRole("textbox", { name: /^Box 1 / }), "12");
  await userEvent.click(screen.getByRole("radio", { name: say("doc.owner.taxpayer") }));
  expect(screen.queryByRole("link", next)).toBeNull();
  await userEvent.click(button("doc.save"));
  expect(await screen.findByRole("link", next)).toHaveAttribute("href", "#/returns/r_1/filed");
  fake.documents = [];
  go("/settings");
  await heading("settings.title");
  go("/returns/r_1/documents");
  await screen.findByText(say("doc.empty.title"));
  expect(screen.queryByRole("link", next)).toBeNull();
});

test.each([["checkup", 2025], ["new", 2026]] as const)("in a %s return of %i, what comes later is listed only where forms will be filled", async (kind, year) => {
  rows = [{ ...rows[0]!, kind, year }];
  await open("/returns/r_1/identity/result");
  await screen.findByRole("heading", { name: kind === "checkup" ? say("interview.next", { title: say("checkup.part.filed") }) : say("interview.after.title") });
  expect(screen.queryByRole("heading", { name: say("later.title") }) === null).toBe(kind === "checkup");
  go("/returns/r_1/documents");
  await screen.findByRole("heading", { name: say("doc.entered") });
  const next = { name: say("interview.next", { title: say("checkup.part.filed") }) };
  if (kind === "checkup") expect(await screen.findByRole("link", next)).toBeVisible();
  else expect(screen.queryByRole("link", next)).toBeNull();
});

test("a corrected line can be below zero, a corrected total cannot, and each says so in its own words", async () => {
  await open("/returns/r_1/filed/history");
  await userEvent.click(within(await screen.findByRole("radiogroup", { name: say("history.irs_changed") })).getByRole("radio", { name: say("yes") }));
  await userEvent.click(button("history.adjusted.columns"));
  const total = screen.getByRole("textbox", { name: say("history.adjusted.total_tax") });
  const [column] = ROUTES.filed.adjusted_lines;
  const field = document.getElementById(`history-irs_adjusted.columns.${column}`) as HTMLInputElement;
  await userEvent.type(total, "-5");
  await userEvent.type(field, "12x");
  await userEvent.click(button("history.save"));
  expect(sent).toEqual([]);
  expect(total).toHaveAccessibleDescription(`${say("history.adjusted.total_tax_letter")} ${say("history.problem.money")}`);
  expect(field).toHaveAccessibleDescription(say("history.problem.signed"));
  await userEvent.clear(total);
  await userEvent.clear(field);
  await userEvent.type(field, "-500");
  await userEvent.click(button("history.save"));
  await screen.findByText(say("history.saved"), { selector: "p.font-semibold" });
  expect(lastPut().body).toMatchObject({ history: { irs_changed: true, irs_adjusted: { total_tax: null, columns: { [column!]: "-500.00" } } } });
});

test("removing the return says that the history goes too", async () => {
  filed.change({ filed: ROUTES.filed.filed, history: ROUTES.filed.history });
  await open("/returns/r_1/filed");
  await userEvent.click(await screen.findByRole("button", { name: say("filed.delete") }));
  expect(screen.getByRole("dialog")).toHaveTextContent(say("filed.delete.body"));
  await userEvent.click(button("filed.delete.confirm"));
  await screen.findByRole("link", { name: say("filed.typed.action") });
  expect(filed.filed).toBeNull();
});

test("a file that cannot be read can be removed", async () => {
  const handle = filed.handle.bind(filed);
  let damaged = true;
  filed.handle = (method, rest, body) => {
    if (method === "DELETE") damaged = false;
    return damaged && rest === "/filed" ? refuse(409, "filed_damaged") : handle(method, rest, body);
  };
  await open("/returns/r_1/filed");
  await screen.findByText(say("filed.damaged.title"));
  await userEvent.click(button("filed.delete"));
  await userEvent.click(button("filed.delete.confirm"));
  await screen.findByRole("link", { name: say("filed.typed.action") });
});

test("for another kind of return these pages say they are not part of it", async () => {
  rows = [{ ...rows[0]!, kind: "new", year: 2026 }];
  await open("/returns/r_1/filed/lines");
  await heading("checkup.not_here.title");
  expect(screen.getAllByRole("link", { name: say("nav.calculation") })[0]).toHaveAttribute("href", "#/calculation");
});

test("a checkup asks for the return that was sent, then the documents, then the questions", async () => {
  const papers = fake.documents;
  fake.answers.clear();
  fake.documents = [];
  await open("/returns/r_1");
  const next = async (key: MessageKey) => {
    go("/settings");
    await heading("settings.title");
    go("/returns/r_1");
    await screen.findByRole("heading", { level: 2, name: say(key) });
  };
  await screen.findByRole("heading", { level: 2, name: say("return.next.filed.title") });
  const parts = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
  expect(parts.slice(0, 3)).toEqual((["checkup.part.filed", "nav.documents", "nav.identity"] as const).map((key) => say(key)));
  filed.change({ filed: ROUTES.filed.filed, history: ROUTES.filed.history });
  await next("return.next.documents.title");
  expect(screen.getByText(say("return.next.documents.body.checkup"))).toBeVisible();
  fake.documents = papers;
  await next("return.next.identity.title");
  expect(screen.getByText(say("return.next.identity.body.checkup"))).toBeVisible();
});

test("the overview has six parts and leads on from one to the next", async () => {
  answerAll();
  const next = async (key: MessageKey, change: () => void) => {
    change();
    go("/settings");
    await heading("settings.title");
    go("/returns/r_1");
    await screen.findByRole("heading", { level: 2, name: say(key) });
  };
  await open("/returns/r_1");
  await screen.findByRole("heading", { level: 2, name: say("return.next.filed.title") });
  for (const key of ["nav.identity", "nav.documents", "checkup.part.filed", "checkup.part.questions", "checkup.part.results", "nav.forms"] as const)
    expect(screen.getByRole("heading", { level: 3, name: say(key) })).toBeVisible();
  const menu = within(screen.getAllByRole("navigation", { name: say("nav.label") })[0]!);
  expect(menu.queryByRole("link", { name: say("nav.calculation") })).toBeNull();
  expect(menu.getByRole("link", { name: say("checkup.part.results") })).toHaveAttribute("href", "#/returns/r_1/checkup");
  await clean();
  await next("return.next.confirm.title", () => filed.change({ filed: { ...ROUTES.filed.filed!, to_confirm: [{ form: "f1040", line: "1a" }] } }));
  await next("return.next.history.title", () => filed.change({ filed: ROUTES.filed.filed }));
  await next("return.next.questions.title", () => filed.change({ history: ROUTES.filed.history }));
  await next("return.next.results.title", () => void (filed.sheet = structuredClone(ROUTES.questions_answered)));
});

test.each(["", "/identity", "/identity/status", "/identity/result", "/documents", "/documents/new", "/documents/new/W-2", "/documents/:doc", "/filed", "/filed/lines",
  "/filed/history", "/questions", "/checkup", "/checkup/f1040.25a", "/checkup/amend"])("the menu of a checkup has its parts, also after a reload on r_1%s", async (rest) => {
  await open(`/returns/r_1${rest.replace(":doc", fake.documents[0]!.id)}`);
  const menu = within(screen.getAllByRole("navigation", { name: say("nav.label") })[0]!);
  for (const key of ["checkup.part.filed", "checkup.part.questions", "checkup.part.results"] as const)
    expect(await menu.findByRole("link", { name: say(key) })).toBeVisible();
  expect(menu.queryByRole("link", { name: say("nav.calculation") })).toBeNull();
});

test("Calculation in the menu opens the only checkup, or says how to start one", async () => {
  rows = [{ ...rows[0]!, id: "r_2", kind: "new", year: 2026 }];
  await open("/calculation");
  await screen.findByText(say("pick.calculation.none.title"));
  rows = [...rows, { ...rows[0]!, id: "r_1", kind: "checkup", year: 2025 }];
  go("/returns");
  await heading("returns.title");
  go("/calculation");
  await waitFor(() => expect(window.location.hash).toBe("#/returns/r_1/checkup"));
});

test("lines stand in the order of the form and are named by its numbers", () => {
  expect(inOrder(["9", "1z", "10", "1a", "25a", "2b"])).toEqual(["1a", "1z", "2b", "9", "10", "25a"]);
  expect(lineNumber("short_term.2.d")).toBe("2(d)");
  expect(lineNumber("25a")).toBe("25a");
});
