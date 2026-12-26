import { ChevronDown } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useApp } from "@/app-context";
import { GoLink, LINK, SaidList } from "@/components/checkup/parts";
import type { Problem } from "@/components/checkup/types";
import { makeWords, problemList, type Said, type Words } from "@/components/checkup/words";
import { ArrowText, ErrorNote, LoadingText, PageHeader, useAfterDraw, useGoTo, useWay, WayText } from "@/components/common";
import { JointText, jointTitle } from "@/components/joint-choice";
import { questionAnchor } from "@/components/interview/question-card";
import { ReturnQuestionCard, sayQuestion } from "@/components/return-questions/card";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { keyOr, useI18n } from "@/i18n";
import { useIsCheckup } from "@/components/only-checkup";
import { api, type Elsewhere, type Interview, type ReturnQuestion, type ReturnQuestions, type TaxDocument } from "@/lib/api";
import { keyOf, useStore, type SheetState } from "@/lib/interview-store";
import { aboutHowMany, canSkip, heldBack, openQuestions, returnQuestionStore, saveLists, unknownAnswers } from "@/lib/return-questions";
import { checkupPath, documentsPath, figuresPath, identityPath, navigate, questionsPath, withBack, type Back } from "@/lib/router";
import type { T } from "@/lib/text";
import { BackToReturn, SaveState } from "@/pages/interview";

/** What the page knows of the person beside the questions. */
type About = { interview?: Interview; documents?: TaxDocument[]; filingStatus?: string };

/** What the calculator still asks, round after round. An answer is saved at once and can bring new questions.
 *  `question` is "taxpayer.treaty_exemption": the one a link leads to. */
export function QuestionsPage({ id, question, back }: { id: string; question?: string; back?: Back }) {
  const { t, locale } = useI18n();
  const { returns } = useApp();
  const store = returnQuestionStore(id);
  const state = useStore(store);
  const [about, setAbout] = useState<About>();
  const checkup = useIsCheckup(id);
  const listed = returns.rows !== undefined || returns.error !== undefined;
  useEffect(() => {
    if (!listed) return;
    let current = true;
    const orNothing = () => undefined;
    // For the names of people and papers in the questions, and for what is on the return: the page works without them.
    void Promise.all([api.interview(id).catch(orNothing), api.documents(id).catch(orNothing), checkup ? api.filed(id).catch(orNothing) : undefined]).then(
      ([interview, list, record]) =>
        current && setAbout({ interview, documents: list?.documents, filingStatus: record?.filed?.filing_status ?? undefined }),
    );
    return () => {
      current = false;
    };
  }, [id, listed, checkup]);
  const year = about?.interview?.year ?? returns.rows?.find((row) => row.id === id)?.year;
  const words = useMemo(
    () => about && year !== undefined && makeWords(t, locale, { id, year, documents: about.documents ?? [], interview: about.interview, back: "questions" }),
    [locale, id, year, about],
  );
  return (
    <>
      <BackToReturn id={id} back={back} />
      {state.sheet && about && words ? (
        <Round id={id} back={back} asked={question} sheet={state.sheet} state={state} words={words} about={about} />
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

function Round({
  id,
  back,
  asked: target,
  sheet,
  state,
  words,
  about,
}: {
  id: string;
  back?: Back;
  asked?: string;
  sheet: ReturnQuestions;
  state: SheetState<ReturnQuestions>;
  words: Words;
  about: About;
}) {
  const { t } = useI18n();
  const { announce } = useApp();
  const checkup = useIsCheckup(id);
  const next = useWay(id, back);
  const way = checkup ? next(checkupPath(id), "checkup.part.results") : next(figuresPath(id), "nav.calculation");
  const store = returnQuestionStore(id);
  const [stopped, setStopped] = useState(false);
  /** The answers given before. */
  const [opened, setOpened] = useState(false);
  const summary = useRef<HTMLDivElement>(null);
  const after = useAfterDraw();
  useGoTo(target && questionAnchor(target), sheet.questions.some((q) => keyOf(q) === target), sheet);

  // The server puts what is answered last. A question that was open here keeps its place, so nothing moves under the
  // person's hands; new ones come after it, and one they are typing in only once they leave it.
  const [order, setOrder] = useState<string[]>([]);
  /** Those that came while the person changed an answer given before: that list stands under the open questions. */
  const [later, setLater] = useState<string[]>([]);
  /** The card the person was in last, and the one whose answer brought the first of those. */
  const [touched, setTouched] = useState<string>();
  const [cause, setCause] = useState<string>();
  const placed = [...order, ...later];
  const asked = sheet.questions.filter((q) => q.state !== "answered" || q.problem !== undefined).map(keyOf);
  const fresh = asked.filter((key) => !placed.includes(key) && !store.isTyping(key));
  if (fresh.length > 0 && opened) {
    setLater([...later, ...fresh]);
    setCause(touched);
  } else if (fresh.length > 0) setOrder([...order, ...fresh]);
  const seen = useRef(false);
  useEffect(() => {
    if (placed.length === 0) return;
    if (seen.current) announce(t("questions.new"));
    seen.current = true;
  }, [placed.length]);
  const byKey = (keys: string[]) => keys.flatMap((key) => sheet.questions.find((q) => keyOf(q) === key) ?? []);
  const shown = byKey(order);
  const below = byKey(later);
  const before = sheet.questions.filter((q) => !placed.includes(keyOf(q)) && !fresh.includes(keyOf(q)));

  const stuck = heldBack(store);
  const open = openQuestions(sheet).length;
  // The changed card can itself have come down there, with an answer that no longer fits.
  const added = openQuestions(sheet).filter((q) => later.includes(keyOf(q)) && keyOf(q) !== cause);
  const unknown = unknownAnswers(sheet).length > 0;
  const optional = [...shown, ...below].filter((q) => canSkip(q) && q.state === "open").length;
  const outside = sheet.problems.filter((p) => p.kind === "out_of_scope");
  const elsewhere = elsewhereList(words, id, sheet);
  // A link to the page itself would lead nowhere.
  const listed = (problems: Problem[]) =>
    problemList(words, problems).map(({ text, go }) => (go?.to.startsWith(questionsPath(id)) ? { text } : { text, go }));
  const rest = listed(sheet.problems.filter((p) => p.kind !== "out_of_scope" && !isAsked(p, sheet) && !sheet.elsewhere.some((e) => isFrom(e, p))));
  // What came up through an answer on this page stands under it, so that the answer stays in view.
  const [onTop] = useState(elsewhere.length > 0 || rest.length > 0);
  const others = (elsewhere.length > 0 || rest.length > 0) && (
    <Card className="space-y-3">
      <h2 className="text-heading font-semibold">{t("questions.elsewhere")}</h2>
      <p className="text-small text-muted">{t("questions.elsewhere_help")}</p>
      <SaidList items={[...elsewhere, ...rest]} />
    </Card>
  );
  const card = (q: (typeof shown)[number]) => (
    <div key={keyOf(q)} onFocusCapture={() => setTouched(keyOf(q))}>
      {single(q)}
      {cause === keyOf(q) && added[0] && (
        <div className="mt-2 rounded-xl bg-accent-soft px-4 py-2 text-small">
          <p>{t("questions.new")}</p>
          <button type="button" className={LINK} onClick={() => document.getElementById(questionAnchor(keyOf(added[0]!)))?.focus()}>
            {sayQuestion(t, words, added[0]).prompt}
          </button>
        </div>
      )}
    </div>
  );
  const single = (q: (typeof shown)[number]) => (
    <ReturnQuestionCard
      question={q}
      store={store}
      words={words}
      problem={state.entries[keyOf(q)]?.problem}
      conflict={state.entries[keyOf(q)]?.conflict}
      showProblems={stopped}
      filed={q.id === "filing_status" ? about.filingStatus : undefined}
      treaty={treatyTexts(t, q, about.interview)}
      resident={about.interview?.conclusion.status === "resident"}
    />
  );
  // What a joint return means for a couple who can have it only by a choice stands before the first question about that.
  const joint = about.interview?.conclusion.joint;
  const ofJoint = joint ? shown.find(({ id: asked, note }) => ["joint_choice", "earlier_joint_choice"].includes(asked) || note?.startsWith("joint_return")) : undefined;
  const explained = joint && (
    <Card key="joint" className="space-y-3">
      <h3 className="text-lead font-semibold">{jointTitle(t, joint)}</h3>
      <JointText joint={joint} year={words.year} />
      {joint.state === "open" && <GoLink go={{ to: checkup ? checkupPath(id) : figuresPath(id), text: t("joint.figures") }} />}
    </Card>
  );
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => void (here.current = false);
  }, []);
  const goOn = async () => {
    const known = sheet.questions.map(keyOf);
    saveLists(store);
    store.flush();
    // The last answer can still be refused.
    await store.settled();
    if (!here.current) return;
    if (heldBack(store).length > 0 && !stopped) {
      setStopped(true);
      return after(() => summary.current?.focus());
    }
    // What was saved just now can have brought new questions: the results would only send the person back for them.
    const next = openQuestions(store.get().sheet ?? sheet).find((q) => !known.includes(keyOf(q)));
    if (next) after(() => document.getElementById(questionAnchor(keyOf(next)))?.focus());
    else navigate(way.to);
  };

  return (
    <>
      <PageHeader
        title={t("checkup.part.questions")}
        intro={words.sentences([...(open > 0 ? [t("questions.size", { count: aboutHowMany(about.interview) })] : []), t("questions.intro")])}
        aside={<SaveState state={state} waiting={store.stuck().length > 0} onRetry={store.retry} />}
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
        {onTop && others}
        {shown.length > 0 && (
          <div className="space-y-4">
            <div>
              <h2 className="text-heading font-semibold">
                {t(
                  open === 1
                    ? "questions.open_one"
                    : open > 0
                      ? "questions.open"
                      : unknown
                        ? "questions.with_unknown"
                        : optional > 0
                          ? "questions.optional_left"
                          : "questions.all_answered",
                  { count: open },
                )}
              </h2>
              {open > 0 && optional > 0 && (
                <p className="text-small text-muted">{t(optional === 1 ? "questions.optional_more_one" : "questions.optional_more", { count: optional })}</p>
              )}
            </div>
            {shown.map((q) => (q === ofJoint ? [explained, card(q)] : card(q)))}
          </div>
        )}
        {!onTop && others}
        {open === 0 && stuck.length === 0 && elsewhere.length === 0 && rest.length === 0 && outside.length === 0 && (
          <Card>
            <p className="font-medium">{t("questions.none")}</p>
            <p className="mt-1 text-small text-muted">{t(unknown ? "questions.unknown_help" : "questions.none_help")}</p>
          </Card>
        )}
        {before.length > 0 && (
          <details className="group/before" open={opened || before.some((q) => keyOf(q) === target || store.isEditing(q))} onToggle={(event) => setOpened(event.currentTarget.open)}>
            <summary className="inline-flex min-h-11 list-none items-center gap-1.5 text-accent underline-offset-4 hover:underline [&::-webkit-details-marker]:hidden">
              <ChevronDown aria-hidden="true" className="size-4 transition-transform group-open/before:rotate-180" />
              <h2>{t(before.length === 1 ? "questions.before_one" : "questions.before", { count: before.length })}</h2>
            </summary>
            <div className="space-y-4 pt-3">{before.map(card)}</div>
          </details>
        )}
        {below.length > 0 && (
          <div className="space-y-4">
            {added.length > 0 && (
              <h2 className="text-heading font-semibold">{t(added.length === 1 ? "questions.added_one" : "questions.added", { count: added.length })}</h2>
            )}
            {below.map(card)}
          </div>
        )}
        <div className="flex border-t border-line pt-6">
          <Button className="ml-auto" onClick={() => void goOn()}>
            {stopped && stuck.length > 0 ? <ArrowText>{t("interview.go_anyway")}</ArrowText> : <WayText way={way} />}
          </Button>
        </div>
      </div>
    </>
  );
}

/** When the treaty with this country usually applies. An exchange visitor (J-1, Q-1) can be a student or a teacher, and
 *  the treaties tell them apart: both are said. */
function treatyTexts(t: T, { id, treaty }: ReturnQuestion, interview?: Interview): string[] {
  if (id !== "treaty_exemption" || !treaty) return [];
  const visas = interview?.questions.find((q) => keyOf(q) === "taxpayer.visa_periods")?.value;
  const exchange = Array.isArray(visas) && visas.some(({ status }) => /^[JQ]-1/.test(String(status)));
  return ["student", "pay", ...(exchange ? ["teacher"] : [])].flatMap((who) => {
    const key = keyOr(`treaty_when.${treaty.country}.${who}`, "q.other.prompt");
    return key === "q.other.prompt" ? [] : [t(key)];
  });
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
      found.set(text, {
        text,
        years: [],
        go: { to: withBack(documentsPath(id, e.document_id), "questions"), text: t(e.document_id ? "questions.place.document" : "questions.place.documents") },
      });
      continue;
    }
    const at = `${e.person}.${e.question}`;
    // An open question goes by its name. Anything else about an answer needs its sentence, which can be about two.
    const open = e.code === "question_open";
    const text = open ? words.question(at) : sentence();
    const go = { to: withBack(identityPath(id, e.step, at), "questions"), text: open ? t("questions.place.questionnaire") : t("questions.place.named", { question: words.question(at) }) };
    const row = found.get(at + text) ?? { text, years: [], go };
    if (open && e.year !== undefined && !row.years.includes(e.year)) row.years.push(e.year);
    found.set(at + text, row);
  }
  return [...found.values()].map(({ text, years, go }) => ({
    go,
    text: years.length > 0 ? t("conclusion.missing_year", { name: text, years: words.join(years.sort().map(String)) }) : text,
  }));
}
