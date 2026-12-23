import { ArrowLeft } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { BulletList, ErrorNote, LoadingText, PageHeader, Sources } from "@/components/common";
import { Amounts, goTo, SaidList, Section } from "@/components/checkup/parts";
import type { AmendmentView, Draft1040NR, Draft1040X } from "@/components/checkup/types";
import { decision, makeWords, missingList, rulesOut, type Words } from "@/components/checkup/words";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { keyOr, useI18n } from "@/i18n";
import { api } from "@/lib/api";
import { isZero } from "@/lib/format";
import { afterSaving } from "@/lib/return-questions";
import { checkupPath, Link } from "@/lib/router";
import { cn } from "@/lib/utils";

const DRAFT = "amendment-draft";
const loadDraft = afterSaving(api.amendment);

/** A draft to read. It is worked out only when the person asks for it, and kept nowhere. */
export function AmendmentPage({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const [draft, setDraft] = useState<AmendmentView>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  // No code of a draft names a document or a year.
  const words = useMemo(() => makeWords(t, locale, { id, year: 0, documents: [] }), [locale, id]);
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
  useEffect(() => {
    if (draft) goTo(DRAFT);
  }, [draft]);

  return (
    <>
      <Link
        to={checkupPath(id)}
        className="mb-4 inline-flex items-center gap-1.5 py-1 text-small text-accent underline-offset-4 hover:underline"
      >
        <ArrowLeft aria-hidden="true" className="size-4" />
        {t("amendment.back")}
      </Link>
      <PageHeader title={t("amendment.title")} intro={t("amendment.intro")} />
      <div className="space-y-10">
        <div className="space-y-4">
          {/* With the draft there it stands at its bottom line, in the words for that direction. */}
          {!draft?.result && <p className="max-w-[42rem]">{t(decision(null))}</p>}
          <Alert>
            <p>{t("checkup.federal_only")}</p>
            <p className="mt-1">{t("amendment.state")}</p>
            <p className="mt-1">{t("amendment.fica")}</p>
          </Alert>
          {!draft && (
            <Button onClick={() => void ask()} disabled={busy}>
              {t(busy ? "amendment.busy" : "amendment.action")}
            </Button>
          )}
          {busy && <LoadingText />}
          {error !== undefined && <ErrorNote error={error} title={t("amendment.failed")} />}
        </div>
        {draft && <Draft words={words} draft={draft} />}
      </div>
    </>
  );
}

function Draft({ words, draft }: { words: Words; draft: AmendmentView }) {
  const { t } = words;
  const { form, result, missing } = draft;
  // Where something rules a draft out, nobody is sent to look up the rest.
  const never = missing.filter(({ code }) => rulesOut(code));
  return (
    <div className="space-y-10">
      {draft.switch && form && (
        <p>{t("amendment.switch", { filed: words.form(form === "1040" ? "1040-NR" : "1040"), expected: words.form(form) })}</p>
      )}
      {result === null ? (
        <Section id={DRAFT} title={t(never.length > 0 ? "amendment.none" : "amendment.missing")}>
          <SaidList items={missingList(words, never.length > 0 ? never : missing)} />
        </Section>
      ) : (
        <>
          <Section id={DRAFT} title={bottomLine(words, result.bottom_line, draft)}>
            {draft.notes.map((note) => (
              <p key={note.code} className="font-medium">
                {words.say(note.code === "refund_not_arrived" ? "amendment.note" : "total.note", note)}
              </p>
            ))}
            <p className="max-w-[42rem]">{t(decision(draft.direction))}</p>
            <p className="text-small text-muted">{t("results.money.no_interest")}</p>
          </Section>
          {"columns" in result ? <Form1040X words={words} result={result} /> : <NewReturn words={words} result={result} />}
          <Section id="amendment-explanation" title={t("amendment.explanation")}>
            <p className="text-muted">{t("amendment.explanation_help")}</p>
            <div lang="en">
              <BulletList items={result.explanation} />
            </div>
          </Section>
          <Sources citations={result.citations} />
        </>
      )}
    </div>
  );
}

function bottomLine({ t, size }: Words, amount: string, { direction, notes }: AmendmentView): string {
  if (isZero(amount)) return t("amendment.even");
  // The time limit leaves less of the refund than these figures give, or nothing.
  const refund = notes.some(({ code }) => code.startsWith("claim_")) ? "amendment.refund.late" : "amendment.refund";
  // The refund that has not come is larger than what the form asks for: nothing is to be paid yet.
  const owed = direction === "pay" ? "amendment.owed" : "amendment.owed.later";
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
        <Card>
          <Amounts
            rows={result.corrected.lines.map(({ line, amount }) => ({
              label: t("answer.pair", { name: line, value: words.name({ form, line }) ?? t("line.other") }),
              value: words.money(amount),
            }))}
          />
        </Card>
      </Section>
    </>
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
