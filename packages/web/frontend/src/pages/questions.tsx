import { ChevronDown } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useApp } from "@/app-context";
import { SaidList } from "@/components/checkup/parts";
import type { Problem } from "@/components/checkup/types";
import { makeWords, problemList, type Said, type Words } from "@/components/checkup/words";
import { ArrowText, ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { questionAnchor } from "@/components/interview/question-card";
import { ReturnQuestionCard, sayQuestion } from "@/components/return-questions/card";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/i18n";
import { api, type Elsewhere, type Interview, type ReturnQuestions, type TaxDocument } from "@/lib/api";
import { keyOf, useStore, type SheetState } from "@/lib/interview-store";
import { openQuestions, returnQuestionStore, unknownAnswers } from "@/lib/return-questions";
import { checkupPath, documentsPath, identityPath, navigate, questionsPath } from "@/lib/router";
import { BackToReturn, SaveState } from "@/pages/interview";

/** What the calculator still asks, round after round. An answer is saved at once and can bring new questions. */
export function QuestionsPage({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const { returns } = useApp();
  const store = returnQuestionStore(id);
  const state = useStore(store);
  const [about, setAbout] = useState<{ interview?: Interview; documents?: TaxDocument[] }>();
  useEffect(() => {
    let current = true;
    // For the names of people and papers in the questions: the page works without them.
    void Promise.all([api.interview(id).catch(() => undefined), api.documents(id).catch(() => undefined)]).then(
      ([interview, list]) => current && setAbout({ interview, documents: list?.documents }),
    );
    return () => {
      current = false;
    };
  }, [id]);
  const year = about?.interview?.year ?? returns.rows?.find((row) => row.id === id)?.year;
  const words = useMemo(
    () => about && year !== undefined && makeWords(t, locale, { id, year, documents: about.documents ?? [], interview: about.interview }),
    [locale, id, year, about],
  );
  return (
    <>
      <BackToReturn id={id} />
      {state.sheet && words ? (
        <Round id={id} sheet={state.sheet} state={state} words={words} />
      ) : (
        <>
          <PageHeader title={t("checkup.part.questions")} />
          {state.loadError !== undefined ? (
            <ErrorNote error={state.loadError} title={t("interview.load_failed")} onRetry={() => void store.load()} />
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

function Round({ id, sheet, state, words }: { id: string; sheet: ReturnQuestions; state: SheetState<ReturnQuestions>; words: Words }) {
  const { t } = useI18n();
  const { announce } = useApp();
  const store = returnQuestionStore(id);
  const [stopped, setStopped] = useState(false);
  const summary = useRef<HTMLDivElement>(null);

  // The server puts what is answered last. A question that was open here keeps its place, so nothing moves under the
  // person's hands; new ones come after it.
  const [order, setOrder] = useState<string[]>([]);
  const asked = sheet.questions.filter((q) => q.state !== "answered" || q.problem !== undefined).map(keyOf);
  const fresh = asked.filter((key) => !order.includes(key));
  if (fresh.length > 0) setOrder([...order, ...fresh]);
  const seen = useRef(false);
  useEffect(() => {
    if (order.length === 0) return;
    if (seen.current) announce(t("questions.new"));
    seen.current = true;
  }, [order.length]);
  const shown = order.flatMap((key) => sheet.questions.find((q) => keyOf(q) === key) ?? []);
  const before = sheet.questions.filter((q) => !order.includes(keyOf(q)) && !fresh.includes(keyOf(q)));

  const stuck = store.stuck();
  const open = openQuestions(sheet).length;
  const unknown = unknownAnswers(sheet).length > 0;
  const outside = sheet.problems.filter((p) => p.kind === "out_of_scope");
  const elsewhere = elsewhereList(words, id, sheet);
  // A link to the page itself would lead nowhere.
  const listed = (problems: Problem[]) =>
    problemList(words, problems).map(({ text, go }) => (go?.to === questionsPath(id) ? { text } : { text, go }));
  const rest = listed(sheet.problems.filter((p) => p.kind !== "out_of_scope" && !isAsked(p, sheet) && !sheet.elsewhere.some((e) => isFrom(e, p))));
  const card = (q: (typeof shown)[number]) => (
    <ReturnQuestionCard
      key={keyOf(q)}
      question={q}
      store={store}
      words={words}
      problem={state.entries[keyOf(q)]?.problem}
      conflict={state.entries[keyOf(q)]?.conflict}
      showProblems={stopped}
    />
  );
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => void (here.current = false);
  }, []);
  const goOn = async () => {
    store.flush();
    // The last answer can still be refused.
    await store.settled();
    if (!here.current) return;
    if (store.stuck().length > 0 && !stopped) {
      setStopped(true);
      setTimeout(() => summary.current?.focus());
    } else navigate(checkupPath(id));
  };

  return (
    <>
      <PageHeader
        title={t("checkup.part.questions")}
        intro={t("questions.intro")}
        aside={<SaveState state={state} waiting={stuck.length > 0} onRetry={store.retry} />}
      />
      <div className="space-y-6">
        {state.loadError !== undefined && <ErrorNote error={state.loadError} title={t("interview.load_failed")} />}
        {outside.length > 0 && (
          <Alert>
            <p className="font-semibold">{t("results.not_covered.title")}</p>
            <p className="mb-3">{t("questions.not_covered")}</p>
            <SaidList items={listed(outside)} />
          </Alert>
        )}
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
                    {sayQuestion(t, words, q).prompt}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {(elsewhere.length > 0 || rest.length > 0) && (
          <Card className="space-y-3">
            <h2 className="text-heading font-semibold">{t("questions.elsewhere")}</h2>
            <p className="text-small text-muted">{t("questions.elsewhere_help")}</p>
            <SaidList items={[...elsewhere, ...rest]} />
          </Card>
        )}
        {shown.length > 0 && (
          <div className="space-y-4">
            <h2 className="text-heading font-semibold">
              {t(open === 1 ? "questions.open_one" : open > 0 ? "questions.open" : unknown ? "questions.with_unknown" : "questions.all_answered", { count: open })}
            </h2>
            {shown.map(card)}
          </div>
        )}
        {open === 0 && stuck.length === 0 && elsewhere.length === 0 && rest.length === 0 && outside.length === 0 && (
          <Card>
            <p className="font-medium">{t("questions.none")}</p>
            <p className="mt-1 text-small text-muted">{t(unknown ? "questions.unknown_help" : "questions.none_help")}</p>
          </Card>
        )}
        {before.length > 0 && (
          <details className="group" open={before.some((q) => stuck.some((s) => keyOf(s) === keyOf(q))) || undefined}>
            <summary className="inline-flex min-h-11 list-none items-center gap-1.5 text-accent underline-offset-4 hover:underline [&::-webkit-details-marker]:hidden">
              <ChevronDown aria-hidden="true" className="size-4 transition-transform group-open:rotate-180" />
              <h2>{t(before.length === 1 ? "questions.before_one" : "questions.before", { count: before.length })}</h2>
            </summary>
            <div className="space-y-4 pt-3">{before.map(card)}</div>
          </details>
        )}
        <div className="flex border-t border-line pt-6">
          <Button className="ml-auto" onClick={() => void goOn()}>
            <ArrowText>
              {stopped && stuck.length > 0 ? t("interview.go_anyway") : t("interview.next", { title: t("checkup.part.results") })}
            </ArrowText>
          </Button>
        </div>
      </div>
    </>
  );
}

const askedIn = ({ params }: Problem): string[] =>
  Array.isArray(params.questions) ? params.questions.map(String) : params.question === undefined ? [] : [String(params.question)];
const personOf = ({ params }: Problem) => (typeof params.person === "string" ? params.person : "taxpayer");

/** Whether this problem is about a question on the page. A contradiction names questions without a person. */
const isAsked = (p: Problem, { questions }: ReturnQuestions) =>
  askedIn(p).some((id) => questions.some((q) => q.id === id && (Array.isArray(p.params.questions) || q.person === personOf(p))));
/** Whether the server made this entry from this problem (`_elsewhere` in checkup_view.py). */
function isFrom(e: Elsewhere, p: Problem): boolean {
  if (e.code !== p.code) return false;
  if (e.place === "questionnaire")
    return personOf(p).startsWith("dependent_") ? e.question === "dependents" : askedIn(p).includes(e.question) && e.person === personOf(p);
  const { place: _, code, ...about } = e;
  const params: Record<string, unknown> = code === "document_damaged" ? { document_id: p.params.id } : p.params;
  return Object.entries(about).every(([key, value]) => JSON.stringify(params[key]) === JSON.stringify(value));
}

/** What another page settles, once each, with the link that leads to it. */
function elsewhereList(words: Words, id: string, sheet: ReturnQuestions): Said[] {
  const { t } = words;
  const found = new Map<string, { text: string; years: number[]; go: Said["go"] }>();
  for (const e of sheet.elsewhere) {
    const problem = sheet.problems.find((p) => isFrom(e, p));
    const sentence = () => (problem && problemList(words, [problem])[0]?.text) ?? words.say("problem", { code: e.code, params: {} });
    if (e.place === "documents") {
      const text = sentence();
      found.set(text, { text, years: [], go: { to: documentsPath(id, e.document_id), text: t(e.document_id ? "questions.place.document" : "questions.place.documents") } });
      continue;
    }
    const at = `${e.person}.${e.question}`;
    // An open question goes by its name. Anything else about an answer needs its sentence, which can be about two.
    const open = e.code === "question_open";
    const text = open ? words.question(at) : sentence();
    const go = { to: identityPath(id, e.step, at), text: open ? t("questions.place.questionnaire") : t("questions.place.named", { question: words.question(at) }) };
    const row = found.get(at + text) ?? { text, years: [], go };
    if (open && e.year !== undefined && !row.years.includes(e.year)) row.years.push(e.year);
    found.set(at + text, row);
  }
  return [...found.values()].map(({ text, years, go }) => ({
    go,
    text: years.length > 0 ? t("conclusion.missing_year", { name: text, years: words.join(years.sort().map(String)) }) : text,
  }));
}
