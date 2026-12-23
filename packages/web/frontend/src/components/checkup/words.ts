import { keyOr, type MessageKey, type Params } from "@/i18n";
import { formKey, lineName } from "@/i18n/lines";
import type { Interview, Note } from "@/lib/api";
import { statusName } from "@/lib/describe";
import { formatCount, formatDate, formatMoney } from "@/lib/format";
import { lineNumber } from "@/lib/filed";
import { checkupPath, documentsPath, filedPath, identityPath, questionsPath } from "@/lib/router";
import { questionText, type T } from "@/lib/text";
import type { CheckupView, Direction, LineRef, Problem, Reason, Ref } from "./types";

type Known = { id: string; year: number; documents: CheckupView["documents"]; interview?: Interview; counts?: CheckupView["count_lines"] };
type Place = "filed" | "lines" | "history" | "questions" | "documents" | "identity" | "results";

const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : [value]);
const DATES = new Set(["last_day", "counted_from", "test_met_on", "paid_on", "filed_on", "due"]);
const MONEY = new Set(["amount", "limit", "short_term", "long_term", "expected", "amount_limit", "refund", "paid"]);
/** Names in a sentence before "and N more". */
const SHOWN = 5;

/** The engine's codes, ids and line numbers in the reader's words: docs/dev/WEB_CONTRACT.md, "Text". */
export function makeWords(t: T, locale: string, { id, year, documents, interview, counts = {} }: Known) {
  const join = (parts: string[]) => [...new Set(parts)].join(t("list.separator"));
  /** For parts that have commas of their own. */
  const several = (parts: string[]) => [...new Set(parts)].join(t("answer.separator"));
  const money = (amount: string | null | undefined, options?: { sign?: boolean }) =>
    amount == null ? t("results.money.not_known") : formatMoney(amount, options);
  const isCount = (at: Ref | LineRef) => counts[at.form ?? ""]?.includes(at.line ?? "") ?? false;
  /** What stands on a line: dollars, or a number of children. */
  const amount = (at: Ref | LineRef, value: string, options?: { sign?: boolean }) =>
    isCount(at) ? formatCount(value, options) : formatMoney(value, options);
  const size = (amount: string) => formatMoney(amount.replace(/^[-+]/, ""));
  const day = (iso: unknown) => formatDate(String(iso), locale);
  const span = ({ start, end }: { start: string; end: string | null }) =>
    end === null ? t("answer.since", { from: day(start) }) : t("answer.span", { from: day(start), to: day(end) });
  const status = (name: unknown) => t(keyOr(`q.filing_status.option.${String(name)}`, "results.money.not_known"));

  // ── people, papers, questions ──
  const dependents = interview?.questions.find((q) => q.id === "dependents")?.value;
  const person = (who: unknown): string => {
    const name = String(who);
    const n = Number(/^dependent_(\d+)$/.exec(name)?.[1] ?? 0);
    if (n > 0) {
      const row = Array.isArray(dependents) ? (dependents[n - 1] as { name?: unknown } | undefined) : undefined;
      return typeof row?.name === "string" && row.name.trim() ? row.name.trim() : t("person.unnamed", { n });
    }
    if (name === "taxpayer" || name === "spouse") return t(`person.${name}`);
    if (name === "joint") return join([t("person.taxpayer"), t("person.spouse")]);
    return join(name.split("+").map(paper));
  };
  const paper = (doc: unknown): string => {
    const found = documents.find((d) => d.id === doc);
    if (!found) return t("doc.damaged.name");
    // A form goes by its number, a pay stub by its name.
    const kind = /\d/.test(found.kind) ? found.kind : t(keyOr(`kindname.${found.kind}`, "kindname.other"));
    return found.payer ? t("results.paper", { kind, payer: found.payer }) : kind;
  };
  const box = (key: unknown) => /^\d+[a-z]?(?=_|$)/.exec(String(key))?.[0] ?? String(key).replaceAll("_", " ");
  const paperBox = (ref: Ref) => t("results.box", { document: paper(ref.document_id), box: box(ref.box) });
  const split = (key: unknown, who = "taxpayer") => {
    const [, owner = who, name = String(key)] = /^([^.]+)\.(.+)$/.exec(String(key)) ?? [];
    return { id: name, owner };
  };
  const question = (key: unknown, who?: string) => {
    const { id: name, owner } = split(key, who);
    const text = questionText(t, { id: name, person: owner === "spouse" ? "spouse" : "taxpayer" }, "name", year);
    if (owner === "taxpayer") return text;
    return owner === "spouse" ? t("conclusion.spouse_fact", { name: text }) : t("answer.pair", { name: person(owner), value: text });
  };

  // ── forms and lines ──
  const form = (key: unknown) => {
    const text = keyOr(`form.short.${formKey(String(key))}`, "form.other");
    return text === "form.other" ? String(key) : t(text);
  };
  const name = (at: Ref | LineRef) => {
    const found = lineName(at.form ?? "", at.line ?? "");
    if (!found) return undefined;
    const text = t(found.name, found.params);
    return found.column ? t("line.with_column", { name: text, column: t(found.column) }) : text;
  };
  const row = (line: string) => /\.row0*(\d+)\./.exec(line)?.[1];
  /** "Form 1040, line 25a". An entry of a list has no number of its own and goes by its name. */
  const place = (at: Ref | LineRef): string => {
    const line = lineNumber(at.line ?? "");
    const called = name(at);
    if (line === "") return called ? t("answer.pair", { name: form(at.form), value: called }) : form(at.form);
    const entry = row(at.line ?? "");
    return entry ? t("line.place_row", { form: form(at.form), line, row: entry }) : t("line.place", { form: form(at.form), line });
  };
  /** The same where the name stands beside it. */
  const spot = (at: Ref | LineRef) => (lineNumber(at.line ?? "") === "" ? form(at.form) : place(at));
  /** The number alone, for a sentence that has the word "line". */
  const number = (line: unknown, of?: unknown) =>
    lineNumber(String(line)) || (name({ form: String(of ?? ""), line: String(line) }) ?? String(line));
  const numbers = (lines: unknown, of?: unknown) =>
    join(
      list(lines).map((at) => {
        if (typeof at !== "object" || at === null) return number(at, of);
        const ref = at as LineRef;
        return /^f1040(nr)?$/.test(formKey(ref.form)) ? number(ref.line, ref.form) : `${number(ref.line, ref.form)} (${form(ref.form)})`;
      }),
    );
  /** Many names, cut short. */
  const some = (names: string[]) => {
    const all = [...new Set(names)];
    const shown = all.slice(0, SHOWN).join(t("list.separator"));
    return all.length > SHOWN ? t("results.more", { list: shown, count: all.length - SHOWN }) : shown;
  };
  /** The checkbox behind the filing status is no numbered line. */
  const places = (lines: LineRef[]) =>
    some(lines.map((at) => (at.line.startsWith("filing_status") ? t("results.unable.status_box") : place(at))));
  /** "15 == max(0, 11b - 14)" for a reader. No line number has three digits: those are dollars. */
  const relation = (text: unknown, of?: unknown) => {
    const [left = "", right = ""] = String(text)
      .replace(/\b[a-z_]+_\d+\.[a-z_]+\b/g, (entry) => number(entry, of))
      .replace(/(?:[a-z_]+\.)?\d+[a-z]?(?:\.row\d+)?\.[a-h]\b/g, (cell) => {
        const entry = row(cell);
        return entry ? t("results.steps.row", { line: lineNumber(cell), row: entry }) : lineNumber(cell);
      })
      .replace(/\b0\.\d+\b/g, (rate) => `${Number((Number(rate) * 100).toPrecision(9))}%`)
      .replace(/\b\d{3,}\b/g, (dollars) => formatMoney(dollars))
      .split(" == ");
    if (!right) return String(text);
    let sum = right
      .replace(/max\((\w+), -\1\)/g, "$1")
      .replace(/sum\((\w+)\.\.(\w+)\)/g, (_, from: string, to: string) => t("results.steps.sum", { from, to }))
      .replace(/min\(([^()]+)\)/g, (_, among: string) => t("results.steps.smaller", { of: among }));
    const floor = /^max\(0, (.+)\)$/.exec(sum)?.[1];
    if (floor) sum = t("results.steps.floor", { sum: floor });
    return `${left} = ${sum}`.replaceAll(" - ", " \u2212 ").replaceAll(" * ", " \u00d7 ");
  };

  /** "treaty_1.months_claimed" and "k.alt_method" are items inside one that has a letter on the form. */
  const openItem = (item: unknown) => {
    const [first, ...rest] = String(item).split(".");
    return t(keyOr(`oi_item.${rest.at(-1)}`, keyOr(`oi_item.${first}`, "oi_item.other")));
  };
  /** What the amount of a schedule is for, and the boxes or answers it comes from. */
  const origin = ({ about, documents: from, boxes, questions }: Record<string, unknown>) => {
    const papers = (Array.isArray(from) ? from : []).map((doc) =>
      t("results.box", { document: paper(doc), box: join(list(boxes).map(box)) }),
    );
    const answers = papers.length > 0 || !Array.isArray(questions) ? [] : questions.map((q) => question(q));
    return several([...(typeof about === "string" ? [t(keyOr(`about.${about}`, "form.other"))] : []), ...papers, ...answers]);
  };

  // ── a code with its params ──
  const one = (key: MessageKey, param: string, value: unknown, all: Record<string, unknown>): string => {
    const names = (word: (item: unknown) => string) => join(list(value).map(word));
    // The reader counts pages and lines; only its forms have other words.
    if (key.startsWith("read.") && !param.startsWith("form")) return names(String);
    switch (param) {
      case "question":
      case "questions":
        return names((q) => question(q, typeof all.person === "string" ? all.person : undefined));
      case "person":
      case "owner":
        return person(value);
      case "document_id":
      case "document":
      case "documents":
      case "other":
        return names(paper);
      case "box":
      case "boxes":
        return names(box);
      case "line":
        return number(value, all.form);
      case "lines":
        return key === "diff.lines_not_given" ? join(list(value).map((at) => place(at as LineRef))) : numbers(value, all.form);
      case "filed":
      case "expected":
        if (key === "diff.filing_status_differs") return status(value);
        if (key.startsWith("formcheck.")) return form(value);
        return all.count ? formatCount(String(value)) : money(String(value));
      case "form":
      case "forms":
        return names(form);
      case "filing_status":
      case "filed_status":
      case "expected_status":
        return status(value);
      case "residency":
        return t(keyOr(`residency.${String(value)}`, "residency.unknown"));
      case "income":
        return names((kind) => t(keyOr(`treaty_income.${String(kind)}`, "form.other")));
      case "item":
        return t(keyOr(`q.other_items.option.${String(value)}`, keyOr(`q.itemized_amounts.option.${String(value)}`, "doccheck.name.other")));
      case "items":
        return several(list(value).map(openItem));
      case "periods":
        return several((value as { start: string; end: string }[]).map(span));
      case "relation":
        return relation(value, all.form);
      case "difference":
        return size(String(value));
    }
    if (DATES.has(param)) return day(value);
    if (MONEY.has(param)) return money(String(value));
    return names(String);
  };
  const fill = (key: MessageKey, params: Record<string, unknown>) => {
    const out: Params = {};
    for (const [param, value] of Object.entries(params)) if (value != null) out[param] = one(key, param, value, params);
    if (key === "problem.facts_contradict")
      out.places = params.boxes
        ? t("place.boxes", { document_id: paper(params.document_id), boxes: join(list(params.boxes).map(box)) })
        : t("place.answers", { questions: String(out.questions ?? "") });
    return t(key, out);
  };
  /** The sentence for a code of an area, or one that carries the code when this version has none. */
  const say = (area: string, note: Note, beside: Record<string, unknown> = {}): string => {
    const other = keyOr(`${area}.other`, "code.other");
    const key = keyOr(`${area}.${note.code}`, area === "problem" ? keyOr(`code.${note.code}`, other) : other);
    return key === other ? t(other, { code: note.code }) : fill(key, { ...beside, ...note.params });
  };
  /** Why the line `at` differs. */
  const reason = (r: Reason, at: LineRef): string => {
    if (r.code === "follows") return t(r.params.checked === false ? "diff.follows.unchecked" : "diff.follows");
    // A step that is written out on the form and not as a formula comes without one.
    if (r.code === "arithmetic" && !r.params.relation)
      return t("results.lines.arithmetic", { expected: amount(at, String(r.params.expected)) });
    const text = say(keyOr(`dochint.${r.code}`, "diff.other") === "diff.other" ? "diff" : "dochint", r, { form: at.form, count: isCount(at) });
    const from = r.code === "schedule_not_on_return" ? origin(r.params) : "";
    // A Chinese sentence ends without a space.
    return from ? [text, t("results.lines.origin", { source: from })].join(text.endsWith("。") ? "" : " ") : text;
  };

  // ── where something is settled ──
  const to: Record<Place, string> = {
    filed: filedPath(id),
    lines: filedPath(id, "lines"),
    history: filedPath(id, "history"),
    questions: questionsPath(id),
    documents: documentsPath(id),
    identity: identityPath(id),
    results: checkupPath(id),
  };
  const PLACE_NAME: Record<Place, MessageKey> = {
    filed: "checkup.part.filed",
    lines: "results.go.lines", // that page has another title for a return that was typed in than for one read from a PDF
    history: "history.title",
    questions: "checkup.part.questions",
    documents: "checkup.part.documents",
    identity: "checkup.part.identity",
    results: "checkup.part.results",
  };
  const link = (at: Place, path = to[at]) => ({ to: path, text: t("results.go", { place: t(PLACE_NAME[at]) }) });
  const questionLink = (key: unknown, who?: string) => {
    const { id: name, owner } = split(key, who);
    const asked = interview?.questions.find((q) => q.id === name && q.person === owner);
    if (!asked) return link("questions");
    return { to: identityPath(id, asked.step, `${owner}.${name}`), text: t("questions.place.named", { question: question(`${owner}.${name}`) }) };
  };
  /** Where the person can settle a problem of the calculator. */
  const problemLink = ({ code, params }: Pick<Problem, "code" | "params">) => {
    if (code.startsWith("residency")) return link("identity");
    if (code === "joint_statement_unknown") return link("history");
    if (params.question !== undefined || params.questions !== undefined)
      return questionLink(list(params.question ?? params.questions)[0], typeof params.person === "string" ? params.person : undefined);
    if (typeof params.document_id === "string") return link("documents", documentsPath(id, params.document_id));
    if (["documents", "document_kind"].some((param) => param in params)) return link("documents");
    return undefined;
  };

  return {
    t, locale, year, join, money, amount, size, day, span, person, paper, paperBox, question, form, place, spot, name, number, some, places, relation, say, reason,
    link, questionLink, problemLink, paperPath: (doc: string) => documentsPath(id, doc),
    step: (op: string) => keyOr(`op.${op}`, "op.other"),
    visa: (value: string) => statusName(t, value),
    checkName: (check: string) => t(keyOr(`doccheck.name.${check}`, "doccheck.name.other")),
    formTitle: (key: string) => t(keyOr(`form.${formKey(key)}`, "form.other")),
  };
}
export type Words = ReturnType<typeof makeWords>;
export type GoTo = ReturnType<Words["link"]>;

const PLACES: Record<Place, readonly string[]> = {
  filed: ["filed_return_not_read", "main_form_missing", "year_differs"],
  lines: ["form_not_given", "totals_not_read", "filing_status_unknown", "due_date_depends_on_wages", "line_not_given",
    "line_not_confirmed", "original_arithmetic"],
  history: ["filed_date_unknown", "filed_date_impossible", "extension_unknown", "payment_with_return_unknown",
    "refund_received_unknown", "refund_difference_unexplained", "refund_offset_unclear", "adjusted_figures_missing",
    "later_changes_unknown", "amended_before_unknown", "irs_change_unknown", "adjusted_columns_missing", "spouse_return_unknown",
    "filed_just_after_due", "payment_date_impossible"],
  documents: ["documents_incomplete"],
  identity: ["fica_not_settled", "residency_result_missing"],
  questions: [],
  results: ["not_recomputed"],
};
/** The page where a person can add what a check or a draft is missing. */
export const placeOf = (code: string): Place | undefined =>
  (Object.keys(PLACES) as Place[]).find((place) => PLACES[place].includes(code));
/** Why there can be no draft, whatever a person adds. */
const NO_DRAFT = new Set(["adjusted_return_not_covered", "already_changed", "applied_overpayment_over", "dual_status_not_covered",
  "engine_refused", "joint_return_not_open", "joint_to_separate_not_covered", "nothing_to_correct"]);
export const rulesOut = (code: string) => NO_DRAFT.has(code);

/** What is said about amending. A claim for money back is the person's own decision; tax still to pay is not put as one. */
export const decision = (direction: Direction): MessageKey =>
  direction === "pay" ? "amendment.decision.owed" : direction === "claim" ? "amendment.decision.refund" : "amendment.decision";

export type Said = { text: string; go?: GoTo };
/** Everything that could not be checked, the lines nobody confirmed first. */
export function unableList(words: Words, view: CheckupView): Said[] {
  const lines = words.link("lines");
  return [
    ...(view.to_confirm.length > 0 ? [{ text: words.t("results.unable.confirm", { lines: words.places(view.to_confirm) }), go: lines }] : []),
    ...(view.unread.length > 0 ? [{ text: words.t("results.unable.unread", { lines: words.places(view.unread) }), go: lines }] : []),
    ...view.unable.map((note) => {
      const place = placeOf(note.code);
      // This is the page of the results.
      return { text: words.say("unable", note), go: place && place !== "results" ? words.link(place) : undefined };
    }),
  ];
}

/** These come once for each line. Lines of one form that need the same are one sentence. */
const PER_LINE = new Map<string, MessageKey>([
  ["line_not_given", "amendment.lines_not_given"],
  ["line_not_confirmed", "amendment.lines_not_confirmed"],
]);
/** What a draft still needs, each with the page that settles it. */
export function missingList(words: Words, notes: Note[]): Said[] {
  const groups = new Map<string, Note[]>();
  for (const note of notes) {
    const key = PER_LINE.has(note.code) ? `${note.code} ${String(note.params.form)}` : JSON.stringify(note);
    groups.set(key, [...(groups.get(key) ?? []), note]);
  }
  return [...groups.values()].flatMap((same) => {
    const [note] = same;
    if (!note) return [];
    const { code, params } = note;
    const together = same.length > 1 ? PER_LINE.get(code) : undefined;
    const lines = words.join(same.map((n) => words.number(n.params.line, n.params.form)));
    const place = placeOf(code);
    return { text: together ? words.t(together, { form: words.form(params.form), lines }) : words.say("amend", note), go: place && words.link(place) };
  });
}

/** Problems once each. A question that is open for several years is one problem with its years. */
export function problemList(words: Words, problems: Problem[]): Said[] {
  const found = new Map<string, { problem: Problem; years: number[] }>();
  for (const problem of problems) {
    const { year, ...params } = problem.params;
    const asked = "question" in params;
    const key = JSON.stringify([problem.code, asked ? params : problem.params]);
    const entry = found.get(key) ?? { problem, years: [] };
    if (asked && typeof year === "number" && !entry.years.includes(year)) entry.years.push(year);
    found.set(key, entry);
  }
  return [...found.values()].map(({ problem, years }) => {
    const { params } = problem;
    const who = typeof params.person === "string" ? params.person : "taxpayer";
    const text =
      years.length > 0
        ? words.t(keyOr(`problem.${problem.code}`, "problem.other"), {
            code: problem.code,
            person: words.person(who),
            question: words.t("conclusion.missing_year", { name: words.question(params.question, who), years: words.join(years.map(String)) }),
          })
        : words.say("problem", problem);
    return { text, go: words.problemLink(problem) };
  });
}
