import { CircleAlert, CircleCheck } from "lucide-react";
import { useId, type ReactNode } from "react";
import type { Words } from "@/components/checkup/words";
import { Sources } from "@/components/common";
import { CountrySelect } from "@/components/country-select";
import { Choices, DateInput, Field, Input, MoneyInput, More, Problem } from "@/components/fields";
import { ConflictNote, questionAnchor, UnknownNote } from "@/components/interview/question-card";
import { CreditsEditor } from "@/components/return-questions/credits";
import { ItemList } from "@/components/return-questions/item-list";
import { LotsEditor } from "@/components/return-questions/lots";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { keyOr, useI18n, type MessageKey, type Params } from "@/i18n";
import type { ApiError, InterestCredit, ReturnQuestion, ReturnQuestions, ShareLot } from "@/lib/api";
import { useCardFocus } from "@/lib/card-focus";
import { today } from "@/lib/days";
import { formatDate, formatMoney } from "@/lib/format";
import { printMoney } from "@/lib/money";
import { keyOf, type AnswerStore } from "@/lib/interview-store";
import { countries, countryName } from "@/lib/places";
import { amountProblem, canSkip, isElection, isReadable, type AmountsDraft, type CreditsDraft, type ItemsDraft, type LotsDraft } from "@/lib/return-questions";
import { noteText, type T } from "@/lib/text";

type Store = AnswerStore<ReturnQuestion, ReturnQuestions>;

/** The words of a question for the person it is about. */
export function sayQuestion(t: T, words: Words, q: ReturnQuestion) {
  const whose =
    // In a checkup the First-Year Choice is behind the person: what counts is whether the return that was sent made it.
    q.id === "first_year_choice" && q.control === "yes_no"
      ? ".sent"
      : q.person === "spouse" ? ".spouse" : q.person.startsWith("dependent_") ? ".dependent" : "";
  const params: Params = {
    year: words.year,
    next: words.year + 1,
    name: words.person(q.person),
    ...(q.year !== undefined && { from_year: q.year }),
    ...(q.documents[0] !== undefined && { document: words.paper(q.documents[0]) }),
    ...(q.documents[1] !== undefined && { other: words.paper(q.documents[1]) }),
    ...(q.first !== undefined && { first: words.day(q.first) }),
    ...(q.last !== undefined && { last: words.day(q.last) }),
    ...(q.companies?.length && { company: q.companies[0], others: q.companies.slice(1).join(t("list.separator")) }),
    ...(q.percent !== undefined && { percent: q.percent }),
    ...(q.amount !== undefined && { limit: formatMoney(q.amount) }),
  };
  // Some things are asked otherwise while the year is running, and some rules are others from 2026 on.
  const keyFor = (part: string): MessageKey | undefined => {
    const base = `q.${q.id}.${part}`;
    const running = today() <= `${words.year}-12-31`;
    const plain = [...(q.variant ? [`${base}.${q.variant}${whose}`, `${base}.${q.variant}`] : []), base + whose, base]
      .flatMap((key) => [...(running ? [`${key}.running`] : []), ...(words.year >= 2026 ? [`${key}.from_2026`] : []), key]);
    const key = plain.map((one) => keyOr(one, "q.other.prompt")).find((one) => one !== "q.other.prompt") ?? "q.other.prompt";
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
  filed,
  treaty,
  resident,
}: {
  question: ReturnQuestion;
  store: Store;
  words: Words;
  problem?: ApiError;
  conflict?: boolean;
  /** Point out what is unfinished: only once the person tries to go on. */
  showProblems: boolean;
  /** The option that stands on the return that was sent. It is named, and not picked for anyone. */
  filed?: string;
  /** When the treaty usually applies, a paragraph for each kind of person. */
  treaty?: string[];
  /** The answers make the person a tax resident: some choices are then made on other lines. */
  resident?: boolean;
}) {
  const { t, locale } = useI18n();
  const id = useId();
  const { say, prompt, option: named } = sayQuestion(t, words, question);
  const option = (code: string) => (code === filed ? t("questions.same_as_filed", { name: named(code) }) : named(code));
  const draft = store.draftOf(question);
  const editing = store.isEditing(question);
  const election = isElection(question);
  const unfinished = !isReadable(question, draft);
  const refusal = problem && (problem.code === "invalid_request" ? (say("refused") ?? t("code.answer_not_readable")) : noteText(t, problem, locale));
  const [help, why] = [say("help"), say("why")];
  const country = question.treaty && (countries(locale).find((c) => c.code === question.treaty!.country)?.name ?? question.treaty.country);
  const wrong = refusal ?? (showProblems && unfinished && editing ? t("interview.unfinished") : undefined);
  const about = {
    "aria-describedby": [help && `${id}-help`, wrong && `${id}-problem`].filter(Boolean).join(" ") || undefined,
    "aria-invalid": wrong ? (true as const) : undefined,
  };
  const note = question.note && keyOr(`questions.note.${question.note}`, "q.other.prompt");
  const card = useCardFocus(questionAnchor(keyOf(question)), store.leave);

  return (
    <section
      {...card}
      aria-labelledby={`${id}-prompt`}
      className="scroll-mt-6 rounded-2xl border border-line bg-surface p-5 outline-none sm:p-6"
    >
      <div className="flex items-start justify-between gap-3">
        <h3 id={`${id}-prompt`} className="text-lead font-semibold">
          {["money", "number", "date", "country"].includes(question.control) && question.state !== "unknown" ? <label htmlFor={`${id}-control`}>{prompt}</label> : prompt}
        </h3>
        {canSkip(question) && question.state === "open" && !editing && <Badge className="mt-1">{t("questions.can_skip")}</Badge>}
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
      {country && <p className="mt-3 text-small">{t("answer.pair", { name: t("questions.treaty"), value: country })}</p>}
      {treaty?.map((text) => (
        <p key={text} className="mt-2 max-w-[38rem] text-small">
          {text}
        </p>
      ))}
      {election && (
        <div className="mt-3 max-w-[38rem] space-y-1 text-small">
          {question.optional && <p>{t("questions.optional")}</p>}
          <p className="font-medium">{t("questions.your_choice")}</p>
          <p>{t("questions.your_choice_help")}</p>
        </div>
      )}

      {conflict && (
        <ConflictNote
          other={describe(t, locale, question, named)}
          onMine={() => store.settle(question, "mine")}
          onTheirs={() => store.settle(question, "theirs")}
        />
      )}

      <div className="mt-4">
        {question.state === "unknown" && !editing ? (
          <UnknownNote onAnswer={() => store.mark(question, "clear")}>{say("unknown")}</UnknownNote>
        ) : (
          <ControlFor
            question={question}
            draft={draft}
            editing={editing}
            onChange={(next, now) => store.edit(question, next, now)}
            option={option}
            hint={(code) => (resident ? say(`option.${code}.hint.resident`) : undefined) ?? say(`option.${code}.hint`)}
            none={say("none")}
            labelledBy={`${id}-prompt`}
            inputId={`${id}-control`}
            about={about}
            showProblems={showProblems}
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
export function describe(t: T, locale: string, { id, control, state, value }: ReturnQuestion, option: (code: string) => string): string {
  if (state === "unknown") return t("interview.dont_know");
  if (state === "open" || value === null) return t("answer.none");
  switch (control) {
    case "yes_no":
      return t(value ? "yes" : "no");
    case "choice":
      return option(String(value));
    case "money":
      return formatMoney(String(value));
    case "number":
      return String(value);
    case "date":
      return formatDate(String(value), locale);
    case "lots":
      return (value as ShareLot[]).length === 0
        ? t(id === "taken_last_year" ? "lots.none_taken" : "lots.none")
        : (value as ShareLot[]).map(({ day, shares }) => t("lots.lot", { day: formatDate(day, locale), shares })).join(t("answer.separator"));
    case "credits":
      return (value as InterestCredit[]).map(({ day, amount }) => t("credits.credit", { day: formatDate(day, locale), amount: printMoney(amount) })).join(t("answer.separator"));
    case "country":
      return countryName(locale, value);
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
  showProblems,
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
  showProblems: boolean;
}): ReactNode {
  const { t } = useI18n();
  switch (question.control) {
    case "yes_no":
      return (
        <Choices
          inline
          labelledBy={labelledBy}
          describedBy={about["aria-describedby"]}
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
          describedBy={about["aria-describedby"]}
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
    case "number":
      return (
        <span className="block max-w-48">
          <Input
            id={inputId}
            inputMode="decimal"
            autoComplete="off"
            maxLength={20}
            value={draft as string}
            onChange={(event) => onChange(event.target.value)}
            className="tabular-nums"
            {...about}
          />
        </span>
      );
    case "date":
      return (
        <span className="block max-w-72">
          <DateInput id={inputId} value={draft as string} onValue={(typed) => onChange(typed)} {...about} />
        </span>
      );
    case "country":
      return <CountrySelect id={inputId} value={draft as string} onValue={(code) => onChange(code, true)} className="max-w-96" {...about} />;
    case "lots": {
      const lots = draft as LotsDraft;
      return (
        <>
          <LotsEditor question={question} draft={lots} onChange={onChange} labelledBy={labelledBy} about={about} showProblems={showProblems} />
          {lots.none === false && (
            <SaveList editing={editing} ready={isReadable(question, lots)} onSave={() => onChange({ ...lots, done: true }, true)} />
          )}
        </>
      );
    }
    case "credits": {
      const credits = draft as CreditsDraft;
      return (
        <div role="group" aria-labelledby={labelledBy} aria-describedby={about["aria-describedby"]}>
          <CreditsEditor question={question} draft={credits} onChange={onChange} showProblems={showProblems} />
          <SaveList editing={editing} ready={isReadable(question, credits)} onSave={() => onChange({ ...credits, done: true }, true)} />
        </div>
      );
    }
    case "items": {
      const items = draft as ItemsDraft;
      return (
        <div role="group" aria-labelledby={labelledBy} aria-describedby={about["aria-describedby"]}>
          <ItemList
            options={question.options}
            items={items}
            option={option}
            hint={hint}
            none={none ?? t("questions.none_of_these")}
            onPick={(change) => onChange({ ...change, done: false })}
          />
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
                  {(ids) => <MoneyInput {...ids} value={typed} onValue={(text) => put(code, text)} />}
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
      {editing && ready && <p className="text-small font-medium">{t("questions.list_unsaved")}</p>}
    </div>
  );
}
