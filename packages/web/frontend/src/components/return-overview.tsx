import { useEffect, useState, type ReactNode } from "react";
import { isEstimate, useApp } from "@/app-context";
import type { CheckupView } from "@/components/checkup/types";
import { GoLink } from "@/components/checkup/parts";
import { ArrowText, ErrorNote, LoadingText } from "@/components/common";
import { Entered } from "@/components/filed/entered";
import { MissingFacts, OutcomeTitle, UnsavedAnswers } from "@/components/interview/conclusion-panel";
import { canCheck, canPrepare } from "@/components/only-checkup";
import { isOutside, needsOnly8843 } from "@/components/outside";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { en } from "@/i18n/en";
import { keyOr, useI18n, type MessageKey, type Params } from "@/i18n";
import { api, type DocumentList, type FiledRecord, type Interview, type Question, type ReturnQuestions, type ReturnRow } from "@/lib/api";
import { draftsIn } from "@/lib/document-drafts";
import { DRAFT, filedDrafts, historyDrafts, isAnswered } from "@/lib/filed";
import { formsApi, lacks8938, type CalculationView, type FormsView } from "@/lib/forms";
import { formatDate, formatMoney } from "@/lib/format";
import { isWithoutWork, openStep, outcomeNow, RESULT, stepsNow, unsettling } from "@/lib/interview";
import { keyOf, useInterview } from "@/lib/interview-store";
import { checklist } from "@/lib/paper";
import { afterSaving, bothChoose, isUndecided, openQuestions, saysNoPay, unknownAnswers } from "@/lib/return-questions";
import { amendPath, checkupPath, documentsPath, exportPath, figuresPath, filedPath, formsPath, identityPath, Link, questionsPath, statesPath, stepsPath } from "@/lib/router";

const loadQuestions = afterSaving(api.returnQuestions);
const loadResults = afterSaving(api.checkup);
const loadFigures = afterSaving(formsApi.calculation);
type Loaded<T> = { data?: T; error?: unknown };
const settled = ({ data, error }: Loaded<unknown>) => data !== undefined || error !== undefined;
/** One part of the return, read when the page opens. `skip` for a part this return does not have. */
function useLoaded<T>(load: (id: string, signal: AbortSignal) => Promise<T>, id: string, turn: number, skip = false): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>({});
  useEffect(() => {
    if (skip) return;
    let current = true;
    const leaving = new AbortController();
    load(id, leaving.signal).then(
      (data) => current && setState({ data }),
      (error: unknown) => current && setState((before) => ({ ...before, error })),
    );
    return () => {
      current = false;
      leaving.abort();
    };
  }, [load, id, turn, skip]);
  return state;
}

const loadForms = (id: string, signal: AbortSignal) => formsApi.forms(id, undefined, signal);

/** What is done in a return, and the one thing to do next. Its parts depend on what it is for. */
export function ReturnProgress({ row: { id, kind, year, ...row } }: { row: ReturnRow }) {
  const { t, locale } = useI18n();
  const { app } = useApp();
  const checked = canCheck(app, { kind, year });
  const prepared = canPrepare(app, { kind, year });
  const { interview, loadError, store } = useInterview(id);
  const [turn, setTurn] = useState(0);
  const { data: documents, error: documentsError } = useLoaded(api.documents, id, turn);
  const filed = useLoaded(api.filed, id, turn, !checked);
  const questions = useLoaded(loadQuestions, id, turn, !checked && !prepared);
  const results = useLoaded(loadResults, id, turn, !checked);
  const figures = useLoaded(loadFigures, id, turn, !prepared);
  // They take a few seconds, so they are not asked for before there is a figure to put on them.
  const comes = figures.data?.computed != null || (kind === "amend" && results.data?.computed != null);
  const forms = useLoaded(loadForms, id, turn, !comes);

  const error = loadError ?? documentsError;
  if (error !== undefined && !interview)
    return (
      <ErrorNote
        error={error}
        title={t("return.load_failed")}
        onRetry={() => {
          void store.load();
          setTurn((n) => n + 1);
        }}
      />
    );
  if (!interview || (!documents && documentsError === undefined) || ((checked || prepared) && !settled(questions)) || (checked && !settled(filed)) || (prepared && !settled(figures)))
    return (
      <>
        <LoadingText />
        <Skeleton className="h-40 rounded-2xl" />
        <Skeleton className="h-56 rounded-2xl" />
      </>
    );
  const stuck = store.stuck();
  const noPay = saysNoPay(questions.data);
  const first = nextStep(id, interview, documents, stuck, checked);
  // A checkup begins with the return that was sent. What is typed and not saved comes before it.
  const sent = checked && !first.what.startsWith("finish") ? nextOnFiled(id, filed.data) : undefined;
  // Without any paper the way to figures, or to a return that is not needed, leads through what is still asked.
  const own: Next = first.what === "documents" && prepared && noPay && asks(questions.data) ? { what: "questions", to: questionsPath(id) } : first;
  const further = !sent && (own.what === "look" || own.what === "done");
  const estimate = isEstimate(app, { kind, year });
  // A couple who can still choose a joint return finds the figures of it on the same page.
  const undecided = questions.data !== undefined && isUndecided(questions.data);
  const outside = !undecided && (prepared ? isOutside(figures.data) : checked && isOutside(results.data)) && !own.what.startsWith("finish");
  const next: Next = outside ? { what: needsOnly8843(figures.data) ? "only_8843" : "outside", to: prepared ? figuresPath(id) : checkupPath(id) }
    : sent ? sent
    : further && checked ? nextInCheckup(id, questions.data, kind === "amend" ? { forms: forms.data } : undefined)
    : further && prepared ? nextInNew(id, questions.data, forms.data, estimate) : own;
  // The forms are read again with every answer, the list of returns is not.
  const exported = forms.data ? forms.data.exported : row.exported ? { at: row.exported, outdated: row.outdated } : null;
  const idle = isWithoutWork(interview) || noPay;
  const ahead = figures.data?.pay_ahead;
  const body =
    checked && next.what === "documents" ? "return.next.documents.body.checkup"
    : checked && next.what === "identity" ? "return.next.identity.body.checkup"
    : next.what === "documents" && idle ? "return.next.documents.body.idle"
    : estimate && next.what === "documents" ? "return.next.documents.body.estimate"
    : next.what === "changed" && forms.data?.progress.changed === 1 ? "return.next.changed.body.one"
    : next.what === "mail" && forms.data && lacks8938(forms.data) ? "return.next.mail.body.8938"
    : ahead && next.what === "later" ? "return.next.later.body.pay"
    : (`return.next.${next.what}.body` as const);
  return (
    <>
      <section className="rounded-2xl bg-accent-soft p-6 sm:p-8">
        <p className="text-fine font-medium text-muted">{t("return.next")}</p>
        {comes && further && !outside && !settled(forms) ? (
          <p className="mt-1" role="status">
            {t("return.next.waiting")}
          </p>
        ) : (
          <>
            <h2 className="mt-1 text-heading font-semibold">{t(`return.next.${next.what}.title`)}</h2>
            <p className="mt-2 max-w-[38rem]">
              {t(body, { step: next.step ? t(keyOr(`step.${next.step}`, "step.other")) : "", year, count: forms.data?.progress.changed ?? 0, date: (next.what === "mail" || next.what === "again") && exported ? formatDate(exported.at, locale) : ahead ? formatDate(ahead, locale) : "" })}
            </p>
            <Button asChild className="mt-5">
              <Link to={next.to}>
                <ArrowText>{t(`return.next.${next.what}.action`)}</ArrowText>
              </Link>
            </Button>
            {next.what === "documents" && prepared && !noPay && (
              <p className="mt-2">
                <GoLink go={{ to: questionsPath(id), text: t("return.next.documents.none") }} />
              </p>
            )}
          </>
        )}
      </section>
      <section>
        <h2 className="mb-3 text-heading font-semibold">{t("return.progress")}</h2>
        <ol className="divide-y divide-line rounded-2xl border border-line bg-surface [counter-reset:step]">
          {checked && <FiledRow id={id} {...filed} />}
          {!checked && <IdentityRow id={id} interview={interview} stuck={stuck} />}
          <DocumentsRow id={id} documents={documents} error={documentsError} idle={idle} asked={interview.questions.some((q) => q.state !== "open")} />
          {checked && <IdentityRow id={id} interview={interview} stuck={stuck} />}
          {(checked || prepared) && <QuestionsRow id={id} early={documents?.documents.length === 0} {...questions} />}
          {checked && (kind === "amend" ? <AmendedRow id={id} {...results} /> : <ResultsRow id={id} {...results} />)}
          {prepared && <FiguresRow id={id} {...figures} />}
          {prepared || kind === "amend" ? (
            (checked || prepared) && (
              <>
                <FormsRow id={id} estimate={estimate} comes={comes} {...forms} />
                <ExportRow id={id} estimate={estimate} exported={exported} data={forms.data} />
                {prepared && (
                  <Row title={t("return.states")} to={statesPath(id)} action="return.states.open">
                    <p className="text-small text-muted">{t("return.states.body")}</p>
                  </Row>
                )}
              </>
            )
          ) : (
            checked && (
              <Row title={t("nav.forms")} to={formsPath(id)} action="return.forms.open">
                <p className="text-small text-muted">{t("return.forms.checkup")}</p>
              </Row>
            )
          )}
          {!checked && !prepared && (
            <Row title={t("nav.calculation")}>
              <p className="text-small text-muted">{t("return.no_figures", { year })}</p>
            </Row>
          )}
        </ol>
      </section>
    </>
  );
}

type OwnStep = "finish" | "finish_document" | "identity" | "go_on" | "documents" | "look" | "done";
type CheckupStep = "finish_filed" | "finish_history" | "filed" | "confirm" | "history" | "questions" | "results";
type FormsStep = "outside" | "only_8843" | "again" | "calculation" | "amended" | "changed" | "forms" | "export" | "too_early" | "mail" | "later";
type Next = { what: OwnStep | CheckupStep | FormsStep; to: string; step?: string };
/** `papersFirst`: the documents come before the questions, as in a checkup. */
export function nextStep(id: string, interview: Interview, list: DocumentList | undefined, stuck: Question[] = [], papersFirst = false): Next {
  const step = openStep(interview);
  const none: Next | undefined = list?.documents.length === 0 ? { what: "documents", to: documentsPath(id, "new") } : undefined;
  if (stuck[0]) return { what: "finish", to: identityPath(id, stuck[0].step, keyOf(stuck[0])), step: stuck[0].step };
  if (papersFirst && draftsIn(id).length > 0) return { what: "finish_document", to: documentsPath(id) };
  if (papersFirst && none) return none;
  if (interview.questions.every((q) => q.state === "open")) return { what: "identity", to: identityPath(id, step) };
  if (step !== undefined) return { what: "go_on", to: identityPath(id, step), step };
  if (draftsIn(id).length > 0) return { what: "finish_document", to: documentsPath(id) };
  if (none) return none;
  if (list?.documents.some((d) => d.missing.length > 0 || d.checks.length > 0)) return { what: "look", to: documentsPath(id) };
  return { what: "done", to: identityPath(id, RESULT) };
}

const asks = (sheet: ReturnQuestions | undefined) => sheet !== undefined && (openQuestions(sheet).length > 0 || sheet.elsewhere.length > 0);
/** The figures first, then every place on the forms, then the paper. `figures`: what to show before anything is checked.
 *  A file to sign counts while nothing it was printed from has changed, also if the new figures were looked at since. */
function nextOnPaper(id: string, forms: FormsView | undefined, figures: Next): Next {
  if (!forms || forms.sheets.length === 0) return figures;
  const { items, checked, changed } = forms.progress;
  if (changed > 0) return { what: "changed", to: formsPath(id) };
  if (checked === 0) return figures;
  if (checked < items) return { what: "forms", to: formsPath(id) };
  if (forms.stamp.includes("too_early")) return { what: "too_early", to: stepsPath(id) };
  if (forms.exported?.outdated) return { what: "again", to: exportPath(id) };
  return forms.exported && forms.stamp.length === 0 ? { what: "mail", to: stepsPath(id) } : { what: "export", to: exportPath(id) };
}
/** Of a new return, once the answers and documents are in: what the calculator still asks, the figures, the forms. After an
 *  estimate there is nothing to print and mail, but something to wait for. */
export const nextInNew = (id: string, sheet: ReturnQuestions | undefined, forms: FormsView | undefined, estimate: boolean): Next => {
  if (asks(sheet)) return { what: "questions", to: questionsPath(id) };
  const next = nextOnPaper(id, forms, { what: "calculation", to: figuresPath(id) });
  return estimate && next.what === "export" ? { what: "later", to: stepsPath(id) } : next;
};

/** Of a checkup, before all else: the filed return and what happened to it. */
export function nextOnFiled(id: string, record: FiledRecord | undefined): Next | undefined {
  if (filedDrafts.get(id, DRAFT)) return { what: "finish_filed", to: filedPath(id, "lines") };
  if (!record?.filed) return { what: "filed", to: filedPath(id) };
  if (record.filed.to_confirm.length > 0) return { what: "confirm", to: filedPath(id, "lines") };
  if (historyDrafts.get(id, DRAFT)) return { what: "finish_history", to: filedPath(id, "history") };
  if (!isAnswered(record.history)) return { what: "history", to: filedPath(id, "history") };
}
/** And once the answers and documents are in too: what the calculator still asks, and the results. `amend`: the return is about the amended one, not the comparison. */
export function nextInCheckup(id: string, sheet: ReturnQuestions | undefined, amend?: { forms?: FormsView }): Next {
  if (asks(sheet)) return { what: "questions", to: questionsPath(id) };
  return amend ? nextOnPaper(id, amend.forms, { what: "amended", to: amendPath(id) }) : { what: "results", to: checkupPath(id) };
}

function Row({
  title,
  badge,
  to,
  action,
  children,
}: {
  title: string;
  badge?: ReactNode;
  to?: string;
  action?: MessageKey;
  children: ReactNode;
}) {
  const { t } = useI18n();
  return (
    <li className="flex flex-wrap items-start [counter-increment:step] gap-x-6 gap-y-3 p-5 sm:flex-nowrap">
      <div className="min-w-0 flex-1 basis-full space-y-1.5 sm:basis-0">
        <h3 className="flex flex-wrap items-center gap-2 font-semibold">
          <span aria-hidden="true" className="font-normal text-muted tabular-nums before:content-[counter(step)]" />
          {title}
          {badge}
        </h3>
        {children}
      </div>
      {to && action && (
        <Button asChild variant="outline" className="shrink-0">
          <Link to={to}>{t(action)}</Link>
        </Button>
      )}
    </li>
  );
}

function IdentityRow({ id, interview, stuck }: { id: string; interview: Interview; stuck: Question[] }) {
  const { t } = useI18n();
  const done = stepsNow(interview, stuck).filter((step) => step.state === "done").length;
  const begun = interview.questions.some((q) => q.state !== "open");
  const outcome = outcomeNow(interview, stuck);
  const unsaved = unsettling(stuck);
  return (
    <Row title={t("nav.identity")} to={identityPath(id)} action="return.identity.open">
      <p className="text-small text-muted">
        {begun ? t("return.identity.steps", { done, total: interview.steps.length }) : t("return.identity.todo")}
      </p>
      {begun && (
        <p className="pt-1 font-medium">
          <OutcomeTitle outcome={outcome} year={interview.year} />
        </p>
      )}
      {begun && unsaved.length > 0 && (
        <div className="text-small">
          <UnsavedAnswers id={id} year={interview.year} unsaved={unsaved} />
        </div>
      )}
      {begun && outcome === "undetermined" && unsaved.length === 0 && <MissingFacts id={id} interview={interview} />}
    </Row>
  );
}

/** `asked`: an answer is given, so the list of papers comes from the answers. */
function DocumentsRow({ id, documents, error, idle, asked }: { id: string; documents?: DocumentList; error?: unknown; idle: boolean; asked: boolean }) {
  const { t } = useI18n();
  const n = documents?.documents.length ?? 0;
  const counted: [MessageKey, Params?] =
    n === 0 ? ["return.documents.none"] : n === 1 ? ["return.documents.one"] : ["return.documents.count", { n }];
  // Papers there is nothing to copy from, a passport among them, are only on the documents page.
  const wanted = documents && checklist(documents, { idle }).filter((d) => d.status === "missing" && !(`need.${d.kind}` in en));
  const kinds = [...new Set(wanted?.map((d) => d.kind))];
  return (
    <Row title={t("nav.documents")} to={documentsPath(id)} action="return.documents.open">
      {error !== undefined ? (
        <ErrorNote error={error} title={t("doc.load_failed")} />
      ) : (
        <>
          <p className="text-small text-muted">{t(...counted)}</p>
          {asked && kinds.length > 0 && (
            <p className="text-small">{t("return.documents.waiting", { kinds: kinds.join(t("list.separator")) })}</p>
          )}
        </>
      )}
    </Row>
  );
}

function FiledRow({ id, data, error }: { id: string } & Loaded<FiledRecord>) {
  const { t } = useI18n();
  const entered = data?.filed;
  const answered = data && isAnswered(data.history);
  return (
    <Row title={t("checkup.part.filed")} to={filedPath(id)} action={entered ? "return.filed.open" : "return.filed.start"}>
      {error !== undefined ? (
        <ErrorNote error={error} title={t("filed.load_failed")} />
      ) : (
        data && (
          <>
            {entered ? <Entered record={data} /> : <p className="text-small text-muted">{t("return.filed.none")}</p>}
            {(entered || answered) && <p className="text-small text-muted">{t(answered ? "history.some" : "history.none")}</p>}
          </>
        )
      )}
    </Row>
  );
}

/** `early`: there is no document yet, and what is asked depends on them. */
function QuestionsRow({ id, early, data, error }: { id: string; early: boolean } & Loaded<ReturnQuestions>) {
  const { t } = useI18n();
  const open = data ? openQuestions(data).length : 0;
  const elsewhere = data?.elsewhere.length ?? 0;
  return (
    <Row title={t("checkup.part.questions")} to={questionsPath(id)} action="return.questions.open">
      {error !== undefined ? (
        <ErrorNote error={error} title={t("interview.load_failed")} />
      ) : (
        <p className="text-small text-muted">
          {open > 0
            ? t(open === 1 ? "questions.open_one" : "questions.open", { count: open })
            : t(elsewhere > 0 && early ? "return.questions.later" : elsewhere > 0 ? "return.questions.elsewhere" : data && unknownAnswers(data).length > 0 ? "questions.with_unknown" : "questions.none")}
        </p>
      )}
      {data && isUndecided(data) && (
        <div className="text-small">
          <p>{t("return.joint.open")}</p>
          <GoLink go={{ to: questionsPath(id, "taxpayer.joint_choice"), text: t("return.joint.open.go") }} />
        </div>
      )}
      {data && bothChoose(data) && <p className="text-small">{t("return.joint.chosen")}</p>}
    </Row>
  );
}

function ResultsRow({ id, data, error }: { id: string } & Loaded<CheckupView>) {
  const { t } = useI18n();
  return (
    <Row title={t("checkup.part.results")} to={checkupPath(id)} action="return.results.open">
      {error !== undefined ? (
        <ErrorNote error={error} title={t("results.load_failed")} />
      ) : (
        <p className="text-small text-muted">{data ? t(`results.summary.${data.summary.income_tax}`) : t("common.loading")}</p>
      )}
    </Row>
  );
}

/** What an amended return would change. The comparison behind it is a click away there. */
function AmendedRow({ id, data, error }: { id: string } & Loaded<CheckupView>) {
  const { t } = useI18n();
  return (
    <Row title={t("checkup.part.results")} to={amendPath(id)} action="return.amended.open">
      {error !== undefined ? (
        <ErrorNote error={error} title={t("results.load_failed")} />
      ) : (
        <p className="text-small text-muted">{data ? t(`results.summary.${data.summary.income_tax}`) : t("common.loading")}</p>
      )}
      <Link to={checkupPath(id)} className="inline-block py-1 text-small text-accent underline underline-offset-4">
        {t("return.results.compare")}
      </Link>
    </Row>
  );
}

function FiguresRow({ id, data, error }: { id: string } & Loaded<CalculationView>) {
  const { t } = useI18n();
  const outcome = data?.computed?.outcome;
  const outside = isOutside(data);
  return (
    <Row title={t("nav.calculation")} badge={data?.goal === "estimate" && <Badge>{t("badge.estimate")}</Badge>} to={figuresPath(id)} action="return.calculation.open">
      {error !== undefined ? (
        <ErrorNote error={error} title={t("calc.load_failed")} />
      ) : (
        data && (
          <p className={outcome ? "font-medium" : "text-small text-muted"}>
            {outcome
              ? t(`return.calculation.${outcome.kind}`, { amount: formatMoney(outcome.amount) })
              : t(needsOnly8843(data) ? "calc.no_return.title" : outside ? "return.calculation.outside" : "return.calculation.missing")}
          </p>
        )
      )}
    </Row>
  );
}

/** `comes`: there are figures to put on them. */
function FormsRow({ id, estimate, comes, data, error }: { id: string; estimate: boolean; comes: boolean } & Loaded<FormsView>) {
  const { t } = useI18n();
  const { checked = 0, items = 0, changed = 0 } = data?.progress ?? {};
  return (
    <Row title={t("nav.forms")} badge={estimate && <Badge>{t("badge.estimate")}</Badge>} to={comes ? formsPath(id) : undefined} action="return.forms.open">
      {error !== undefined ? (
        <ErrorNote error={error} title={t("forms.load_failed")} />
      ) : (
        <p className="text-small text-muted">
          {!comes || data?.sheets.length === 0
            ? t(estimate ? "return.forms.later.estimate" : "return.forms.later")
            : data
              ? t(items > 0 && checked === items ? "return.forms.done" : "return.forms.progress", { checked, items })
              : t("return.next.waiting")}
        </p>
      )}
      {changed > 0 && <p className="text-small font-medium">{t(changed === 1 ? "return.next.changed.body.one" : "return.next.changed.body", { count: changed })}</p>}
    </Row>
  );
}

function ExportRow({ id, estimate, exported, data }: { id: string; estimate: boolean; exported: FormsView["exported"]; data?: FormsView }) {
  const { t, locale } = useI18n();
  const there = data !== undefined && data.sheets.length > 0;
  const checked = there && !data.stamp.some((reason) => reason !== "by_hand_open");
  if (estimate)
    return (
      <Row title={t("nav.export.estimate")} to={there ? exportPath(id) : undefined} action="return.export.save">
        <p className="text-small text-muted">{t("return.export.estimate")}</p>
        {there && (
          <Link to={stepsPath(id)} className="inline-block py-1 text-small text-accent underline underline-offset-4">
            {t("steps.title.estimate")}
          </Link>
        )}
      </Row>
    );
  return (
    <Row title={t("nav.export")} to={there ? exportPath(id) : undefined} action="return.export.open">
      <p className="text-small text-muted">{t(!there ? "return.export.later" : checked ? "return.export.checked" : "return.export.body")}</p>
      {exported && <p className={exported.outdated ? "text-small font-medium" : "text-small"}>{t(exported.outdated ? "return.export.old" : "return.export.made", { date: formatDate(exported.at, locale) })}</p>}
      {checked && (
        <Link to={stepsPath(id)} className="inline-block py-1 text-small text-accent underline underline-offset-4">
          {t("steps.title")}
        </Link>
      )}
    </Row>
  );
}
