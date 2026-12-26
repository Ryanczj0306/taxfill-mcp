import { useMemo } from "react";
import { Sources } from "@/components/common";
import { isZero } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Disclosure, Leaves, LINK, Trio } from "./parts";
import type { CheckupView, LineDiff, Ref, Source } from "./types";
import type { Words } from "./words";

export const keyOf = (at: Ref) => `${at.form}.${at.line}`;
export const cardId = (key: string) => `line-${key}`;
/** How far back a calculation can be opened. */
const DEPTH = 12;
/** From this step back, a phone has no room left to move the next one in. */
const FLAT = 3;

/** The figures of a checkup or of a new return. */
type Figures = Pick<CheckupView, "computed">;
export type Computed = Map<string, { amount: string; source: Source | null }>;
export const linesOf = (view: Figures): Computed =>
  new Map(
    Object.entries(view.computed?.forms ?? {}).flatMap(([form, lines]) =>
      lines.map(({ line, amount, source }) => [`${form}.${line}`, { amount, source }] as const),
    ),
  );
/** The step of a line that is 0 only because nobody has said yet whether the treaty is claimed. */
const WAITING = "waiting";
export const stepOf = (source: Source, { reasons }: LineDiff): Source =>
  source.op === "not_due" && reasons.some((r) => r.params.answered === false) ? { ...source, op: WAITING } : source;

/** Where differences start, each with the lines that differ only because of it. `others` follow from several of them. */
export function byCause(diffs: LineDiff[]): { roots: { diff: LineDiff; followers: LineDiff[] }[]; others: LineDiff[] } {
  const roots = diffs.filter((d) => d.root).map((diff) => ({ diff, followers: [] as LineDiff[] }));
  const others: LineDiff[] = [];
  for (const diff of diffs.filter((d) => !d.root)) {
    const causes = new Set(diff.reasons.flatMap((r) => r.caused_by.map(keyOf)));
    const root = causes.size === 1 ? roots.find((r) => causes.has(keyOf(r.diff))) : undefined;
    (root?.followers ?? others).push(diff);
  }
  return { roots, others };
}

/** The documents and answers a line rests on, and the first sources met on the way to them. */
export function behind(diff: LineDiff, computed: Computed, view: CheckupView) {
  const leaves = new Map<string, Ref>();
  const seen = new Set<string>();
  let citations = diff.source?.citations ?? [];
  if (citations.length === 0)
    citations = view.document_checks.find((c) => c.lines.some((at) => keyOf(at) === keyOf(diff)))?.citations ?? [];
  let turn: Ref[] = diff.source ? diff.source.inputs : diff.reasons.flatMap((r) => r.caused_by);
  while (turn.length > 0) {
    const next: Ref[] = [];
    for (const ref of turn) {
      const key = JSON.stringify(ref);
      if (seen.has(key)) continue;
      seen.add(key);
      if (!ref.line) {
        leaves.set(key, ref);
        continue;
      }
      const source = computed.get(keyOf(ref))?.source;
      if (!source) continue;
      if (citations.length === 0) citations = source.citations;
      next.push(...source.inputs);
    }
    turn = next;
  }
  return { leaves: [...leaves.values()], citations };
}

type Shared = {
  words: Words;
  view: CheckupView;
  opened: ReadonlySet<string>;
  toggle: (key: string) => void;
  /** Open a line, wherever it is folded, and go to it. */
  show: (key: string) => void;
};

/** One line that differs. It opens to what stands behind it. */
export function Difference({ diff, small = false, ...shared }: Shared & { diff: LineDiff; small?: boolean }) {
  const { words, opened, toggle } = shared;
  const { t } = words;
  const key = keyOf(diff);
  const Heading = small ? "h4" : "h3";
  const blank = diff.source === null && isZero(diff.recomputed);
  return (
    <article aria-labelledby={cardId(key)} className="space-y-3">
      <Heading id={cardId(key)} tabIndex={-1} className={cn("font-semibold outline-none", small && "text-small")}>
        <span className="block text-fine font-normal text-muted">{words.spot(diff)}</span>
        {words.name(diff) ?? t("line.other")}
      </Heading>
      <Trio
        cells={[
          { label: t("results.lines.filed"), value: words.amount(diff, diff.as_filed) },
          { label: t("results.lines.computed"), value: blank ? t("results.lines.blank") : words.amount(diff, diff.recomputed) },
          { label: t("results.lines.difference"), value: words.amount(diff, diff.difference, { sign: true }) },
        ]}
      />
      {!small && <Reasons diff={diff} {...shared} />}
      {diff.confirm && <p className="text-small text-muted">{t("results.confirm_first")}</p>}
      <Disclosure
        id={`open-${key}`}
        summary={
          <>
            {t("results.lines.details")}
            <span className="sr-only">: {words.place(diff)}</span>
          </>
        }
        open={opened.has(key)}
        onToggle={() => toggle(key)}
      >
        <Details diff={diff} small={small} {...shared} />
      </Disclosure>
    </article>
  );
}

function Reasons({ diff, words, show }: Shared & { diff: LineDiff }) {
  const { t } = words;
  return (
    <div className="space-y-1.5">
      {diff.reasons.map((reason) => (
        <div key={reason.code + JSON.stringify(reason.params)}>
          <p>{words.reason(reason, diff, diff.reasons.length === 1)}</p>
          {reason.caused_by.map((cause) => (
            <button key={keyOf(cause)} type="button" className={LINK} onClick={() => show(keyOf(cause))}>
              {t("results.lines.see", { line: words.place(cause) })}
            </button>
          ))}
          {reason.code === "age_or_blindness" && <p className="text-small text-muted">{t("diff.age_or_blindness.hint")}</p>}
        </div>
      ))}
    </div>
  );
}

function Details({ diff, small, ...shared }: Shared & { diff: LineDiff; small: boolean }) {
  const { words, view } = shared;
  const { t } = words;
  const computed = useMemo(() => linesOf(view), [view]);
  const { leaves, citations } = useMemo(() => behind(diff, computed, view), [diff, computed, view]);
  return (
    <div className="space-y-5 rounded-xl bg-sunken p-4 text-small sm:p-5">
      {small && (
        <div>
          <p className="mb-1 font-semibold">{t("results.lines.reason")}</p>
          <Reasons diff={diff} {...shared} />
        </div>
      )}
      <div>
        <p className="mb-1 font-semibold">{t("results.lines.sources")}</p>
        {leaves.length === 0 ? <p>{t("results.lines.no_documents")}</p> : <Leaves words={words} refs={leaves} />}
      </div>
      <div className="space-y-1">
        <p className="font-semibold">{t("results.lines.steps")}</p>
        {diff.source === null ? (
          <p>{t("results.steps.blank")}</p>
        ) : (
          <>
            <p className="font-medium tabular-nums">{t("results.steps.result", { amount: words.amount(diff, diff.recomputed) })}</p>
            <Step words={words} computed={computed} source={stepOf(diff.source, diff)} depth={0} />
          </>
        )}
      </div>
      {citations.length > 0 ? (
        <Sources citations={citations} />
      ) : (
        diff.source?.kind === "calculation" && <p className="text-muted">{t("results.steps.printed")}</p>
      )}
    </div>
  );
}

type Walk = { words: Words; computed: Computed; depth: number };

/** One step, and under each line it takes the step that made that line. */
export function Step({ words, computed, source, depth }: Walk & { source: Source }) {
  const lines = source.inputs.filter((ref) => ref.line);
  const leaves = source.inputs.filter((ref) => !ref.line);
  return (
    <div className="space-y-1">
      <p>{words.t(source.op === WAITING ? "results.lines.not_used_yet" : words.step(source.op))}</p>
      {/* At the top they stand in a list of their own. */}
      {depth > 0 && leaves.length > 0 && <Leaves words={words} refs={leaves} />}
      {lines.length > 0 && (
        <ul className="space-y-1">
          {lines.map((ref) => (
            <li key={keyOf(ref)} className={cn("border-l-2 border-field pl-3", depth >= FLAT && "max-sm:border-l-0 max-sm:pl-0")}>
              <StepLine words={words} computed={computed} at={ref} depth={depth} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function StepLine({ words, computed, at, depth }: Walk & { at: Ref }) {
  const { t } = words;
  const line = computed.get(keyOf(at));
  const called = words.name(at);
  const text = t("answer.pair", {
    name: called ? `${words.spot(at)} · ${called}` : words.place(at),
    value: line ? words.amount(at, line.amount) : t("results.lines.blank"),
  });
  if (!line?.source || depth >= DEPTH) return <p className="py-1 tabular-nums">{text}</p>;
  return (
    <details>
      <summary className="min-h-9 content-center py-1 tabular-nums">{text}</summary>
      <div className={cn("space-y-1 py-1 pl-4", depth >= FLAT && "max-sm:pl-0")}>
        <Step words={words} computed={computed} source={line.source} depth={depth + 1} />
        <Sources citations={line.source.citations} />
      </div>
    </details>
  );
}

/** Every line of the new figures, each with its steps: for a return on another form there are no lines to compare. */
export function AllLines({ words, view }: { words: Words; view: Figures }) {
  const computed = useMemo(() => linesOf(view), [view]);
  return (
    <div className="space-y-5 rounded-xl bg-sunken p-4 text-small sm:p-5">
      {Object.entries(view.computed?.forms ?? {}).map(([form, lines]) => (
        <div key={form}>
          <p className="mb-1 font-semibold">{words.formTitle(form)}</p>
          <ul className="space-y-1">
            {lines.map(({ line }) => (
              <li key={line}>
                <StepLine words={words} computed={computed} at={{ form, line }} depth={0} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}
