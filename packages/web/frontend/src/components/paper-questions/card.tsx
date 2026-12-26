import { CircleCheck, Plus } from "lucide-react";
import { useId, type ReactNode } from "react";
import type { Words } from "@/components/checkup/words";
import { Sources } from "@/components/common";
import { Checkbox, Choices, DateInput, Field, Input, More, Problem, RowCard, Select, Suggestion } from "@/components/fields";
import { ConflictNote, questionAnchor } from "@/components/interview/question-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { keyOr, useI18n, type MessageKey, type Params } from "@/i18n";
import type { ApiError } from "@/lib/api";
import { useCardFocus } from "@/lib/card-focus";
import { formatDate } from "@/lib/format";
import { keyOf } from "@/lib/interview-store";
import { emptyRow, fixedRows, rowProblem, toValue, UNFIT, type PaperItem, type PaperStore, type Row, type RowsDraft } from "@/lib/paper-questions";
import { countries, countryName } from "@/lib/places";
import { noteText, type T } from "@/lib/text";

type Column = PaperItem["columns"][number];
const LIKELY = ["CN", "IN", "KR", "TW", "JP", "CA", "MX", "BR"];
/** What the paper's own English phrases say. They are printed as they stand, so they are not translated in place. */
const MEANING: Record<string, MessageKey> = {
  "Present in U.S.-No U.S. immigration status": "paper.option.present_without_status",
  "Not present in U.S.-No U.S. immigration status": "paper.option.absent_without_status",
  "I received another Form W-2 after I filed my return.": "paper.option.another_w2",
  "I received another Form 1099 after I filed my return.": "paper.option.another_1099",
  "I forgot to claim the child tax credit or the credit for other dependents.": "paper.option.child_credit",
  "Changing the filing status": "paper.option.new_status",
};
/** The one sentence that names an article and a country is known by how it begins. */
export const meaningOf = (text: string): MessageKey | undefined =>
  MEANING[text] ?? (text.startsWith("I did not claim the exemption under article ") ? "paper.option.treaty" : undefined);

/** The words of a question of the paper: for a spouse, for a couple together, or about the relative whose school it is. */
export function sayPaper(t: T, words: Words, q: Pick<PaperItem, "id" | "person" | "params">) {
  const { year, params: asked } = { year: words.year, params: q.params };
  const variant = asked.joint === true ? ".joint" : asked.family === true ? ".family" : q.person === "spouse" ? ".spouse" : "";
  const list = (value: unknown, one: (item: unknown) => string = String) => words.join((Array.isArray(value) ? value : [value]).map(one));
  const span = (value: unknown) => {
    const [from, to] = value as [string | number, string | number];
    const show = (end: string | number) => (typeof end === "string" ? formatDate(end, words.locale) : end);
    return t("answer.span", { from: show(from), to: show(to) });
  };
  const params: Params = { year, next: year + 1, name: words.person(q.person) };
  for (const [name, value] of Object.entries(asked)) {
    if (value == null || typeof value === "boolean" || name === "year") continue;
    params[name] = name === "country" ? countryName(words.locale, value) : name === "between" ? span(value) : name === "spans" ? list(value, span) : list(value);
  }
  const say = (part: string): string | undefined => {
    const key = keyOr(`pq.${q.id}.${part}${variant}`, keyOr(`pq.${q.id}.${part}`, "q.other.prompt"));
    return key === "q.other.prompt" ? undefined : t(key, params);
  };
  return { say, prompt: say("prompt") ?? t("q.other.prompt", { id: q.id }), name: say("name") ?? t("q.other.prompt", { id: q.id }) };
}

/** A saved answer in one line, for the choice between two of them. */
function describe(t: T, words: Words, question: PaperItem): string {
  const one = ({ control }: Pick<Column, "control">, value: unknown) =>
    control === "yes_no" ? t(value ? "yes" : "no")
    : control === "country" ? countryName(words.locale, value)
    : control === "date" ? formatDate(String(value), words.locale)
    : String(value);
  if (question.state === "unknown") return t("paper.by_hand");
  if (question.state === "open" || question.value === null) return t("answer.none");
  if (question.control !== "rows") return one(question, question.value);
  const rows = question.value as Record<string, unknown>[];
  if (rows.length === 0) return sayPaper(t, words, question).say("none") ?? t("no");
  return words.several(rows.map((row) => words.join(question.columns.flatMap((c) => (row[c.id] == null ? [] : [one(c, row[c.id])])))));
}

export function PaperCard({ question, store, words, problem, conflict, showProblems, estimate = false, citizenship }: {
  question: PaperItem;
  store: PaperStore;
  words: Words;
  problem?: ApiError;
  conflict?: boolean;
  /** Point out what is unfinished: only once the person tries to go on. */
  showProblems: boolean;
  /** Nothing has to be answered, and nothing is written on the paper. */
  estimate?: boolean;
  /** To offer for the passport: as a rule it is the same country. */
  citizenship?: string;
}) {
  const { t, locale } = useI18n();
  const id = useId();
  const { say, prompt } = sayPaper(t, words, question);
  const draft = store.draftOf(question);
  const editing = store.isEditing(question);
  const byHand = question.state === "unknown" && !editing;
  const typed = ["text", "date", "country", "number"].includes(question.control);
  const refusal =
    problem &&
    (problem.code === UNFIT
      ? (say("unfit") ?? t("paper.unfit"))
      : problem.code === "invalid_request"
        ? t("paper.not_taken")
        : noteText(t, problem, locale));
  const unfinished = editing && toValue(question, draft) === undefined;
  // What the paper cannot print is said at its own field.
  const odd = problem?.code === "invalid_request" && question.control === "rows" ? misprint(draft as RowsDraft) : undefined;
  const wrong = (odd ? undefined : refusal) ?? (showProblems && unfinished ? t(question.control === "rows" ? "interview.unfinished_rows" : "interview.unfinished") : undefined);
  const help = say("help");
  const about = {
    "aria-describedby": [help && `${id}-help`, wrong && `${id}-problem`].filter(Boolean).join(" ") || undefined,
    "aria-invalid": wrong ? (true as const) : undefined,
  };
  const card = useCardFocus(questionAnchor(keyOf(question)), store.leave);
  const edit = (next: unknown, now?: boolean) => store.edit(question, next, now);

  let control: ReactNode;
  if (question.control === "yes_no")
    control = <YesNo labelledBy={`${id}-prompt`} value={draft === null ? "" : draft ? "yes" : "no"} onPick={(value) => edit(value === "yes", true)} />;
  else if (question.control === "rows")
    control = <Rows question={question} draft={draft as RowsDraft} onChange={edit} say={say} showProblems={showProblems} odd={odd} locale={locale} described={about["aria-describedby"]} />;
  else
    control = (
      <>
        <span className={question.control === "text" ? "block max-w-[34rem]" : "block max-w-80"}>
          <One column={question} value={draft as string} onValue={(value) => edit(value, question.control === "country")} locale={locale} {...about} id={`${id}-control`} />
        </span>
        {question.id === "passport_country" && citizenship && citizenship !== draft && (
          <Suggestion onClick={() => edit(citizenship, true)}>{t("paper.use_citizenship", { country: countryName(locale, citizenship) })}</Suggestion>
        )}
        {question.options.length > 0 && (
          <ul className="mt-2 space-y-1">
            {question.options.map((text) => {
              const meaning = meaningOf(text);
              return (
                <li key={text}>
                  <Suggestion onClick={() => edit(text, true)}>
                    <span>
                      <span lang="en" className="block">{text}</span>
                      {meaning && <span className="block font-normal text-muted">{t(meaning)}</span>}
                    </span>
                  </Suggestion>
                </li>
              );
            })}
          </ul>
        )}
      </>
    );

  return (
    <section
      {...card}
      aria-labelledby={`${id}-prompt`}
      className="scroll-mt-6 rounded-2xl border border-line bg-surface p-5 outline-none sm:p-6"
    >
      <div className="flex items-start justify-between gap-3">
        <h3 id={`${id}-prompt`} className="text-lead font-semibold">
          {typed && !byHand ? <label htmlFor={`${id}-control`}>{prompt}</label> : prompt}
        </h3>
        {(question.optional || estimate) && question.state === "open" && !editing && <Badge className="mt-1">{t("questions.can_skip")}</Badge>}
        {question.state === "answered" && !editing && (
          <Badge className="mt-1 gap-1">
            <CircleCheck aria-hidden="true" className="size-3.5 text-accent" />
            {t("questions.answered")}
          </Badge>
        )}
      </div>
      {help && (
        <p id={`${id}-help`} className="mt-1 max-w-[38rem] text-small text-muted">
          {help}
        </p>
      )}
      {conflict && (
        <ConflictNote other={describe(t, words, question)} onMine={() => store.settle(question, "mine")} onTheirs={() => store.settle(question, "theirs")} />
      )}
      <div className="mt-4">
        {byHand ? (
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-xl bg-sunken px-4 py-3">
            <p className="text-small">{t("paper.by_hand_noted")}</p>
            <Button variant="outline" onClick={() => store.mark(question, "clear")}>
              {t("interview.answer_now")}
            </Button>
          </div>
        ) : (
          control
        )}
        <Problem id={`${id}-problem`}>{wrong}</Problem>
      </div>
      <div className="mt-4 flex flex-wrap items-start gap-x-6 gap-y-1 border-t border-line pt-3">
        <More summary={t("paper.why")}>
          <p>{say("why")}</p>
          <Sources citations={question.citations} />
        </More>
        {!byHand && !estimate && (
          <button
            type="button"
            onClick={() => store.mark(question, "unknown")}
            className="min-h-11 text-small text-accent underline-offset-4 hover:underline sm:ml-auto"
          >
            {t("paper.write_by_hand")}
          </button>
        )}
      </div>
    </section>
  );
}

function YesNo({ labelledBy, value, onPick }: { labelledBy: string; value: string; onPick: (value: string) => void }) {
  const { t } = useI18n();
  return (
    <Choices
      inline
      labelledBy={labelledBy}
      value={value || null}
      onPick={onPick}
      options={[
        { value: "yes", text: t("yes") },
        { value: "no", text: t("no") },
      ]}
    />
  );
}

/** One value: words, a day, a country, a number or one of a list. */
function One({ column, value, onValue, locale, ...ids }: {
  column: Pick<Column, "control" | "most" | "options">;
  value: string;
  onValue: (value: string) => void;
  locale: string;
  id: string;
  "aria-describedby"?: string;
  "aria-invalid"?: true;
}) {
  const { t } = useI18n();
  switch (column.control) {
    case "date":
      return <DateInput value={value} onValue={onValue} {...ids} />;
    case "country": {
      // The forms ask for foreign countries here.
      const all = countries(locale).filter(({ code }) => code !== "US" && code !== "UM");
      const option = ({ code, name }: (typeof all)[number]) => (
        <option key={code} value={code}>
          {name}
        </option>
      );
      return (
        <Select value={value} onChange={(event) => onValue(event.target.value)} {...ids}>
          <option value="">{t("choose")}</option>
          <optgroup label={t("country.common")}>{all.filter(({ code }) => LIKELY.includes(code)).map(option)}</optgroup>
          <optgroup label={t("country.all")}>{all.filter(({ code }) => !LIKELY.includes(code)).map(option)}</optgroup>
        </Select>
      );
    }
    case "choice":
      return (
        <Select value={value} onChange={(event) => onValue(event.target.value)} {...ids}>
          <option value="">{t("choose")}</option>
          {column.options.map((form) => (
            <option key={form} value={form}>
              {t("paper.form", { form })}
            </option>
          ))}
        </Select>
      );
    case "number":
      return <Input inputMode="numeric" autoComplete="off" maxLength={4} value={value} onChange={(event) => onValue(event.target.value)} {...ids} />;
    default:
      return <Input lang="en" autoComplete="off" maxLength={column.most ?? 200} value={value} onChange={(event) => onValue(event.target.value)} {...ids} />;
  }
}

/** The field with letters that are not English ones, or with a number that looks like a tax ID. */
function misprint({ rows }: RowsDraft): { at: number; column: string } | undefined {
  for (const [at, row] of rows.entries()) {
    const column = Object.keys(row).find((name) => /[^\x20-\x7e\u00a0-\u00ff\u2010-\u2015\u2018-\u201f\u2026\u20ac\u2122\u3000-\u3002\uff01-\uff5e]|\b\d{3}-?\d{2}-?\d{4}\b/.test(row[name]!));
    if (column) return { at, column };
  }
  return undefined;
}

/** A list of its own rows. Some have as many as the form asks about, some just one, and the others grow. */
function Rows({ question, draft, onChange, say, showProblems, odd, locale, described }: {
  question: PaperItem;
  draft: RowsDraft;
  onChange: (draft: RowsDraft, now?: boolean) => void;
  say: (part: string) => string | undefined;
  showProblems: boolean;
  odd?: { at: number; column: string };
  locale: string;
  described?: string;
}) {
  const { t } = useI18n();
  const group = useId();
  const fixed = fixedRows(question);
  const { none, rows } = draft;
  const canBeNone = question.options.includes("none");
  const single = question.most === 1;
  const columns = question.columns.filter(({ id }) => id !== fixed?.column);
  const payers = question.id === "schools" && Array.isArray(question.params.payers) ? question.params.payers.filter((p): p is string => typeof p === "string" && p !== "") : [];
  const put = (at: number, column: string, value: string) => onChange({ none: false, rows: rows.map((row, i) => (i === at ? { ...row, [column]: value } : row)) });

  const fields = (row: Row, at: number) => {
    const problem = rowProblem(question, rows, at);
    // What contradicts itself is said at once, what is only missing once the person goes on.
    const shown = problem && (showProblems || !["empty", "unreadable"].includes(problem.what)) ? problem : undefined;
    return (
      <div className="grid gap-4 sm:grid-cols-2">
        {columns.map((column) => {
          const label = fixed ? t(fixed.column === "year" ? "paper.days_in" : "paper.months_for", { which: row[fixed.column]! }) : (say(`column.${column.id}`) ?? column.id);
          const wrong = odd?.at === at && odd.column === column.id ? t("paper.not_taken") : shown?.column === column.id ? t(`paper.row.${shown.what}`) : undefined;
          const free = payers.filter((payer) => !rows.some((other) => other.name === payer));
          if (column.control === "yes_no")
            return (
              <div key={column.id} className="sm:col-span-2">
                <p id={`${group}-${at}-${column.id}`} className="mb-1 text-small font-medium">
                  {label}
                </p>
                <YesNo labelledBy={`${group}-${at}-${column.id}`} value={row[column.id] ?? ""} onPick={(value) => put(at, column.id, value)} />
                <Problem>{wrong}</Problem>
              </div>
            );
          return (
            <Field
              key={column.id}
              label={column.optional ? t("paper.optional_field", { name: label }) : label}
              hint={say(`hint.${column.id}`)}
              problem={wrong}
              className={column.id === "address" ? "sm:col-span-2" : undefined}
            >
              {(ids) => (
                <>
                  <One column={column} value={row[column.id] ?? ""} onValue={(value) => put(at, column.id, value)} locale={locale} {...ids} />
                  {column.id === "name" && !row.name && free.map((payer) => (
                    <Suggestion key={payer} onClick={() => put(at, "name", payer)}>
                      {t("paper.use_payer", { payer })}
                    </Suggestion>
                  ))}
                </>
              )}
            </Field>
          );
        })}
      </div>
    );
  };
  return (
    <div role="group" aria-describedby={described} className="space-y-3">
      {canBeNone && (
        <Checkbox label={say("none")} checked={none} onChange={(event) => onChange({ none: event.target.checked, rows: [] }, true)} />
      )}
      {!none &&
        rows.map((row, at) =>
          fixed || (single && !canBeNone) || (rows.length === 1 && !canBeNone) ? (
            <div key={at}>{fields(row, at)}</div>
          ) : (
            <RowCard key={at} title={t("paper.row.title", { n: at + 1 })} onRemove={() => onChange({ none: false, rows: rows.filter((_, i) => i !== at) }, true)}>
              {fields(row, at)}
            </RowCard>
          ),
        )}
      {!none && !fixed && rows.length < (question.most ?? 100) && (
        <Button variant="outline" onClick={() => onChange({ none: false, rows: [...rows, emptyRow(question)] })}>
          <Plus aria-hidden="true" />
          {say("add") ?? t("paper.add")}
        </Button>
      )}
    </div>
  );
}
