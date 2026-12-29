import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useApp } from "@/app-context";
import { NoFigures } from "@/components/calculation/no-figures";
import { StepList } from "@/components/calculation/step-list";
import { AllLines } from "@/components/checkup/difference";
import { Fold, GoLink, Section } from "@/components/checkup/parts";
import { makeWords, type Words } from "@/components/checkup/words";
import { ArrowText, BulletList, ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { JointSection } from "@/components/joint-choice";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/i18n";
import { api, type Interview } from "@/lib/api";
import { formsApi, type CalculationView } from "@/lib/forms";
import { afterSaving } from "@/lib/return-questions";
import { formsPath, Link, paperPath, statesPath, stepsPath, withBack } from "@/lib/router";
import { Unsaved } from "@/pages/checkup";
import { BackToReturn } from "@/pages/interview";

const loadFigures = afterSaving(formsApi.calculation);
/** The notes that say what an estimate rests on, and what it leaves out: they stand above how it was worked out. */
const COUNTS_ON = ["year_not_over_yet", "projected_from_paystub", "newer_paystub_exists", "drafts_used"];
const NOT_IN_IT = ["federal_public_benefit_not_paid", "tips_on_the_w2_to_come", "overtime_on_the_w2_to_come", "underpayment_penalty_not_figured"];

/** The figures of a new return: what comes out, how, and the way to the forms. */
export function CalculationPage({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const { app, returns } = useApp();
  const [view, setView] = useState<CalculationView>();
  const [interview, setInterview] = useState<Interview | null>();
  const [error, setError] = useState<unknown>();
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let current = true;
    setError(undefined);
    loadFigures(id).then((found) => current && setView(found), (caught: unknown) => current && setError(caught));
    // For the names of people and questions: the page works without them.
    api.interview(id).then((found) => current && setInterview(found), () => current && setInterview(null));
    return () => {
      current = false;
    };
  }, [id, turn]);
  const words = useMemo(
    () => view && interview !== undefined && makeWords(t, locale, {
      id, year: view.year, documents: view.documents.map((d) => ({ ...d, payer: d.payer ?? "" })), interview: interview ?? undefined,
      counts: view.count_lines, back: "calculation",
    }),
    [view, locale, id, interview],
  );
  const joint = words && <JointSection id={id} words={words} interview={interview} />;
  const choosing = interview?.conclusion.joint?.state === "open";
  const year = returns.rows?.find((row) => row.id === id)?.year;
  const estimate = view ? view.goal === "estimate" : app.years.some((y) => y.year === year && y.goal === "estimate");
  return (
    <>
      <BackToReturn id={id} />
      <PageHeader title={t("nav.calculation")} aside={estimate && <Badge className="mt-2">{t("badge.estimate")}</Badge>} />
      {error !== undefined ? (
        <ErrorNote error={error} title={t("calc.load_failed")} onRetry={() => setTurn((n) => n + 1)} />
      ) : !view || !words ? (
        <div className="space-y-6">
          <LoadingText />
          <Skeleton className="h-40 rounded-2xl" />
          <Skeleton className="h-72 rounded-2xl" />
        </div>
      ) : (
        <div className="space-y-10">
          <Unsaved words={words} id={id} />
          {!view.computed && choosing && joint}
          {view.computed ? <Figures id={id} words={words} view={view} computed={view.computed} joint={joint} /> : <NoFigures words={words} problems={view.problems} form8843={view.form_8843} due={view.due} />}
          {!view.computed && !choosing && joint}
        </div>
      )}
    </>
  );
}

function Figures({ id, words, view, computed, joint }: {
  id: string;
  words: Words;
  view: CalculationView;
  computed: NonNullable<CalculationView["computed"]>;
  joint: ReactNode;
}) {
  const { t } = words;
  const [opened, setOpened] = useState(false);
  const { outcome, forms } = computed;
  const estimate = view.goal === "estimate";
  const wait = !estimate && view.wait;
  const form = words.form(computed.form === "1040-NR" ? "f1040nr" : "f1040");
  const due = view.due && t(`calc.due.${outcome.kind === "owed" ? "owed" : "return"}${view.due.passed ? "_passed" : ""}`, { date: words.day(view.due.date) });
  const said = (codes: string[]) => (estimate ? codes.flatMap((code) => computed.notes.filter((note) => note.code === code)) : []);
  const [counts, missing] = [said(COUNTS_ON), said(NOT_IN_IT)];
  const further = computed.notes.filter((note) => !counts.includes(note) && !missing.includes(note));
  const notes = (part: "counts" | "not_in" | "notes", list: typeof further) =>
    list.length > 0 && (
      <Section id={`calculation-${part}`} title={t(`calc.${part}.title`)}>
        <BulletList items={[...new Set(list.map(words.packetNote))]} />
      </Section>
    );
  const questions = { to: withBack(paperPath(id), "calculation"), text: t("calc.paper_go") };
  return (
    <>
      <section className="space-y-3 rounded-2xl bg-accent-soft p-6 sm:p-8">
        <h2 className="max-w-[38rem] text-heading font-semibold">
          {t(`calc.head.${outcome.kind}${estimate ? ".estimate" : ""}`, { amount: words.money(outcome.amount), year: view.year })}
        </h2>
        {due && <p className="max-w-[42rem]">{due}</p>}
        {wait && (
          <p className="max-w-[42rem]">
            {words.sentences([wait.day ? t("joint.wait.day", { day: words.day(wait.day) }) : t("joint.wait.open", { next: view.year + 1 }),
              ...(view.due?.passed ? [] : [t("calc.wait_extension")])])}
          </p>
        )}
        {view.pay_ahead && (
          <div>
            <p className="max-w-[42rem]">{t("calc.ahead", { date: words.day(view.pay_ahead) })}</p>
            <GoLink go={{ to: stepsPath(id), text: t("calc.ahead_go") }} />
          </div>
        )}
        <p className="max-w-[42rem] text-small text-muted">
          {words.sentences([t("calc.basis", { form, status: words.status(computed.filing_status) }), t("calc.federal"), ...(estimate ? [] : [t("calc.draft")])])}
        </p>
        <GoLink go={{ to: statesPath(id), text: t("return.states.open") }} />
      </section>
      {view.questions_open > 0 && !estimate && (
        <Section id="calculation-paper" title={t("paper.title")}>
          <p>{t(view.questions_open === 1 ? "calc.paper_one" : "calc.paper", { count: view.questions_open })}</p>
          <GoLink go={questions} />
        </Section>
      )}
      {joint}
      {notes("counts", counts)}
      {notes("not_in", missing)}
      <Section id="calculation-steps" title={t("calc.steps.title")}>
        <p className="max-w-[42rem] text-muted">{t("calc.steps.body")}</p>
        {"f1040" in forms && "f1040nr" in forms && <p className="max-w-[42rem]">{t("calc.two_parts")}</p>}
        <StepList words={words} computed={computed} />
      </Section>
      {notes("notes", further)}
      <div className="border-y border-line">
        <Fold id="calculation-lines" title={t("calc.all.title")} result={t("calc.all.result")} open={opened} onToggle={() => setOpened(!opened)}>
          <AllLines words={words} view={{ computed }} />
        </Fold>
      </div>
      <section className="space-y-3">
        <p className="max-w-[42rem]">{t(estimate ? "calc.next.estimate" : "calc.next")}</p>
        <div className="flex flex-wrap gap-3">
          <Button asChild>
            <Link to={formsPath(id)}>
              <ArrowText>{t("calc.to_forms")}</ArrowText>
            </Link>
          </Button>
          {estimate && (
            <Button asChild variant="outline">
              <Link to={stepsPath(id)}>{t("steps.title.estimate")}</Link>
            </Button>
          )}
        </div>
        {estimate && view.questions_open > 0 && (
          <div>
            <p className="max-w-[42rem]">{t(view.questions_open === 1 ? "forms.questions.estimate_one" : "forms.questions.estimate", { count: view.questions_open })}</p>
            <GoLink go={questions} />
          </div>
        )}
      </section>
    </>
  );
}
