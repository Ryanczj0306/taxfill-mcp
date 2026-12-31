import { Plus } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type ComponentProps, type FormEvent, type ReactNode } from "react";
import { useApp } from "@/app-context";
import { Disclosure } from "@/components/checkup/parts";
import type { CheckupView } from "@/components/checkup/types";
import { makeWords } from "@/components/checkup/words";
import { ErrorNote, PageHeader, Sources, useAfterDraw, useWay } from "@/components/common";
import { Choices, DateField, Field, MoneyInput, Problem, RowCard } from "@/components/fields";
import type { HalfProps } from "@/components/filed/lines-form";
import { useNextPart } from "@/components/next-part";
import { SaveBar } from "@/components/save-bar";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { keyOr, useI18n } from "@/i18n";
import { formKey } from "@/i18n/lines";
import { api, ApiError, type FiledRecord } from "@/lib/api";
import {
  ADJUSTED, daysAfter, DRAFT, EMPTY_FICA, EMPTY_PAYMENT, historyDraft, historyDrafts, isAnswered, noticeDays, sameHistory, saveHalf, toHistory,
  type FieldProblem, type HistoryDraft, type PaymentDraft,
} from "@/lib/filed";
import { formatDate, formatMoney, isZero, subtract } from "@/lib/format";
import { isMarried } from "@/lib/interview";
import { readMoney } from "@/lib/money";
import { afterSaving } from "@/lib/return-questions";
import { checkupPath, questionsPath } from "@/lib/router";

const loadInterview = afterSaving(api.interview);
const loadView = afterSaving(api.checkup);
const halfOf = (record: FiledRecord) => JSON.stringify(record.history);
const fieldId = (field: string) => `history-${field}`;
/** The places with more time, each with the notice that names the new day. The list does not have the one about Israel, which
 *  is for returns due from September 30, 2025 to September 29, 2026. */
const disasters = (year: number) => [
  { title: "IRS, Tax relief in disaster situations", url: "https://www.irs.gov/newsroom/tax-relief-in-disaster-situations" },
  ...(year === 2025
    ? [{ title: "IRS Notice 2025-53, for people in Israel, the West Bank or Gaza", url: "https://www.irs.gov/pub/irs-drop/n-25-53.pdf" }]
    : []),
];

/** Payments, the refund, and what the IRS did: only the person knows it. Each part may stay unanswered. */
export function HistoryForm({ id, year, record, onRecord, reload, back }: HalfProps) {
  const { t, locale } = useI18n();
  const { announce } = useApp();
  const saved = useMemo(() => historyDraft(record.history), [record]);
  const [draft, setDraft] = useState<HistoryDraft>(() => historyDrafts.get(id, DRAFT) ?? saved);
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [turn, setTurn] = useState(0);
  const [columns, setColumns] = useState(() => Object.keys(draft.columns).length > 0);
  const top = useRef<HTMLDivElement>(null);
  const after = useAfterDraw();
  const way = useWay(id, back);
  const next = useNextPart(id, "filed");
  const { married, view, refresh } = useAbout(id);
  const words = useMemo(() => makeWords(t, locale, { id, year, documents: view?.documents ?? [] }), [locale, id, year, view]);

  const changed = !sameHistory(draft, saved);
  const conflict = changed && draft.base !== saved.base;
  useEffect(() => {
    if (changed) historyDrafts.keep(id, DRAFT, draft);
    else historyDrafts.drop(id, DRAFT);
  }, [changed, draft, id]);

  // The refund the return asked for; where that line is not known, what was overpaid shows whether there is a difference.
  // After a change it can also be what the new totals leave. What the results ask about is always asked here.
  const refund = filedAmount(record, "35a");
  const [tax, paid] = [readMoney(draft.adjusted.total_tax), readMoney(draft.adjusted.total_payments)];
  const expected = [refund ?? filedAmount(record, "34"), tax && paid && subtract(paid, tax)].filter((amount) => amount != null && amount !== "");
  const received = readMoney(draft.refund_received);
  const owed = filedAmount(record, "37");
  // A return with tax to pay asks for no refund: that is said, and the question waits behind a button.
  const [refundAsked, setRefundAsked] = useState(false);
  const noRefund =
    owed !== undefined && !isZero(owed) && isZero(filedAmount(record, "34") ?? "0") && !refundAsked && draft.refund_received === "" &&
    !draft.irs_changed && !draft.amended_before && !view?.unable.some(({ code }) => code === "refund_received_unknown");
  /** Interest and penalties start after the due date, and line 37 leaves them out. */
  const holdsInterest = ({ kind, amount, paid_on, interest }: PaymentDraft) => {
    const more = owed !== undefined && subtract(readMoney(amount) || "0", owed);
    return kind === "after_filing" || interest !== "" || (kind === "with_return" && (paid_on > `${year + 1}-04-15` || (Boolean(more) && !isZero(more as string) && !(more as string).startsWith("-"))));
  };
  const wanted = view?.unable.some(({ code }) => code === "refund_difference_unexplained" || code === "refund_offset_unclear");
  const askWhy =
    Boolean(received) &&
    (wanted || (expected.length === 0 ? draft.refund_difference !== "" : expected.every((amount) => !isZero(subtract(received!, amount!) ?? "0"))));
  // Whoever sent the return by its last day needs no other reason for a later one. With Form 4868 somebody abroad can have had
  // more time still. An answer that is there stays, so it can be taken back.
  const { due, due_abroad, due_abroad_sure, due_extended } = record;
  const without = draft.extended ? due_extended : due;
  const last = !draft.extended && draft.abroad && due_abroad_sure && due_abroad ? due_abroad : without;
  const askAbroad = draft.abroad !== null || (due_abroad !== null && draft.filed_on > without);
  const askDisaster = draft.disaster !== null || draft.filed_on > last;
  // Nothing on this page shows what was typed about a document that is gone, so it cannot stand in the way either.
  const known = view && new Set(view.documents.map((d) => d.id));
  const fica = Object.fromEntries(Object.entries(draft.fica).filter(([doc]) => !known || known.has(doc)));
  const [days, notice] = [daysAfter(year), noticeDays(year)];
  const { history, bad } = toHistory({ ...draft, fica, refund_difference: askWhy ? draft.refund_difference : "" }, days, notice);
  // A field the server refused although it read well here, such as an amount with nine digits. It does not repeat which
  // document the field is about.
  const refused =
    error instanceof ApiError && error.code === "invalid_request" && Array.isArray(error.params.fields)
      ? (error.params.fields as string[]).map((field) => field.replace(/^body\.history\./, ""))
      : [];
  const problem = (field: string): string | undefined => {
    const found: FieldProblem | "refused" | undefined =
      (tried ? bad[field] : undefined) ?? (refused.includes(field.replace(/\bd_\w+/, "*")) ? "refused" : undefined);
    return found && t(`history.problem.${found}`, { year, next: year + 1, after: year + 2 });
  };
  const set = (change: Partial<HistoryDraft>) => {
    setDraft((before) => ({ ...before, ...change }));
    if (refused.length > 0) setError(undefined);
  };
  const setPayment = (at: number, change: Partial<PaymentDraft>) =>
    set({ payments: draft.payments.map((row, i) => (i === at ? { ...row, ...change } : row)) });

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setTried(true);
    const wrong = Object.keys(bad);
    if (wrong.length > 0) {
      if (wrong.some((field) => field.startsWith("irs_adjusted.columns"))) setColumns(true);
      return void after(() => document.getElementById(fieldId(wrong[0]!))?.focus());
    }
    setBusy(true);
    setError(undefined);
    try {
      const next = await saveHalf(record, halfOf, halfOf(record), (revision) => api.saveHistory(id, revision, history), reload);
      if (next) {
        // This answer can bring a question. It is there before the page says that all is saved.
        if (draft.interest_in_full !== saved.interest_in_full) await refresh();
        onRecord(next);
        const fresh = historyDraft(next.history);
        // What was typed while the answer was on its way stays, and is not saved yet.
        setDraft((now) => (now === draft ? fresh : { ...now, base: fresh.base }));
        setTried(false);
        setTurn(turn + 1);
      } else after(() => top.current?.focus());
    } catch (caught) {
      setError(caught);
      after(() => top.current?.focus());
    } finally {
      setBusy(false);
    }
  };
  const discard = () => {
    historyDrafts.drop(id, DRAFT);
    setDraft(saved);
    setError(undefined);
    setTried(false);
    announce(t("doc.discarded"));
    after(() => document.querySelector<HTMLElement>("main h1")?.focus());
  };
  /** Where the figures after a change stand: in the letter of the IRS, or on the Form 1040-X that was sent. */
  const where = (name: (typeof ADJUSTED)[number]) =>
    [draft.irs_changed && t(`history.adjusted.${name}_letter`), draft.amended_before && t(`history.adjusted.${name}_help`)].filter(Boolean).join(" ");

  const money = (field: string, value: string, onValue: (value: string) => void, label: string, hint?: string) => (
    <MoneyField key={field} field={field} label={label} hint={hint} value={value} onValue={onValue} problem={problem(field)} />
  );
  const yesNo = (
    field: "extended" | "abroad" | "disaster" | "irs_changed" | "amended_before" | "spouse_filed" | "joint_statement" | "interest_in_full",
    label: string,
    help?: string,
  ) => (
    <Asked label={label} help={help}>
      {(labelledBy) => <YesNo labelledBy={labelledBy} value={draft[field]} onPick={(value) => set({ [field]: value })} />}
    </Asked>
  );
  const papers = (view?.fica.findings ?? []).filter((f) => f.code.startsWith("split_") || f.code === "withheld_while_exempt");
  // The interest from abroad may be missing for more than this year.
  const askBefore = view?.interest_abroad_in_doubt || draft.abroad_before !== null;
  const ask8938 = (view?.interest_abroad_in_doubt && view.computed?.notes.some(({ code }) => code === "form_8938_due")) || draft.form_8938_sent !== null;
  const open = turn === 0 || saved.interest_in_full === null ? undefined : askBefore && !saved.abroad_before ? "abroad_before" : ask8938 && !saved.form_8938_sent ? "form_8938_sent" : undefined;
  const ficaIds = [...new Set([...papers.map((f) => f.document_id), ...Object.keys(fica)])];

  return (
    <>
      <PageHeader title={t("history.title")} intro={t("history.intro")} />
      <form onSubmit={submit} noValidate className="-mt-3 space-y-5">
        <div ref={top} tabIndex={-1} className="space-y-4 outline-none empty:hidden">
          {conflict && (
            <Alert tone="error" role="alert">
              <p className="font-semibold">{t("history.conflict.title")}</p>
              <p>{t("doc.conflict.body")}</p>
              <OtherHistory draft={draft} saved={saved} year={year} due={due} />
              <Button variant="outline" className="mt-3" onClick={discard}>
                {t("interview.conflict.theirs")}
              </Button>
            </Alert>
          )}
          {error !== undefined && (
            <ErrorNote error={refused.length > 0 ? new ApiError("answer_not_readable", 422) : error} title={t("history.save_failed")} />
          )}
        </div>
        <p className="text-small text-muted">{t("history.any")}</p>

        <Card className="space-y-6">
          <DateField
            id={fieldId("filed_on")}
            label={t("history.filed_on")}
            hint={t("history.filed_on_help")}
            problem={problem("filed_on")}
            className="[&_input]:max-w-56"
            {...days}
            value={draft.filed_on}
            onChange={(filed_on) => set({ filed_on })}
          />
          {yesNo("extended", t("history.extended"))}
          {askAbroad && (
            <div className="space-y-2">
              {yesNo("abroad", t("history.abroad", { due: formatDate(due, locale) }), t("history.abroad_help"))}
              {draft.abroad && due_abroad === null && <p className="font-medium">{t("history.abroad_not_counted")}</p>}
            </div>
          )}
          {askDisaster && (
            <div className="space-y-4">
              {yesNo("disaster", t("history.disaster", { year }), t("history.disaster_help", { last: formatDate(last, locale) }))}
              <Sources citations={disasters(year)} />
              {draft.disaster && (
                <DateField
                  id={fieldId("disaster_until")}
                  label={t("history.disaster_until")}
                  hint={t("history.disaster_until_help")}
                  problem={problem("disaster_until")}
                  className="[&_input]:max-w-56"
                  {...notice}
                  value={draft.disaster_until}
                  onChange={(disaster_until) => set({ disaster_until })}
                />
              )}
            </div>
          )}
        </Card>

        {(view?.form_check.statement || draft.joint_statement !== null) && (
          <Card>{yesNo("joint_statement", t("history.joint_statement"), t("history.joint_statement_help"))}</Card>
        )}

        <Card className="space-y-4">
          <Asked label={t("history.paid")} help={t("history.paid_help")}>
            {(labelledBy) => (
              <YesNo
                labelledBy={labelledBy}
                value={draft.paid}
                no={t("history.paid_none")}
                onPick={(paid) => set({ paid, payments: paid && draft.payments.length === 0 ? [EMPTY_PAYMENT] : draft.payments })}
              />
            )}
          </Asked>
          {draft.paid && (
            <div id={fieldId("payments")} tabIndex={-1} className="space-y-3 outline-none">
              {draft.payments.map((row, i) => (
                <RowCard
                  key={i}
                  title={t("history.payment.title", { n: i + 1 })}
                  onRemove={() => {
                    set({ payments: draft.payments.filter((_, at) => at !== i) });
                    after(() => document.getElementById("add-payment")?.focus());
                  }}
                >
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div id={fieldId(`payments.${i}.kind`)} tabIndex={-1} className="outline-none sm:col-span-2">
                      <Asked label={t("history.payment.kind")}>
                        {(labelledBy) => (
                          <Choices
                            inline
                            labelledBy={labelledBy}
                            value={row.kind || null}
                            onPick={(kind) => setPayment(i, { kind: kind as PaymentDraft["kind"] })}
                            options={(["with_return", "after_filing"] as const).map((kind) => ({ value: kind, text: t(`history.payment.${kind}`) }))}
                          />
                        )}
                      </Asked>
                      <Problem>{problem(`payments.${i}.kind`)}</Problem>
                    </div>
                    {money(`payments.${i}.amount`, row.amount, (amount) => setPayment(i, { amount }), t("history.payment.amount"))}
                    <DateField
                      id={fieldId(`payments.${i}.paid_on`)}
                      label={t("history.payment.date")}
                      problem={problem(`payments.${i}.paid_on`)}
                      {...days}
                      value={row.paid_on}
                      onChange={(paid_on) => setPayment(i, { paid_on })}
                    />
                    {holdsInterest(row) && (
                      <div className="sm:col-span-2">
                        {money(
                          `payments.${i}.interest`,
                          row.interest,
                          (interest) => setPayment(i, { interest }),
                          t("history.payment.interest"),
                          t(row.kind === "after_filing" ? "history.payment.interest_help" : "history.payment.interest_help_with_return"),
                        )}
                      </div>
                    )}
                  </div>
                </RowCard>
              ))}
              <Problem>{problem("payments")}</Problem>
              <Button
                id="add-payment"
                variant="outline"
                onClick={() => {
                  set({ payments: [...draft.payments, EMPTY_PAYMENT] });
                  after(() => document.querySelector<HTMLElement>(`#${CSS.escape(fieldId(`payments.${draft.payments.length}.kind`))} input`)?.focus());
                }}
              >
                <Plus aria-hidden="true" />
                {t("history.payment.add")}
              </Button>
            </div>
          )}
        </Card>

        <Card className="space-y-6">
          {noRefund ? (
            <div>
              <p>{t("history.no_refund", { amount: formatMoney(owed!) })}</p>
              <Button
                variant="ghost"
                className="-ml-3 px-3"
                onClick={() => {
                  setRefundAsked(true);
                  after(() => document.getElementById(fieldId("refund_received"))?.focus());
                }}
              >
                {t("history.no_refund_change")}
              </Button>
            </div>
          ) : (
            money("refund_received", draft.refund_received, (refund_received) => set({ refund_received }), t("history.refund"), t("history.refund_help"))
          )}
          {askWhy && (
            <Asked label={t("history.refund_difference")} help={refund && t("history.refund_on_return", { amount: formatMoney(refund) })}>
              {(labelledBy) => (
                <Choices
                  labelledBy={labelledBy}
                  value={draft.refund_difference || "other"}
                  onPick={(why) => set({ refund_difference: why === "other" ? "" : (why as HistoryDraft["refund_difference"]) })}
                  options={[
                    { value: "treasury_offset", text: t("history.refund_difference.treasury_offset"), hint: t("history.refund_difference.treasury_offset.hint") },
                    { value: "not_yet_issued", text: t("history.refund_difference.not_yet_issued") },
                    { value: "other", text: t("history.refund_difference.other") },
                  ]}
                />
              )}
            </Asked>
          )}
        </Card>

        <Card className="space-y-6">
          {yesNo("irs_changed", t("history.irs_changed"), t("history.irs_changed_help"))}
          {yesNo("amended_before", t("history.amended_before"), t("history.amended_before_help"))}
          {(draft.irs_changed || draft.amended_before) && (
            <fieldset className="space-y-4">
              <legend className="font-medium">{t("history.adjusted")}</legend>
              <p className="text-small text-muted">{t("history.adjusted_help")}</p>
              <div className="grid gap-4 sm:grid-cols-2">
                {ADJUSTED.map((name) =>
                  money(
                    `irs_adjusted.${name}`,
                    draft.adjusted[name],
                    (typed) => set({ adjusted: { ...draft.adjusted, [name]: typed } }),
                    t(`history.adjusted.${name}`),
                    where(name),
                  ),
                )}
              </div>
              <Disclosure id="adjusted-columns" summary={t("history.adjusted.columns")} open={columns} onToggle={() => setColumns(!columns)}>
                <p className="mb-3 text-small text-muted">{t("history.adjusted.columns_help")}</p>
                <div className="grid items-end gap-4 sm:grid-cols-2">
                  {record.adjusted_lines.map((line) =>
                    money(
                      `irs_adjusted.columns.${line}`,
                      draft.columns[line] ?? "",
                      (typed) => set({ columns: { ...draft.columns, [line]: typed } }),
                      t("answer.pair", { name: t("line.name", { line }), value: t(keyOr(`line.f1040x.${line}`, "line.other")) }),
                    ),
                  )}
                </div>
              </Disclosure>
            </fieldset>
          )}
        </Card>

        {(view?.other_rate || draft.interest_in_full !== null) && (
          <Card>{yesNo("interest_in_full", t("history.interest_in_full"), t("history.interest_in_full_help"))}</Card>
        )}

        {askBefore && (
          <Card id={fieldId("abroad_before")}>
            <Asked label={t("history.abroad_before")} help={t("history.abroad_before_help")}>
              {(labelledBy) => (
                <Choices
                  labelledBy={labelledBy}
                  value={draft.abroad_before}
                  onPick={(said) => set({ abroad_before: said as HistoryDraft["abroad_before"] })}
                  options={(["no", "yes", "not_sure"] as const).map((said) => ({ value: said, text: t(`history.abroad_before.${said}`) }))}
                />
              )}
            </Asked>
          </Card>
        )}

        {ask8938 && (
          <Card id={fieldId("form_8938_sent")}>
            <Asked label={t("history.form_8938_sent")} help={t("history.form_8938_sent_help")}>
              {(labelledBy) => (
                <Choices
                  labelledBy={labelledBy}
                  value={draft.form_8938_sent}
                  onPick={(said) => set({ form_8938_sent: said as HistoryDraft["form_8938_sent"] })}
                  options={(["yes", "no", "not_sure"] as const).map((said) => ({ value: said, text: t(`history.form_8938_sent.${said}`) }))}
                />
              )}
            </Asked>
          </Card>
        )}

        {/* A joint return is the return of both. */}
        {((married && record.filed?.filing_status !== "married_filing_jointly") || draft.spouse_filed !== null) && <Card>{yesNo("spouse_filed", t("history.spouse_filed", { year }), t("history.spouse_filed_help"))}</Card>}

        {ficaIds.map((doc) => {
          const row = draft.fica[doc] ?? EMPTY_FICA;
          const put = (change: Partial<typeof row>) => set({ fica: { ...draft.fica, [doc]: { ...row, ...change } } });
          const found = papers.find((f) => f.document_id === doc);
          const split = found?.code.startsWith("split_") || row.social_security !== "" || row.medicare !== "";
          const time = (found?.exempt ?? []).map(words.span).join(t("answer.separator"));
          return (
            <Card key={doc} className="space-y-5">
              <h2 className="text-heading font-semibold">{t("history.fica", { document: view ? words.paper(doc) : "W-2" })}</h2>
              <p className="text-small text-muted">{t("history.fica_help")}</p>
              {split && (
                <fieldset className="space-y-3">
                  <legend className="mb-2 font-medium">{time ? t("history.fica_parts_when", { time }) : t("history.fica_parts")}</legend>
                  <div className="grid gap-4 sm:grid-cols-2">
                    {money(`fica_parts.${doc}.social_security`, row.social_security, (social_security) => put({ social_security }), t("history.fica_parts.social_security"))}
                    {money(`fica_parts.${doc}.medicare`, row.medicare, (medicare) => put({ medicare }), t("history.fica_parts.medicare"))}
                  </div>
                </fieldset>
              )}
              {money(`fica_repaid.${doc}`, row.repaid, (repaid) => put({ repaid }), t("history.fica_repaid"), t("history.fica_repaid_help"))}
            </Card>
          );
        })}

        <SaveBar
          busy={busy}
          unsaved={changed}
          save={t("history.save")}
          onDiscard={discard}
          turn={turn}
          first={
            open && !changed
              ? { text: t("history.asked_now"), beside: true, onClick: () => document.querySelector<HTMLElement>(`#${fieldId(open)} input`)?.focus() }
              : undefined
          }
          saved={
            turn > 0 || isAnswered(record.history)
              ? {
                  text: t("history.saved"),
                  // With new figures nothing is left to ask: the person came back from the results.
                  way: view?.computed ? way(checkupPath(id), "checkup.part.results") : way(next?.to ?? questionsPath(id), next?.part ?? "checkup.part.questions"),
                }
              : undefined
          }
        />
      </form>
    </>
  );
}

/** Whether a spouse is asked about, and which W-2s have Social Security tax to look at. The page works without both. */
function useAbout(id: string) {
  const [married, setMarried] = useState(false);
  const [view, setView] = useState<CheckupView>();
  useEffect(() => {
    let current = true;
    void loadInterview(id).then((interview) => current && setMarried(isMarried(interview)), () => undefined);
    void loadView(id).then((next) => current && setView(next), () => undefined);
    return () => {
      current = false;
    };
  }, [id]);
  const refresh = () => loadView(id).then(setView, () => undefined);
  return { married, view, refresh };
}

/** A line of the main form as it was filed; undefined while nobody has looked at it or it could not be read. */
function filedAmount({ filed }: FiledRecord, line: string): string | undefined {
  const at = filed?.form ? filed.lines[formKey(filed.form)]?.[line] : undefined;
  return at && at.state !== "unread" ? (at.amount ?? "0.00") : undefined;
}

function Asked({ label, help, children }: { label: string; help?: string; children: (labelledBy: string) => ReactNode }) {
  const id = useId();
  return (
    <div>
      <p id={id} className="font-medium">
        {label}
      </p>
      {help && <p className="text-small text-muted">{help}</p>}
      <div className="mt-2">{children(id)}</div>
    </div>
  );
}

/** "Not answered" is a choice of its own, so an answer can be taken back. */
function YesNo({ value, no, onPick, labelledBy }: { value: boolean | null; no?: string; onPick: (value: boolean | null) => void; labelledBy: string }) {
  const { t } = useI18n();
  return (
    <Choices
      inline
      labelledBy={labelledBy}
      value={value === null ? "open" : value ? "yes" : "no"}
      onPick={(picked) => onPick(picked === "open" ? null : picked === "yes")}
      options={[
        { value: "yes", text: t("yes") },
        { value: "no", text: no ?? t("no") },
        { value: "open", text: t("history.not_answered") },
      ]}
    />
  );
}

function MoneyField({
  field,
  onValue,
  value,
  ...rest
}: { field: string; value: string; onValue: (value: string) => void } & Omit<ComponentProps<typeof Field>, "children">) {
  return (
    <Field id={fieldId(field)} {...rest}>
      {(ids) => (
        <span className="block max-w-72">
          <MoneyInput {...ids} value={value} onValue={onValue} />
        </span>
      )}
    </Field>
  );
}

/** What the other version says where it differs. */
function OtherHistory({ draft, saved, year, due }: { draft: HistoryDraft; saved: HistoryDraft; year: number; due: string }) {
  const { t, locale } = useI18n();
  const [mine, theirs] = [toHistory(draft).history, toHistory(saved).history];
  const differs = <K extends keyof typeof mine>(key: K) => JSON.stringify(mine[key]) !== JSON.stringify(theirs[key]);
  const yes = (value: boolean | null) => (value === null ? t("history.not_answered") : t(value ? "yes" : "no"));
  const amount = (value: string | null) => (value === null ? t("history.not_answered") : formatMoney(value));
  const rows: [string, string][] = [
    ...(differs("filed_on") ? [[t("history.filed_on"), theirs.filed_on ? formatDate(theirs.filed_on, locale) : t("history.not_answered")] as [string, string]] : []),
    ...(differs("extended") ? [[t("history.extended"), yes(theirs.extended)] as [string, string]] : []),
    ...(differs("abroad") ? [[t("history.abroad", { due: formatDate(due, locale) }), yes(theirs.abroad)] as [string, string]] : []),
    ...(differs("disaster") ? [[t("history.disaster", { year }), yes(theirs.disaster)] as [string, string]] : []),
    ...(differs("disaster_until")
      ? [[t("history.disaster_until"), theirs.disaster_until ? formatDate(theirs.disaster_until, locale) : t("history.not_answered")] as [string, string]]
      : []),
    ...(differs("payments")
      ? [[
          t("history.paid"),
          theirs.payments === null
            ? t("history.not_answered")
            : theirs.payments.length === 0
              ? t("history.paid_none")
              : theirs.payments.map((p) => `${formatDate(p.paid_on, locale)} ${formatMoney(p.amount)}`).join(t("answer.separator")),
        ] as [string, string]]
      : []),
    ...(differs("refund_received") ? [[t("history.refund"), amount(theirs.refund_received)] as [string, string]] : []),
    ...(differs("refund_difference") ? [[t("history.refund_difference"), t(`history.refund_difference.${theirs.refund_difference ?? "other"}`)] as [string, string]] : []),
    ...(differs("irs_changed") ? [[t("history.irs_changed"), yes(theirs.irs_changed)] as [string, string]] : []),
    ...(differs("amended_before") ? [[t("history.amended_before"), yes(theirs.amended_before)] as [string, string]] : []),
    ...(differs("irs_adjusted")
      ? ADJUSTED.map((name) => [t(`history.adjusted.${name}`), amount(theirs.irs_adjusted?.[name] ?? null)] as [string, string])
      : []),
    ...(differs("joint_statement") ? [[t("history.joint_statement_short"), yes(theirs.joint_statement)] as [string, string]] : []),
    ...(differs("abroad_before")
      ? [[t("history.abroad_before_short"), t(theirs.abroad_before ? `history.abroad_before.${theirs.abroad_before}` : "history.not_answered")] as [string, string]]
      : []),
    ...(differs("interest_in_full") ? [[t("history.interest_in_full_short"), yes(theirs.interest_in_full)] as [string, string]] : []),
    ...(differs("form_8938_sent")
      ? [[t("history.form_8938_sent_short"), t(theirs.form_8938_sent ? `history.form_8938_sent.${theirs.form_8938_sent}` : "history.not_answered")] as [string, string]]
      : []),
    ...(differs("spouse_filed") ? [[t("history.spouse_filed_short"), yes(theirs.spouse_filed)] as [string, string]] : []),
    ...(differs("fica_parts") || differs("fica_repaid") ? [[t("results.fica.title"), t("history.conflict.fica")] as [string, string]] : []),
  ];
  return (
    <div className="mt-2">
      <p>{t("doc.conflict.other")}</p>
      <ul className="list-disc pl-5">
        {rows.map(([name, value]) => (
          <li key={name} className="break-words">
            {t("answer.pair", { name, value })}
          </li>
        ))}
      </ul>
    </div>
  );
}
