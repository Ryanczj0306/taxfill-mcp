import { useEffect, useMemo, useState } from "react";
import { BulletList, ErrorNote, LoadingText, PageHeader, UpLink } from "@/components/common";
import { GoLink, goTo, SaidList, Section } from "@/components/checkup/parts";
import { Arithmetic, Checked, Dates, DocumentChecks, DOCUMENTS, FICA, Fica, First, LINES, Money, Notes, notesOf, Unable } from "@/components/checkup/sections";
import type { CheckupView } from "@/components/checkup/types";
import { makeWords, problemList, type Words } from "@/components/checkup/words";
import { PrintedDifferences } from "@/components/export/printed-difference";
import { PrintButton, PrintSheet, useMade } from "@/components/export/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/i18n";
import { api } from "@/lib/api";
import { useInterview } from "@/lib/interview-store";
import { afterSaving } from "@/lib/return-questions";
import { checkupPath } from "@/lib/router";

const loadResults = afterSaving(api.checkup);

/** The results of a checkup on paper: the same words and figures as on the page of the results, everything open. */
export function ReportPage({ id }: { id: string }) {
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
    <PrintSheet>
      <div className="screen-only">
        <UpLink id={id} to={checkupPath(id)}>
          {t("checkup.part.results")}
        </UpLink>
      </div>
      {error !== undefined ? (
        <>
          <PageHeader title={t("report.short")} />
          <ErrorNote error={error} title={t("report.load_failed")} onRetry={() => setTurn((n) => n + 1)} />
        </>
      ) : !view || !words || (!interview && loadError === undefined) ? (
        <>
          <PageHeader title={t("report.short")} />
          <div className="space-y-6">
            <LoadingText />
            <Skeleton className="h-72 rounded-2xl" />
          </div>
        </>
      ) : (
        <Report words={words} view={view} />
      )}
    </PrintSheet>
  );
}

function Report({ words, view }: { words: Words; view: CheckupView }) {
  const { t } = words;
  const made = useMade();
  const both = { words, view };
  const nothing = view.filed === null;
  const problems = view.computed ? [] : view.problems.length > 0 ? view.problems : view.form_check.problems;
  return (
    <>
      <PageHeader title={t("report.title", { year: view.year })} intro={nothing ? undefined : t("report.intro")} />
      {nothing ? (
        <div className="space-y-4">
          <p>{t("report.nothing")}</p>
          <GoLink go={{ to: checkupPath(words.id), text: t("report.nothing.action") }} />
        </div>
      ) : (
        <div className="space-y-10">
          <div className="space-y-3">
            <p className="text-small text-muted">{t("report.made", made)}</p>
            <div className="screen-only space-y-2">
              <PrintButton text={t("report.print")} />
              <p className="text-small text-muted">{t("report.print_hint")}</p>
            </div>
          </div>
          <First {...both} reveal={goTo} />
          <Section id="report-compared" title={t("report.compared")}>
            <Checked {...both} />
            {view.documents.length > 0 && (
              <div>
                <h3 className="mb-2 font-semibold">{t("report.used")}</h3>
                <BulletList items={[...new Set(view.documents.map((d) => words.paper(d.id)))]} />
              </div>
            )}
          </Section>
          {problems.length > 0 && (
            <Section id="report-missing" title={t("report.missing")}>
              <SaidList items={problemList(words, problems)} />
            </Section>
          )}
          {view.line_diffs.length > 0 && (
            <Section id={LINES} title={t("report.diffs")}>
              <PrintedDifferences {...both} />
            </Section>
          )}
          {view.document_checks.length > 0 && (
            <Section id={DOCUMENTS} title={t("results.documents.title")}>
              <DocumentChecks {...both} />
            </Section>
          )}
          {view.arithmetic.length > 0 && (
            <Section id="report-arithmetic" title={t("results.arithmetic.title")}>
              <Arithmetic {...both} />
            </Section>
          )}
          <Section id="report-money" title={t("results.money.title")}>
            <Money {...both} />
          </Section>
          {view.summary.fica === "found" && (
            <Section id={FICA} title={t("results.fica.title")}>
              <Fica {...both} />
            </Section>
          )}
          {notesOf(view).length > 0 && (
            <Section id="report-notes" title={t("results.notes.title")}>
              <Notes {...both} />
            </Section>
          )}
          {view.deadlines.length > 0 && (
            <Section id="report-dates" title={t("results.dates.title")}>
              <Dates {...both} />
            </Section>
          )}
          <Unable {...both} />
          <p className="text-small text-muted">{t("report.not_advice")}</p>
        </div>
      )}
    </>
  );
}
