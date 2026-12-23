import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { translate, type MessageKey, type Params } from "../src/i18n";
import type { FiledInput, FilingHistory, Language, Preview, ReturnRow } from "../src/lib/api";
import { DRAFT, draftFrom, filedDrafts, historyDraft, historyDrafts, inOrder, lineNumber, toInput, withPreview } from "../src/lib/filed";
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
  rows = [{ id: "r_1", year: 2025, return_id: "checkup-1", kind: "checkup", stage: "empty", documents: 1, updated: null }];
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
  const text = document.querySelector("main")!.textContent!;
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
  const refund = screen.getByRole("textbox", { name: say("history.refund") });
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
  expect(screen.getByRole("textbox", { name: say("history.adjusted.owed") })).toHaveAccessibleDescription(say("history.adjusted.owed_help"));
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

test("a line that counts children has no dollar sign and no cents, here and in another window's version", async () => {
  // As a PDF gives them: when a return is typed, these lines are not asked for.
  const from = (amount: string) => ({ state: "amount" as const, amount, how: "field" as const, page: 5, confirm: false });
  const read = (children: string) => ({ ...ROUTES.filed.filed!, lines: { ...ROUTES.filed.filed!.lines, sched_8812: { "4": from(children), "5": from("4400.00") } } });
  filed.change({ filed: read("2.00") });
  await open("/returns/r_1/filed/lines");
  await screen.findByRole("button", { name: say("filed.save") });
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
  const view = ROUTES.checkup_differences;
  const share = {
    code: "split_needed", params: { periods: [{ start: "2025-01-01", end: "2025-09-30" }] }, document_id: view.documents[0]!.id, at_most: "6426.00", repaid: "0.00",
    exempt: [{ status: "F-1", start: "2025-01-01", end: "2025-09-30" }], social_security: null, medicare: null, additional_medicare: null,
    amount: null, conditions: [],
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
  await screen.findByRole("heading", { name: say("interview.after.title") });
  expect(screen.queryByRole("heading", { name: say("later.title") }) === null).toBe(kind === "checkup");
  go("/returns/r_1/documents");
  await screen.findByRole("heading", { name: say("doc.entered") });
  expect(screen.queryByRole("link", { name: say("interview.next", { title: say("checkup.part.filed") }) }) !== null).toBe(kind === "checkup");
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
  expect(total).toHaveAccessibleDescription(`${say("history.adjusted.total_tax_help")} ${say("history.problem.money")}`);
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

test("the overview has five parts and leads on from one to the next", async () => {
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
  for (const key of ["nav.identity", "nav.documents", "checkup.part.filed", "checkup.part.questions", "checkup.part.results"] as const)
    expect(screen.getByRole("heading", { level: 3, name: say(key) })).toBeVisible();
  expect(screen.queryByText(say("return.later"))).toBeNull();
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
