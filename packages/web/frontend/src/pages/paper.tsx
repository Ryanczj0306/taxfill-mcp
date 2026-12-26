import { useEffect, useMemo, useRef, useState } from "react";
import { useIsEstimate } from "@/app-context";
import { makeWords, type Words } from "@/components/checkup/words";
import { NoFigures } from "@/components/calculation/no-figures";
import { ArrowText, ErrorNote, LoadingText, PageHeader, UpLink, useAfterDraw, useGoTo, useWay, WayLink } from "@/components/common";
import { questionAnchor } from "@/components/interview/question-card";
import { PaperCard, sayPaper } from "@/components/paper-questions/card";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/i18n";
import { api, type Interview } from "@/lib/api";
import type { Goal } from "@/lib/forms";
import { keyOf, useStore, type SheetState } from "@/lib/interview-store";
import { openPaper, paperStore, type PaperItem, type PaperSheet } from "@/lib/paper-questions";
import { backTo, formsPath, navigate, type Back } from "@/lib/router";
import { SaveState } from "@/pages/interview";

/** The parts of the paper in the order of the packet. */
const GROUPS = ["f1040x", "main", "sched_b", "f8863", "sched_oi", "f8843", "statement"] as const;
type Group = (typeof GROUPS)[number];
const isGroup = (name: string): name is Group => (GROUPS as readonly string[]).includes(name);
/** A question that several sheets ask stands with the one a person sees first. What Form 1040-X only repeats belongs to the
 *  return behind it. */
function groupOf({ at }: PaperItem): Group {
  const found = at.map(({ sheet }): Group => (sheet === "f1040" || sheet === "f1040nr" ? "main" : isGroup(sheet) ? sheet : /^f8863/.test(sheet) ? "f8863" : "statement"));
  const order = ["main", "sched_b", "f8863", "sched_oi", "f8843", "statement", "f1040x"] as const;
  return order.find((group) => found.includes(group)) ?? "main";
}

/** What only the paper asks: facts that change no amount, by the sheet that wants them. `question` is
 *  "taxpayer.digital_assets", the one a link leads to. */
export function PaperPage({ id, question, goal, back }: { id: string; question?: string; goal?: Goal; back?: Back }) {
  const { t, locale } = useI18n();
  const store = paperStore(id, goal);
  const state = useStore(store);
  const [interview, setInterview] = useState<Interview | null>();
  useEffect(() => {
    let current = true;
    // For the names of the people in the questions: the page works without them.
    api.interview(id).then((found) => current && setInterview(found), () => current && setInterview(null));
    return () => {
      current = false;
    };
  }, [id]);
  const { sheet } = state;
  const words = useMemo(
    () => sheet && interview !== undefined && makeWords(t, locale, {
      id, year: sheet.year, documents: sheet.documents.map((d) => ({ ...d, payer: d.payer ?? "" })), interview: interview ?? undefined, back: back ?? backTo("forms", goal),
    }),
    [locale, id, sheet?.year, sheet?.documents, interview, back, goal],
  );
  return (
    <>
      <UpLink id={id} back={back} to={formsPath(id, undefined, goal)}>
        {t("nav.forms")}
      </UpLink>
      {sheet && words ? (
        <Round id={id} goal={goal} back={back} asked={question} sheet={sheet} state={state} words={words} interview={interview ?? undefined} />
      ) : (
        <>
          <PageHeader title={t("paper.title")} />
          {state.loadError !== undefined ? (
            <ErrorNote error={state.loadError} title={t("paper.load_failed")} onRetry={() => void store.load()} />
          ) : (
            <div className="space-y-4">
              <LoadingText />
              <Skeleton className="h-40 rounded-2xl" />
              <Skeleton className="h-40 rounded-2xl" />
            </div>
          )}
        </>
      )}
    </>
  );
}

function Round({ id, goal, back, asked, sheet, state, words, interview }: {
  id: string;
  goal?: Goal;
  back?: Back;
  asked?: string;
  sheet: PaperSheet;
  state: SheetState<PaperSheet>;
  words: Words;
  interview?: Interview;
}) {
  const { t } = useI18n();
  const store = paperStore(id, goal);
  const estimate = useIsEstimate(id);
  const next = { to: formsPath(id, undefined, goal), text: t("interview.next", { title: t("nav.forms") }) };
  const toBack = useWay(id, back)(next.to, "nav.forms");
  const [stopped, setStopped] = useState(false);
  const summary = useRef<HTMLDivElement>(null);
  const after = useAfterDraw();
  useGoTo(asked && questionAnchor(asked), sheet.questions.some((q) => keyOf(q) === asked), sheet);
  const { questions } = sheet;
  const open = openPaper(sheet).length;
  const left = t(open === 1 ? "questions.open_one" : open > 0 ? "questions.open" : questions.some((q) => q.state === "open") ? "questions.optional_left" : "questions.all_answered", { count: open });
  const stuck = store.stuck();
  const citizenship = (person: string) => {
    const said = [...(interview?.questions ?? []), ...questions].find((q) => keyOf(q) === `${person}.citizenship` && q.value)?.value;
    return typeof said === "string" ? said : undefined;
  };

  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => void (here.current = false);
  }, []);
  const goOn = async () => {
    store.leave();
    store.flush();
    await store.settled(); // the last answer can still be refused
    if (!here.current) return;
    if (store.stuck().length > 0 && !stopped) {
      setStopped(true);
      return after(() => summary.current?.focus());
    }
    navigate(next.to);
  };

  if (sheet.problems.length > 0 && questions.length === 0)
    return (
      <>
        <PageHeader title={t("paper.title")} />
        <NoFigures words={words} problems={sheet.problems} form8843={sheet.form_8843} />
      </>
    );
  return (
    <>
      <PageHeader title={t("paper.title")} intro={t(estimate ? "paper.intro.estimate" : "paper.intro")} aside={<SaveState state={state} waiting={stuck.length > 0} onRetry={store.retry} />} />
      <div className="space-y-10">
        {state.loadError !== undefined && <ErrorNote error={state.loadError} title={t("paper.load_failed")} />}
        {stopped && stuck.length > 0 && (
          <div ref={summary} tabIndex={-1} role="alert" className="rounded-xl border border-danger bg-surface p-4 outline-none">
            <p className="font-semibold">{t("interview.not_saved.title")}</p>
            <p className="text-small">{t("interview.not_saved.body")}</p>
            <ul className="mt-2 list-disc pl-5">
              {stuck.map((q) => (
                <li key={keyOf(q)}>
                  <button
                    type="button"
                    className="min-h-9 text-left text-small text-accent underline underline-offset-4"
                    onClick={() => document.getElementById(questionAnchor(keyOf(q)))?.focus()}
                  >
                    {sayPaper(t, words, q).name}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {questions.length === 0 ? (
          <Card>
            <p className="font-medium">{t("paper.none")}</p>
          </Card>
        ) : (
          <div>
            <p className="font-semibold">
              {left}
            </p>
            <p className="max-w-[42rem] text-small text-muted">{t("paper.known")}</p>
          </div>
        )}
        {GROUPS.map((group) => {
          const own = questions.filter((q) => groupOf(q) === group);
          return (
            own.length > 0 && (
              <section key={group} aria-labelledby={`paper-${group}`} className="space-y-4">
                <div>
                  <h2 id={`paper-${group}`} className="text-heading font-semibold">
                    {t(`paper.group.${group}.title`)}
                  </h2>
                  <p className="max-w-[42rem] text-small text-muted">{t(`paper.group.${group}.intro`)}</p>
                </div>
                {own.map((q) => (
                  <PaperCard
                    key={keyOf(q)}
                    question={q}
                    store={store}
                    words={words}
                    problem={state.entries[keyOf(q)]?.problem}
                    conflict={state.entries[keyOf(q)]?.conflict}
                    showProblems={stopped}
                    estimate={estimate}
                    citizenship={citizenship(q.person)}
                  />
                ))}
              </section>
            )
          );
        })}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3 border-t border-line pt-6">
          {questions.length > 0 && <p className="text-small text-muted">{left}</p>}
          <div className="ml-auto flex flex-wrap items-center gap-x-4 gap-y-3">
            {toBack.back && back !== "forms" && <WayLink way={toBack} />}
            <Button onClick={() => void goOn()}>
              <ArrowText>{stopped && stuck.length > 0 ? t("interview.go_anyway") : next.text}</ArrowText>
            </Button>
          </div>
        </div>
      </div>
    </>
  );
}
