import { useEffect, useRef, useState } from "react";
import { Fold, GoLink, goTo, Section } from "@/components/checkup/parts";
import type { Ref, Source } from "@/components/checkup/types";
import { BulletList, ErrorNote, LoadingText, OutsideLink, PageHeader, Sources } from "@/components/common";
import { blanksIn } from "@/components/export/blanks";
import { save } from "@/components/export/done";
import { StateQuestions } from "@/components/states/questions";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { keyOr, useI18n, type MessageKey } from "@/i18n";
import { formatDate, formatMoney } from "@/lib/format";
import { stateKey } from "@/lib/places";
import { afterSaving } from "@/lib/return-questions";
import { documentsPath, figuresPath, identityPath } from "@/lib/router";
import { FILE_AT, STATE_FORM_NAMES, statesApi, type StateEntry, type StateProblem, type StatesView } from "@/lib/states";
import { sentences, type T } from "@/lib/text";
import { BackToReturn } from "@/pages/interview";

const loadStates = afterSaving(statesApi.states);
const stateName = (t: T, code: string) => t(keyOr(`st.name.${code}`, stateKey(code)));
const formName = (form: string) => STATE_FORM_NAMES[form] ?? form;
/** The state's box of a line: "2b_B" is column B of line 2b. */
function lineName(t: T, line: string) {
  const [, row = line, column] = /^(.+)_([A-Z])$/.exec(line) ?? [];
  return column ? t("st.line.column", { line: row, column }) : t("st.line", { line: row });
}

function makeSay(t: T, view: StatesView) {
  const list = (items: string[]) => items.join(t("list.separator"));
  const paper = (id: unknown) => {
    const found = typeof id === "string" ? view.documents[id] : undefined;
    return found ? (found.payer ? t("answer.pair", { name: found.kind, value: found.payer }) : found.kind) : t("st.paper.gone");
  };
  const params = ({ params }: { params: Record<string, unknown> }, state: string) => ({
    ...(params as Record<string, string>),
    document: paper(params.document_id),
    state: typeof params.state === "string" ? stateName(t, params.state) : "",
    states: Array.isArray(params.states) ? list(params.states.map((code) => stateName(t, String(code)))) : "",
    lines: Array.isArray(params.lines) ? params.lines.join(t("list.separator")) : "",
    items: Array.isArray(params.items) ? params.items.join(t("list.separator")) : "",
    item: t(keyOr(`st.item.${String(params.item)}`, "st.item.other_differences")),
    most: params.most === undefined ? "" : formatMoney(String(params.most)),
    credits: Array.isArray(params.credits)
      ? list(params.credits.map((name) => t(keyOr(`st.credit.${state.toLowerCase()}.${name}`, "st.item.other_differences"))))
      : "",
  });
  const from = (ref: Ref): string => {
    if (ref.document_id) return ref.box ? t("st.paper.box", { paper: paper(ref.document_id), box: ref.box.replace("_", " ") }) : paper(ref.document_id);
    if (ref.question) {
      const id = ref.question.split(".").at(-1)!;
      const key = [`st.q.${id}`, `q.${id}.name`].map((name) => keyOr(name, "st.paper.gone")).find((name) => name !== "st.paper.gone");
      return t("st.answer", { question: key ? t(key).replace(/[？?]$/, "") : id });
    }
    const [, row = ref.line ?? "", column] = /^(.+)_([A-Z])$/.exec(ref.line ?? "") ?? [];
    return t("st.on_form", { form: formName(ref.form ?? ""), line: column ? `${row}${column}` : row });
  };
  return {
    problem: (p: StateProblem, state: string) => t(keyOr(`st.p.${p.code}`, "st.head.outside"), { ...params(p, state), year: view.year }),
    note: (n: { code: string; params: Record<string, unknown> }, state: string) => t(keyOr(`st.n.${n.code}`, "st.notes"), params(n, state)),
    source: ({ op, inputs }: Source) => {
      const how = t(keyOr(`st.op.${op}`, "st.op.calculate"));
      const all = [...new Set(inputs.map(from))];
      if (all.length === 0 && (op === "copy" || op === "add")) return t("st.op.none");
      return all.length > 0 ? t("st.from", { how, inputs: list(all) }) : how;
    },
  };
}
type Say = ReturnType<typeof makeSay>;

/** State tax of a new return: the questions of each state, the figures, and a draft to copy from. */
export function StatesPage({ id }: { id: string }) {
  const { t } = useI18n();
  const [view, setView] = useState<StatesView>();
  const [error, setError] = useState<unknown>();
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let current = true;
    setError(undefined);
    loadStates(id).then((found) => current && setView(found), (caught: unknown) => current && setError(caught));
    return () => {
      current = false;
    };
  }, [id, turn]);
  const again = () => setTurn((n) => n + 1);
  return (
    <>
      <BackToReturn id={id} />
      <PageHeader title={t("nav.states")} intro={t("st.intro")} />
      {error !== undefined ? (
        <ErrorNote error={error} title={t("st.load_failed")} onRetry={again} />
      ) : !view ? (
        <div className="space-y-6">
          <LoadingText />
          <Skeleton className="h-40 rounded-2xl" />
          <Skeleton className="h-72 rounded-2xl" />
        </div>
      ) : view.states.length === 0 ? (
        <div className="space-y-2">
          <p>{t(view.residence_known ? "st.none" : "st.residence.body")}</p>
          <GoLink go={{ to: identityPath(id, "states"), text: t(view.residence_known ? "st.fix.residence" : "st.residence.go") }} />
        </div>
      ) : (
        <div className="space-y-14">
          {view.states.map((entry) => (
            <OneState key={entry.state} id={id} view={view} entry={entry} say={makeSay(t, view)} onView={setView} onReload={again} />
          ))}
        </div>
      )}
    </>
  );
}

/** Where a problem can be looked at or put right. */
const FEDERAL = ["state_federal_first", "state_federal_not_covered", "state_income_not_covered", "state_itemized_not_covered", "state_treaty_not_covered",
  "state_needs_form_1040", "state_filing_status_not_covered"];
const PAPERS = ["state_w2_of_another_state", "state_w2_without_state", "state_wages_missing", "state_wages_differ", "state_local_tax_unclear", "state_414h_on_w2", "state_paystub_not_covered"];
const RESIDENCE = ["state_part_of_year_not_covered", "state_two_states_not_covered"];

function OneState({ id, view, entry, say, onView, onReload }: {
  id: string;
  view: StatesView;
  entry: StateEntry;
  say: Say;
  onView: (view: StatesView) => void;
  onReload: () => void;
}) {
  const { t, locale } = useI18n();
  const [opened, setOpened] = useState(false);
  const { state, result } = entry;
  const name = stateName(t, state);
  const heading = `state-${state}`;
  if (!result)
    return (
      <Section id={heading} title={name}>
        <p>{t("st.no_return")}</p>
      </Section>
    );
  const { computed } = result;
  // An open question stands in the list below, so it is not named a second time.
  const problems = result.problems.filter((p) => p.code !== "state_question_open");
  const outside = problems.some((p) => p.kind === "out_of_scope");
  const fixes: [string[], string, MessageKey][] = [
    [FEDERAL, figuresPath(id), "st.fix.federal"],
    [PAPERS, documentsPath(id), "st.fix.documents"],
    [RESIDENCE, identityPath(id, "states"), "st.fix.residence"],
  ];
  const title = computed
    ? t(`st.head.${computed.outcome.kind}`, { state: name, amount: formatMoney(computed.outcome.amount) })
    : t(outside ? "st.head.outside" : problems.length > 0 ? "results.open.title" : "st.head.waiting");
  const at = FILE_AT[state];
  return (
    <Section id={heading} title={name}>
      <div className="space-y-3 rounded-2xl bg-accent-soft p-6 sm:p-8" role="status">
        <h3 className="max-w-[38rem] text-heading font-semibold">{title}</h3>
        {problems.length > 0 && <BulletList items={problems.map((p) => say.problem(p, state))} />}
        {outside && <p className="max-w-[42rem]">{t("st.outside.help")}</p>}
        {fixes.filter(([codes]) => problems.some((p) => codes.includes(p.code))).map(([, to, text]) => (
          <div key={to}>
            <GoLink go={{ to, text: t(text) }} />
          </div>
        ))}
        {computed && (
          <p className="max-w-[42rem] text-small text-muted">
            {sentences([t("st.basis", { form: formName(result.form), year: view.year }),
              ...(view.due ? [t(view.due.passed ? "st.due_passed" : "st.due", { date: formatDate(view.due.date, locale) })] : [])])}
          </p>
        )}
      </div>
      {result.questions.length > 0 && (
        <StateQuestions id={id} state={state} questions={result.questions} revision={view.revision} onView={onView} onReload={onReload} />
      )}
      {computed && (
        <>
          <div className="space-y-3 pt-4">
            <h3 className="font-semibold">{t("st.notes")}</h3>
            <BulletList items={[...computed.notes.map((note) => say.note(note, state)), t("st.n.itemizing")]} />
          </div>
          <div className="border-y border-line">
            <Fold id={`${heading}-lines`} title={t("st.lines")} result={formName(result.form)} open={opened} onToggle={() => setOpened(!opened)}>
              <Lines computed={computed} say={say} />
            </Fold>
          </div>
          <Draft id={id} state={state} year={view.year} />
          {at && (
            <div>
              <p className="max-w-[42rem]">{t("st.file")}</p>
              <OutsideLink url={at.url}>{t("st.file.go", { site: at.site })}</OutsideLink>
            </div>
          )}
        </>
      )}
    </Section>
  );
}

function Lines({ computed, say }: { computed: NonNullable<NonNullable<StateEntry["result"]>["computed"]>; say: Say }) {
  const { t } = useI18n();
  return (
    <div className="space-y-8 pb-6">
      {Object.entries(computed.forms).map(([form, lines]) => (
        <div key={form}>
          <h3 className="mb-2 font-semibold">{formName(form)}</h3>
          <ul className="divide-y divide-line">
            {lines.map(({ line, amount, source }) => (
              <li key={line} className="py-3">
                <div className="flex items-baseline justify-between gap-4">
                  <span className="min-w-0">
                    <span className="text-muted">{lineName(t, line)}</span> {t(keyOr(`st.l.${form}.${line}`, "st.lines"))}
                  </span>
                  <span className="shrink-0 font-medium tabular-nums">{formatMoney(amount)}</span>
                </div>
                <p className="text-small text-muted">{say.source(source)}</p>
                <Sources citations={source.citations} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function Draft({ id, state, year }: { id: string; state: string; year: number }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState<"st.draft.busy" | "st.blanks.busy">();
  const [error, setError] = useState<unknown>();
  const work = useRef<AbortController>(undefined);
  const url = useRef<string>(undefined);
  useEffect(
    () => () => {
      work.current?.abort();
      if (url.current) URL.revokeObjectURL(url.current);
    },
    [],
  );
  const blanks = blanksIn(error);
  const make = async (forms?: string[]) => {
    const { signal } = (work.current = new AbortController());
    setError(undefined);
    try {
      if (forms) {
        setBusy("st.blanks.busy");
        await statesApi.blanks(state, forms, year, signal);
      }
      setBusy("st.draft.busy");
      const file = await statesApi.draft(id, state, signal);
      if (signal.aborted) return;
      if (url.current) URL.revokeObjectURL(url.current);
      url.current = URL.createObjectURL(file);
      save({ url: url.current, name: `TaxFill-${year}-${state}-draft.pdf` });
    } catch (caught) {
      if (signal.aborted) return;
      setError(caught);
      if (blanksIn(caught)) goTo(`blanks-${state}`);
    }
    if (!signal.aborted) setBusy(undefined);
  };
  return (
    <div className="space-y-3 pt-2">
      <h3 className="font-semibold">{t("st.draft.title")}</h3>
      <p className="max-w-[42rem]">{t("st.draft.body")}</p>
      {!blanks && (
        <Button disabled={busy !== undefined} onClick={() => void make()}>
          {t("st.draft.action")}
        </Button>
      )}
      <p role="status" className="text-small text-muted empty:hidden">
        {busy && t(busy)}
      </p>
      {blanks ? (
        <Alert id={`blanks-${state}`} tabIndex={-1}>
          <p className="font-semibold">{t("filed.blanks.title")}</p>
          <p>{t("st.blanks.body", { site: FILE_AT[state]?.site ?? "", forms: blanks.map(formName).join(t("list.separator")) })}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button onClick={() => void make(blanks)}>{t("st.blanks.action")}</Button>
            <Button variant="outline" onClick={() => setError(undefined)}>
              {t("common.cancel")}
            </Button>
          </div>
        </Alert>
      ) : (
        error !== undefined && <ErrorNote error={error} title={t("st.draft.failed")} onRetry={() => void make()} />
      )}
    </div>
  );
}
