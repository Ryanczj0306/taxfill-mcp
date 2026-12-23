import { CircleAlert, CircleCheck } from "lucide-react";
import { useId, type ReactNode } from "react";
import type { Words } from "@/components/checkup/words";
import { Sources } from "@/components/common";
import { Checkbox, Choices, Field, MoneyInput, More, Problem } from "@/components/fields";
import { ConflictNote, questionAnchor, UnknownNote } from "@/components/interview/question-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { keyOr, useI18n, type MessageKey, type Params } from "@/i18n";
import type { ApiError, ReturnQuestion, ReturnQuestions } from "@/lib/api";
import { useCardFocus } from "@/lib/card-focus";
import { formatMoney } from "@/lib/format";
import { keyOf, type AnswerStore } from "@/lib/interview-store";
import { printMoney, readMoney } from "@/lib/money";
import { countries } from "@/lib/places";
import { amountProblem, isElection, toValue, type AmountsDraft, type ItemsDraft } from "@/lib/return-questions";
import { noteText, type T } from "@/lib/text";

type Store = AnswerStore<ReturnQuestion, ReturnQuestions>;

/** The words of a question for the person it is about. */
export function sayQuestion(t: T, words: Words, q: ReturnQuestion) {
  const whose = q.person === "spouse" ? ".spouse" : q.person.startsWith("dependent_") ? ".dependent" : "";
  const params: Params = {
    year: words.year,
    next: words.year + 1,
    name: words.person(q.person),
    ...(q.year !== undefined && { from_year: q.year }),
    ...(q.documents[0] !== undefined && { document: words.paper(q.documents[0]) }),
    ...(q.documents[1] !== undefined && { other: words.paper(q.documents[1]) }),
  };
  const keyFor = (part: string): MessageKey | undefined => {
    const key = keyOr(`q.${q.id}.${part}${whose}`, keyOr(`q.${q.id}.${part}`, "q.other.prompt"));
    return key === "q.other.prompt" ? undefined : key;
  };
  const say = (part: string): string | undefined => {
    const key = keyFor(part);
    return key && t(key, params);
  };
  return {
    say,
    prompt: say("prompt") ?? t("q.other.prompt", { id: q.id }),
    option: (code: string) => say(`option.${code}`) ?? t("q.other.option", { id: code }),
  };
}

export function ReturnQuestionCard({
  question,
  store,
  words,
  problem,
  conflict,
  showProblems,
}: {
  question: ReturnQuestion;
  store: Store;
  words: Words;
  problem?: ApiError;
  conflict?: boolean;
  /** Point out what is unfinished: only once the person tries to go on. */
  showProblems: boolean;
}) {
  const { t, locale } = useI18n();
  const id = useId();
  const { say, prompt, option } = sayQuestion(t, words, question);
  const draft = store.draftOf(question);
  const editing = store.isEditing(question);
  const election = isElection(question);
  const unfinished = toValue(question, draft) === undefined;
  const refusal = problem && (problem.code === "invalid_request" ? t("code.answer_not_readable") : noteText(t, problem, locale));
  const [help, why] = [say("help"), say("why")];
  const country = question.treaty && (countries(locale).find((c) => c.code === question.treaty!.country)?.name ?? question.treaty.country);
  const wrong = refusal ?? (showProblems && unfinished && editing ? t("interview.unfinished") : undefined);
  const about = {
    "aria-describedby": [help && `${id}-help`, wrong && `${id}-problem`].filter(Boolean).join(" ") || undefined,
    "aria-invalid": wrong ? (true as const) : undefined,
  };
  const note = question.note && keyOr(`questions.note.${question.note}`, "q.other.prompt");
  const card = useCardFocus(questionAnchor(keyOf(question)));

  return (
    <section
      {...card}
      aria-labelledby={`${id}-prompt`}
      className="scroll-mt-6 rounded-2xl border border-line bg-surface p-5 outline-none sm:p-6"
    >
      <div className="flex items-start justify-between gap-3">
        <h3 id={`${id}-prompt`} className="text-lead font-semibold">
          {question.control === "money" && question.state !== "unknown" ? <label htmlFor={`${id}-control`}>{prompt}</label> : prompt}
        </h3>
        {question.state === "answered" && !editing && (
          <Badge className="mt-1 gap-1">
            <CircleCheck aria-hidden="true" className="size-3.5 text-accent" />
            {t("questions.answered")}
          </Badge>
        )}
      </div>
      {help && (
        <p id={`${id}-help`} className="mt-1 max-w-[38rem] text-small text-muted">
          {help}
        </p>
      )}
      {note && note !== "q.other.prompt" && <p className="mt-3 max-w-[38rem] text-small">{t(note)}</p>}
      {question.problem && !editing && (
        <p className="mt-3 flex gap-2 rounded-lg bg-accent-soft px-3 py-2 text-small">
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-accent" />
          {t(question.problem === "facts_contradict" ? "questions.contradicts" : "questions.not_readable")}
        </p>
      )}
      {(election || question.optional) && (
        <div className="mt-3 max-w-[38rem] space-y-1 text-small">
          {question.optional && <p>{t("questions.optional")}</p>}
          {election && (
            <p>
              <span className="font-medium">{t("questions.your_choice")}</span> {t("questions.your_choice_help")}
            </p>
          )}
        </div>
      )}
      {country && <p className="mt-3 text-small">{t("answer.pair", { name: t("questions.treaty"), value: country })}</p>}

      {conflict && (
        <ConflictNote
          other={describe(t, question, option)}
          onMine={() => store.settle(question, "mine")}
          onTheirs={() => store.settle(question, "theirs")}
        />
      )}

      <div className="mt-4">
        {question.state === "unknown" && !editing ? (
          <UnknownNote onAnswer={() => store.mark(question, "clear")} />
        ) : (
          <ControlFor
            question={question}
            draft={draft}
            editing={editing}
            onChange={(next, now) => store.edit(question, next, now)}
            option={option}
            hint={(code) => say(`option.${code}.hint`)}
            none={say("none")}
            labelledBy={`${id}-prompt`}
            inputId={`${id}-control`}
            about={about}
          />
        )}
        <Problem id={`${id}-problem`}>{wrong}</Problem>
      </div>
      {question.treaty && (
        <div className="mt-3">
          <Sources citations={question.treaty.citations} />
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-start gap-x-6 gap-y-1 border-t border-line pt-3">
        {why && (
          <More summary={t("interview.why")}>
            <p>{why}</p>
          </More>
        )}
        {question.state !== "unknown" && (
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

/** A saved answer in one line. */
export function describe(t: T, { control, state, value }: ReturnQuestion, option: (code: string) => string): string {
  if (state === "unknown") return t("interview.dont_know");
  if (state === "open" || value === null) return t("answer.none");
  switch (control) {
    case "yes_no":
      return t(value ? "yes" : "no");
    case "choice":
      return option(String(value));
    case "money":
      return formatMoney(String(value));
    case "items":
      return (value as string[]).length === 0 ? t("questions.none_of_these") : (value as string[]).map(option).join(t("answer.separator"));
    case "amounts": {
      const rows = Object.entries(value as Record<string, string>);
      if (rows.length === 0) return t("questions.none_of_these");
      return rows.map(([code, amount]) => t("answer.pair", { name: option(code), value: formatMoney(amount) })).join(t("answer.separator"));
    }
  }
}

function ControlFor({
  question,
  draft,
  editing,
  onChange,
  option,
  hint,
  none,
  labelledBy,
  inputId,
  about,
}: {
  question: ReturnQuestion;
  draft: unknown;
  editing: boolean;
  /** `now` saves at once, for a pick; typing waits for a pause. */
  onChange: (draft: unknown, now?: boolean) => void;
  option: (code: string) => string;
  hint: (code: string) => string | undefined;
  none?: string;
  labelledBy: string;
  inputId: string;
  about: { "aria-describedby"?: string; "aria-invalid"?: true };
}): ReactNode {
  const { t } = useI18n();
  switch (question.control) {
    case "yes_no":
      return (
        <Choices
          inline
          labelledBy={labelledBy}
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
          value={(draft as string) || null}
          onPick={(value) => onChange(value, true)}
          options={question.options.map((code) => ({ value: code, text: option(code), hint: hint(code) }))}
        />
      );
    case "money":
      return (
        <span className="block max-w-72">
          <MoneyInput id={inputId} value={draft as string} onValue={(typed) => onChange(typed)} {...about} />
        </span>
      );
    case "items": {
      const items = draft as ItemsDraft;
      const put = (change: Partial<ItemsDraft>) => onChange({ ...items, ...change, done: false });
      return (
        <div role="group" aria-labelledby={labelledBy} aria-describedby={about["aria-describedby"]}>
          <div className="grid gap-x-6 sm:grid-cols-2">
            {question.options.map((code) => (
              <Checkbox
                key={code}
                label={
                  <>
                    {option(code)}
                    {hint(code) && <span className="block text-fine text-muted">{hint(code)}</span>}
                  </>
                }
                checked={items.picked.includes(code)}
                onChange={(event) =>
                  put({
                    none: false,
                    picked: question.options.filter((o) => (o === code ? event.target.checked : items.picked.includes(o))),
                  })
                }
              />
            ))}
          </div>
          <div className="mt-2 border-t border-line pt-2">
            <Checkbox
              label={none ?? t("questions.none_of_these")}
              checked={items.none}
              onChange={(event) => put({ none: event.target.checked, picked: [] })}
            />
          </div>
          <SaveList
            editing={editing}
            ready={items.none || items.picked.length > 0}
            onSave={() => onChange({ ...items, done: true }, true)}
          />
        </div>
      );
    }
    case "amounts": {
      const amounts = draft as AmountsDraft;
      const put = (code: string, text: string) => onChange({ typed: { ...amounts.typed, [code]: text }, done: false });
      const bad = question.options.some((code) => amountProblem(amounts.typed[code] ?? ""));
      return (
        <div role="group" aria-labelledby={labelledBy} aria-describedby={about["aria-describedby"]}>
          <div className="grid items-end gap-4 sm:grid-cols-2">
            {question.options.map((code) => {
              const typed = amounts.typed[code] ?? "";
              return (
                <Field key={code} label={option(code)} hint={hint(code)} problem={amountProblem(typed) && t("doc.bad_money")}>
                  {(ids) => (
                    <MoneyInput
                      {...ids}
                      value={typed}
                      onValue={(text) => put(code, text)}
                      onBlur={() => {
                        const amount = readMoney(typed);
                        if (amount && printMoney(amount) !== typed) put(code, printMoney(amount));
                      }}
                    />
                  )}
                </Field>
              );
            })}
          </div>
          <SaveList editing={editing || question.state !== "answered"} ready={!bad} onSave={() => onChange({ ...amounts, done: true }, true)} />
        </div>
      );
    }
  }
}

function SaveList({ editing, ready, onSave }: { editing: boolean; ready: boolean; onSave: () => void }) {
  const { t } = useI18n();
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3">
      <Button variant={editing && ready ? "primary" : "outline"} disabled={!editing || !ready} onClick={onSave}>
        {t("questions.save_list")}
      </Button>
      {editing && ready && <p className="text-small font-medium">{t("doc.unsaved")}</p>}
    </div>
  );
}
