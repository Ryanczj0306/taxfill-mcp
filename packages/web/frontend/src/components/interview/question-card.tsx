import { CircleHelp } from "lucide-react";
import { useId, type ReactNode } from "react";
import { Checkbox, Choices, DateInput, Input, More, Problem, Select } from "@/components/fields";
import { DependentsEditor, FormsEditor, StatesEditor } from "@/components/interview/list-editors";
import { PresenceEditor } from "@/components/interview/presence-editor";
import { VisaEditor } from "@/components/interview/visa-editor";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import type { DependentsDraft, FormsDraft, PresenceDraft, StatesDraft, VisaRow } from "@/lib/answers";
import { toValue } from "@/lib/answers";
import type { ApiError, Question } from "@/lib/api";
import { useCardFocus } from "@/lib/card-focus";
import { describeAnswer } from "@/lib/describe";
import { keyOf, type InterviewStore } from "@/lib/interview-store";
import { countries } from "@/lib/places";
import { noteText, questionKey, questionText, type T } from "@/lib/text";

const LIKELY = ["CN", "IN", "KR", "TW", "JP", "CA", "MX", "BR"];
const LISTS = new Set(["visa_periods", "presence", "state_periods", "dependents"]);
export const questionAnchor = (key: string) => `question-${key}`;

export function QuestionCard({
  question,
  store,
  year,
  problem,
  conflict,
  showProblems,
}: {
  question: Question;
  store: InterviewStore;
  year: number;
  problem?: ApiError;
  conflict?: boolean;
  showProblems: boolean;
}) {
  const { t, locale } = useI18n();
  const id = useId();
  const draft = store.draftOf(question);
  const say = (part: string) => questionText(t, question, part, year);
  const has = (part: string) => questionKey(question, part) !== undefined;
  const unfinished = showProblems && toValue(question, draft) === undefined;
  const refusal =
    problem && !saidInPlace(problem) && (problem.code === "invalid_request" ? t("code.invalid_answer") : noteText(t, problem, locale));
  const recorded = question.value === "citizen_or_green_card" ? "citizen_or_green_card" : undefined;
  const typed = !LISTS.has(question.control) && !["yes_no", "choice", "filed_forms"].includes(question.control);
  const card = useCardFocus(questionAnchor(keyOf(question)), store.leave);

  return (
    <section
      {...card}
      aria-labelledby={`${id}-prompt`}
      className="scroll-mt-6 rounded-2xl border border-line bg-surface p-5 outline-none sm:p-6"
    >
      <h3 id={`${id}-prompt`} className="text-lead font-semibold">
        {typed && question.state !== "unknown" && !question.fixed ? <label htmlFor={`${id}-control`}>{say("prompt")}</label> : say("prompt")}
      </h3>
      {has("help") && (
        <p id={`${id}-help`} className="mt-1 max-w-[38rem] text-small text-muted">
          {say("help")}
        </p>
      )}

      {conflict && (
        <ConflictNote
          other={describeAnswer(t, question, year, locale)}
          onMine={() => store.settle(question, "mine")}
          onTheirs={() => store.settle(question, "theirs")}
        />
      )}

      <div className="mt-4">
        {question.fixed ? (
          <p className="rounded-xl bg-sunken px-4 py-3 text-small">{t("interview.fixed", { value: fixedValue(t, question) })}</p>
        ) : question.state === "unknown" && !store.isEditing(question) ? (
          <UnknownNote onAnswer={() => store.mark(question, "clear")} />
        ) : (
          <>
            {recorded && (
              <p className="mb-3 rounded-xl bg-sunken px-4 py-3 text-small">
                {t("interview.recorded", { value: say(`option.${recorded}`) })}
              </p>
            )}
            <ControlFor
              question={question}
              draft={draft}
              onChange={(next, now) => store.edit(question, next, now)}
              showProblems={showProblems}
              year={year}
              labelledBy={`${id}-prompt`}
              inputId={`${id}-control`}
              describedBy={[has("help") && `${id}-help`, (refusal || unfinished) && `${id}-problem`].filter(Boolean).join(" ")}
              invalid={problem !== undefined || unfinished}
              refused={problem}
            />
          </>
        )}
        <Problem id={`${id}-problem`}>
          {refusal ?? (unfinished ? t(LISTS.has(question.control) ? "interview.unfinished_rows" : "interview.unfinished") : null)}
        </Problem>
      </div>

      <div className="mt-4 flex flex-wrap items-start gap-x-6 gap-y-1 border-t border-line pt-3">
        {has("why") && (
          <More summary={t("interview.why")}>
            <p>{say("why")}</p>
          </More>
        )}
        {question.state !== "unknown" && !question.fixed && (
          <button
            type="button"
            onClick={() => store.mark(question, "unknown")}
            className="min-h-11 text-small text-accent underline-offset-4 hover:underline sm:ml-auto"
          >
            {t("interview.dont_know")}
          </button>
        )}
      </div>
    </section>
  );
}

/** Another window saved a different answer: which one stays is the person's to say. */
export function ConflictNote({ other, onMine, onTheirs }: { other: string; onMine: () => void; onTheirs: () => void }) {
  const { t } = useI18n();
  return (
    <div role="alert" className="mt-4 rounded-xl border border-accent bg-accent-soft p-4 text-small">
      <p className="font-semibold">{t("interview.conflict.title")}</p>
      <p>{t("interview.conflict.body")}</p>
      <p className="mt-2 break-words">{t("interview.conflict.other", { value: other })}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button onClick={onMine}>{t("interview.conflict.mine")}</Button>
        <Button variant="outline" onClick={onTheirs}>
          {t("interview.conflict.theirs")}
        </Button>
      </div>
    </div>
  );
}

/** "I don't know" is a saved answer; this takes it back. */
export function UnknownNote({ onAnswer }: { onAnswer: () => void }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-sunken px-4 py-3">
      <p className="flex items-center gap-2.5 text-small">
        <CircleHelp aria-hidden="true" className="size-5 shrink-0 text-muted" />
        {t("interview.unknown_saved")}
      </p>
      <Button variant="outline" onClick={onAnswer}>
        {t("interview.answer_now")}
      </Button>
    </div>
  );
}

/** A refusal the editor shows on the rows it is about: not said again below them. */
const saidInPlace = ({ code, params }: ApiError) =>
  typeof params.trip === "number" || code === "periods_overlap" || code === "open_period_not_last";

/** What another program recorded, for a question this page cannot change. */
function fixedValue(t: T, { value }: Question): string {
  return typeof value === "boolean" ? t(value ? "yes" : "no") : typeof value === "string" ? value : t("interview.fixed_value");
}

function ControlFor(props: {
  question: Question;
  draft: unknown;
  onChange: (draft: unknown, now?: boolean) => void;
  showProblems: boolean;
  year: number;
  labelledBy: string;
  inputId: string;
  describedBy: string;
  invalid: boolean;
  refused?: ApiError;
}): ReactNode {
  const { t, locale } = useI18n();
  const { question, draft, onChange, year, labelledBy } = props;
  const list = { question, onChange, showProblems: props.showProblems, year, labelledBy };
  const input = {
    id: props.inputId,
    "aria-describedby": props.describedBy || undefined,
    "aria-invalid": props.invalid || undefined,
  };
  switch (question.control) {
    case "yes_no":
      return (
        <Choices
          inline
          labelledBy={labelledBy}
          describedBy={input["aria-describedby"]}
          value={draft === null ? null : draft ? "yes" : "no"}
          onPick={(value) => onChange(value === "yes", true)}
          options={[
            { value: "yes", text: t("yes") },
            { value: "no", text: t("no") },
          ]}
        />
      );
    case "choice":
      return (
        <Choices
          labelledBy={labelledBy}
          describedBy={input["aria-describedby"]}
          value={draft as string}
          onPick={(value) => onChange(value, true)}
          options={(question.options ?? []).map((code) => {
            const hint = questionKey(question, `option.${code}.hint`);
            return { value: code, text: questionText(t, question, `option.${code}`, year), hint: hint && t(hint, { year }) };
          })}
        />
      );
    case "date":
      return (
        <DateInput value={draft as string} min={question.min} max={question.max} onValue={onChange} className="max-w-56" {...input} />
      );
    case "integer":
      return (
        <Input
          inputMode="numeric"
          autoComplete="off"
          value={draft as string}
          onChange={(event) => onChange(event.target.value)}
          className="max-w-40"
          {...input}
        />
      );
    case "text": {
      const none = question.options?.includes("none") ?? false;
      const isNone = none && (draft as string).trim().toLowerCase() === "none";
      return (
        <>
          {!isNone && (
            <Input
              value={draft as string}
              maxLength={500}
              autoComplete="off"
              onChange={(event) => onChange(event.target.value)}
              {...input}
            />
          )}
          {none && (
            <Checkbox
              id={isNone ? input.id : undefined}
              label={t(questionKey(question, "none") ?? "q.none.option", { year })}
              checked={isNone}
              onChange={(event) => onChange(event.target.checked ? "none" : "", true)}
            />
          )}
        </>
      );
    }
    case "country": {
      const all = countries(locale);
      const option = ({ code, name }: { code: string; name: string }) => (
        <option key={code} value={code}>
          {name}
        </option>
      );
      return (
        <Select value={draft as string} onChange={(event) => onChange(event.target.value, true)} className="max-w-96" {...input}>
          <option value="">{t("choose")}</option>
          <optgroup label={t("country.common")}>{all.filter((c) => LIKELY.includes(c.code)).map(option)}</optgroup>
          <optgroup label={t("country.all")}>{all.filter((c) => !LIKELY.includes(c.code)).map(option)}</optgroup>
        </Select>
      );
    }
    case "visa_periods":
      return <VisaEditor {...list} draft={draft as VisaRow[]} />;
    case "presence":
      return <PresenceEditor {...list} draft={draft as PresenceDraft} refused={props.refused} />;
    case "state_periods":
      return <StatesEditor {...list} draft={draft as StatesDraft} />;
    case "dependents":
      return <DependentsEditor {...list} draft={draft as DependentsDraft} />;
    case "filed_forms":
      return <FormsEditor {...list} draft={draft as FormsDraft} />;
  }
}
