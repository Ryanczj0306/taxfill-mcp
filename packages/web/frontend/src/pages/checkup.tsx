import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { byCause, cardId, Difference, keyOf } from "@/components/checkup/difference";
import { Disclosure, Fold, GoLink, goTo, SaidList, Section } from "@/components/checkup/parts";
import { Arithmetic, Checked, Dates, DocumentChecks, FICA, Fica, First, FormCheck, LINES, Money, Next, Notes, notesOf, results, Unable } from "@/components/checkup/sections";
import type { CheckupView, LineDiff } from "@/components/checkup/types";
import { JointSection } from "@/components/joint-choice";
import { makeWords, problemList, type Words } from "@/components/checkup/words";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { type MessageKey, useI18n } from "@/i18n";
import { api } from "@/lib/api";
import { draftsIn } from "@/lib/document-drafts";
import { filedDrafts, historyDrafts } from "@/lib/filed";
import { interviewStore, keyOf as keyOfAnswer, useInterview } from "@/lib/interview-store";
import { afterSaving, returnQuestionStore } from "@/lib/return-questions";
import { reportPath } from "@/lib/router";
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
    () => view && makeWords(t, locale, { id, year: view.year, documents: view.documents, interview, counts: view.count_lines, rows: view.line_diffs, back: "results" }),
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
        <Results id={id} view={view} words={words} line={line} joint={<JointSection id={id} words={words} interview={interview} />} />
      )}
    </>
  );
}

function Results({ id, view, words, line, joint }: { id: string; view: CheckupView; words: Words; line?: string; joint: ReactNode }) {
  const { t } = words;
  const known = line !== undefined && view.line_diffs.some((d) => keyOf(d) === line);
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set(known ? [LINES] : []));
  useEffect(() => {
    if (known) setOpened((before) => new Set([...before, LINES]));
  }, [known, line]);
  const toggle = (part: string) =>
    setOpened((before) => {
      const next = new Set(before);
      if (!next.delete(part)) next.add(part);
      return next;
    });
  /** Open a part, if it is folded, and go to it. */
  const reveal = (part: string) => {
    setOpened((before) => new Set([...before, part]));
    goTo(part);
  };
  const found = view.summary.fica === "found";
  const result = results(words, view);
  const both = { words, view };
  const fold = (part: string, title: MessageKey, said: string, body: ReactNode) => (
    <Fold key={part} id={part} title={t(title)} result={said} open={opened.has(part)} onToggle={() => toggle(part)}>
      {body}
    </Fold>
  );
  return (
    <div className="space-y-10">
      <Unsaved words={words} id={id} />
      <First {...both} reveal={reveal} />
      <Next {...both} reveal={reveal} />
      {found && (
        <Section id={FICA} title={t("results.fica.title")}>
          <Fica {...both} />
        </Section>
      )}
      <WhyNoFigure {...both} />
      {joint}
      <Unable {...both} />
      <div>
        <p className="mb-2 text-small font-medium text-muted">{t("results.detail.title")}</p>
        <div className="divide-y divide-line border-y border-line">
          {fold("checkup-form", "results.form.title", result.form, <FormCheck {...both} />)}
          {fold("checkup-documents", "results.documents.title", result.documents, <DocumentChecks {...both} />)}
          {fold("checkup-money", "results.money.title", result.money, <Money {...both} />)}
          {(view.line_diffs.length > 0 || view.checked.some((c) => c.code === "lines")) &&
            fold(LINES, "results.lines.title", result.lines, <Lines {...both} line={line} />)}
          {view.arithmetic.length > 0 && fold("checkup-arithmetic", "results.arithmetic.title", result.arithmetic, <Arithmetic {...both} />)}
          {notesOf(view).length > 0 && fold("checkup-notes", "results.notes.title", result.notes, <Notes {...both} />)}
          {!found && fold(FICA, "results.fica.title", result.fica, view.fica.code === null && <Fica {...both} />)}
          {view.deadlines.length > 0 && fold("checkup-dates", "results.dates.title", result.dates, <Dates {...both} />)}
          {view.checked.length > 0 && fold("checkup-checked", "results.checked.title", result.checked, <Checked {...both} />)}
        </div>
      </div>
      {view.filed && <GoLink go={{ to: reportPath(id), text: t("report.open") }} />}
    </div>
  );
}

/** What was typed on another page and has not reached the server: the results below know nothing of it. */
export function Unsaved({ words, id }: { words: Words; id: string }) {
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

  if (view.line_diffs.length === 0) return <p>{t("results.lines.none")}</p>;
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
    <>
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
    </>
  );
}
