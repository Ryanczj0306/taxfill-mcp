import { useEffect, useState, type ReactNode } from "react";
import { ArrowText, ErrorNote, LoadingText } from "@/components/common";
import { MissingFacts, OutcomeTitle, UnsavedAnswers } from "@/components/interview/conclusion-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { en } from "@/i18n/en";
import { keyOr, useI18n, type MessageKey, type Params } from "@/i18n";
import { api, type DocumentList, type Interview, type Question } from "@/lib/api";
import { draftsIn } from "@/lib/document-drafts";
import { openStep, outcomeNow, RESULT, stepsNow, unsettling } from "@/lib/interview";
import { keyOf, useInterview } from "@/lib/interview-store";
import { documentsPath, identityPath, Link } from "@/lib/router";

/** What is done in a return, and the one thing to do next. */
export function ReturnProgress({ id }: { id: string }) {
  const { t } = useI18n();
  const { interview, loadError, store } = useInterview(id);
  const [documents, setDocuments] = useState<DocumentList>();
  const [documentsError, setDocumentsError] = useState<unknown>();
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let current = true;
    setDocumentsError(undefined);
    api.documents(id).then(
      (list) => current && setDocuments(list),
      (error: unknown) => current && setDocumentsError(error),
    );
    return () => {
      current = false;
    };
  }, [id, turn]);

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
  if (!interview || (!documents && documentsError === undefined))
    return (
      <>
        <LoadingText />
        <Skeleton className="h-40 rounded-2xl" />
        <Skeleton className="h-56 rounded-2xl" />
      </>
    );
  const stuck = store.stuck();
  const next = nextStep(id, interview, documents, stuck);
  return (
    <>
      <section className="rounded-2xl bg-accent-soft p-6 sm:p-8">
        <p className="text-fine font-medium text-muted">{t("return.next")}</p>
        <h2 className="mt-1 text-heading font-semibold">{t(`return.next.${next.what}.title`)}</h2>
        <p className="mt-2 max-w-[38rem]">
          {t(`return.next.${next.what}.body`, { step: next.step ? t(keyOr(`step.${next.step}`, "step.other")) : "" })}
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
          <DocumentsRow id={id} documents={documents} error={documentsError} />
          <Row area="calculation" badge={<Badge>{t("badge.coming")}</Badge>}>
            <p className="text-small text-muted">{t("return.calculation.body")}</p>
          </Row>
        </ul>
      </section>
    </>
  );
}

type Next = { what: "finish" | "finish_document" | "identity" | "go_on" | "documents" | "look" | "done"; to: string; step?: string };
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

function Row({
  area,
  badge,
  to,
  action,
  children,
}: {
  area: "identity" | "documents" | "calculation";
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
          {t(`nav.${area}`)}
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
    <Row area="identity" to={identityPath(id)} action="return.identity.open">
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

function DocumentsRow({ id, documents, error }: { id: string; documents?: DocumentList; error?: unknown }) {
  const { t } = useI18n();
  const n = documents?.documents.length ?? 0;
  const counted: [MessageKey, Params?] =
    n === 0 ? ["return.documents.none"] : n === 1 ? ["return.documents.one"] : ["return.documents.count", { n }];
  // Papers there is nothing to copy from, a passport among them, are only on the documents page.
  const wanted = documents?.required.filter((d) => d.status === "missing" && !(`need.${d.kind}` in en));
  const kinds = [...new Set(wanted?.map((d) => d.kind))];
  return (
    <Row area="documents" to={documentsPath(id)} action="return.documents.open">
      {error !== undefined ? (
        <ErrorNote error={error} title={t("doc.load_failed")} />
      ) : (
        <>
          <p className="text-small text-muted">{t(...counted)}</p>
          {kinds.length > 0 && (
            <p className="text-small">{t("return.documents.waiting", { kinds: kinds.join(t("list.separator")) })}</p>
          )}
        </>
      )}
    </Row>
  );
}
