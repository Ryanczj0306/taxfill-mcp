import { ArrowRight, CircleAlert, CircleCheck, CircleDashed, Split } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { GoLink } from "@/components/checkup/parts";
import { BulletList, Sources } from "@/components/common";
import { useIsCheckup, useIsPrepared } from "@/components/only-checkup";
import { JointText, jointTitle } from "@/components/joint-choice";
import { keyOr, useI18n } from "@/i18n";
import { api, type Conclusion, type FiledRecord, type Interview, type Question } from "@/lib/api";
import { CHOICES, outcomeOf, type Outcome } from "@/lib/conclusion";
import { formatDate } from "@/lib/format";
import { keyOf } from "@/lib/interview-store";
import { unsettling } from "@/lib/interview";
import { checkupPath, figuresPath, identityPath, Link } from "@/lib/router";
import { noteText, questionText, type T } from "@/lib/text";

const ICON = {
  resident: CircleCheck,
  nonresident: CircleCheck,
  dual_status: Split,
  unsupported: CircleAlert,
  undetermined: CircleDashed,
  choice_continues: CircleAlert,
};

export function OutcomeTitle({ outcome, year }: { outcome: Outcome; year: number }) {
  const { t } = useI18n();
  const Icon = ICON[outcome];
  return (
    <span className="flex items-start gap-2.5">
      <Icon aria-hidden="true" className="mt-0.5 size-6 shrink-0 text-accent" />
      <span>{t(`conclusion.${outcome}.title`, { year })}</span>
    </span>
  );
}

/** The facts the answer still waits for, each a link to its question. */
export function MissingFacts({ id, interview }: { id: string; interview: Interview }) {
  const { t } = useI18n();
  const facts = missingFacts(interview);
  return (
    <ul className="space-y-1">
      {facts.map(({ key, question, years }) => {
        const whose = factName(t, question, interview.year, years);
        return (
          <li key={key}>
            {question.step ? (
              <QuestionLink id={id} question={question}>
                {whose}
              </QuestionLink>
            ) : (
              <span className="text-small font-medium">{whose}</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

type Fact = { key: string; question: Pick<Question, "id" | "person"> & { step?: string }; years: number[] };
/** The spouse's are here too: they decide what the two can do together. */
function missingFacts({ conclusion, questions }: Interview): Fact[] {
  const facts = new Map<string, Fact>();
  for (const { question: id, person = "taxpayer", year } of [...conclusion.missing, ...(conclusion.spouse?.missing ?? [])]) {
    const key = keyOf({ id, person });
    const fact = facts.get(key) ?? { key, question: questions.find((q) => keyOf(q) === key) ?? { id, person }, years: [] };
    if (year !== undefined) fact.years.push(year);
    facts.set(key, fact);
  }
  return [...facts.values()];
}

/** The answers being changed, each a link to its question. */
export function UnsavedAnswers({ id, year, unsaved }: { id: string; year: number; unsaved: Question[] }) {
  const { t } = useI18n();
  return (
    <div>
      <p>{t("conclusion.unsaved", { year })}</p>
      <ul className="mt-1 space-y-1">
        {unsaved.map((question) => (
          <li key={keyOf(question)}>
            <QuestionLink id={id} question={question}>
              {factName(t, question, year)}
            </QuestionLink>
          </li>
        ))}
      </ul>
    </div>
  );
}

function QuestionLink({ id, question, children }: { id: string; question: Fact["question"]; children: ReactNode }) {
  return (
    <Link
      to={identityPath(id, question.step, keyOf(question))}
      className="inline-flex min-h-11 items-center gap-1.5 py-1 text-small font-medium text-accent underline underline-offset-4 hover:text-accent-hover"
    >
      {children}
      <ArrowRight aria-hidden="true" className="size-4 shrink-0" />
    </Link>
  );
}

function factName(t: T, question: Fact["question"], year: number, years: number[] = []): string {
  const name = questionText(t, question, "name", year);
  const text = years.length > 0 ? t("conclusion.missing_year", { name, years: years.join(t("list.separator")) }) : name;
  return question.person === "spouse" ? t("conclusion.spouse_fact", { name: text }) : text;
}

function Reasons({ codes, year, facts }: { codes: string[]; year: number; facts: Conclusion["facts"] }) {
  const { t, locale } = useI18n();
  const params = { ...facts, year, last: year - 1, before_last: year - 2, next: year + 1 };
  return <BulletList items={codes.map((code) => noteText(t, { code, params }, locale, "reason"))} />;
}

/** What the answers mean so far. `short` leaves the numbers, choices and limits to the result step. While an answer
 *  behind it is being changed, the saved conclusion does not fit the page and is not shown. */
export function ConclusionBody({
  id,
  interview,
  stuck,
  short = false,
}: {
  id: string;
  interview: Interview;
  stuck: Question[];
  short?: boolean;
}) {
  const { t } = useI18n();
  // With figures, a split year is worked out here.
  const checkup = useIsCheckup(id);
  const prepared = useIsPrepared(id);
  const { conclusion, year } = interview;
  const outcome = outcomeOf(conclusion);
  const reasons = conclusion.reason_codes.filter((code) => !(code in CHOICES));
  const missing = conclusion.missing.length + (conclusion.spouse?.missing.length ?? 0);
  const unsaved = unsettling(stuck);
  if (unsaved.length > 0)
    return (
      <div className={short ? "space-y-4 text-small" : "space-y-6"}>
        <UnsavedAnswers id={id} year={year} unsaved={unsaved} />
        {outcome === "undetermined" && missing > 0 && (
          <div>
            <p className="font-semibold">{t("conclusion.missing")}</p>
            <MissingFacts id={id} interview={interview} />
          </div>
        )}
      </div>
    );
  const leaving = outcome === "resident" && conclusion.reason_codes.includes("left_before_year_end");
  return (
    <div className={short ? "space-y-4 text-small" : "space-y-6"}>
      <p>{t(leaving ? "conclusion.resident.body_leaving" : `conclusion.${outcome}.body`, { year })}</p>
      {missing > 0 && (
        <div>
          <p className="font-semibold">{t(outcome === "undetermined" ? "conclusion.missing" : "conclusion.missing_record")}</p>
          <MissingFacts id={id} interview={interview} />
        </div>
      )}
      {reasons.length > 0 && (
        <div>
          <p className="mb-1.5 font-semibold">{t("conclusion.why")}</p>
          <Reasons codes={reasons} year={year} facts={conclusion.facts} />
        </div>
      )}
      {!short && <DayCount conclusion={conclusion} year={year} soFar={isCounting(interview)} />}
      {!short &&
        outcome === "dual_status" &&
        (checkup || prepared ? (
          <div>
            <p className="mb-1.5 font-semibold">{t("limits.checkup.title")}</p>
            <p>{t(checkup ? "limits.checkup.body" : "limits.new.body")}</p>
          </div>
        ) : (
          conclusion.limits && <Limits limits={conclusion.limits} />
        ))}
      {!short && conclusion.spouse && <SpouseConclusion conclusion={conclusion.spouse} year={year} />}
      {!short && <PossibleChoices id={id} interview={interview} />}
      {!short && conclusion.joint && (
        <div className="rounded-xl border border-field bg-surface p-4 sm:p-5">
          <p className="mb-2 font-semibold">{jointTitle(t, conclusion.joint)}</p>
          <div className="text-small">
            <JointText joint={conclusion.joint} year={year} />
          </div>
          {conclusion.joint.state === "open" && (checkup || prepared) && (
            <GoLink go={{ to: prepared ? figuresPath(id) : checkupPath(id), text: t("joint.figures") }} />
          )}
        </div>
      )}
      {(outcome === "resident" || outcome === "nonresident") && (
        <p className="text-fine text-muted">{t("conclusion.tax_only")}</p>
      )}
      <Sources citations={conclusion.citations} />
      {short && (
        <Link
          to={identityPath(id, "result")}
          className="inline-flex min-h-11 items-center text-accent underline underline-offset-4 hover:text-accent-hover"
        >
          {t("conclusion.see_full")}
        </Link>
      )}
    </div>
  );
}

/** The year is running and its days are counted up to today, not taken from the person's own total. */
const isCounting = ({ conclusion, questions, year }: Interview) =>
  conclusion.facts.year_running === true &&
  questions.some((q) => keyOf(q) === PRESENCE && Boolean(q.computed?.[year]?.through));
const PRESENCE = "taxpayer.presence";

/** The engine's own numbers for the day test, and the day residency starts. */
function DayCount({ conclusion, year, soFar }: { conclusion: Conclusion; year: number; soFar: boolean }) {
  const { t, locale } = useI18n();
  const { facts, reason_codes } = conclusion;
  const rows = (["full", "third", "sixth"] as const).flatMap((share, i) => {
    const days = facts[["counted", "counted_last", "counted_before_last"][i]!];
    if (typeof days !== "number") return [];
    const here = facts[["days", "days_last", "days_before_last"][i]!];
    const running = i === 0 && soFar;
    const row = t(`conclusion.count.${running ? "so_far" : share}`, { year: year - i, days });
    // Someone who was here all year must not read "0 days".
    if (typeof here !== "number" || here <= days) return [row];
    if (days === 0) return [t(running ? "conclusion.count.none_so_far" : "conclusion.count.none", { year: year - i, days: here })];
    return [t("conclusion.count.part", { row, days: here })];
  });
  const total = facts.weighted_days;
  const starts = facts.residency_starting_date;
  const tested = reason_codes.some((code) => code.startsWith("substantial_presence_") || code === "recount_days");
  return (
    <>
      {tested && rows.length === 3 && (typeof total === "string" || typeof total === "number") && (
        <div>
          <p className="mb-1.5 font-semibold">{t("conclusion.count.title")}</p>
          <BulletList items={rows} />
          <p className="mt-1.5">{t("conclusion.count.total", { total })}</p>
        </div>
      )}
      {typeof starts === "string" && !starts.endsWith("-01-01") && (
        <p>{t("conclusion.starts", { date: formatDate(starts, locale) })}</p>
      )}
    </>
  );
}

function Limits({ limits }: { limits: NonNullable<Conclusion["limits"]> }) {
  const { t } = useI18n();
  const { tax_year } = limits;
  return (
    <div>
      <p className="mb-1.5 font-semibold">{t("limits.title")}</p>
      {limits.within ? (
        <p>{t("limits.within", { tax_year })}</p>
      ) : (
        <>
          <p className="mb-1.5">{t("limits.outside")}</p>
          <BulletList items={limits.outside.map((code) => t(keyOr(`limits.${code}`, "limits.other"), { tax_year }))} />
        </>
      )}
      <p className="mt-1.5">{t("limits.what_now")}</p>
    </div>
  );
}

function SpouseConclusion({ conclusion, year }: { conclusion: Conclusion; year: number }) {
  const { t } = useI18n();
  const outcome = outcomeOf(conclusion);
  return (
    <div>
      <p className="mb-1.5 font-semibold">{t("conclusion.spouse.title")}</p>
      <p className="mb-1.5">{t(keyOr(`conclusion.spouse.${outcome}`, "conclusion.spouse.undetermined"), { year })}</p>
      <Reasons codes={conclusion.reason_codes.filter((code) => !(code in CHOICES))} year={year} facts={conclusion.facts} />
    </div>
  );
}

/** The return that was sent, in a checkup. Null while there is none, and undefined while it is read. */
function useSent(id: string): FiledRecord["filed"] | undefined {
  const checkup = useIsCheckup(id);
  const [sent, setSent] = useState<FiledRecord["filed"]>();
  useEffect(() => {
    if (!checkup) return setSent(null);
    let current = true;
    api.filed(id).then(
      ({ filed }) => current && setSent(filed),
      () => current && setSent(null),
    );
    return () => {
      current = false;
    };
  }, [id, checkup]);
  return sent;
}

function PossibleChoices({ id, interview }: { id: string; interview: Interview }) {
  const { t } = useI18n();
  const { year, conclusion } = interview;
  const codes = conclusion.reason_codes;
  const days = interview.questions.find((q) => keyOf(q) === PRESENCE && (q.optional_years?.length ?? 0) > 0);
  const sent = useSent(id);
  const all = [...new Set(codes.flatMap((code) => CHOICES[code] ?? []))];
  // The First-Year Choice is made on the return itself: a Form 1040-NR that was sent did not make it.
  const closed = sent?.form === "1040-NR" && all.includes("first_year_choice");
  const families = all.filter((family) => family !== "first_year_choice" || (sent !== undefined && !closed));
  if (closed && families.length === 0) return <p>{t("choice.first_year_choice.closed", { year })}</p>;
  if (families.length === 0) return null;
  return (
    <div className="rounded-xl border border-field bg-surface p-4 sm:p-5">
      <p className="font-semibold">{t("choice.title")}</p>
      <p className="mt-0.5 text-small text-muted">{t("choice.yours")}</p>
      {families.map((family) => (
        <div key={family} className="mt-3">
          <p className="font-medium">{t(`choice.${family}.title`)}</p>
          <p className="text-small">{t(`choice.${family}.body`, { year, next: year + 1 })}</p>
          {family === "first_year_choice" && codes.includes("first_year_choice_waits") && (
            <p className="mt-1 text-small">{t("reason.first_year_choice_waits", { next: year + 1 })}</p>
          )}
          {family === "first_year_choice" && conclusion.facts.next_year_met === true && (
            <p className="mt-1 text-small">{t("choice.first_year_choice.next_met", { next: year + 1 })}</p>
          )}
          {family === "first_year_choice" && days && (
            <QuestionLink id={id} question={days}>
              {t("choice.first_year_choice.days", { next: year + 1 })}
            </QuestionLink>
          )}
        </div>
      ))}
      {closed && <p className="mt-3 text-small">{t("choice.first_year_choice.closed", { year })}</p>}
    </div>
  );
}
