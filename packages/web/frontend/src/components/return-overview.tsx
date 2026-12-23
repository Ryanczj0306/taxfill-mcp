import { useEffect, useState, type ReactNode } from "react";
import type { CheckupView } from "@/components/checkup/types";
import { ArrowText, ErrorNote, LoadingText } from "@/components/common";
import { Entered } from "@/components/filed/entered";
import { MissingFacts, OutcomeTitle, UnsavedAnswers } from "@/components/interview/conclusion-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { en } from "@/i18n/en";
import { keyOr, useI18n, type MessageKey, type Params } from "@/i18n";
import { api, type DocumentList, type FiledRecord, type Interview, type Question, type ReturnQuestions } from "@/lib/api";
import { draftsIn } from "@/lib/document-drafts";
import { DRAFT, filedDrafts, historyDrafts, isAnswered } from "@/lib/filed";
import { openStep, outcomeNow, RESULT, stepsNow, unsettling } from "@/lib/interview";
import { keyOf, useInterview } from "@/lib/interview-store";
import { checklist } from "@/lib/paper";
import { afterSaving, openQuestions, unknownAnswers } from "@/lib/return-questions";
import { checkupPath, documentsPath, filedPath, identityPath, Link, questionsPath } from "@/lib/router";

const loadQuestions = afterSaving(api.returnQuestions);
const loadResults = afterSaving(api.checkup);
type Loaded<T> = { data?: T; error?: unknown };
const settled = ({ data, error }: Loaded<unknown>) => data !== undefined || error !== undefined;
/** One part of the return, read when the page opens. `skip` for a part this return does not have. */
function useLoaded<T>(load: (id: string) => Promise<T>, id: string, turn: number, skip = false): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>({});
  useEffect(() => {
    if (skip) return;
    let current = true;
    load(id).then(
      (data) => current && setState({ data }),
      (error: unknown) => current && setState((before) => ({ ...before, error })),
    );
    return () => {
      current = false;
    };
  }, [load, id, turn, skip]);
  return state;
}

/** What is done in a return, and the one thing to do next. `checkup`: the filed return can be compared here. */
export function ReturnProgress({ id, checkup }: { id: string; checkup: boolean }) {
  const { t } = useI18n();
  const { interview, loadError, store } = useInterview(id);
  const [turn, setTurn] = useState(0);
  const { data: documents, error: documentsError } = useLoaded(api.documents, id, turn);
  const filed = useLoaded(api.filed, id, turn, !checkup);
  const questions = useLoaded(loadQuestions, id, turn, !checkup);
  const results = useLoaded(loadResults, id, turn, !checkup);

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
  if (!interview || (!documents && documentsError === undefined) || (checkup && !(settled(filed) && settled(questions))))
    return (
      <>
        <LoadingText />
        <Skeleton className="h-40 rounded-2xl" />
        <Skeleton className="h-56 rounded-2xl" />
      </>
    );
  const stuck = store.stuck();
  const own = nextStep(id, interview, documents, stuck);
  const next: Next = checkup && (own.what === "look" || own.what === "done") ? nextInCheckup(id, filed.data, questions.data) : own;
  return (
    <>
      <section className="rounded-2xl bg-accent-soft p-6 sm:p-8">
        <p className="text-fine font-medium text-muted">{t("return.next")}</p>
        <h2 className="mt-1 text-heading font-semibold">{t(`return.next.${next.what}.title`)}</h2>
        <p className="mt-2 max-w-[38rem]">
          {t(`return.next.${next.what}.body`, {
            step: next.step ? t(keyOr(`step.${next.step}`, "step.other")) : "",
          })}
        </p>
        <Button asChild className="mt-5">
          <Link to={next.to}>
            <ArrowText>{t(`return.next.${next.what}.action`)}</ArrowText>
          </Link>
        </Button>
      </section>
      <section>
        <h2 className="mb-3 text-heading font-semibold">{t("return.progress")}</h2>
        <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
          <IdentityRow id={id} interview={interview} stuck={stuck} />
          <DocumentsRow id={id} documents={documents} error={documentsError} asked={interview.questions.some((q) => q.state !== "open")} />
          {checkup ? (
            <>
              <FiledRow id={id} {...filed} />
              <QuestionsRow id={id} {...questions} />
              <ResultsRow id={id} {...results} />
            </>
          ) : (
            <Row title={t("nav.calculation")} badge={<Badge>{t("badge.coming")}</Badge>}>
              <p className="text-small text-muted">{t("return.calculation.body")}</p>
            </Row>
          )}
        </ul>
      </section>
    </>
  );
}

type OwnStep = "finish" | "finish_document" | "identity" | "go_on" | "documents" | "look" | "done";
type CheckupStep = "finish_filed" | "finish_history" | "filed" | "confirm" | "history" | "questions" | "results";
type Next = { what: OwnStep | CheckupStep; to: string; step?: string };
export function nextStep(id: string, interview: Interview, list: DocumentList | undefined, stuck: Question[] = []): Next {
  const step = openStep(interview);
  if (stuck[0]) return { what: "finish", to: identityPath(id, stuck[0].step, keyOf(stuck[0])), step: stuck[0].step };
  if (interview.questions.every((q) => q.state === "open")) return { what: "identity", to: identityPath(id, step) };
  if (step !== undefined) return { what: "go_on", to: identityPath(id, step), step };
  if (draftsIn(id).length > 0) return { what: "finish_document", to: documentsPath(id) };
  if (list?.documents.length === 0) return { what: "documents", to: documentsPath(id, "new") };
  if (list?.documents.some((d) => d.missing.length > 0 || d.checks.length > 0)) return { what: "look", to: documentsPath(id) };
  return { what: "done", to: identityPath(id, RESULT) };
}

/** Once the answers and documents are in: the filed return, what happened to it, and what the calculator still asks. */
export function nextInCheckup(id: string, record: FiledRecord | undefined, sheet: ReturnQuestions | undefined): Next {
  if (filedDrafts.get(id, DRAFT)) return { what: "finish_filed", to: filedPath(id, "lines") };
  if (!record?.filed) return { what: "filed", to: filedPath(id) };
  if (record.filed.to_confirm.length > 0) return { what: "confirm", to: filedPath(id, "lines") };
  if (historyDrafts.get(id, DRAFT)) return { what: "finish_history", to: filedPath(id, "history") };
  if (!isAnswered(record.history)) return { what: "history", to: filedPath(id, "history") };
  if (sheet && (openQuestions(sheet).length > 0 || sheet.elsewhere.length > 0)) return { what: "questions", to: questionsPath(id) };
  return { what: "results", to: checkupPath(id) };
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
    <li className="flex flex-wrap items-start gap-x-6 gap-y-3 p-5 sm:flex-nowrap">
      <div className="min-w-0 flex-1 basis-full space-y-1.5 sm:basis-0">
        <h3 className="flex flex-wrap items-center gap-2 font-semibold">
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
function DocumentsRow({ id, documents, error, asked }: { id: string; documents?: DocumentList; error?: unknown; asked: boolean }) {
  const { t } = useI18n();
  const n = documents?.documents.length ?? 0;
  const counted: [MessageKey, Params?] =
    n === 0 ? ["return.documents.none"] : n === 1 ? ["return.documents.one"] : ["return.documents.count", { n }];
  // Papers there is nothing to copy from, a passport among them, are only on the documents page.
  const wanted = documents && checklist(documents).filter((d) => d.status === "missing" && !(`need.${d.kind}` in en));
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

function QuestionsRow({ id, data, error }: { id: string } & Loaded<ReturnQuestions>) {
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
            : t(elsewhere > 0 ? "return.questions.elsewhere" : data && unknownAnswers(data).length > 0 ? "questions.with_unknown" : "questions.none")}
        </p>
      )}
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
