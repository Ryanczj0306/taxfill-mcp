import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowText, ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { byCause, cardId, Difference, keyOf } from "@/components/checkup/difference";
import { Disclosure, GoLink, goTo, SaidList, Section } from "@/components/checkup/parts";
import { Answers, Arithmetic, Checked, Dates, DocumentChecks, Fica, FormCheck, Money, Notes, Unable } from "@/components/checkup/sections";
import type { CheckupView, LineDiff } from "@/components/checkup/types";
import { decision, makeWords, problemList, type Words } from "@/components/checkup/words";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/i18n";
import { api } from "@/lib/api";
import { draftsIn } from "@/lib/document-drafts";
import { filedDrafts, historyDrafts } from "@/lib/filed";
import { interviewStore, keyOf as keyOfAnswer, useInterview } from "@/lib/interview-store";
import { afterSaving, returnQuestionStore } from "@/lib/return-questions";
import { amendPath, Link } from "@/lib/router";
import { BackToReturn } from "@/pages/interview";

const loadResults = afterSaving(api.checkup);

/** What the filed return, the documents and the answers say about each other. `line` is "f1040.25a": the difference to
 *  open. The page may be opened at any time; it says what can be told so far and names what is missing. */
export function CheckupPage({ id, line }: { id: string; line?: string }) {
  const { t, locale } = useI18n();
  const { interview, loadError } = useInterview(id);
  const [view, setView] = useState<CheckupView>();
  const [error, setError] = useState<unknown>();
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let current = true;
    setError(undefined);
    loadResults(id).then(
      (next) => current && setView(next),
      (problem: unknown) => current && setError(problem),
    );
    return () => {
      current = false;
    };
  }, [id, turn]);
  const words = useMemo(
    () => view && makeWords(t, locale, { id, year: view.year, documents: view.documents, interview, counts: view.count_lines }),
    // t changes with the language alone
    [view, locale, id, interview],
  );

  return (
    <>
      <BackToReturn id={id} />
      <PageHeader title={t("checkup.part.results")} />
      {error !== undefined ? (
        <ErrorNote error={error} title={t("results.load_failed")} onRetry={() => setTurn((n) => n + 1)} />
      ) : !view || !words || (!interview && loadError === undefined) ? (
        <div className="space-y-6">
          <LoadingText />
          <Skeleton className="h-72 rounded-2xl" />
          <Skeleton className="h-48 rounded-2xl" />
        </div>
      ) : (
        <Results id={id} view={view} words={words} line={line} />
      )}
    </>
  );
}

function Results({ id, view, words, line }: { id: string; view: CheckupView; words: Words; line?: string }) {
  const { t } = words;
  const clean = view.summary.income_tax === "none_found";
  return (
    <div className="space-y-10">
      <Unsaved words={words} id={id} />
      <Answers words={words} view={view} />
      {clean && <Checked words={words} view={view} />}
      <WhyNoFigure words={words} view={view} />
      <FormCheck words={words} view={view} />
      <DocumentChecks words={words} view={view} />
      <Arithmetic words={words} view={view} />
      <Money words={words} view={view} />
      <Lines words={words} view={view} line={line} />
      <Notes words={words} view={view} />
      <Fica words={words} view={view} />
      <Dates words={words} view={view} />
      <Unable words={words} view={view} />
      {!clean && <Checked words={words} view={view} />}
      {/* Without new figures there is nothing to put into a draft. */}
      {view.summary.income_tax === "differences_found" && view.computed !== null && (
        <Card className="space-y-3">
          <CardTitle>{t("results.amend.title")}</CardTitle>
          <p>{t(decision(view.totals.direction))}</p>
          <Button asChild variant="outline">
            <Link to={amendPath(id)}>
              <ArrowText>{t("results.amend.action")}</ArrowText>
            </Link>
          </Button>
        </Card>
      )}
    </div>
  );
}

/** What was typed on another page and has not reached the server: the results below know nothing of it. */
function Unsaved({ words, id }: { words: Words; id: string }) {
  const [answer] = interviewStore(id).stuck();
  const pages = [
    answer !== undefined && words.questionLink(keyOfAnswer(answer)),
    draftsIn(id).length > 0 && words.link("documents"),
    filedDrafts.in(id).length > 0 && words.link("lines"),
    historyDrafts.in(id).length > 0 && words.link("history"),
    returnQuestionStore(id).stuck().length > 0 && words.link("questions"),
  ].filter((go) => go !== false);
  if (pages.length === 0) return null;
  return (
    <Alert>
      <p className="font-medium">{words.t("results.unsaved")}</p>
      {pages.map((go) => (
        <p key={go.to}>
          <GoLink go={go} />
        </p>
      ))}
    </Alert>
  );
}

/** Every missing answer or document, or what this version does not cover, each with the page that settles it. */
function WhyNoFigure({ words, view }: { words: Words; view: CheckupView }) {
  const { t } = words;
  const problems = view.problems.length > 0 ? view.problems : view.form_check.problems;
  if (view.computed || problems.length === 0) return null;
  const outside = problems.some((p) => p.kind === "out_of_scope");
  return (
    <Section id="checkup-open" title={t(outside ? "results.not_covered.title" : "results.open.title")}>
      <p>{t(outside ? "results.not_covered.body" : "results.open.body")}</p>
      <SaidList items={problemList(words, problems)} />
    </Section>
  );
}

const OTHERS = "others";
/** Where differences start, and folded under each the lines that only follow. */
function Lines({ words, view, line }: { words: Words; view: CheckupView; line?: string }) {
  const { t } = words;
  const { roots, others } = useMemo(() => byCause(view.line_diffs), [view]);
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  const toggle = (key: string) =>
    setOpened((before) => {
      const next = new Set(before);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  // The line is drawn only once its fold is open, so the way to it is an effect of its own.
  const [goal, setGoal] = useState<{ key: string }>();
  const show = useCallback(
    (key: string) => {
      const fold = roots.find((r) => r.followers.some((d) => keyOf(d) === key));
      const inOthers = others.some((d) => keyOf(d) === key);
      setOpened((before) => new Set([...before, key, ...(fold ? [`under-${keyOf(fold.diff)}`] : inOthers ? [OTHERS] : [])]));
      setGoal({ key });
    },
    [roots, others],
  );
  useEffect(() => {
    if (goal) goTo(cardId(goal.key));
  }, [goal]);
  useEffect(() => {
    if (line && view.line_diffs.some((d) => keyOf(d) === line)) show(line);
  }, [line, view, show]);

  if (view.line_diffs.length === 0)
    return view.checked.some((c) => c.code === "lines") ? (
      <Section id="checkup-lines" title={t("results.lines.title")}>
        <p>{t("results.lines.none")}</p>
      </Section>
    ) : null;
  const shared = { words, view, opened, toggle, show };
  const fold = (key: string, summary: string, diffs: LineDiff[]) => (
    <Disclosure id={key} summary={summary} open={opened.has(key)} onToggle={() => toggle(key)}>
      <ul className="space-y-5 border-l-2 border-line pl-4">
        {diffs.map((diff) => (
          <li key={keyOf(diff)}>
            <Difference diff={diff} small {...shared} />
          </li>
        ))}
      </ul>
    </Disclosure>
  );
  return (
    <Section id="checkup-lines" title={t("results.lines.title")}>
      <p className="text-small text-muted">{t("checkup.federal_only")}</p>
      {roots.map(({ diff, followers }) => (
        <Card key={keyOf(diff)} className="space-y-3">
          <p className="text-fine font-semibold text-accent">{t("results.lines.root")}</p>
          <Difference diff={diff} {...shared} />
          {followers.length > 0 &&
            fold(
              `under-${keyOf(diff)}`,
              followers.length === 1 ? t("results.lines.follower_one") : t("results.lines.followers", { count: followers.length }),
              followers,
            )}
        </Card>
      ))}
      {others.length > 0 && (
        <Card>
          <h3 className="sr-only">{t("results.lines.others")}</h3>
          {fold(OTHERS, t("results.lines.others"), others)}
        </Card>
      )}
    </Section>
  );
}
