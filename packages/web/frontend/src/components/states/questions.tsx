import { useEffect, useRef, useState } from "react";
import { ErrorNote } from "@/components/common";
import { Field, MoneyInput } from "@/components/fields";
import { Button } from "@/components/ui/button";
import { keyOr, useI18n } from "@/i18n";
import { ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { printMoney, readMoney } from "@/lib/money";
import { statesApi, type StateQuestion, type StatesView } from "@/lib/states";

type Save = (question: string, value: unknown) => Promise<void>;
const NONE = "none";

/** The questions only a state asks. A choice is saved at once, an amount and a list with their button. */
export function StateQuestions({ id, state, questions, revision, onView, onReload }: {
  id: string;
  state: string;
  questions: StateQuestion[];
  revision: string;
  onView: (view: StatesView) => void;
  onReload: () => void;
}) {
  const { t } = useI18n();
  const [busy, setBusy] = useState<string>();
  const [failed, setFailed] = useState<{ question: string; error: unknown }>();
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const store: Save = async (question, value) => {
    setBusy(question);
    setFailed(undefined);
    try {
      const next = await statesApi.answer(id, { state, question, value, revision });
      if (alive.current) onView(next);
    } catch (error) {
      if (alive.current) setFailed({ question, error });
    }
    if (alive.current) setBusy(undefined);
  };
  const stale = failed?.error instanceof ApiError && failed.error.code === "changed_elsewhere";
  return (
    <div className="space-y-4 pt-4">
      <div>
        <h3 className="font-semibold">{t("st.questions")}</h3>
        <p className="text-small text-muted">{t("st.questions.body")}</p>
      </div>
      <ol className="divide-y divide-line rounded-2xl border border-line bg-surface">
        {questions.map((q) => (
          <li key={q.id} className="space-y-3 p-5 sm:p-6">
            {/* A saved answer comes back in the server's form, and the control starts from it again. */}
            <Control key={JSON.stringify(q.value)} state={state} question={q} disabled={busy !== undefined} onSave={store} />
            <p role="status" className="text-small text-muted empty:hidden">
              {busy === q.id && t("st.saving")}
            </p>
            {failed?.question === q.id && <ErrorNote error={failed.error} title={t("st.save_failed")} onRetry={stale ? onReload : undefined} />}
          </li>
        ))}
      </ol>
    </div>
  );
}

function Control({ state, question: q, disabled, onSave }: { state: string; question: StateQuestion; disabled: boolean; onSave: Save }) {
  const { t } = useI18n();
  const most = q.params.most === undefined ? "" : formatMoney(String(q.params.most));
  const label = t(keyOr(`st.q.${q.id}`, "st.questions"));
  const helpKey = keyOr(`st.q.${q.id}.help`, "st.questions");
  const help = helpKey === "st.questions" ? undefined : t(helpKey, { most });
  if (q.control === "money") return <Money label={label} help={help} question={q} disabled={disabled} onSave={onSave} />;
  if (q.control === "items") return <Items label={label} help={help} question={q} disabled={disabled} onSave={onSave} />;
  const options =
    q.control === "yes_no"
      ? [{ value: true as unknown, text: t("st.yes") }, { value: false as unknown, text: t("st.no") }]
      : q.options.map((option) => ({ value: option as unknown, text: t(keyOr(`st.q.${q.id}.${option}`, "st.questions")) }));
  const hint = `${state}-${q.id}-hint`;
  return (
    <fieldset disabled={disabled} aria-describedby={help ? hint : undefined}>
      <legend className="font-medium">{label}</legend>
      {help && <p id={hint} className="mt-1 max-w-[42rem] text-small text-muted">{help}</p>}
      <div className={q.control === "yes_no" ? "mt-2 flex flex-wrap gap-x-8" : "mt-2"}>
        {options.map(({ value, text }) => (
          <label key={String(value)} className="flex min-h-11 cursor-pointer items-center gap-3">
            <input
              type="radio"
              name={`${state}-${q.id}`}
              className="size-5 shrink-0 accent-accent"
              checked={q.value === value}
              onChange={() => void onSave(q.id, value)}
            />
            <span>{text}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

type Part = { label: string; help?: string; question: StateQuestion; disabled: boolean; onSave: Save };

function Money({ label, help, question: q, disabled, onSave }: Part) {
  const { t } = useI18n();
  const saved = typeof q.value === "string" ? printMoney(q.value) : "";
  const [typed, setTyped] = useState(saved);
  const [bad, setBad] = useState(false);
  const store = () => {
    const amount = readMoney(typed);
    if (amount === undefined || amount.startsWith("-") || (amount === "" && saved === "")) return setBad(true);
    void onSave(q.id, amount === "" ? null : amount);
  };
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        store();
      }}
    >
      <Field label={label} hint={help} problem={bad && t("st.money_bad")}>
        {(props) => (
          <span className="block max-w-[16rem]">
            <MoneyInput
              {...props}
              value={typed}
              disabled={disabled}
              onValue={(value) => {
                setTyped(value);
                setBad(false);
              }}
            />
          </span>
        )}
      </Field>
      {(typed !== saved || saved === "") && (
        <Button type="submit" variant="outline" className="mt-3" disabled={disabled}>
          {t("st.save")}
        </Button>
      )}
    </form>
  );
}

function Items({ label, help, question: q, disabled, onSave }: Part) {
  const { t } = useI18n();
  const saved = Array.isArray(q.value) ? (q.value.length > 0 ? (q.value as string[]) : [NONE]) : [];
  const [ticked, setTicked] = useState<string[]>(saved);
  const toggle = (name: string) =>
    setTicked((now) => (now.includes(name) ? now.filter((n) => n !== name) : name === NONE ? [NONE] : [...now.filter((n) => n !== NONE), name]));
  const same = [...ticked].sort().join() === [...saved].sort().join();
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void onSave(q.id, ticked.length === 0 ? null : ticked.filter((n) => n !== NONE));
      }}
    >
      <fieldset disabled={disabled}>
        <legend className="font-medium">{label}</legend>
        {help && <p className="mt-1 text-small text-muted">{help}</p>}
        <div className="mt-2">
          {[...q.options, NONE].map((name) => (
            <label key={name} className="flex min-h-11 cursor-pointer items-center gap-3 py-1">
              <input type="checkbox" className="size-5 shrink-0 accent-accent" checked={ticked.includes(name)} onChange={() => toggle(name)} />
              <span>{name === NONE ? t("st.items_none") : t(keyOr(`st.item.${name}`, "st.item.other_differences"))}</span>
            </label>
          ))}
        </div>
        {!same && (
          <Button type="submit" variant="outline" className="mt-3">
            {t("st.save")}
          </Button>
        )}
      </fieldset>
    </form>
  );
}
