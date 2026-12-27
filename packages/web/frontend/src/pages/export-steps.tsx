import { useEffect, useId, useMemo, useState } from "react";
import { useIsEstimate } from "@/app-context";
import { ArrowText, ErrorNote, LoadingText, PageHeader, UpLink } from "@/components/common";
import { NoFigures } from "@/components/calculation/no-figures";
import { GoLink, Section } from "@/components/checkup/parts";
import { makeWords, type Words } from "@/components/checkup/words";
import { BlankForms, blanksIn } from "@/components/export/blanks";
import { PrintButton, PrintSheet, useMade } from "@/components/export/sheet";
import { OldFile } from "@/components/export/old-file";
import { firstOpen } from "@/components/export/open";
import { besideGroup, earlyGroup, estimateGroups, filingGroups, stepText, StepParts, type Waiting } from "@/components/export/steps";
import { ABROAD, toldFor } from "@/components/export/told";
import { ADDRESS_STATES, addressState } from "@/components/export/typed";
import { Choices, Field, Select } from "@/components/fields";
import { Form8843Note } from "@/components/form-8843";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/i18n";
import { ApiError, type Question } from "@/lib/api";
import { formsApi, isFiling, type FilingSteps, type Form8843, type FormsView, type Goal, type Step } from "@/lib/forms";
import { useInterview } from "@/lib/interview-store";
import { amendPath, backTo, checkupPath, exportPath, figuresPath, Link } from "@/lib/router";

/** Undefined: the person has not said it. */
type Answers = { where?: string; online?: boolean; deposit?: boolean };

/** What to do with the paper, in order. Where the person lives and how they pay decide some of it; the page takes over what
 *  the export was told, asks for the rest and keeps neither. */
export function StepsPage({ id, goal }: { id: string; goal?: Goal }) {
  const { t, locale } = useI18n();
  const { interview } = useInterview(id);
  const [steps, setSteps] = useState<FilingSteps>();
  /** The reasons, once there are no forms to do anything with. */
  const [none, setNone] = useState<FormsView>();
  const [error, setError] = useState<unknown>();
  const [turn, setTurn] = useState(0);
  const [answers, setAnswers] = useState<Answers>(() => toldFor(id));
  const { where, online, deposit } = answers;
  useEffect(() => {
    let current = true;
    setError(undefined);
    const ask = async () => {
      const view = goal ? undefined : await formsApi.forms(id);
      if (view?.sheets.length === 0) return current && setNone(view);
      try {
        const next = await formsApi.steps(id, {
          goal: goal ?? view!.goal, state: where && where !== ABROAD ? where : null, foreign: where === ABROAD, paid_online: online ?? false, deposit: deposit ?? false,
        });
        if (current) setSteps(next);
      } catch (problem) {
        if (!(problem instanceof ApiError) || problem.code !== "nothing_to_export") throw problem;
        const why = await formsApi.forms(id, goal);
        if (current) setNone(why);
      }
    };
    ask().catch((problem: unknown) => current && setError(problem));
    return () => {
      current = false;
    };
  }, [id, goal, where, online, deposit, turn]);
  const words = useMemo(
    () => makeWords(t, locale, { id, year: (steps ?? none)?.year ?? 0, documents: (none?.documents ?? []).map((d) => ({ ...d, payer: d.payer ?? "" })), interview, back: backTo("export", goal) }),
    [locale, id, steps?.year, none, interview, goal],
  );
  const again = () => setTurn((n) => n + 1);
  const blanks = blanksIn(error);
  const estimate = useIsEstimate(id);
  return (
    <PrintSheet>
      <div className="screen-only">
        <UpLink id={id} to={exportPath(id, goal)}>
          {t(estimate ? "nav.export.estimate" : "nav.export")}
        </UpLink>
      </div>
      <PageHeader
        title={t(estimate ? "steps.title.estimate" : "steps.title")}
        intro={!steps ? undefined : estimate ? t("steps.intro.estimate", { year: steps.year }) : steps.stamp.length === 0 ? t("steps.intro") : undefined}
      />
      {blanks ? (
        <BlankForms forms={blanks} form={words.form} onDone={again} />
      ) : (
        error !== undefined && (
          <div className="mb-6">
            <ErrorNote error={error} title={t("steps.load_failed")} onRetry={again} />
          </div>
        )
      )}
      {none ? (
        <div className="space-y-10">
          <OldFile words={words} exported={none.exported} goal={none.goal} stuck />
          <NoFigures words={words} problems={none.problems} form8843={none.form_8843} />
        </div>
      ) : steps ? (
        <Body words={words} steps={steps} form8843={interview?.conclusion.form_8843 ?? undefined} family={interview?.questions.some(hasFamily)} answers={answers} onAnswer={(more) => setAnswers((before) => ({ ...before, ...more }))} />
      ) : (
        error === undefined && (
          <div className="space-y-6">
            <LoadingText />
            <Skeleton className="h-40 rounded-2xl" />
            <Skeleton className="h-72 rounded-2xl" />
          </div>
        )
      )}
    </PrintSheet>
  );
}

/** Somebody beside the person who can need a Form 8843 of their own. */
const hasFamily = ({ id, value }: Question) => (id === "marital_status" && value === "married") || (id === "dependents" && Array.isArray(value) && value.length > 0);

function Body({ words, steps, form8843, family = false, answers, onAnswer }: { words: Words; steps: FilingSteps; form8843?: Form8843; family?: boolean; answers: Answers; onAnswer: (more: Answers) => void }) {
  const { t, id } = words;
  const made = useMade();
  const { goal } = steps;
  const packed = steps.assemble.some(({ params }) => Array.isArray(params.sheets) && params.sheets.includes("f8843"));
  const has = (...codes: string[]) => steps.pay.some(({ code }) => codes.includes(code));
  if (goal === "estimate")
    return (
      <div className="space-y-10 print:space-y-5">
        <Alert>
          <p className="font-semibold">{t("steps.estimate.title")}</p>
          {steps.mail.filter(({ code }) => code === "not_for_filing").map((step) => (
            <p key={step.code}>{stepText(words, step)}</p>
          ))}
          <p>{t("steps.estimate.body", { year: steps.year })}</p>
        </Alert>
        <div className="screen-only flex flex-wrap items-center gap-x-6 gap-y-3">
          <PrintButton text={t("steps.print")} />
          <GoLink go={{ to: figuresPath(id), text: t("steps.estimate.action") }} />
        </div>
        <StepParts words={words} groups={estimateGroups(words, steps)} />
        <p className="text-fine text-muted">{t("steps.foot", made)}</p>
      </div>
    );
  if (steps.stamp.length > 0) {
    const filing = isFiling(goal);
    const next = filing ? firstOpen(words, goal, steps.stamp) : undefined;
    const early = earlyGroup(words, steps);
    const say = (step: Step) => <p key={step.code}>{stepText(words, step)}</p>;
    return (
      <div className="space-y-8">
        <OldFile words={words} exported={steps.exported} goal={goal} />
        <Alert>
          <p className="font-semibold">{t(filing ? "steps.draft.title" : "steps.compare.title")}</p>
          {steps.mail.filter((step) => !early.steps.includes(step)).map(say)}
        </Alert>
        {next && (
          <Button asChild>
            <Link to={next.to}>
              <ArrowText>{next.text}</ArrowText>
            </Link>
          </Button>
        )}
        {goal === "compare" && (
          <div className="flex flex-wrap gap-x-6">
            <GoLink go={{ to: checkupPath(id), text: t("steps.compare.action") }} />
            <GoLink go={{ to: amendPath(id), text: t("steps.amend.action") }} />
          </div>
        )}
        {steps.dates.length + steps.beside.length > 0 && (
          <StepParts words={words} groups={[early, besideGroup(words, steps)].filter((group) => group.steps.length > 0)} dates={steps.dates} />
        )}
      </div>
    );
  }
  const owed = has("pay_online", "pay_by_check");
  const refund = has("refund_deposit", "refund_no_account");
  const waiting: Waiting = {
    where: answers.where === undefined, pay: owed && answers.online === undefined, deposit: refund && answers.deposit === undefined,
  };
  return (
    <div className="space-y-10 print:space-y-5">
      <p className="hidden font-semibold print:block">{t(goal === "amend" ? "kind.amend" : "kind.new", { year: steps.year })}</p>
      <OldFile words={words} exported={steps.exported} goal={goal}>
        <GoLink go={{ to: exportPath(id, goal), text: t("return.next.again.title") }} />
      </OldFile>
      <Ask words={words} answers={answers} onAnswer={onAnswer} owed={owed} refund={refund} />
      <div className="screen-only">
        {Object.values(waiting).some(Boolean) ? <p className="text-small text-muted">{t("steps.print_waits")}</p> : <PrintButton text={t("steps.print")} />}
      </div>
      <StepParts words={words} groups={filingGroups(words, steps, waiting)} dates={steps.dates} money={owed ? "owed" : refund ? "refund" : undefined}>
        {form8843 && (!packed || family) && (
          <Section id="steps-8843" title={t("f8843.title")}>
            <Form8843Note words={words} form={form8843} packed={packed} />
          </Section>
        )}
      </StepParts>
      <p className="text-fine text-muted">{t("steps.foot", made)}</p>
    </div>
  );
}

/** What the address and the way of the money depend on. Nothing is chosen at first: a wrong address would look like a fact. */
function Ask({ words, answers, onAnswer, owed, refund }: { words: Words; answers: Answers; onAnswer: (more: Answers) => void; owed: boolean; refund: boolean }) {
  const { t } = words;
  return (
    <Card role="group" aria-labelledby="steps-ask" className="screen-only space-y-5 border-accent">
      <h2 id="steps-ask" className="text-heading font-semibold">
        {t(owed || refund ? "steps.ask.title" : "steps.ask.title_one")}
      </h2>
      <Field label={t("steps.ask.where")} hint={t(toldFor(words.id).where ? "steps.ask.told" : "steps.ask.where_hint")}>
        {(ids) => (
          <Select
            {...ids}
            autoComplete="off"
            className="sm:max-w-[20rem]"
            value={answers.where ?? ""}
            onChange={(event) => onAnswer({ where: event.target.value || undefined })}
          >
            <option value="">{t("export.choose")}</option>
            <option value={ABROAD}>{t("steps.ask.abroad")}</option>
            <optgroup label={t("steps.ask.state")}>
              {ADDRESS_STATES.map((code) => (
                <option key={code} value={code}>
                  {addressState(t, code)}
                </option>
              ))}
            </optgroup>
          </Select>
        )}
      </Field>
      {owed && (
        <Pick
          title={t("steps.ask.pay")}
          value={answers.online}
          options={[t("steps.ask.pay_online"), t("steps.ask.pay_check")]}
          onPick={(online) => onAnswer({ online })}
        />
      )}
      {refund && (
        <Pick
          title={t("steps.ask.deposit")}
          value={answers.deposit}
          options={[t("steps.ask.yes"), t("steps.ask.no")]}
          onPick={(deposit) => onAnswer({ deposit })}
        />
      )}
    </Card>
  );
}

function Pick({ title, value, options: [yes, no], onPick }: { title: string; value?: boolean; options: [string, string]; onPick: (yes: boolean) => void }) {
  const id = useId();
  return (
    <div>
      <p id={id} className="mb-1.5 text-small font-medium">
        {title}
      </p>
      <Choices
        inline
        labelledBy={id}
        value={value === undefined ? null : value ? "yes" : "no"}
        options={[
          { value: "yes", text: yes },
          { value: "no", text: no },
        ]}
        onPick={(next) => onPick(next === "yes")}
      />
    </div>
  );
}
