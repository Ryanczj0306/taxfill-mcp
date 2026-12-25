import { ArrowRight, ChevronDown } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "@/lib/router";
import { cn } from "@/lib/utils";
import type { Deadline, Ref } from "./types";
import type { GoTo, Said, Words } from "./words";

/** Boxes and answers listed before "and N more". */
const MANY = 8;

/** The heading takes focus when a button leads here. */
export function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="space-y-4">
      <h2 id={id} tabIndex={-1} className="text-heading font-semibold outline-none">
        {title}
      </h2>
      {children}
    </section>
  );
}

/** A part of the details: folded, its result beside its name. Without anything in it, the result is all there is. */
export function Fold({ id, title, result, open, onToggle, children }: {
  id: string;
  title: string;
  result: string;
  open: boolean;
  onToggle: () => void;
  children?: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="py-1">
      <h2 id={id} tabIndex={-1} className={cn("outline-none", !children && "pt-2.5 font-semibold")}>
        {children ? (
          <button
            type="button"
            aria-expanded={open}
            aria-describedby={`${id}-result`}
            onClick={onToggle}
            className="flex min-h-11 w-full items-center justify-between gap-3 pt-2.5 text-left font-semibold underline-offset-4 hover:underline"
          >
            {title}
            <ChevronDown aria-hidden="true" className={cn("size-5 shrink-0 text-accent transition-transform", open && "rotate-180")} />
          </button>
        ) : (
          title
        )}
      </h2>
      <p id={`${id}-result`} className="pb-2.5 text-small text-muted">
        {result}
      </p>
      {open && children && <div className="space-y-4 pb-5 pt-1">{children}</div>}
    </section>
  );
}

/** Steps with their numbers, as in the practice run. */
export function Steps({ items }: { items: { key: string; text: ReactNode; action?: ReactNode }[] }) {
  return (
    <ol className="space-y-4">
      {items.map(({ key, text, action }, i) => (
        <li key={key} className="flex gap-3 sm:gap-4">
          {items.length > 1 && (
            <span
              aria-hidden="true"
              className="flex size-8 shrink-0 items-center justify-center rounded-full border border-accent text-small font-semibold text-accent"
            >
              {i + 1}
            </span>
          )}
          <div className="min-w-0 max-w-[42rem] space-y-2 pt-0.5">
            <p>{text}</p>
            {action}
          </div>
        </li>
      ))}
    </ol>
  );
}

/** Bring a part of the page into view and the focus with it, once the page has been drawn. */
export function goTo(id: string) {
  requestAnimationFrame(() => {
    const target = document.getElementById(id);
    target?.scrollIntoView({ block: "start" });
    target?.focus({ preventScroll: true });
  });
}

export const LINK =
  "inline-flex min-h-11 items-center gap-1.5 py-1 text-left text-small font-medium text-accent underline underline-offset-4 hover:text-accent-hover";

export function GoLink({ go }: { go: GoTo }) {
  return (
    <Link to={go.to} className={LINK}>
      {go.text}
      <ArrowRight aria-hidden="true" className="size-4 shrink-0" />
    </Link>
  );
}

/** Sentences, and under those that share a page the one link to it. */
export function SaidList({ items }: { items: Said[] }) {
  const groups = new Map<string, Said[]>();
  items.forEach((item, i) => {
    const key = item.go?.to ?? `alone-${i}`;
    groups.set(key, [...(groups.get(key) ?? []), item]);
  });
  return (
    <ul className="space-y-3">
      {[...groups].map(([key, group]) => (
        <li key={key} className="border-l-2 border-line pl-4">
          {group.map(({ text }) => (
            <p key={text} className="mb-1.5">
              {text}
            </p>
          ))}
          {group[0]?.go && <GoLink go={group[0].go} />}
        </li>
      ))}
    </ul>
  );
}

export function Disclosure({
  id,
  summary,
  open,
  onToggle,
  children,
}: {
  id: string;
  summary: ReactNode;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <div>
      <button
        type="button"
        id={id}
        aria-expanded={open}
        aria-controls={open ? `${id}-panel` : undefined}
        onClick={onToggle}
        className="flex min-h-11 items-center gap-1.5 text-left text-small font-medium text-accent underline-offset-4 hover:underline"
      >
        <ChevronDown aria-hidden="true" className={cn("size-4 shrink-0 transition-transform", open && "rotate-180")} />
        <span>{summary}</span>
      </button>
      {open && (
        <div id={`${id}-panel`} className="pt-2">
          {children}
        </div>
      )}
    </div>
  );
}

/** Boxes of documents and answers, each a link to where it was entered. */
export function Leaves({ words, refs }: { words: Words; refs: Ref[] }) {
  const { t } = words;
  const first = refs.slice(0, MANY);
  return (
    <ul>
      {first.map((ref) => (
        <li key={JSON.stringify(ref)}>
          <Link to={ref.document_id ? words.paperPath(ref.document_id) : words.questionLink(ref.question).to} className={LINK}>
            {ref.document_id ? words.paperBox(ref) : words.question(ref.question)}
          </Link>
        </li>
      ))}
      {refs.length > first.length && <li>{t("results.lines.more", { count: refs.length - first.length })}</li>}
    </ul>
  );
}
/** Labelled amounts, one to a row, the amounts under each other however long a name is. */
export function Amounts({ rows, className }: { rows: { label: string; value: ReactNode; strong?: boolean }[]; className?: string }) {
  return (
    <dl className={cn("text-small", className)}>
      {rows.map(({ label, value, strong }) => (
        <div
          key={label}
          className={cn(
            "grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 py-1",
            strong && "mt-1 border-t border-field pt-2 font-semibold",
          )}
        >
          <dt className={strong ? undefined : "text-muted"}>{label}</dt>
          <dd className={cn("text-right tabular-nums", strong && "text-lead")}>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Three amounts side by side, each with its label: they fit beside each other on a phone. */
export function Trio({ cells }: { cells: { label: string; value: string }[] }) {
  return (
    <dl className="grid grid-cols-3 gap-x-3 text-small sm:max-w-[30rem]">
      {cells.map(({ label, value }) => (
        <div key={label} className="flex min-w-0 flex-col justify-between gap-0.5">
          <dt className="text-fine text-muted">{label}</dt>
          <dd className="font-semibold tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** What is not known and would make a day later, each with the day then. */
export function LaterDays({ words, later }: { words: Words; later: Deadline["later"] }) {
  const { t } = words;
  if (later.length === 0) return null;
  return (
    <>
      <p>{t("results.dates.later")}</p>
      <ul className="list-disc space-y-1 pl-5">
        {later.map(({ why, until }) => {
          const said = words.say("deadline.later", { code: why, params: {} });
          return <li key={why}>{until ? t("answer.pair", { name: words.day(until), value: said }) : said}</li>;
        })}
      </ul>
    </>
  );
}
