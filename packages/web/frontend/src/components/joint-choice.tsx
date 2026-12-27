import { useEffect, useState } from "react";
import { GoLink, SaidList, Section } from "@/components/checkup/parts";
import { problemList, type Words } from "@/components/checkup/words";
import { BulletList, ErrorNote } from "@/components/common";
import { useI18n } from "@/i18n";
import { api, type Interview, type JointChoice, type JointChoiceView, type JointOption, type JointWay, type Person } from "@/lib/api";
import { formatDate, formatMoney, isZero } from "@/lib/format";
import { afterSaving } from "@/lib/return-questions";
import { sentences, type T } from "@/lib/text";
import { cn } from "@/lib/utils";

const loadChoice = afterSaving(api.jointChoice);
const PEOPLE: Person[] = ["taxpayer", "spouse"];
const ROWS = ["income", "adjusted", "deductions", "taxable", "total_tax", "payments"] as const;
/** A year in two parts takes both. */
const MAIN = ["f1040", "f1040nr"];
/** What the joint figures leave out or rest on, beside the notes of each way. */
const SAID = ["foreign_pay_exclusion_not_checked", "spouse_treaty_not_checked", "treaty_not_claimed", "fbar_without_accounts_of", "credits_need_a_tax_number",
  "investment_tax_each_alone", "investment_tax_form_of_each", "investment_tax_election_made", "investment_tax_election_goes_on",
  "investment_tax_election_too_late"];

const TITLE = { open: "joint.title", in_force: "joint.in_force.title", not_open: "joint.not_open.title", not_settled: "joint.not_settled.title" } as const;
export const jointTitle = (t: T, { state }: JointChoice) => t(TITLE[state]);

/** What a couple of whom one was no resident all year can choose together, what it means, and else why they cannot. It tells of
 *  the choice and advises nothing. */
export function JointText({ joint, year }: { joint: JointChoice; year: number }) {
  const { t } = useI18n();
  return (
    <div className="space-y-3">
      <Told joint={joint} year={year} />
      {joint.family_alone.map((who) => (
        <p key={who} className="max-w-[42rem]">{t(`joint.family_alone.${who}`, { year })}</p>
      ))}
    </div>
  );
}

function Told({ joint, year }: { joint: JointChoice; year: number }) {
  const { t, locale } = useI18n();
  const params = { year, next: year + 1 };
  if (joint.state === "not_open")
    return (
      <div className="max-w-[42rem] space-y-2">
        <p>{t("joint.not_open")}</p>
        {joint.reasons.map((why) => (
          <p key={why}>{t(`joint.reason.${why}` as "joint.reason.choice_used", params)}</p>
        ))}
      </div>
    );
  if (joint.state === "not_settled") return <p className="max-w-[42rem]">{t(joint.earlier ? "joint.not_settled.earlier" : "joint.not_settled")}</p>;
  if (joint.state === "in_force")
    return (
      <div className="max-w-[42rem] space-y-3">
        <p>{t("joint.in_force", params)}</p>
        {joint.reasons.map((why) => (
          <p key={why}>{t(`joint.reason.${why}` as "joint.reason.choice_used", params)}</p>
        ))}
        <Meaning items={[t("joint.means.income"), t("joint.means.treaty"), t("joint.in_force.ends"), t("joint.means.payroll")]} />
      </div>
    );
  if (joint.statement_open) return <p className="max-w-[42rem]">{t("joint.statement_open", params)}</p>;
  const { options, made } = joint;
  const way = ({ section, first_year_choices: makers }: JointOption) =>
    sentences([...(makers.length > 0 ? [t(`joint.first.${makers.length > 1 ? "both" : makers[0]!}`)] : []), t(`joint.way.${section}`, params)]);
  const waits = made ? [] : options.filter(({ met }) => !met);
  const days = [...new Set(waits.map(({ day }) => day))];
  return (
    <div className="max-w-[42rem] space-y-3">
      <p>{t(made ? "joint.made" : "joint.open", params)}</p>
      {options.length === 1 ? (
        <p>{way(options[0]!)}</p>
      ) : (
        <div>
          <p className="mb-1.5">{t("joint.ways")}</p>
          <BulletList items={options.map(way)} />
        </div>
      )}
      {waits.length > 0 && (
        <p>
          {sentences([
            ...days.map((day) => (day ? t("joint.wait.day", { day: formatDate(day, locale) }) : t("joint.wait.open", params))),
            ...(joint.extend_by ? [t("joint.wait.extension")] : []),
            t("joint.wait.not_before"),
          ])}
        </p>
      )}
      <Meaning
        items={[
          t("joint.means.income"), t("joint.means.liable"), t("joint.means.treaty"),
          ...(["g", "h"] as const).filter((section) => options.some((o) => o.section === section)).map((section) => t(`joint.means.${section}`, params)),
          ...(made ? [] : [t("joint.means.statement")]), t("joint.means.final"), t("joint.means.payroll"),
        ]}
      />
    </div>
  );
}

function Meaning({ items }: { items: string[] }) {
  const { t } = useI18n();
  return (
    <div>
      <p className="mb-1.5 font-semibold">{t("joint.means")}</p>
      <BulletList items={items} />
    </div>
  );
}

/** The choice on a page with figures: what it means, what the two answered, and every way worked out beside the others. Nothing for
 *  a return that has no such choice to think of. */
export function JointSection({ id, words, interview }: { id: string; words: Words; interview?: Interview | null }) {
  const { t } = words;
  const concerned = Boolean(interview?.conclusion.joint);
  const [view, setView] = useState<JointChoiceView>();
  const [error, setError] = useState<unknown>();
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    if (!concerned) return;
    let current = true;
    setError(undefined);
    loadChoice(id).then((found) => current && setView(found), (caught: unknown) => current && setError(caught));
    return () => {
      current = false;
    };
  }, [id, concerned, turn]);
  if (error !== undefined) return <ErrorNote error={error} title={t("joint.load_failed")} onRetry={() => setTurn((n) => n + 1)} />;
  if (!view?.joint) return null;
  return (
    <Section id="joint-choice" title={jointTitle(t, view.joint)}>
      <JointText joint={view.joint} year={view.year} />
      {view.joint.earlier && <GoLink go={words.questionLink("taxpayer.earlier_joint_choice")} />}
      {view.joint.statement_open && <GoLink go={words.link("history")} />}
      {view.joint.state === "open" && !view.joint.made && !view.joint.statement_open && <Answers words={words} view={view} />}
      {/* One way alone is the return itself, and the page has its figures already. */}
      {view.ways.length > 1 && <Comparison words={words} view={view} inForce={view.joint.state === "in_force"} />}
    </Section>
  );
}

function Answers({ words, view: { answers, question } }: { words: Words; view: JointChoiceView }) {
  const { t } = words;
  const said = PEOPLE.map((p) => answers[p]);
  const state = said.includes("do_not_choose") ? "declined" : said.every((one) => one === "choose") ? "chosen" : "undecided";
  const value = (one: (typeof said)[number]) =>
    one === null ? t("joint.answers.none") : one === "unknown" ? t("interview.dont_know") : t(`q.joint_choice.option.${one}`);
  return (
    <div className="max-w-[42rem] rounded-xl border border-field bg-surface px-4 py-3">
      <h3 className="font-semibold">{t("joint.answers")}</h3>
      {PEOPLE.map((p) => (
        <p key={p}>{t("answer.pair", { name: t(`joint.answers.${p}`), value: value(answers[p]) })}</p>
      ))}
      <p className="mt-2">{t(`joint.${state}`)}</p>
      {question && <GoLink go={{ ...words.questionLink(question), text: t(state === "undecided" ? "joint.answer" : "joint.change") }} />}
    </div>
  );
}

function Comparison({ words, view: { ways, extension }, inForce }: { words: Words; view: JointChoiceView; inForce: boolean }) {
  const { t } = words;
  const name = ({ way }: JointWay) => t(way === "without_choice" && inForce ? "joint.way.without_choice.in_force" : `joint.way.${way}`, { year: words.year });
  const result = (back: string) =>
    isZero(back) ? t("joint.even") : t(back.startsWith("-") ? "joint.owed" : "joint.refund", { amount: formatMoney(back.replace("-", "")) });
  const notesOf = (way: JointWay) => [
    ...new Set([
      ...way.notes,
      ...(way.way === "joint_by_choice" ? way.returns.flatMap((r) => r.computed?.notes ?? []).filter(({ code }) => SAID.includes(code)) : []),
    ].map((note) => words.say("note", note))),
  ];
  const noted = ways.filter((way) => notesOf(way).length > 0);
  const left = ways.some((way) => way.still !== null);
  const cell = "border-t border-line py-2 pl-2 text-right align-top tabular-nums sm:pl-4";
  return (
    <div className="space-y-4">
      <h3 className="font-semibold">{t("joint.compare")}</h3>
      <p className="max-w-[42rem]">{t("joint.compare.body")}</p>
      <table className="w-full max-w-[42rem] table-fixed border-collapse text-small">
        <thead>
          <tr>
            <th scope="col" className="py-2 text-left align-bottom font-normal text-muted">{t("joint.row")}</th>
            {ways.map((way) => (
              <th key={way.way} scope="col" className="py-2 pl-2 text-right align-bottom font-semibold sm:pl-4">{name(way)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[...ROWS, "back" as const].map((row, i) => (
            <tr key={row} className={cn(row === "back" && "font-semibold")}>
              <th scope="row" className={cn("border-t border-line py-2 text-left align-top", row === "back" ? "font-semibold" : "font-normal text-muted")}>
                {t(`joint.row.${row}`)}
              </th>
              {ways.map((way) =>
                way.amounts && way.back !== null ? (
                  <td key={way.way} className={cell}>{row === "back" ? result(way.back) : formatMoney(way.amounts[row])}</td>
                ) : (
                  i === 0 && (
                    <td key={way.way} rowSpan={ROWS.length + 1} className={cn(cell, "font-normal text-muted")}>
                      {t("joint.no_figure")}
                    </td>
                  )
                ),
              )}
            </tr>
          ))}
          {left && (
            <tr>
              <th scope="row" className="border-t border-line py-2 text-left align-top font-semibold">{t("joint.row.still")}</th>
              {ways.map((way) => (
                <td key={way.way} className={cn(cell, way.still === null ? "text-muted" : "font-semibold")}>
                  {way.still === null ? t("joint.no_figure") : result(way.still)}
                </td>
              ))}
            </tr>
          )}
        </tbody>
      </table>
      {ways.filter((way) => way.problems.length > 0).map((way) => (
        <div key={way.way}>
          <h4 className="mb-2 font-semibold">{t("joint.missing", { way: name(way) })}</h4>
          <SaidList items={problemList(words, way.problems)} />
        </div>
      ))}
      {ways.some((way) => way.amounts) && (
        <div className="max-w-[42rem]">
          <h4 className="mb-1.5 font-semibold">{t("joint.returns")}</h4>
          <dl className="space-y-2 text-small">
            {ways.filter((way) => way.amounts).map((way) => (
              <div key={way.way}>
                <dt className="text-muted">{name(way)}</dt>
                {way.returns.map(({ person, why, computed }) => (
                  <dd key={person}>
                    {computed
                      ? t(`joint.returns.${person}`, { form: words.join(MAIN.filter((form) => form in computed.forms).map(words.form)), status: words.status(computed.filing_status) })
                      : why && t("joint.returns.no_income")}
                  </dd>
                ))}
              </div>
            ))}
          </dl>
        </div>
      )}
      {noted.length > 0 && (
        <div className="max-w-[42rem] space-y-2">
          <h4 className="font-semibold">{t("joint.notes")}</h4>
          {noted.map((way) => (
            <div key={way.way}>
              <p className="mb-1.5 text-small text-muted">{name(way)}</p>
              <BulletList items={notesOf(way)} />
            </div>
          ))}
        </div>
      )}
      {extension && (
        <div className="max-w-[42rem]">
          <h4 className="mb-1.5 font-semibold">{t("joint.extension.title")}</h4>
          <p>{t("joint.extension", { tax: formatMoney(extension.tax), paid: formatMoney(extension.paid), to_pay: formatMoney(extension.to_pay) })}</p>
        </div>
      )}
    </div>
  );
}
