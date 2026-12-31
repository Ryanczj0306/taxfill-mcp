import { ArrowLeft, Check, ChevronDown } from "lucide-react";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { useApp, useIsEstimate, useReturns } from "@/app-context";
import {
  ArrowText, ErrorNote, LoadingText, PageHeader, UpLink, useAfterDraw, useGoTo, useWay, WayText,
} from "@/components/common";
import { makeWords } from "@/components/checkup/words";
import { ConclusionBody, OutcomeTitle } from "@/components/interview/conclusion-panel";
import { questionAnchor, QuestionCard } from "@/components/interview/question-card";
import { Form8843Note } from "@/components/form-8843";
import { useNextPart } from "@/components/next-part";
import { useIsCheckup } from "@/components/only-checkup";
import { OutsideNote } from "@/components/outside";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { keyOr, useI18n } from "@/i18n";
import type { Interview, Question, StepId } from "@/lib/api";
import { openStep, outcomeNow, RESULT, stepsNow } from "@/lib/interview";
import { keyOf, useInterview, type InterviewState, type InterviewStore } from "@/lib/interview-store";
import { documentsPath, identityPath, Link, navigate, returnPath, withBack, type Back } from "@/lib/router";
import { questionText, returnTitle } from "@/lib/text";
import { cn } from "@/lib/utils";

/** What an estimate leaves out for good: nobody has to type it later. */
const NOT_FOR_ESTIMATE = new Set(["tax_id", "address", "bank_account", "retirement_savings", "last_year_figures"]);

export function BackToReturn({ id, back }: { id: string; back?: Back }) {
  const { t } = useI18n();
  const { rows } = useReturns();
  const row = rows?.find((r) => r.id === id);
  return (
    <UpLink id={id} back={back} to={returnPath(id)}>
      {row ? returnTitle(t, row) : t("return.back_one")}
    </UpLink>
  );
}

export function InterviewPage({ id, step, question, back }: { id: string; step?: string; question?: string; back?: Back }) {
  const { t } = useI18n();
  const { store, ...state } = useInterview(id);
  const { interview, loadError } = state;

  useEffect(() => {
    if (interview && step === undefined)
      navigate(withBack(identityPath(id, openStep(interview, store.stuck()) ?? RESULT), back), { replace: true });
  }, [interview, step, id, store, back]);

  const known = step === RESULT || interview?.steps.some((s) => s.id === step);
  return (
    <>
      <BackToReturn id={id} back={back} />
      {interview && step !== undefined && known ? (
        <Step id={id} step={step} asked={question} back={back} interview={interview} state={state} store={store} />
      ) : interview && step !== undefined ? (
        <PageHeader title={t("missing.title")} intro={t("missing.body")} />
      ) : (
        <>
          <PageHeader title={t("nav.identity")} />
          {loadError !== undefined ? (
            <ErrorNote error={loadError} title={t("interview.load_failed")} onRetry={() => void store.load()} />
          ) : (
            <div className="space-y-4">
              <LoadingText />
              <Skeleton className="h-10" />
              <Skeleton className="h-64 rounded-2xl" />
            </div>
          )}
        </>
      )}
    </>
  );
}

function Step({
  id,
  step,
  asked,
  back,
  interview,
  state,
  store,
}: {
  id: string;
  step: string;
  asked?: string;
  back?: Back;
  interview: Interview;
  state: InterviewState;
  store: InterviewStore;
}) {
  const { t } = useI18n();
  const { announce } = useApp();
  const [stopped, setStopped] = useState(false);
  const summary = useRef<HTMLDivElement>(null);
  const after = useAfterDraw();
  const names = [...interview.steps.map((s) => s.id), RESULT];
  const at = names.indexOf(step);
  const title = t(keyOr(`step.${step}`, "step.other"));
  const running = interview.conclusion.facts.year_running === true;
  const questions = interview.questions
    .filter((q) => q.step === step)
    // December 31 is still to come, so the question cannot ask what "was".
    .map((q) => (running && q.id === "marital_status" ? { ...q, variant: "running" } : q));
  const stuck = store.stuck();
  const unsaved = questions.filter((q) => stuck.some((s) => keyOf(s) === keyOf(q)));

  useEffect(() => setStopped(false), [step]);
  useGoTo(asked && questionAnchor(asked), questions.some((q) => keyOf(q) === asked), interview);

  const outcome = outcomeNow(interview, stuck);
  const before = useRef(outcome);
  useEffect(() => {
    if (before.current === outcome) return;
    before.current = outcome;
    announce(t("conclusion.changed", { title: t(`conclusion.${outcome}.title`, { year: interview.year }) }));
  }, [outcome, announce, t, interview.year]);

  // What was said belongs to this page and goes with it.
  useEffect(() => () => announce(""), [announce, step]);

  const next = names[at + 1] ?? RESULT;
  const coming = interview.questions.filter((q) => q.step === next && q.needed && q.state === "open");
  // A page already done for the person themselves: straight to what it asks about the spouse, further down.
  const target = coming.every((q) => q.person === "spouse") ? coming[0] : undefined;
  const way = useWay(id, back)(identityPath(id, next, target && keyOf(target)), keyOr(`step.${next}`, "step.other"));
  const goOn = () => {
    store.flush();
    if (unsaved.length > 0 && !stopped) {
      setStopped(true);
      after(() => summary.current?.focus());
    } else navigate(way.to);
  };
  const people = (["taxpayer", "spouse"] as const).filter((person) => questions.some((q) => q.person === person));
  const lowest = questions.filter((q) => q.person === people.at(-1)).at(-1);
  // "Married" puts questions about the spouse into steps that are already behind the person.
  const spouseNext = interview.questions.find(
    (q) => q.person === "spouse" && q.needed && q.state === "open" && names.indexOf(q.step) < at,
  );

  return (
    <>
      <Path id={id} step={step} steps={stepsNow(interview, stuck)} back={back} />
      <PageHeader
        title={title}
        intro={t(keyOr(`step.${step}.intro`, "step.other.intro"), { year: interview.year })}
        aside={step !== RESULT && <SaveState state={state} waiting={unsaved.length > 0} onRetry={store.retry} />}
      />
      {step === RESULT ? (
        <Result id={id} interview={interview} stuck={stuck} />
      ) : (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_17.5rem]">
          <div className="min-w-0 space-y-4">
            {state.loadError !== undefined && <ErrorNote error={state.loadError} title={t("interview.load_failed")} />}
            {stopped && unsaved.length > 0 && (
              <div ref={summary} tabIndex={-1} role="alert" className="rounded-xl border border-danger bg-surface p-4 outline-none">
                <p className="font-semibold">{t("interview.not_saved.title")}</p>
                <p className="text-small">{t("interview.not_saved.body")}</p>
                <ul className="mt-2 list-disc pl-5">
                  {unsaved.map((q) => (
                    <li key={keyOf(q)}>
                      <button
                        type="button"
                        className="min-h-9 text-left text-small text-accent underline underline-offset-4"
                        onClick={() => document.getElementById(questionAnchor(keyOf(q)))?.focus()}
                      >
                        {questionText(t, q, "prompt", interview.year)}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {people.map((person) => (
              <div key={person} className="space-y-4">
                {people.length > 1 && <h2 className="pt-2 text-heading font-semibold">{t(`interview.person.${person}`)}</h2>}
                {people.length === 1 && person === "taxpayer" && <h2 className="sr-only">{t("interview.questions")}</h2>}
                {people.length === 1 && person === "spouse" && (
                  <h2 className="text-heading font-semibold">{t("interview.person.spouse")}</h2>
                )}
                {questions
                  .filter((q) => q.person === person)
                  .map((q) => (
                    <Fragment key={keyOf(q)}>
                      <QuestionCard
                        question={q}
                        store={store}
                        year={interview.year}
                        problem={state.entries[keyOf(q)]?.problem}
                        conflict={state.entries[keyOf(q)]?.conflict}
                        showProblems={stopped}
                      />
                      {/* The person came for this question alone: the way back is right under it, as it is under the last one. */}
                      {back && keyOf(q) === asked && q !== lowest && (
                        <Button variant="outline" onClick={goOn}>
                          <WayText way={way} />
                        </Button>
                      )}
                      {q.id === "marital_status" && spouseNext && (
                        <Button asChild variant="outline">
                          <Link to={withBack(identityPath(id, spouseNext.step, keyOf(spouseNext)), back)}>
                            <ArrowText>{t("q.marital_status.spouse_next")}</ArrowText>
                          </Link>
                        </Button>
                      )}
                    </Fragment>
                  ))}
              </div>
            ))}
            {questions.length === 0 && (
              <Card>
                <p>{t(step === "documents" ? "interview.empty_documents" : "interview.empty")}</p>
              </Card>
            )}
            {step === "documents" && (
              <Button asChild variant="outline">
                <Link to={documentsPath(id)}>{t("return.documents.open")}</Link>
              </Button>
            )}
            <div className="flex flex-wrap items-center gap-3 border-t border-line pt-6">
              {at > 0 && !back && (
                <Button asChild variant="outline">
                  <Link to={identityPath(id, names[at - 1])}>
                    <ArrowLeft aria-hidden="true" />
                    {t("interview.back")}
                  </Link>
                </Button>
              )}
              <Button className="ml-auto" onClick={goOn}>
                {stopped && unsaved.length > 0 ? <ArrowText>{t("interview.go_anyway")}</ArrowText> : <WayText way={way} />}
              </Button>
            </div>
          </div>
          <aside aria-labelledby="so-far" className="rounded-2xl bg-accent-soft p-5 lg:sticky lg:top-6 lg:max-h-[calc(100dvh-3rem)] lg:overflow-y-auto">
            <h2 id="so-far" className="mb-2 text-fine font-medium text-muted">
              {t("conclusion.so_far")}
            </h2>
            <p className="mb-3 font-semibold">
              <OutcomeTitle outcome={outcome} year={interview.year} />
            </p>
            <ConclusionBody id={id} interview={interview} stuck={stuck} short />
          </aside>
        </div>
      )}
    </>
  );
}

function Path({ id, step, steps: asked, back }: { id: string; step: string; steps: Interview["steps"]; back?: Back }) {
  const { t } = useI18n();
  const steps: { id: StepId | typeof RESULT; state?: string }[] = [...asked, { id: RESULT }];
  const at = steps.findIndex((s) => s.id === step);
  const name = (s: string) => t(keyOr(`step.${s}`, "step.other"));
  const link = (s: (typeof steps)[number], n: number, className: string): ReactNode => (
    <Link to={withBack(identityPath(id, s.id), back)} aria-current={n === at ? "step" : undefined} className={className}>
      <span className="flex items-center gap-1">
        {name(s.id)}
        {s.state === "done" && <Check aria-hidden="true" className="size-3.5 shrink-0 text-accent" />}
      </span>
      {s.state && <span className="sr-only">{t(keyOr(`step.state.${s.state}`, "step.state.todo"))}</span>}
    </Link>
  );
  return (
    <nav aria-label={t("interview.steps")} className="mb-7">
      <ol className="hidden grid-flow-col auto-cols-fr gap-2 sm:grid">
        {steps.map((s, n) => (
          <li key={s.id}>
            {link(
              s,
              n,
              cn(
                "block h-full border-t-4 pt-1.5 text-fine",
                n === at ? "border-accent font-semibold text-ink" : "text-muted hover:text-ink",
                n !== at && (s.state === "done" ? "border-accent" : s.state === "started" ? "border-field" : "border-line"),
              ),
            )}
          </li>
        ))}
      </ol>
      <details className="group/steps rounded-xl border border-line bg-surface sm:hidden">
        <summary className="flex list-none items-center justify-between gap-3 px-4 py-3 text-small [&::-webkit-details-marker]:hidden">
          {step === RESULT ? name(step) : t("interview.step_of", { step: at + 1, total: asked.length, title: name(step) })}
          <ChevronDown aria-hidden="true" className="size-4 shrink-0 text-accent transition-transform group-open/steps:rotate-180" />
        </summary>
        <ol className="border-t border-line py-1">
          {steps.map((s, n) => (
            <li key={s.id}>
              {link(s, n, cn("flex min-h-11 items-center px-4 text-small", n === at && "font-semibold text-accent"))}
            </li>
          ))}
        </ol>
      </details>
    </nav>
  );
}

export function SaveState({
  state,
  waiting,
  onRetry,
}: {
  state: Pick<InterviewState, "saveError" | "saving" | "pending" | "saved">;
  waiting: boolean;
  onRetry: () => void;
}) {
  const { t } = useI18n();
  if (state.saveError !== undefined)
    return (
      <div className="w-full">
        <ErrorNote error={state.saveError} title={t("interview.save.failed")} onRetry={onRetry} />
      </div>
    );
  const text = state.saving || state.pending ? "saving" : waiting ? "waiting" : state.saved ? "saved" : "auto";
  return (
    <p role="status" className="flex min-h-6 items-center gap-1.5 text-fine text-muted">
      {text === "saved" && <Check aria-hidden="true" className="size-4 text-accent" />}
      {t(`interview.save.${text}`)}
    </p>
  );
}

function Result({ id, interview, stuck }: { id: string; interview: Interview; stuck: Question[] }) {
  const { t, locale } = useI18n();
  const checkup = useIsCheckup(id);
  const estimate = useIsEstimate(id);
  const next = useNextPart(id, "identity");
  // In a checkup the documents are usually in by now.
  const further = next?.part === "nav.documents" ? undefined : next;
  const later = interview.handled_later.filter((code) => !(estimate && NOT_FOR_ESTIMATE.has(code)));
  const outcome = outcomeNow(interview, stuck);
  const unfinished = stepsNow(interview, stuck).filter((s) => s.state !== "done");
  return (
    <div className="space-y-6">
      <section className="rounded-2xl bg-accent-soft p-6 sm:p-8">
        <h2 className="mb-4 text-heading font-semibold">
          <OutcomeTitle outcome={outcome} year={interview.year} />
        </h2>
        <div className="max-w-[42rem]">
          <ConclusionBody id={id} interview={interview} stuck={stuck} />
        </div>
      </section>
      <OutsideNote id={id} />
      {interview.conclusion.form_8843 && outcome !== "undetermined" && (
        <Card className="space-y-3">
          <CardTitle>{t("f8843.title")}</CardTitle>
          <Form8843Note words={makeWords(t, locale, { id, year: interview.year, documents: [], interview })} form={interview.conclusion.form_8843} />
        </Card>
      )}
      {unfinished.length > 0 && (
        <Card className="space-y-2">
          <CardTitle>{t("interview.unfinished_steps")}</CardTitle>
          <ul>
            {unfinished.map((s) => (
              <li key={s.id}>
                <Link
                  to={identityPath(id, s.id)}
                  className="inline-flex min-h-11 items-center text-accent underline underline-offset-4 hover:text-accent-hover"
                >
                  {t(keyOr(`step.${s.id}`, "step.other"))}
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {/* In a checkup it is first looked up what is still missing. */}
      {(!checkup || next) && (
        <Card className="space-y-4">
          <CardTitle>{further ? t("interview.next", { title: t(further.part) }) : t("interview.after.title")}</CardTitle>
          {!further && <p>{t(estimate ? "interview.after.body.estimate" : "interview.after.body")}</p>}
          <div className="flex flex-wrap gap-3">
            {further && (
              <Button asChild>
                <Link to={further.to}>
                  <ArrowText>{t("home.continue")}</ArrowText>
                </Link>
              </Button>
            )}
            <Button asChild variant={further ? "outline" : "primary"}>
              <Link to={documentsPath(id)}>{further ? t("return.documents.open") : <ArrowText>{t("return.documents.open")}</ArrowText>}</Link>
            </Button>
          </div>
        </Card>
      )}
      {/* A checkup needs no personal details, and what the calculator still asks has its own page there. */}
      {!checkup && interview.handled_later.length > 0 && (
        <Card className="space-y-3 bg-transparent">
          <CardTitle>{t("later.title")}</CardTitle>
          {later.length > 0 && (
            <>
              <p className="text-small text-muted">{t("later.intro")}</p>
              <ul className="space-y-2 text-small">
                {later.map((code) => (
                  <li key={code}>{t(keyOr(`later.${code}`, "later.other"))}</li>
                ))}
              </ul>
            </>
          )}
          {estimate && <p className="text-small">{t("later.estimate")}</p>}
        </Card>
      )}
      <Alert>{t("conclusion.check_yourself")}</Alert>
    </div>
  );
}
