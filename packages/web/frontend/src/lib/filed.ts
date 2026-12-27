import { formKey } from "@/i18n/lines";
import type { LineRef } from "@/components/checkup/types";
import {
  api, ApiError, type Filed, type FiledInput, type FiledLine, type FiledRecord, type FilingHistory, type KeyLine, type MainForm,
  type Note, type Preview,
} from "@/lib/api";
import { isDay, today } from "@/lib/days";
import { draftBox } from "@/lib/drafts";
import { subtract } from "@/lib/format";
import { printMoney, readMoney } from "@/lib/money";

// ── the lines of the return, as they are typed ─────────────────────────────
/** One line on the page. Neither text nor `blank`: nobody has looked at it, and it is not sent. */
export type LineDraft = {
  text: string;
  blank: boolean;
  /** What the server or the PDF has for it. It is sent back as it is while nothing here differs from it. */
  read?: FiledLine;
  /** Said to be the same as on the paper. Only a line that was read needs it. */
  same: boolean;
};
export type FiledDraft = {
  form: MainForm | "";
  status: string;
  /** The checkbox a PDF's filing status was read from: it needs confirming like a line. */
  statusBox?: { name: string; status: string };
  statusSame: boolean;
  lines: Record<string, Record<string, LineDraft>>;
  boxes: Filed["boxes"];
  copies: string[];
  /** What the reader had to say about a PDF. */
  notices: Note[];
  /** The saved lines this began from, to see when another window changed them. */
  base: string;
};
export const MAIN_FORMS: MainForm[] = ["1040", "1040-NR"];
const MAIN_KEYS = MAIN_FORMS.map(formKey);
export const isMain = (form: string) => MAIN_KEYS.includes(form);
export const EMPTY_LINE: LineDraft = { text: "", blank: false, same: false };

export const baseOf = (record: Pick<FiledRecord, "filed">) => JSON.stringify(record.filed);

const STATUS_BOX = /^filing_status\./;

export function draftFrom(filed: Filed | null, base: string, notices: Note[] = []): FiledDraft {
  if (filed === null)
    return { form: "", status: "", statusSame: false, lines: {}, boxes: {}, copies: [], notices, base };
  const main = filed.form ? formKey(filed.form) : "";
  const said = filed.confirmed[main]?.find((name) => STATUS_BOX.test(name));
  const box = said ?? filed.to_confirm.find((at) => at.form === main && STATUS_BOX.test(at.line))?.line;
  const line = (form: string, name: string, read: FiledLine): LineDraft => ({
    text: read.amount === null ? "" : printMoney(read.amount),
    blank: read.state === "blank",
    read,
    same: filed.confirmed[form]?.includes(name) ?? false,
  });
  return {
    form: filed.form ?? "",
    status: filed.filing_status ?? "",
    statusBox: box !== undefined && filed.filing_status ? { name: box, status: filed.filing_status } : undefined,
    statusSame: said !== undefined,
    lines: Object.fromEntries(
      Object.entries(filed.lines).map(([form, rows]) => [
        form,
        Object.fromEntries(Object.entries(rows).map(([name, read]) => [name, line(form, name, read)])),
      ]),
    ),
    boxes: filed.boxes,
    copies: filed.copies,
    notices,
    base,
  };
}

/** The line still says what was read. */
export const untouched = (line: LineDraft): line is LineDraft & { read: FiledLine } =>
  line.read !== undefined && line.blank === (line.read.state === "blank") && readMoney(line.text) === (line.read.amount ?? "");
/** Read, and it does not count until the person says it is the same as on the paper. */
export const needsLook = (line: LineDraft) => untouched(line) && line.read.confirm && line.read.state !== "unread";
export const waits = (line: LineDraft) => needsLook(line) && !line.same;
export const isUnread = (line: LineDraft) => untouched(line) && line.read.state === "unread";
/** Some of it came from a PDF: the person compares it with the paper instead of typing it. */
export const isRead = ({ notices, lines }: FiledDraft) =>
  notices.length > 0 || Object.values(lines).some((rows) => Object.values(rows).some(({ read }) => read !== undefined && read.how !== "typed"));
export const isBad = (line: LineDraft) => readMoney(line.text) === undefined;
export const isEmpty = (line: LineDraft) => line.text.trim() === "" && !line.blank && !isUnread(line);

/** Of the two main forms only the chosen one counts; the other one's lines stay in the draft in case of a slip. */
const formsOf = (draft: FiledDraft) => Object.keys(draft.lines).filter((form) => !isMain(form) || form === formKey(draft.form));

export const statusWaits = (draft: FiledDraft) =>
  draft.statusBox !== undefined && draft.statusBox.status === draft.status && !draft.statusSame;
/** What needs a look, by how many ticks that takes: one for each entry and for the filing status, and one for all blank
 *  lines of a form together. `begun`: at least one of them is there. */
export function ticksOf(draft: FiledDraft): { count: number; entries: number; blank: number; begun: boolean } {
  const rows = formsOf(draft).map((form) => Object.values(draft.lines[form]!));
  const open = rows.map((lines) => lines.filter(waits));
  const blank = open.map((lines) => lines.filter((line) => line.blank).length);
  const entries = open.flat().filter((line) => !line.blank).length + (statusWaits(draft) ? 1 : 0);
  return {
    count: entries + blank.filter((lines) => lines > 0).length,
    entries,
    blank: blank.reduce((sum, lines) => sum + lines, 0),
    begun: draft.statusSame || rows.flat().some((line) => needsLook(line) && line.same),
  };
}

export function toInput(draft: FiledDraft): { input: FiledInput; bad: LineRef[] } {
  const input: FiledInput = {
    form: draft.form || null,
    filing_status: draft.status || null,
    lines: {},
    boxes: Object.fromEntries(Object.entries(draft.boxes).filter(([form]) => !isMain(form) || form === formKey(draft.form))),
    copies: draft.copies,
    confirmed: {},
  };
  const bad: LineRef[] = [];
  for (const form of formsOf(draft)) {
    const rows: Record<string, FiledLine> = {};
    const confirmed: string[] = [];
    for (const [name, row] of Object.entries(draft.lines[form]!)) {
      const amount = readMoney(row.text);
      if (untouched(row)) {
        rows[name] = row.read;
        if (row.same && row.read.confirm) confirmed.push(name);
      } else if (amount === undefined) bad.push({ form, line: name });
      else if (row.blank || amount)
        rows[name] = { state: row.blank ? "blank" : "amount", amount: row.blank ? null : amount, how: "typed", page: null, confirm: false };
    }
    if (Object.keys(rows).length > 0) input.lines[form] = rows;
    if (confirmed.length > 0) input.confirmed[form] = confirmed;
  }
  if (draft.statusBox && draft.statusSame && draft.statusBox.status === draft.status) {
    const main = formKey(draft.form);
    input.confirmed[main] = [...(input.confirmed[main] ?? []), draft.statusBox.name];
  }
  return { input, bad };
}

const canonical = (draft: FiledDraft): string => {
  const { input, bad } = toInput(draft);
  const lines = Object.entries(input.lines).flatMap(([form, rows]) =>
    Object.entries(rows).map(([name, { state, amount, how }]) => [form, name, state, amount, how].join("|")),
  );
  const confirmed = Object.entries(input.confirmed).flatMap(([form, names]) => names.map((name) => `${form}|${name}`));
  const unreadable = bad.map(({ form, line }) => [form, line, draft.lines[form]![line]!.text]);
  return JSON.stringify([input.form, input.filing_status, lines.sort(), confirmed.sort(), unreadable, input.copies]);
};
/** Whether two drafts would save the same return. */
export const sameReturn = (a: FiledDraft, b: FiledDraft) => canonical(a) === canonical(b);

/** Where the other version of the return says something else: each line with what it has there. */
export function otherLines(draft: FiledDraft, other: FiledDraft): { form: string; line: string; there: FiledLine | undefined }[] {
  const [mine, theirs] = [toInput(draft).input.lines, toInput(other).input.lines];
  const forms = [...new Set([...Object.keys(mine), ...Object.keys(theirs)])];
  return forms.flatMap((form) => {
    const names = inOrder([...new Set([...Object.keys(mine[form] ?? {}), ...Object.keys(theirs[form] ?? {})])]);
    return names.flatMap((line) => {
      const [here, there] = [mine[form]?.[line], theirs[form]?.[line]];
      return here?.state === there?.state && here?.amount === there?.amount ? [] : [{ form, line, there }];
    });
  });
}

/** Lines as they stand on the form. A browser puts the keys "9" and "15" of an object before "1a". Names that do not
 *  begin with a number keep the order they came in, part by part ("short_term.", then "long_term."), before the numbers. */
export function inOrder(lines: string[]): string[] {
  const parts: string[] = [];
  const split = lines.map((line) => {
    const [, part = "", rest = ""] = /^([^\d]*)(.*)$/.exec(line)!;
    if (part !== "" && !parts.includes(part)) parts.push(part);
    return { line, part, rest };
  });
  const rank = (part: string) => (part === "" ? parts.length : parts.indexOf(part));
  return split
    .sort((a, b) => rank(a.part) - rank(b.part) || a.rest.localeCompare(b.rest, "en", { numeric: true }))
    .map(({ line }) => line);
}

/** "2(d)" for "short_term.2.d", "22a(ii)" for "22a.ii": the number a person finds on the paper. "" for an entry of a list. */
export function lineNumber(line: string): string {
  const cell = /^(?:[a-z_]+\.)?(\d+[a-z]?)(?:\.row\d+)?\.([a-h]|i+)$/.exec(line);
  return cell ? `${cell[1]}(${cell[2]})` : (/^\d+[a-z]*/.exec(line)?.[0] ?? "");
}

/** The lines TaxFill asks for on a form, with the label printed there. */
export const keyLinesOf = (record: FiledRecord, form: string): KeyLine[] =>
  record.key_lines[MAIN_FORMS.find((name) => formKey(name) === form) ?? form] ?? [];

/** A PDF of schedules is added to what is there; the other way round, a return joins schedules that came first. */
export const adds = (before: FiledDraft, preview: Preview) => preview.form === null || before.form === "";
/** What a line says, blank as 0; undefined where nothing is entered, or nothing could be read. */
const says = (line: LineDraft | undefined) => (line?.blank ? "0.00" : (line && (readMoney(line.text) ?? line.text)) || undefined);
const clash = (mine: LineDraft | undefined, read: LineDraft | undefined) =>
  says(mine) !== undefined && says(read) !== undefined && says(mine) !== says(read);
/** The forms on which the PDF would replace an entry with another one. */
export const replaced = (before: FiledDraft, preview: Preview): string[] => {
  const read = draftFrom(preview, "").lines;
  return Object.keys(read).filter((form) => Object.keys(read[form]!).some((line) => clash(before.lines[form]?.[line], read[form]![line])));
};
export function withPreview(before: FiledDraft | undefined, preview: Preview, base: string): FiledDraft {
  const read = draftFrom(preview, before?.base ?? base, preview.notices);
  if (before === undefined || !adds(before, preview)) return read;
  const main = preview.form === null ? before : read;
  /** Of a schedule that is here already, what the PDF does not contradict stays as it was entered, with its tick. */
  const join = (form: string) =>
    Object.entries(before.lines[form] ?? {}).filter(([name, line]) => says(line) !== undefined && !clash(line, read.lines[form]![name]));
  return {
    ...main,
    lines: {
      ...before.lines,
      ...Object.fromEntries(Object.entries(read.lines).map(([form, rows]) => [form, { ...rows, ...Object.fromEntries(join(form)) }])),
    },
    boxes: { ...before.boxes, ...read.boxes },
    copies: [...new Set([...before.copies, ...read.copies])],
    notices: [...before.notices.filter((old) => !read.notices.some((note) => JSON.stringify(note) === JSON.stringify(old))), ...read.notices].filter(
      ({ code }) => code !== "main_form_missing" || main.form === "",
    ),
  };
}

/** Lines that nothing is entered for become blank ones. */
const withBlank = (draft: FiledDraft, lines: LineRef[]): FiledDraft =>
  lines.reduce((next, { form: key, line }) => {
    const form = formKey(key);
    const row = next.lines[form]?.[line] ?? EMPTY_LINE;
    if (row.text.trim() !== "") return next;
    return { ...next, lines: { ...next.lines, [form]: { ...next.lines[form], [line]: { ...row, blank: true, same: true } } } };
  }, draft);

// ── what happened afterwards ───────────────────────────────────────────────
/** `interest`: how much of the payment was interest and penalties. The bill for a later payment has some in it. */
export type PaymentDraft = { kind: "with_return" | "after_filing" | ""; amount: string; paid_on: string; interest: string };
export type HistoryDraft = {
  filed_on: string;
  extended: boolean | null;
  abroad: boolean | null;
  disaster: boolean | null;
  disaster_until: string;
  paid: boolean | null;
  payments: PaymentDraft[];
  refund_received: string;
  refund_difference: "treasury_offset" | "not_yet_issued" | "";
  irs_changed: boolean | null;
  amended_before: boolean | null;
  adjusted: Record<(typeof ADJUSTED)[number], string>;
  columns: Record<string, string>;
  spouse_filed: boolean | null;
  joint_statement: boolean | null;
  abroad_before: FilingHistory["abroad_before"];
  interest_in_full: boolean | null;
  form_8938_sent: FilingHistory["form_8938_sent"];
  fica: Record<string, { social_security: string; medicare: string; repaid: string }>;
  base: string;
};
export const ADJUSTED = ["total_tax", "total_payments", "overpaid", "owed"] as const;
export const EMPTY_PAYMENT: PaymentDraft = { kind: "", amount: "", paid_on: "", interest: "" };
export const EMPTY_FICA = { social_security: "", medicare: "", repaid: "" };

const shown = (amount: string | null | undefined) => (amount ? printMoney(amount) : "");
export function historyDraft(history: FilingHistory): HistoryDraft {
  const documents = new Set([...Object.keys(history.fica_parts), ...Object.keys(history.fica_repaid)]);
  return {
    filed_on: history.filed_on ?? "",
    extended: history.extended,
    abroad: history.abroad,
    disaster: history.disaster,
    disaster_until: history.disaster_until ?? "",
    paid: history.payments && history.payments.length > 0,
    payments: (history.payments ?? []).map((p) => ({ ...p, amount: printMoney(p.amount), interest: shown(p.interest) })),
    refund_received: shown(history.refund_received),
    refund_difference: history.refund_difference ?? "",
    irs_changed: history.irs_changed,
    amended_before: history.amended_before,
    adjusted: Object.fromEntries(ADJUSTED.map((name) => [name, shown(history.irs_adjusted?.[name])])) as HistoryDraft["adjusted"],
    columns: Object.fromEntries(Object.entries(history.irs_adjusted?.columns ?? {}).map(([line, amount]) => [line, printMoney(amount)])),
    spouse_filed: history.spouse_filed,
    joint_statement: history.joint_statement,
    abroad_before: history.abroad_before,
    interest_in_full: history.interest_in_full,
    form_8938_sent: history.form_8938_sent,
    fica: Object.fromEntries(
      [...documents].map((id) => [
        id,
        {
          social_security: shown(history.fica_parts[id]?.social_security),
          medicare: shown(history.fica_parts[id]?.medicare),
          repaid: shown(history.fica_repaid[id]),
        },
      ]),
    ),
    base: JSON.stringify(history),
  };
}

export type FieldProblem = "money" | "signed" | "date" | "impossible_date" | "notice_date" | "kind" | "both" | "payments" | "interest";
type Span = { min: string; max: string };
/** The days on which a return for `year` can have been sent, or paid with it or after it. */
export const daysAfter = (year: number): Span => ({ min: `${year + 1}-01-01`, max: today() });
/** The days that a notice about a disaster can give for it: postponed_days() in checkup.py. */
export const noticeDays = (year: number): Span => ({ min: `${year + 1}-04-16`, max: `${year + 2}-12-31` });
/** The history to save, and the fields that cannot be read, by the names the server uses for them. */
export function toHistory(draft: HistoryDraft, days?: Span, notice?: Span): { history: FilingHistory; bad: Record<string, FieldProblem> } {
  const bad: Record<string, FieldProblem> = {};
  /** `below`: an amount that can be less than zero. */
  const money = (field: string, typed: string, below = false): string | null => {
    const amount = readMoney(typed);
    if (amount === undefined || (!below && amount.startsWith("-"))) bad[field] = below ? "signed" : "money";
    return amount || null;
  };
  const day = (field: string, typed: string, span = days, outside: FieldProblem = "impossible_date") => {
    if (typed !== "" && !isDay(typed)) bad[field] = "date";
    else if (typed !== "" && span && (typed < span.min || typed > span.max)) bad[field] = outside;
    return typed || null;
  };
  // Another answer than "yes" hides the rows and keeps them for a slip: they are nothing to send or to check then.
  const payments = (draft.paid ? draft.payments : []).map((row, i) => {
    const at = `payments.${i}`;
    if (row.kind === "") bad[`${at}.kind`] = "kind";
    if (row.paid_on === "") bad[`${at}.paid_on`] = "date";
    if (row.amount.trim() === "") bad[`${at}.amount`] = "money";
    const amount = money(`${at}.amount`, row.amount) ?? "";
    const interest = money(`${at}.interest`, row.interest);
    if (amount && interest && subtract(amount, interest)?.startsWith("-")) bad[`${at}.interest`] = "interest";
    return { kind: row.kind || "with_return", amount, paid_on: day(`${at}.paid_on`, row.paid_on) ?? "", interest } as const;
  });
  // "Yes" with no payment written down is not an answer, and not "none" either.
  if (draft.paid && payments.length === 0) bad.payments = "payments";
  const changed = draft.irs_changed === true || draft.amended_before === true;
  const adjusted = Object.fromEntries(ADJUSTED.map((name) => [name, changed ? money(`irs_adjusted.${name}`, draft.adjusted[name]) : null]));
  const columns = Object.entries(changed ? draft.columns : {}).flatMap(([line, typed]) => {
    const amount = money(`irs_adjusted.columns.${line}`, typed, true);
    return amount === null ? [] : [[line, amount]];
  });
  const history: FilingHistory = {
    filed_on: day("filed_on", draft.filed_on),
    extended: draft.extended,
    abroad: draft.abroad,
    disaster: draft.disaster,
    disaster_until: draft.disaster ? day("disaster_until", draft.disaster_until, notice, "notice_date") : null,
    payments: draft.paid === null ? null : payments,
    refund_received: money("refund_received", draft.refund_received),
    refund_difference: draft.refund_difference || null,
    irs_changed: draft.irs_changed,
    irs_adjusted:
      columns.length > 0 || Object.values(adjusted).some((amount) => amount !== null)
        ? ({ ...adjusted, columns: columns.length > 0 ? Object.fromEntries(columns) : null } as FilingHistory["irs_adjusted"])
        : null,
    amended_before: draft.amended_before,
    spouse_filed: draft.spouse_filed,
    joint_statement: draft.joint_statement,
    abroad_before: draft.abroad_before,
    interest_in_full: draft.interest_in_full,
    form_8938_sent: draft.form_8938_sent,
    fica_parts: {},
    fica_repaid: {},
  };
  for (const [id, row] of Object.entries(draft.fica)) {
    const [social_security, medicare] = [
      money(`fica_parts.${id}.social_security`, row.social_security),
      money(`fica_parts.${id}.medicare`, row.medicare),
    ];
    if (social_security !== null && medicare !== null) history.fica_parts[id] = { social_security, medicare };
    else if (social_security !== null) bad[`fica_parts.${id}.medicare`] ??= "both";
    else if (medicare !== null) bad[`fica_parts.${id}.social_security`] ??= "both";
    const repaid = money(`fica_repaid.${id}`, row.repaid);
    if (repaid !== null) history.fica_repaid[id] = repaid;
  }
  return { history, bad };
}
export const sameHistory = ({ base: _, ...a }: HistoryDraft, { base: __, ...b }: HistoryDraft) => JSON.stringify(a) === JSON.stringify(b);
export const isAnswered = (history: FilingHistory) =>
  Object.values(history).some((value) => value !== null && !(typeof value === "object" && !Array.isArray(value) && Object.keys(value).length === 0));

// ── drafts and saving ──────────────────────────────────────────────────────
export const filedDrafts = draftBox<FiledDraft>();
export const historyDrafts = draftBox<HistoryDraft>();
/** There is one of each to a return. */
export const DRAFT = "filed";

/**
 * Saves one half of the file, the lines or the history. The revision covers both, so it can be old because of the other
 * half: then it is sent again with the new one. Undefined when this half itself was changed somewhere else.
 */
export async function saveHalf(
  record: FiledRecord,
  half: (record: FiledRecord) => string,
  base: string,
  send: (revision: string) => Promise<FiledRecord>,
  reload: () => Promise<FiledRecord>,
): Promise<FiledRecord | undefined> {
  let now = record;
  for (let tries = 0; ; tries += 1) {
    try {
      return await send(now.revision);
    } catch (error) {
      if (!(error instanceof ApiError && error.code === "changed_elsewhere") || tries >= 5) throw error;
      now = await reload();
      if (half(now) !== base) return undefined;
    }
  }
}

/** Saves these lines as blank on the return, in one go: "are they all blank?" on the page of the draft. A line that has
 *  an amount keeps it. */
export async function saveBlank(id: string, lines: LineRef[]): Promise<FiledRecord> {
  const reload = () => api.filed(id);
  const record = await reload();
  const base = baseOf(record);
  const { input } = toInput(withBlank(draftFrom(record.filed, base), lines));
  const next = await saveHalf(record, baseOf, base, (revision) => api.saveFiled(id, revision, input), reload);
  if (!next) throw new ApiError("changed_elsewhere", 409);
  // What is typed and not saved stays, and knows these lines too.
  const typed = filedDrafts.get(id, DRAFT);
  if (typed) filedDrafts.keep(id, DRAFT, { ...withBlank(typed, lines), base: typed.base === base ? baseOf(next) : typed.base });
  return next;
}
