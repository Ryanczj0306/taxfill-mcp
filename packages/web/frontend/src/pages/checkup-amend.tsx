import { useEffect, useMemo, useState, type ReactNode } from "react";
import { ArrowText, BulletList, ErrorNote, LoadingText, PageHeader, Sources, UpLink } from "@/components/common";
import { openNow, payBy } from "@/components/checkup/headline";
import { Amounts, GoLink, goTo, SaidList, Section, Steps } from "@/components/checkup/parts";
import type { AmendmentView, Draft1040NR, Draft1040X } from "@/components/checkup/types";
import { decision, makeWords, missingList, rulesOut, type Words } from "@/components/checkup/words";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { keyOr, type MessageKey, useI18n } from "@/i18n";
import { api, type Note } from "@/lib/api";
import { lineNumber, saveBlank } from "@/lib/filed";
import { isZero } from "@/lib/format";
import { afterSaving } from "@/lib/return-questions";
import { checkupPath, formsPath, Link } from "@/lib/router";
import { cn } from "@/lib/utils";

const DRAFT = "amendment-draft";
const loadDraft = afterSaving(api.amendment);

/** A draft to read. It is worked out when the page opens, and kept nowhere. */
export function AmendmentPage({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const [draft, setDraft] = useState<AmendmentView>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(true);
  // No code of a draft names a document or a year.
  const counts = draft?.count_lines;
  const words = useMemo(() => makeWords(t, locale, { id, year: 0, documents: [], counts, back: "draft" }), [locale, id, counts]);
  const ask = async () => {
    setBusy(true);
    setError(undefined);
    try {
      setDraft(await loadDraft(id));
    } catch (problem) {
      setError(problem);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => void ask(), [id]);

  return (
    <>
      <UpLink id={id} to={checkupPath(id)}>
        {t("checkup.part.results")}
      </UpLink>
      <PageHeader title={t("amendment.title")} intro={t("amendment.intro")} />
      <div className="space-y-10">
        <div className="space-y-4">
          {/* With the draft there it stands at its bottom line, in the words for that direction. */}
          {!draft?.result && <p className="max-w-[42rem]">{t(decision(null))}</p>}
          <Alert>
            <p>{t("checkup.federal_only")}</p>
            <p className="mt-1">{t("amendment.fica")}</p>
          </Alert>
          {busy && !draft && (
            <>
              <LoadingText />
              <Skeleton className="h-40 rounded-2xl" />
            </>
          )}
          {error !== undefined && <ErrorNote error={error} title={t("amendment.failed")} onRetry={() => void ask()} />}
        </div>
        {draft && <Draft words={words} draft={draft} again={() => ask().then(() => goTo(DRAFT))} busy={busy} />}
      </div>
    </>
  );
}

/** No draft, because there is nothing it could change. */
const SETTLED = new Set(["already_changed", "nothing_to_correct", "only_a_reading"]);
/** Where an answer is given that is still missing and could make the draft void. */
const settled = (words: Words, { code, params: { questions } }: Note) =>
  code === "first_year_choice_day_unknown" ? words.link("identity") : words.questionLink(Array.isArray(questions) ? questions[0] : "first_year_choice");
type DraftProps = { words: Words; draft: AmendmentView };
function Draft({ words, draft, again, busy }: DraftProps & { again: () => Promise<void>; busy: boolean }) {
  const { t } = words;
  const { form, result, missing, filed_status, expected_status, open_lines } = draft;
  // Where something rules a draft out, nobody is sent to look up the rest.
  const never = missing.filter(({ code }) => rulesOut(code));
  const others = missing.filter(({ code }) => !["line_not_given", "line_not_confirmed"].includes(code));
  const title =
    result !== null
      ? bottomLine(words, result.bottom_line, draft)
      : never.length > 0
        ? t(never.every(({ code }) => SETTLED.has(code)) ? "amendment.nothing" : "amendment.none")
        : others.length > 0 || open_lines.length === 0
          ? t("amendment.missing")
          : open_lines.length === 1
            ? t("amendment.open.title_one")
            : t("amendment.open.title", { count: open_lines.length });
  return (
    <div className="space-y-10">
      <Section id={DRAFT} title={title}>
        {result !== null &&
          draft.open.map((note) => (
            <Alert key={note.code}>
              <p>{words.say("amendment.still_open", note)}</p>
              <GoLink go={settled(words, note)} />
            </Alert>
          ))}
        {result !== null && <Connection words={words} draft={draft} />}
        {draft.switch && form && (
          <p>{t("amendment.switch", { filed: words.form(form === "1040" ? "1040-NR" : "1040"), expected: words.form(form) })}</p>
        )}
        {filed_status !== null && expected_status !== null && filed_status !== expected_status && (
          <p>{t("amendment.status", { filed: words.status(filed_status), expected: words.status(expected_status) })}</p>
        )}
        {result === null ? (
          <>
            <SaidList items={missingList(words, never.length > 0 ? never : others)} />
            {never.length === 0 && open_lines.length > 0 && <OpenLines words={words} draft={draft} again={again} busy={busy} />}
            {/* What is open does not wait for a draft. */}
            <Connection words={words} draft={draft} />
          </>
        ) : (
          <>
            <p className="max-w-[42rem]">{t(decision(draft.direction))}</p>
            <p className="text-small text-muted">{t("results.money.no_interest")}</p>
            <ToForms words={words} />
          </>
        )}
      </Section>
      {result !== null && (
        <>
          <Section id="amendment-steps" title={t("amendment.steps")}>
            <Steps items={steps(words, draft).map((text) => ({ key: text, text }))} />
          </Section>
          {"columns" in result ? <Form1040X words={words} result={result} /> : <NewReturn words={words} result={result} />}
          {draft.attach.filter(({ lines }) => lines.length > 0).map(({ form: schedule, lines }) => (
            <Section key={schedule} id={`amendment-${schedule}`} title={t("amendment.attached", { form: words.form(schedule) })}>
              <LineAmounts words={words} form={schedule} lines={lines} />
            </Section>
          ))}
          <Section id="amendment-explanation" title={t("amendment.explanation")}>
            <p className="text-muted">{t(draft.explained ? "amendment.explanation_help.explained" : "amendment.explanation_help")}</p>
            <div lang="en">
              <BulletList items={result.explanation} />
            </div>
          </Section>
          <Sources citations={result.citations} />
          <ToForms words={words} />
        </>
      )}
    </div>
  );
}

const ToForms = ({ words: { t, id } }: { words: Words }) => (
  <Button asChild>
    <Link to={formsPath(id, undefined, "amend")}>
      <ArrowText>{t("amendment.to_forms")}</ArrowText>
    </Link>
  </Button>
);

/** What was paid and refunded, what the new figures make of it, and what neither of them knows. */
function Connection({ words, draft }: DraftProps) {
  const { totals, interest_from, notes } = draft;
  const said = openNow(words, totals, interest_from);
  return (
    <div className="max-w-[42rem] space-y-2">
      {said.length > 0 && <p className="font-medium">{words.sentences(said)}</p>}
      {notes.map((note) => (
        <p key={note.code}>{words.say(note.code === "refund_not_arrived" ? "amendment.note" : "total.note", note)}</p>
      ))}
    </div>
  );
}

/** Lines nobody has looked at are often all blank. One question settles them; otherwise just these are opened. */
function OpenLines({ words, draft, again, busy }: DraftProps & { again: () => Promise<void>; busy: boolean }) {
  const { t } = words;
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>();
  const waiting = draft.open_lines.filter(({ state }) => state === "not_given");
  const look = draft.open_lines.filter(({ state }) => state !== "not_given");
  const one = waiting.length === 1;
  const lines = words.join(waiting.map(words.short));
  const blank = async () => {
    setSaving(true);
    setError(undefined);
    try {
      await saveBlank(words.id, waiting);
      await again();
    } catch (problem) {
      setError(problem);
    } finally {
      setSaving(false);
    }
  };
  const fill = (text: MessageKey) => (
    <Button asChild variant="outline">
      <Link to={words.linesLink(draft.open_lines).to}>{t(text)}</Link>
    </Button>
  );
  return (
    <div className="max-w-[42rem] space-y-3">
      {look.length > 0 && <p>{t("amendment.open.look", { lines: words.join(look.map(words.short)) })}</p>}
      {waiting.length > 0 && (
        <p>{draft.blank_fits ? t(one ? "amendment.open.ask_one" : "amendment.open.ask", { lines }) : t("amendment.open.need", { lines })}</p>
      )}
      <div className="flex flex-wrap gap-3">
        {waiting.length > 0 && draft.blank_fits ? (
          <>
            <Button onClick={() => void blank()} disabled={saving || busy}>
              {t(one ? "amendment.open.blank_one" : "amendment.open.blank")}
            </Button>
            {fill("amendment.open.fill")}
          </>
        ) : (
          fill("amendment.open.go")
        )}
      </div>
      {error !== undefined && <ErrorNote error={error} title={t("amendment.open.failed")} />}
    </div>
  );
}

function steps({ t, form, size, day, join, sentences }: Words, draft: AmendmentView): string[] {
  const { result, form: main, totals, notes, interest_from, attach, papers, states } = draft;
  const name = form(main);
  const threeColumns = result !== null && "columns" in result;
  const these = [...attach.map((a) => form(a.form)), ...papers.map((kind) => t("amendment.paper", { kind }))];
  const owed = totals.still_open?.startsWith("-") ? size(totals.still_open) : undefined;
  // Once no claim can bring the money back, there is nothing to wait for.
  const waits = !owed && !notes.some(({ code }) => code === "claim_time_passed");
  const by = payBy(interest_from);
  return [
    t("amendment.step.check"),
    sentences([
      threeColumns
        ? t(draft.explained ? "amendment.step.fill.explained" : "amendment.step.fill")
        : t(draft.explained ? "amendment.step.fill_new.explained" : "amendment.step.fill_new", { form: name }),
      ...(draft.signers.length > 1 ? [t("amendment.step.both_sign")] : []),
    ]),
    sentences([
      threeColumns ? t("amendment.step.attach", { form: name }) : t("amendment.step.attach_new"),
      ...(these.length > 0 ? [t("amendment.step.these", { forms: join(these) })] : []),
    ]),
    ...(owed ? [by ? t("amendment.step.pay_by", { amount: owed, date: day(by) }) : t("amendment.step.pay", { amount: owed })] : []),
    ...(waits ? [t("amendment.step.wait")] : []),
    // Some states tax no pay, and there is no state return then.
    ...(states === null
      ? [t("amendment.step.state")]
      : states.length > 0
        ? [t("amendment.step.state_named", { states: join(states.map((code) => t(keyOr(`state.${code}`, "state.other")))) })]
        : []),
  ];
}

function bottomLine({ t, size }: Words, amount: string, { notes, further, totals, interest_from }: AmendmentView): string {
  if (isZero(amount)) return t("amendment.even");
  // The time limit leaves less of the refund than these figures give, or nothing.
  const refund = notes.some(({ code }) => code.startsWith("claim_"))
    ? further ? "amendment.refund.late.further" : "amendment.refund.late"
    : further ? "amendment.refund.further" : "amendment.refund";
  // The refund that has not come is larger than what the form asks for: nothing is to be paid yet.
  const later = notes.some(({ code }) => code === "refund_not_arrived") && !totals.still_open?.startsWith("-");
  // "Plus interest" is said only where it runs for certain.
  const owed = later ? "amendment.owed.later" : interest_from?.passed === false ? "amendment.owed.ahead" : "amendment.owed";
  return t(amount.startsWith("-") ? owed : refund, { amount: size(amount) });
}

function Form1040X({ words, result }: { words: Words; result: Draft1040X }) {
  const { t } = words;
  return (
    <>
      <Section id="amendment-columns" title={t("amendment.columns")}>
        <ThreeColumns
          words={words}
          caption={t("amendment.columns")}
          heads={[t("amendment.column.original"), t("amendment.column.change"), t("amendment.column.corrected")]}
          none={t("results.lines.blank")}
          rows={result.columns.map((c) => ({
            key: c.line,
            name: t("answer.pair", { name: c.line, value: words.name({ form: "f1040x", line: c.line }) ?? c.label }),
            cells: [c.original, c.net_change, c.correct],
            change: 1,
          }))}
        />
      </Section>
      <Section id="amendment-lines" title={t("amendment.lines")}>
        <Card>
          <Amounts
            rows={result.lines.map(({ line, amount }) => ({
              label: t("answer.pair", { name: line, value: words.name({ form: "f1040x", line }) ?? t("line.other") }),
              value: words.money(amount),
            }))}
          />
        </Card>
      </Section>
    </>
  );
}

/** Form 1040-NR, or another form than the one filed: a whole new return behind Form 1040-X, not three columns. */
function NewReturn({ words, result }: { words: Words; result: Draft1040NR }) {
  const { t } = words;
  const { form } = result.corrected;
  return (
    <>
      <Section id="amendment-comparison" title={t("amendment.comparison")}>
        <ThreeColumns
          words={words}
          caption={t("amendment.comparison")}
          heads={[t("results.lines.filed"), t("amendment.nr.change"), t("amendment.nr.corrected")]}
          none={t("amendment.no_line")}
          rows={result.comparison.map((c) => ({
            key: c.role,
            name: t(keyOr(`amendment.role.${c.role}`, "line.other")),
            cells: [c.original, c.change, c.corrected],
            change: 1,
          }))}
        />
      </Section>
      <Section id="amendment-settlement" title={t("amendment.settlement.title")}>
        <Card>
          <Amounts
            rows={Object.entries(result.settlement).map(([name, amount]) => ({
              label: t(keyOr(`amendment.settlement.${name}`, "line.other")),
              value: words.money(amount),
              strong: name === "further_refund" || name === "tax_to_pay_now",
            }))}
          />
        </Card>
      </Section>
      <Section id="amendment-new" title={t("amendment.new_form", { form: words.form(form) })}>
        <p>{t("amendment.nr", { form: words.form(form) })}</p>
        <LineAmounts words={words} form={form} lines={result.corrected.lines} />
      </Section>
    </>
  );
}

/** The lines of a form with their new amounts, to copy from: the number on the paper, then the name. An entry of a list has
 *  no number there, and one of several sales says which it is. */
function LineAmounts({ words, form, lines }: { words: Words; form: string; lines: { line: string; amount: string }[] }) {
  const exempt = lines.some(({ line, amount }) => line === "1k" && !isZero(amount));
  const label = (line: string) => {
    const [number, row] = [lineNumber(line), /\.row0*(\d+)\./.exec(line)?.[1]];
    const value = line === "1a" && exempt ? words.t("line.any.1a.less_treaty") : (words.name({ form, line }) ?? words.t("line.other"));
    return number === "" ? value : words.t("answer.pair", { name: row ? words.t("results.steps.row", { line: number, row }) : number, value });
  };
  return (
    <Card>
      <Amounts
        rows={lines.map(({ line, amount }) => ({
          label: label(line),
          value: words.amount({ form, line }, amount),
        }))}
      />
    </Card>
  );
}

type Row = { key: string; name: string; cells: (string | null)[]; change: number };
type Table = { words: Words; caption: string; heads: string[]; rows: Row[]; none: string };
/** A line's name stands above its three amounts, so the columns stay side by side on a phone. `none` is said where a form
 *  has no amount; then there is no change either. */
function ThreeColumns({ words, caption, heads, rows, none }: Table) {
  const cell = (row: Row, i: number): ReactNode => {
    const amount = row.cells[i];
    if (amount == null) return i === row.change ? "–" : none;
    return words.money(amount, { sign: i === row.change });
  };
  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-surface">
      <table className="w-full table-fixed border-collapse text-small">
        <caption className="sr-only">{caption}</caption>
        <thead className="bg-sunken text-fine text-muted">
          <tr>
            {heads.map((head) => (
              <th key={head} scope="col" className="px-3 py-2.5 text-left align-bottom font-medium sm:px-5">
                {head}
              </th>
            ))}
          </tr>
        </thead>
        {rows.map((row) => {
          const moved = row.cells[row.change] != null && !isZero(row.cells[row.change]!);
          return (
            <tbody key={row.key} className={cn("border-t border-line", moved && "bg-accent-soft font-semibold")}>
              <tr>
                <th scope="rowgroup" colSpan={3} className={cn("px-3 pt-2.5 text-left sm:px-5", !moved && "font-normal text-muted")}>
                  {row.name}
                </th>
              </tr>
              <tr>
                {heads.map((head, i) => (
                  <td key={head} className="px-3 pb-2.5 pt-0.5 tabular-nums sm:px-5">
                    {cell(row, i)}
                  </td>
                ))}
              </tr>
            </tbody>
          );
        })}
      </table>
    </div>
  );
}
