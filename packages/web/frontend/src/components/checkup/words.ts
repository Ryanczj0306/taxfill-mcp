import { keyOr, type MessageKey, type Params } from "@/i18n";
import { formKey, lineName } from "@/i18n/lines";
import type { Interview, Note } from "@/lib/api";
import { statusName } from "@/lib/describe";
import { printMoney } from "@/lib/money";
import { formatCount, formatDate, formatMoney } from "@/lib/format";
import { isMain, lineNumber } from "@/lib/filed";
import { DEPOSIT_ABROAD, isAbroad } from "@/lib/paper";
import { readDay } from "@/lib/days";
import { type Back, checkupPath, documentsPath, filedPath, identityPath, linesPath, questionsPath, withBack } from "@/lib/router";
import { countryName } from "@/lib/places";
import type { Because } from "@/lib/forms";
import { questionText, sentences, type T } from "@/lib/text";
import { whichSale, type Paper } from "./papers";
import type { CheckupView, Direction, LineRef, Problem, Reason, Ref, Source } from "./types";

type Known = { id: string; year: number; documents: Paper[]; interview?: Interview; counts?: CheckupView["count_lines"];
  /** The page these words stand on: where a link to another page leads back to. */
  back?: Back;
  /** Lines with the papers behind them: a row of Schedule B goes by its payer. */
  rows?: readonly (LineRef & { source: Source | null })[] };
type Place = "filed" | "lines" | "history" | "questions" | "documents" | "identity" | "results";

const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : [value]);
const DATES = new Set(["last_day", "counted_from", "test_met_on", "paid_on", "filed_on", "due", "joint_choice_until", "until", "extended", "date", "since", "day", "first", "last"]);
const MONEY = new Set(["amount", "limit", "short_term", "long_term", "expected", "amount_limit", "exemption", "refund", "paid", "owed",
  "before", "after", "old", "full", "threshold", "over", "cut", "lowest", "standard", "itemized", "each", "on_return", "child_amount",
  "other_amount", "used", "education_credit", "bill", "state_tax", "wages", "state_wages", "added", "adjusted", "cost", "pay", "price", "printed", "room", "value", "worked",
  "dollars", "taken_off", "at_most", "total", "highest", "year_end", "limit_year_end", "limit_any_day", "interest", "listed"]);
/** What a bank abroad added on one day, and what one account counts for a report. */
type Credit = { day: string; amount: string };
type Held = { document_id: string; amount: string | number };
/** Names in a sentence before "and N more". */
const SHOWN = 5;
/** What the list of dependents says of each person. */
const LISTED: ReadonlySet<string> = new Set(["birth_date", "has_ssn", "us_status"]);
/** So many lines of a schedule still have their numbers in a sentence. */
const FEW = 3;
/** Texts whose lines come with their forms, which a sentence names once each. */
const BY_FORM: readonly string[] = ["diff.lines_not_given", "doccheck.line_not_read", "unable.document_line_not_read"];

/** The engine's codes, ids and line numbers in the reader's words: docs/dev/WEB_CONTRACT.md, "Text". */
export function makeWords(t: T, locale: string, { id, year, documents, interview, counts = {}, back, rows = [] }: Known) {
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
  /** A form goes by its number, a pay stub by its name. */
  const kindName = (kind: unknown) => (/\d/.test(String(kind)) ? String(kind) : t(keyOr(`kindname.${String(kind)}`, "kindname.other")));
  const paper = (doc: unknown): string => {
    const found = documents.find((d) => d.id === doc);
    if (!found) return t("doc.damaged.name");
    const kind = kindName(found.kind);
    const sale = join(whichSale(found, documents).map(([part, value]) =>
      part === "what" ? value : part === "price" ? t("results.sale.price", { price: money(value) }) : t(`results.sale.${part}`, { date: day(value) })));
    const ends = depositEnd(found);
    if (ends) return t("results.paper.deposit", { kind, payer: found.payer, day: ends });
    if (sale) return found.payer ? t("results.paper.sale", { kind, payer: found.payer, sale }) : t("results.paper.sale_alone", { kind, sale });
    return found.payer ? t("results.paper", { kind, payer: found.payer }) : kind;
  };
  /** One bank can hold several deposits: their last days tell them apart. */
  const depositEnd = ({ kind, payer, boxes, until }: Paper) => {
    const last = readDay(String(until ?? boxes?.last_day ?? ""));
    return kind === DEPOSIT_ABROAD && payer && last ? day(last) : undefined;
  };
  /** In a note about interest abroad the name of the bank is enough. */
  const bank = (doc: unknown): string => {
    const found = documents.find((d) => d.id === doc);
    const ends = found && depositEnd(found);
    if (ends) return t("bank.deposit", { bank: found.payer, day: ends });
    return found && isAbroad(found.kind) && found.payer ? found.payer : paper(doc);
  };
  /** Who sent it, for a sentence about them. */
  const payer = (doc: unknown): string | undefined => documents.find((d) => d.id === doc)?.payer || undefined;
  /** A box by its number on the paper: "2_long_term" is box 2. Two have another number in one year: 14a of the W-2 was 14 before
   *  2026, and 11 of the 1099-G is 12 from then on. Where the paper prints no number, as on a pay stub, by its name. */
  const box = (key: unknown, doc?: unknown) => {
    const text = String(key);
    const [, what = text, when] = /^(\w+)_(current|ytd)$/.exec(text) ?? [];
    const called = keyOr(`paystub.${what}`, "form.other");
    if (called !== "form.other") return when ? t(when === "ytd" ? "paystub.ytd" : "paystub.current", { name: t(called) }) : t(called);
    const own = isAbroad(documents.find((d) => d.id === doc)?.kind ?? "") ? keyOr(`abroad_box.${text}`, "form.other") : "form.other";
    if (own !== "form.other") return t(own);
    const number = /^\d+[a-z]?(?=_|$)/.exec(text)?.[0] ?? text.replaceAll("_", " ");
    const kind = documents.find((d) => d.id === doc)?.kind ?? "W-2";
    if (number === "11" && year >= 2026 && kind === "1099-G") return "12";
    return number === "14a" && year < 2026 && kind === "W-2" ? "14" : number;
  };
  /** The sentence for a box: `.named` for one without a number, `.current` or `.ytd` where that says more about an amount. */
  const boxed = (key: MessageKey, boxes: unknown) => {
    const nameless = list(boxes).map(String).find((one) => !/^\d/.test(one));
    return nameless ? keyOr(`${key}.${/_(current|ytd)$/.exec(nameless)?.[1] ?? "named"}`, keyOr(`${key}.named`, key)) : key;
  };
  const paperBox = (ref: Ref) => t(boxed("results.box", ref.box), { document: paper(ref.document_id), box: box(ref.box, ref.document_id) });
  const split = (key: unknown, who = "taxpayer") => {
    const [, owner = who, name = String(key)] = /^([^.]+)\.(.+)$/.exec(String(key)) ?? [];
    return { id: name, owner };
  };
  /** A fact of a dependent that stands in the list of dependents, not among the questions. */
  const inList = (name: string, owner: string) => owner.startsWith("dependent_") && LISTED.has(name);
  const question = (key: unknown, who?: string) => {
    const { id: name, owner } = split(key, who);
    // The question of this name is about the visa of the person who files.
    const text = name === "us_status" && inList(name, owner) ? t("dependents.us_status") : questionText(t, { id: name, person: owner === "spouse" ? "spouse" : "taxpayer" }, "name", year);
    if (owner === "taxpayer" || name === "resident_all_year") return text; // that one is about the spouse by its name
    return owner === "spouse" ? t("conclusion.spouse_fact", { name: text }) : t("answer.pair", { name: person(owner), value: text });
  };

  /** What the answer decides, in a sentence. */
  const why = (key: unknown, who?: string) => {
    const { id: name, owner } = split(key, who);
    const own = keyOr(inList(name, owner) ? `dependents.why.${name}` : `head.why.${name}`, "q.other.prompt");
    return own === "q.other.prompt" ? questionText(t, { id: name, person: owner === "spouse" ? "spouse" : "taxpayer" }, "why", year) : t(own);
  };

  // ── forms and lines ──
  const form = (key: unknown) => {
    const text = keyOr(`form.short.${formKey(String(key))}`, "form.other");
    return text === "form.other" ? String(key) : t(text);
  };
  /** Who paid what stands on a row of Schedule B: "Example Bank of Pune (India)". The place of the row can be another one on the return
   *  that was sent. */
  const rowPayer = (at: Ref | LineRef) => {
    const [, part] = (formKey(at.form ?? "") === "sched_b" && /^(interest|dividend)_\d+\.amount$/.exec(at.line ?? "")) || [];
    const read = part ? rows.find((row) => row.form === at.form && row.line === at.line)?.source?.inputs : undefined;
    const names = (read ?? []).map(({ document_id }) => {
      const found = documents.find((d) => d.id === document_id);
      return found?.payer && found.country ? t("results.payer.abroad", { payer: found.payer, country: countryName(locale, found.country) }) : found?.payer;
    });
    if (!part || names.length === 0 || !names.every(Boolean)) return undefined;
    return t(part === "interest" ? "results.payer.interest" : "results.payer.dividend", { payer: some(names as string[]) });
  };
  const name = (at: Ref | LineRef) => {
    const from = rowPayer(at);
    if (from) return from;
    const found = lineName(at.form ?? "", at.line ?? "", year);
    if (!found) return undefined;
    const text = t(found.name, found.params);
    return found.column ? t("line.with_column", { name: text, column: t(found.column) }) : text;
  };
  /** A line in words first, its number behind: "Tax withheld on Forms W-2 (line 25a)". */
  const short = (at: Ref | LineRef): string => {
    // A remark in brackets, or the form an amount comes from, is for the list of lines.
    const called = name(at)?.replace(/\s*[(（][^()（）]*[)）]$/, "").replace(/(, from |，来自 ).*$/, "");
    if (!called || lineNumber(at.line ?? "") === "") return place(at);
    return t("results.line", { name: called, line: /^f1040(nr)?$/.test(formKey(at.form ?? "")) ? t("results.line.number", { line: lineNumber(at.line ?? "") }) : place(at) });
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
  /** The numbers form by form. Many cells of a schedule are counted. The checkbox behind the filing status has no number. */
  const places = (lines: LineRef[]) => {
    const forms = new Map<string, LineRef[]>();
    for (const at of lines) {
      const alone = lineNumber(at.line) === "" || row(at.line) !== undefined;
      const key = alone ? `${at.form}.${at.line}` : at.form;
      forms.set(key, [...(forms.get(key) ?? []), at]);
    }
    return several(
      [...forms.values()].map((group) => {
        const [first] = group as [LineRef];
        if (first.line.startsWith("filing_status")) return t("results.unable.status_box");
        const named = [...new Set(group.map(({ line }) => lineNumber(line)))];
        if (named.length <= 1) return first.line === "" ? form(first.form) : place(first);
        return named.length > FEW && !isMain(first.form)
          ? t("results.lines.group", { count: named.length, form: form(first.form) })
          : t("results.lines.together", { form: form(first.form), lines: some(named) });
      }),
    );
  };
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
    const said = `${left} = ${sum}`.replaceAll(" - ", " \u2212 ").replaceAll(" * ", " \u00d7 ");
    // Form 1040-X has three columns, and a line without one is the third.
    if (!/\.(original|net_change)\b/.test(said)) return said;
    return said.replace(/\b([1-9]\d?[ab]?)(\.original|\.net_change)?(?![\w.%]|,\d)/g, (_, line: string, side?: string) => `${line}(${side === ".original" ? "A" : side ? "B" : "C"})`);
  };

  /** The question whose list has this item: what else there was in the year, or the amounts to itemize. */
  const listOf = (item: unknown) => (keyOr(`q.other_items.option.${String(item)}`, "form.other") === "form.other" ? "itemized_amounts" : "other_items");
  /** "treaty_1.months_claimed" and "k.alt_method" are items inside one that has a letter on the form. */
  const openItem = (item: unknown) => {
    const [first, ...rest] = String(item).split(".");
    return t(keyOr(`oi_item.${rest.at(-1)}`, keyOr(`oi_item.${first}`, "oi_item.other")));
  };
  /** What the amount of a schedule is for, and the boxes or answers it comes from. */
  const origin = ({ about, documents: from, boxes, questions }: Record<string, unknown>) => {
    const papers = (Array.isArray(from) ? from : []).map((doc) =>
      t(boxed("results.box", boxes), { document: paper(doc), box: join(list(boxes).map((one) => box(one, doc))) }),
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
      case "people":
      case "names":
        return names(person);
      case "reasons":
      case "joint_reasons":
        return sentences(["", ...list(value).map((why) => t(keyOr(`joint.reason.${String(why)}`, "code.other"), { code: String(why), year, next: year + 1 }))]).trim();
      case "person":
      case "owner":
        return person(value);
      case "document_id":
      case "document":
      case "documents":
      case "other":
        return names(key.startsWith("note.") ? bank : paper);
      case "document_kind":
        return names(kindName);
      case "box":
      case "boxes":
        return names((one) => box(one, all.document_id ?? list(all.documents)[0]));
      case "line":
        return number(value, all.form);
      case "lines":
        return BY_FORM.includes(key) ? places(list(value) as LineRef[]) : numbers(value, all.form);
      case "filed":
      case "expected":
        if (key.endsWith(".filing_status_differs")) return status(value);
        if (key.startsWith("formcheck.") || key.startsWith("results.detail.form") || key === "head.other_form") return form(value);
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
      case "about":
        return names((what) => t(keyOr(`about.${String(what)}`, "form.other")));
      case "kind":
      case "kinds":
        return names((kind) => t(keyOr(`head.kind.${String(kind)}`, "form.other")));
      case "check":
        return t(keyOr(`doccheck.name.${String(value)}`, "doccheck.name.other"));
      case "because":
        return names((why) => t(keyOr(`results.fica.because.${String(why)}`, "form.other")));
      case "statuses":
        return names((held) => statusName(t, String(held)));
      case "income":
        if (/^-?\d/.test(String(value))) return money(String(value));
        return names((kind) => t(keyOr(`treaty_income.${String(kind)}`, "form.other")));
      case "item":
        return t(keyOr(`q.${listOf(value)}.option.${String(value)}`, "doccheck.name.other"));
      case "items":
        return several(list(value).map(openItem));
      case "periods":
        return several((value as { start: string; end: string }[]).map(span));
      case "relation":
        return relation(value, all.form);
      case "difference":
        return size(String(value));
      case "accounts":
        // Two accounts can hold the same amount at the same bank, and the list has to add up.
        return (value as Held[]).map((held) => t("answer.pair", { name: bank(held.document_id), value: money(String(held.amount)) })).join(t("answer.separator"));
      case "counted":
      case "not_counted":
        return several((value as Credit[]).map((credit) => t("credits.credit", { day: day(credit.day), amount: printMoney(credit.amount) })));
      case "average":
        return t(keyOr(`rate.${String(value)}`, "rate.irs"), { rate: String(all.rate) });
      case "foreign":
      case "foreign_left":
        return printMoney(String(value));
      case "country":
      case "treaty":
      case "residence":
        return countryName(locale, value);
    }
    if (DATES.has(param)) return day(value);
    if (MONEY.has(param)) return money(String(value));
    return names(String);
  };
  /** `ready`: what is in words already. */
  const fill = (key: MessageKey, params: Record<string, unknown>, ready: Params = {}) => {
    const out: Params = {};
    for (const [param, value] of Object.entries(params)) if (value != null && !(param in ready)) out[param] = one(key, param, value, params);
    Object.assign(out, ready);
    const boxes = join(list(params.boxes).map((one) => box(one, params.document_id)));
    if (key === "problem.facts_contradict" && params.boxes && params.questions)
      out.places = t("place.boxes_and_answers", { document_id: paper(params.document_id), boxes, questions: String(out.questions ?? "") });
    else if (key === "problem.facts_contradict")
      out.places = params.boxes
        ? t(boxed("place.boxes", params.boxes), { document_id: paper(params.document_id), boxes })
        : t("place.answers", { questions: String(out.questions ?? "") });
    return t(params.box === undefined ? key : boxed(key, params.box), out);
  };
  /** What the cost of shares from an employer is made of: only the parts that there are. */
  const costOfShares = (params: Record<string, unknown>) => {
    const [paid, pay, taxed, added] = ["paid", "pay", "on_return", "added"].map((name) => Number(params[name] ?? 0)) as [number, number, number, number];
    const parts = ([["paid", paid], ["pay", pay - taxed], ["on_return", taxed], ["added", added]] as const)
      .filter(([, amount]) => amount >= 0.005)
      .map(([name, amount]) => t(`note.share_cost.${name}`, { amount: money(String(amount.toFixed(2))) }));
    return sentences([
      fill("note.share_cost", { document_id: params.document_id, cost: params.cost }, { parts: parts.join(t("note.share_cost.and")) }),
      ...(params.each == null ? [] : [t("note.share_cost.each", { amount: money(String(params.each)) })]),
      params.printed == null ? t("note.share_cost.no_cost") : t("note.share_cost.printed", { amount: money(String(params.printed)) }),
    ]);
  };
  /** The sentence for a code of an area, or one that carries the code when this version has none. */
  const say = (area: string, note: Note, beside: Record<string, unknown> = {}): string => {
    const other = keyOr(`${area}.other`, "code.other");
    const general = keyOr(`${area}.${note.code}`, area === "problem" ? keyOr(`code.${note.code}`, other) : other);
    // What is not known yet, or has no reason but the couple's own answer, has words of its own.
    const bare = note.code === "joint_return_not_before" && note.params.day === null ? "open"
      : note.code === "joint_return_can_be_changed_until" && note.params.extended === null ? "date"
      : note.code === "first_year_choice_waits" && note.params.day === null ? (note.params.by === null ? "open_late" : "open")
      : note.code === "first_year_choice_waits" && note.params.by === null ? "late"
      : note.code === "wash_sale_keep" && note.params.days === 0 ? "no_days"
      : note.code === "share_cost_as_printed" && Number(note.params.added) > 0 ? "added"
      : note.code === "documents_differ" && list(note.params.boxes).some((one) => !/^\d/.test(String(one))) ? "named"
      : note.code === "long_deposit_part" && Number(note.params.foreign_left) === 0 ? "last"
      : ["foreign_interest_counted", "long_deposit_part"].includes(note.code) && note.params.currency === "USD" ? "dollars"
      : note.code === "foreign_bank_tax_not_credited" && note.params.at_most === null ? "no_limit"
      : note.code === "foreign_interest_in_two_parts" && list(note.params.counted).length === 0 ? "none"
      : note.code === "foreign_interest_in_two_parts" && list(note.params.not_counted).length === 0 ? "all"
      : note.code === "item_not_covered" && note.params.item === "interest_or_dividends" ? "interest_or_dividends"
      : note.code === "deposit_taxed_at_the_end" && note.params.short === true ? "short"
      : note.code === "deposit_counted_twice" && note.params.which !== "running" ? String(note.params.which)
      : note.code === "foreign_interest_stays_low" && note.params.deposits === true ? "beside_deposits"
      : note.code === "deposit_money_not_entered" && note.params.said === "long_deposit" ? "long_deposit"
      // The sum of the highest balances is over the limit, and the person has said that no single day was.
      : note.code === "form_8938_under_limits" && Number(note.params.highest) > Number(note.params.limit_any_day) ? (note.params.provisional === true ? "by_answer_provisional" : "by_answer")
      : ["fbar_not_due", "form_8938_under_limits"].includes(note.code) && note.params.provisional === true ? "provisional"
      : note.code === "file_fbar" && note.params.time !== "open" ? String(note.params.time)
      : note.code === "form_8938_due" && note.params.year_end === null ? "open"
      : note.code === "form_8938_due" && note.params.at_least === true ? "at_least"
      : note.code === "document_kind_not_covered" && note.params.split_year === true ? "split_year"
      : note.code === "document_kind_not_compared" && note.params.waits === true ? "waits"
      : note.code === "document_kind_not_compared" && !/\d/.test(String(note.params.document_kind)) ? "named"
      // One sum went from one of these into another, and each still counts with its highest value.
      : note.code === "fbar_accounts" && (note.params.accounts as Held[]).length > 1 && (note.params.accounts as Held[]).some((held) => documents.some((d) => d.id === held.document_id && d.kind === DEPOSIT_ABROAD)) ? "deposits"
      : note.params.paystub ? "paystub"
      : note.code === "joint_return_not_open" && list(note.params.reasons).length === 0 ? "declined" : undefined;
    if (area === "note" && note.code === "share_cost") return costOfShares(note.params);
    if (bare) return fill(keyOr(`${area}.${note.code}.${bare}`, general), note.params);
    // Some boxes of a form have their own sentence.
    const kind = documents.find((d) => d.id === note.params.document_id)?.kind;
    const key = keyOr(`${area}.${note.code}.${kind}.${String(note.params.box)}`, general);
    if (key === other) return t(other, { code: note.code });
    const said = fill(key, { ...beside, ...note.params });
    const rule = note.code === "not_a_dependent" ? keyOr(`dependents.rule.${String(note.params.question)}`, "code.other") : "code.other";
    return rule === "code.other" ? said : sentences([said, t(rule)]);
  };
  /** A note about the forms: one of the paper's own, or one that came with the figures. A few of those have other words here,
   *  because the usual ones point to parts of the checkup or ask for what the forms have. */
  const packetNote = (note: Note) => {
    const { pay_days: ahead, ...params } = note.params;
    if (note.code === "first_year_choice_late" && params.extended) return fill("steps.late_choice_unless_extended", params);
    const text = say(keyOr(`packet_note.${note.code}`, "code.other") === "code.other" ? "note" : "packet_note", { code: note.code, params }, { year });
    if (!ahead) return text;
    const stubs = Object.entries(ahead as Record<string, string[]>).map(([stub, days]) => ({ name: paper(stub), value: payDays(note.code, days) }));
    return sentences([text, ...stubs.map((stub) => (stubs.length > 1 ? t("answer.pair", stub) : stub.value))]);
  };
  /** How many pay days a pay stub is carried on for, and which. */
  const payDays = (code: string, days: string[]) =>
    days.length === 0
      ? t("note.pay_days.none")
      : t(code === "newer_paystub_exists" ? "note.pay_days.passed" : "note.pay_days", {
          count: days.length, dates: days.length <= 6 ? join(days.map(day)) : t("steps.range", { from: day(days[0]), to: day(days.at(-1)) }),
        });
  /** Why the line `at` differs. `alone`: there is no other reason beside it. */
  const reason = (r: Reason, at: LineRef, alone = true): string => {
    if (r.code === "follows") return t(r.params.checked === false ? "diff.follows.unchecked" : alone ? "diff.follows" : "diff.follows.too");
    // A step that is written out on the form and not as a formula comes without one.
    if (r.code === "arithmetic" && !r.params.relation)
      return t("results.lines.arithmetic", { expected: amount(at, String(r.params.expected)) });
    const text = say(keyOr(`dochint.${r.code}`, "diff.other") === "diff.other" ? "diff" : "dochint", r, { form: at.form, count: isCount(at) });
    const from = r.code === "schedule_not_on_return" || r.code === "line_left_out" ? origin(r.params) : "";
    return sentences([
      text,
      ...(from ? [t("results.lines.origin", { source: from })] : []),
      ...(r.code.startsWith("child_credit_") && r.params.used != null ? [fill("diff.child_credit_used", r.params)] : []),
      ...(r.code === "state_tax_limit_reduced" && r.params.half ? [t("diff.state_tax_limit_reduced.half")] : []),
      ...(r.code === "itemized_over_state_tax_limit" && r.params.half ? [t("diff.itemized_over_state_tax_limit.half")] : []),
      ...(r.code === "state_tax_on_exempt_wages" && r.params.wages != null && r.params.state_wages != null ? [fill("results.lines.state_tax_sum", r.params)] : []),
      ...(r.params.seems ? [t("diff.seems")] : []),
    ]);
  };

  // ── where something is settled ──
  const from = (path: string) => withBack(path, back);
  const to: Record<Place, string> = {
    filed: from(filedPath(id)),
    lines: from(filedPath(id, "lines")),
    history: from(filedPath(id, "history")),
    questions: from(questionsPath(id)),
    documents: from(documentsPath(id)),
    identity: from(identityPath(id)),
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
  /** The page with just these lines, or with all of them. */
  const linesLink = (lines: LineRef[]) => link("lines", lines.length > 0 ? from(linesPath(id, lines)) : to.lines);
  const questionLink = (key: unknown, who?: string) => {
    const given = split(key, who);
    const { id: name, owner } = inList(given.id, given.owner) ? { id: "dependents", owner: "taxpayer" } : given;
    const asked = interview?.questions.find((q) => q.id === name && q.person === owner);
    const at = `${owner}.${name}`;
    return { to: from(asked ? identityPath(id, asked.step, at) : questionsPath(id, at)), text: t("questions.place.named", { question: question(at) }) };
  };
  /** Where the person can settle a problem of the calculator. */
  const problemLink = ({ code, params }: Pick<Problem, "code" | "params">) => {
    if (code.startsWith("residency")) return link("identity");
    if (code === "joint_statement_unknown") return link("history");
    if (["foreign_interest_not_entered", "foreign_accounts_may_be_missing", "long_deposit_not_entered"].includes(code)) return link("documents");
    if (code === "item_not_covered") {
      // It may have been ticked by mistake. The question goes by its own words here: its name says little about a list.
      const at = listOf(params.item);
      return { to: questionLink(at).to, text: t("questions.place.named", { question: questionText(t, { id: at, person: "taxpayer" }, "prompt", year) }) };
    }
    if (params.question !== undefined || params.questions !== undefined)
      return questionLink(list(params.question ?? params.questions)[0], typeof params.person === "string" ? params.person : undefined);
    if (typeof params.document_id === "string") return link("documents", from(documentsPath(id, params.document_id)));
    if (["documents", "document_kind"].some((param) => param in params)) return link("documents");
    return undefined;
  };

  return {
    t, id, locale, year, nonresident: interview?.conclusion.return_form === "1040-NR", join, several, money, amount, size, day, span, status, person, paper, paperBox, payer, question, why, form, place, spot, short, name, number, some, places,
    relation, sentences, fill, say, packetNote, reason, link, linesLink, questionLink, problemLink, paperPath: (doc: string) => from(documentsPath(id, doc)),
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
  lines: ["form_not_given", "totals_not_read", "filing_status_unknown", "due_date_depends_on_wages", "document_line_not_read",
    "line_not_given", "line_not_confirmed", "original_arithmetic"],
  history: ["filed_date_unknown", "filed_date_impossible", "extension_unknown", "abroad_unknown", "abroad_not_counted",
    "disaster_unknown", "payment_with_return_unknown",
    "refund_received_unknown", "refund_difference_unexplained", "refund_offset_unclear", "adjusted_figures_missing",
    "later_changes_unknown", "amended_before_unknown", "irs_change_unknown", "adjusted_columns_missing", "spouse_return_unknown",
    "filed_just_after_due", "payment_date_impossible", "payment_interest_unknown", "abroad_before_unknown", "interest_in_full_unknown", "form_8938_unknown", "first_year_choice_late",
    "first_year_choice_may_be_late"],
  documents: ["documents_incomplete", "scholarship_above_tuition"],
  identity: ["fica_not_settled"],
  questions: [],
  results: ["not_recomputed"],
};
/** The page where a person can add what a check or a draft is missing. */
export const placeOf = (code: string): Place | undefined =>
  (Object.keys(PLACES) as Place[]).find((place) => PLACES[place].includes(code));
/** Why there can be no draft, whatever a person adds. */
const NO_DRAFT = new Set(["abroad_before_not_covered", "adjusted_return_not_covered", "already_changed", "applied_overpayment_over", "dual_status_not_covered",
  "engine_refused", "extension_payment_differs", "form_8938_left_out", "joint_return_not_open", "joint_to_separate_not_covered", "nothing_to_correct",
  "only_a_reading", "return_not_covered", "spouse_return_left_out", "treaty_claim_left_out"]);
export const rulesOut = (code: string) => NO_DRAFT.has(code);

/** What is said about amending. A claim for money back is the person's own decision; tax still to pay is not put as one. */
export const decision = (direction: Direction): MessageKey =>
  direction === "pay" ? "amendment.decision.owed" : direction === "claim" ? "amendment.decision.refund" : "amendment.decision";

/** The filing status has a field of its own on the page of the lines. */
export const numbered = (lines: LineRef[]) => (lines.some(({ line }) => line.startsWith("filing_status")) ? [] : lines);

/** The lines that a check says it waits for. One without a number is the whole schedule. */
function waitsFor({ filed }: CheckupView, { code, params }: Note): LineRef[] {
  const main = formKey(filed?.form ?? "1040");
  if (code === "form_not_given") return [{ form: String(params.form), line: "" }];
  if (code === "document_line_not_read") return params.lines as LineRef[];
  if (code === "totals_not_read") return (params.lines as string[]).map((line) => ({ form: main, line }));
  if (code === "due_date_depends_on_wages") return ["1a", "25a"].map((line) => ({ form: main, line }));
  return [];
}
/** What is open on the return that was filed: lines to compare with the copy, lines to fill in, and schedules to add. */
export function openLines(view: CheckupView): { confirm: LineRef[]; fill: LineRef[]; forms: LineRef[] } {
  const waiting = view.unable.flatMap((note) => waitsFor(view, note));
  const behind = view.line_diffs.flatMap((d) => d.reasons.flatMap((r) => (r.code === "schedule_not_given" ? [{ form: String(r.params.form), line: "" }] : [])));
  const known = new Set(view.to_confirm.map(({ form, line }) => `${form}.${line}`));
  const once = (lines: LineRef[]) => [...new Map(lines.map((at) => [`${at.form}.${at.line}`, at])).values()];
  return {
    confirm: view.to_confirm,
    fill: once([...view.unread, ...waiting.filter(({ line }) => line !== "")]).filter(({ form, line }) => !known.has(`${form}.${line}`)),
    forms: once([...waiting.filter(({ line }) => line === ""), ...behind]),
  };
}

export type Said = { text: string; go?: GoTo };
/** Notes beside the figures that say what TaxFill did not look at. */
const NOT_CHECKED: readonly string[] = ["treaty_not_checked", "treaty_green_card_not_checked"];
export const isUnchecked = ({ code }: Note) => NOT_CHECKED.includes(code);
/** Everything that could not be checked, the lines nobody confirmed first. */
export function unableList(words: Words, view: CheckupView): Said[] {
  return [
    ...(view.to_confirm.length > 0 ? [{ text: words.t("results.unable.confirm", { lines: words.places(view.to_confirm) }), go: words.linesLink(numbered(view.to_confirm)) }] : []),
    ...(view.unread.length > 0 ? [{ text: words.t("results.unable.unread", { lines: words.places(view.unread) }), go: words.linesLink(numbered(view.unread)) }] : []),
    ...view.unable.map((note) => {
      const place = placeOf(note.code);
      const lines = waitsFor(view, note);
      // This is the page of the results.
      return { text: words.say("unable", note), go: lines.length > 0 ? words.linesLink(lines) : place && place !== "results" ? words.link(place) : undefined };
    }),
    ...(view.computed?.notes ?? []).filter(isUnchecked).map((note) => ({ text: words.say("note", note) })),
  ];
}

/** What a draft still needs, each with the page that settles it. */
export const missingList = (words: Words, notes: Note[]): Said[] =>
  notes.map((note) => {
    const place = placeOf(note.code);
    return { text: words.say("amend", note), go: place && words.link(place) };
  });

/** The answer or the document that TaxFill has no rule for, by name and with the way to it. */
function behind(words: Words, because: Because[] = []): { text?: string; go?: GoTo } {
  const [first] = because;
  if (!first) return {};
  if (first.place === "documents") return { go: words.link("documents", words.paperPath(first.document_id)) };
  const names = because.flatMap((one) => (one.place === "documents" ? [] : [words.question(one.question, one.person)]));
  return { text: words.t("calc.because", { answers: words.join(names) }), go: words.questionLink(first.question, first.person) };
}

/** Problems once each. A question that is open for several years is one problem with its years. */
export function problemList(words: Words, problems: (Problem & { because?: Because[] })[]): Said[] {
  const found = new Map<string, { problem: (typeof problems)[number]; years: number[] }>();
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
    // What hangs on an open question differs from one to the next.
    const why = problem.code === "question_open" ? [words.why(params.question, who)] : [];
    const text =
      years.length > 0
        ? words.t(keyOr(`problem.${problem.code}`, "problem.other"), {
            code: problem.code,
            person: words.person(who),
            question: words.t("conclusion.missing_year", { name: words.question(params.question, who), years: words.join(years.map(String)) }),
          })
        : words.say("problem", problem);
    const from = behind(words, problem.because);
    return { text: words.sentences([text, ...why, ...(from.text ? [from.text] : [])]), go: from.go ?? words.problemLink(problem) };
  });
}
