import { CircleAlert, Plus } from "lucide-react";
import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { useApp } from "@/app-context";
import { Disclosure } from "@/components/checkup/parts";
import type { LineRef } from "@/components/checkup/types";
import { makeWords, type Words } from "@/components/checkup/words";
import { BulletList, ErrorNote, PageHeader, useAfterDraw, useWay } from "@/components/common";
import { problemsOf } from "@/components/documents/document-form";
import { Checkbox, Choices, MoneyInput, Problem } from "@/components/fields";
import { ticksText } from "@/components/filed/entered";
import { SaveBar } from "@/components/save-bar";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { keyOr, useI18n } from "@/i18n";
import { formKey } from "@/i18n/lines";
import { api, type FiledRecord, type MainForm } from "@/lib/api";
import {
  baseOf, DRAFT, draftFrom, EMPTY_LINE, filedDrafts, inOrder, isBad, isEmpty, isMain, isRead, isUnread, keyLinesOf, lineNumber,
  MAIN_FORMS, needsLook, otherLines, sameReturn, saveHalf, ticksOf, toInput, waits, type FiledDraft, type LineDraft,
} from "@/lib/filed";
import { isZero } from "@/lib/format";
import { readMoney } from "@/lib/money";
import { filedPath, type Back } from "@/lib/router";
import { cn } from "@/lib/utils";

export type HalfProps = {
  id: string;
  year: number;
  record: FiledRecord;
  onRecord: (record: FiledRecord) => void;
  reload: () => Promise<FiledRecord>;
  /** The page that sent the person here for one thing. */
  back?: Back;
};
const lineId = ({ form, line }: LineRef) => `line-${form}-${line}`;
/** More differences than this are counted, not listed. */
const LISTED = 12;

/** Line 12 of Form 1040-NR is the total of its own Schedule A: only students from India take the standard deduction. */
const ITEMIZED = { form: "f1040nr", line: "12", schedule: "sched_a_nr" };
/** Too much paid, or too little: what the whole page is about, near its end. */
const TOTALS = ["34", "37"];

/** The key lines of the filed return, typed or read from a PDF. Saved with a button: half a return is not one.
 *  `lines`: the person is here for these alone, and nothing else is shown until they ask for it. */
export function LinesForm({ id, year, record, onRecord, reload, lines: asked, back }: HalfProps & { lines?: LineRef[] }) {
  const { t, locale } = useI18n();
  const { announce } = useApp();
  const base = baseOf(record);
  const saved = useMemo(() => draftFrom(record.filed, base), [record, base]);
  const [draft, setDraft] = useState<FiledDraft>(() => filedDrafts.get(id, DRAFT) ?? saved);
  const [restored, setRestored] = useState(() => {
    const kept = filedDrafts.get(id, DRAFT);
    return kept !== undefined && !isRead(kept);
  });
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [turn, setTurn] = useState(0);
  const main = draft.form ? formKey(draft.form) : undefined;
  const wanted = (asked ?? [])
    .flatMap(({ form: key, line }) => {
      const form = formKey(key);
      return line ? [{ form, line }] : keyLinesOf(record, form).map((k) => ({ form, line: k.line }));
    })
    .filter(({ form }) => form === main || (!isMain(form) && form in record.key_lines));
  const [only, setOnly] = useState(main !== undefined && wanted.length > 0);
  const top = useRef<HTMLDivElement>(null);
  const area = useRef<HTMLFormElement>(null);
  const after = useAfterDraw();
  const way = useWay(id, back);
  const words = useMemo(() => makeWords(t, locale, { id, year, documents: [], counts: record.count_lines }), [locale, id, year, record]);

  const changed = !sameReturn(draft, saved);
  const conflict = changed && draft.base !== base;
  useEffect(() => {
    if (changed) filedDrafts.keep(id, DRAFT, draft);
    else filedDrafts.drop(id, DRAFT);
  }, [changed, draft, id]);

  const { input, bad } = toInput(draft);
  const refused = problemsOf(error);
  const edit = (next: FiledDraft) => {
    setDraft(next);
    if (refused.length > 0) setError(undefined);
  };
  const setLine = (at: LineRef, line: LineDraft) =>
    edit({ ...draft, lines: { ...draft.lines, [at.form]: { ...draft.lines[at.form], [at.line]: line } } });
  const setLines = (form: string, names: string[], change: (line: LineDraft) => LineDraft) => {
    const rows = draft.lines[form] ?? {};
    edit({ ...draft, lines: { ...draft.lines, [form]: { ...rows, ...Object.fromEntries(names.map((name) => [name, change(rows[name] ?? EMPTY_LINE)])) } } });
  };

  const schedules = Object.keys(record.key_lines).filter((form) => !(MAIN_FORMS as string[]).includes(form));
  const isWanted = (form: string) => wanted.some((at) => at.form === form);
  const itemized = readMoney(draft.lines[ITEMIZED.form]?.[ITEMIZED.line]?.text ?? "");
  /** The schedule then stands under the line that it is the total of. */
  const under = main === ITEMIZED.form && !only && itemized && !isZero(itemized) && ITEMIZED.schedule in record.key_lines ? ITEMIZED.schedule : undefined;
  const shown = [...(main ? [main] : []), ...schedules.filter((form) => form in draft.lines || isWanted(form)),
    // A schedule from a PDF that TaxFill does not ask for when it is typed.
    ...Object.keys(draft.lines).filter((form) => !isMain(form) && !schedules.includes(form))]
    .filter((form) => form !== under && (!only || isWanted(form)));
  const place = ({ form, line }: LineRef) => t("line.place", { form: words.form(form), line: lineNumber(line) || (words.name({ form, line }) ?? line) });
  const problemOf = (at: LineRef): string | undefined => {
    const number = { line: lineNumber(at.line) || (words.name(at) ?? at.line) };
    if (tried && bad.some((b) => b.form === at.form && b.line === at.line)) return t("code.not_an_amount", number);
    const server = refused.find((p) => p.params.form === at.form && p.params.line === at.line);
    return server && t(keyOr(`code.${server.code}`, "code.not_an_amount"), number);
  };
  const wrong: { key: string; text: string; target: string }[] = [
    ...(tried && draft.form === "" ? [{ key: "form", text: t("filed.form"), target: "filed-form" }] : []),
    ...[...(tried ? bad : []), ...refused.flatMap((p) => (typeof p.params.line === "string" ? [{ form: String(p.params.form), line: p.params.line }] : []))].map(
      (at) => ({ key: lineId(at), text: place(at), target: lineId(at) }),
    ),
    ...(refused.some((p) => p.code === "unknown_filing_status") ? [{ key: "status", text: t("code.unknown_filing_status"), target: "filed-status" }] : []),
  ];
  const general = refused.filter((p) => p.params.line === undefined && p.code !== "unknown_filing_status");
  const ticks = ticksOf(draft);
  const left = wanted.filter(({ form, line }) => isEmpty(draft.lines[form]?.[line] ?? EMPTY_LINE)).length;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setTried(true);
    /** What stands in the way is said at the top, with the way to each line. */
    const show = (all = true) => {
      if (all) setOnly(false);
      after(() => top.current?.focus());
    };
    if (bad.length > 0 || draft.form === "") return void show(bad.some((at) => !wanted.some((line) => lineId(line) === lineId(at))));
    setBusy(true);
    setError(undefined);
    try {
      const next = await saveHalf(record, baseOf, base, (revision) => api.saveFiled(id, revision, input), reload);
      if (next) {
        onRecord(next);
        const fresh = draftFrom(next.filed, baseOf(next));
        // What was typed while the answer was on its way stays, and is not saved yet.
        setDraft((now) => (now === draft ? fresh : { ...now, base: fresh.base }));
        setRestored(false);
        setTried(false);
        setTurn(turn + 1);
      } else show();
    } catch (caught) {
      setError(caught);
      show();
    } finally {
      setBusy(false);
    }
  };
  const discard = () => {
    filedDrafts.drop(id, DRAFT);
    setDraft(saved);
    setRestored(false);
    setError(undefined);
    setTried(false);
    announce(t("doc.discarded"));
    after(() => document.querySelector<HTMLElement>("main h1")?.focus());
  };
  const toFirstTick = () => {
    setOnly(false);
    after(() => {
      const tick = area.current?.querySelector<HTMLElement>("[data-tick]:not(:checked)");
      tick?.scrollIntoView({ block: "center" });
      tick?.focus({ preventScroll: true });
    });
  };

  const toTotals = () => {
    setOnly(false);
    after(() => main && document.getElementById(lineId({ form: main, line: TOTALS[0]! }))?.focus());
  };
  const noTotals = !changed && !only && main !== undefined && TOTALS.every((line) => isEmpty(draft.lines[main]?.[line] ?? EMPTY_LINE));

  const remove = (form: string) => {
    const { [form]: _, ...lines } = draft.lines;
    const { [form]: __, ...boxes } = draft.boxes;
    edit({ ...draft, lines, boxes, copies: draft.copies.filter((copy) => copy !== form) });
    after(() => document.getElementById("add-schedule")?.focus());
  };

  const rows = { draft, record, words, problemOf, setLine, setLines, wanted, only };
  const statuses = record.filing_statuses[draft.form] ?? [];
  const read = isRead(draft);
  // Amounts from the fields of a filled form are what the PDF says. Those read by their place on the page need a tick each.
  const look = Object.values(draft.lines).some((rows) => Object.values(rows).some(needsLook));
  return (
    <>
      <PageHeader
        title={t(only ? "filed.asked.title" : read ? "filed.lines.title" : "filed.typed.title")}
        intro={t(only ? "filed.asked.intro" : !read ? "filed.typed.how" : look ? "filed.lines.intro" : "filed.lines.intro_fields")}
      />
      <form ref={area} onSubmit={submit} onKeyDown={onEnter} noValidate className="-mt-3 space-y-6">
        <div ref={top} tabIndex={-1} className="space-y-4 outline-none empty:hidden">
          {restored && changed && !conflict && (
            <Alert>
              <p className="font-semibold">{t("doc.unsaved")}</p>
              <p>{t("doc.restored")}</p>
            </Alert>
          )}
          {conflict && (
            <Alert tone="error" role="alert">
              <p className="font-semibold">{t("filed.conflict.title")}</p>
              <p>{t("doc.conflict.body")}</p>
              <OtherLines words={words} draft={draft} saved={saved} place={place} />
              <Button variant="outline" className="mt-3" onClick={discard}>
                {t("interview.conflict.theirs")}
              </Button>
            </Alert>
          )}
          {error !== undefined && refused.length === 0 && <ErrorNote error={error} title={t("filed.save_failed")} />}
          {(wrong.length > 0 || general.length > 0) && (
            <div role="alert" className="rounded-xl border border-danger bg-surface p-4">
              <p className="font-semibold">{t("doc.fix.title")}</p>
              {general.map((p) => (
                <p key={p.code} className="text-small">
                  {words.say("code", p)}
                </p>
              ))}
              <ul className="mt-1 list-disc pl-5">
                {wrong.map(({ key, text, target }) => (
                  <li key={key}>
                    <button
                      type="button"
                      className="min-h-9 text-left text-small text-accent underline underline-offset-4"
                      onClick={() => document.getElementById(target)?.focus()}
                    >
                      {text}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {!only && draft.notices.length > 0 && (
          <Alert>
            <p className="mb-2 font-semibold">{t("filed.notices")}</p>
            <BulletList items={draft.notices.map((note) => words.say("read", note))} />
          </Alert>
        )}

        {!only && (
          <section id="filed-form" tabIndex={-1} className="space-y-3 outline-none">
            <h2 id="filed-form-title" className="text-heading font-semibold">
              {t("filed.form")}
            </h2>
            <p className="text-small text-muted">{t("filed.form_help")}</p>
            <Choices
              labelledBy="filed-form-title"
              value={draft.form || null}
              onPick={(form) =>
                edit({ ...draft, form: form as MainForm, status: record.filing_statuses[form]?.includes(draft.status) ? draft.status : "" })
              }
              options={MAIN_FORMS.map((form) => ({ value: form, text: t(keyOr(`form.${formKey(form)}`, "form.other")) }))}
            />
          </section>
        )}

        {main && !only && (
          <>
            <section id="filed-status" tabIndex={-1} className="space-y-3 outline-none">
              <h2 id="filed-status-title" className="text-heading font-semibold">
                {t("filed.status")}
              </h2>
              <p className="text-small text-muted">{t("filed.status_help")}</p>
              <Choices
                inline
                labelledBy="filed-status-title"
                value={draft.status || null}
                onPick={(status) => edit({ ...draft, status })}
                options={statuses.map((status) => ({ value: status, text: t(keyOr(`q.filing_status.option.${status}`, "form.other")) }))}
              />
              {draft.statusBox?.status === draft.status && (
                <Checkbox
                  data-tick
                  label={t("filed.lines.confirm")}
                  aria-label={t("filed.status.confirm_label")}
                  checked={draft.statusSame}
                  onChange={(event) => edit({ ...draft, statusSame: event.target.checked })}
                />
              )}
            </section>
            <div className="space-y-1 text-small text-muted">
              <p>{t("filed.lines.whole_dollars")}</p>
              <p>{t("filed.lines.empty_rule")}</p>
              <p className="hidden sm:block">{t("filed.lines.keys")}</p>
            </div>
          </>
        )}

        {shown.map((form) => (
          <FormLines
            key={form}
            form={form}
            {...rows}
            onRemove={isMain(form) || only ? undefined : () => remove(form)}
            below={under && form === ITEMIZED.form ? { line: ITEMIZED.line, content: <FormLines form={under} {...rows} nested /> } : undefined}
          />
        ))}
        {main && !only && <AddSchedule words={words} forms={schedules.filter((form) => !(form in draft.lines) && form !== under)} onAdd={(form) => {
          edit({ ...draft, lines: { ...draft.lines, [form]: {} } });
          after(() => document.getElementById(`form-${form}`)?.focus());
        }} />}
        {only && (
          <Button variant="outline" onClick={() => setOnly(false)}>
            {t("filed.asked.all")}
          </Button>
        )}

        <SaveBar
          busy={busy}
          unsaved={changed}
          save={t("filed.save")}
          onDiscard={discard}
          turn={turn}
          saved={record.filed ? { text: t("filed.saved"), way: way(filedPath(id, "history"), "history.title") } : undefined}
          // Nothing of the PDF counts yet: the first tick comes before anything else.
          first={
            ticks.count > 0 && !ticks.begun
              ? { text: t("filed.ticks.go"), onClick: toFirstTick }
              : noTotals
                ? { text: t("filed.totals.go"), onClick: toTotals, beside: true }
                : undefined
          }
        >
          {noTotals && <p>{t("filed.totals.missing")}</p>}
          {left > 0 && <p>{t(left === 1 ? "filed.asked.left_one" : "filed.asked.left", { count: left })}</p>}
          {ticks.count > 0 && <p>{ticksText(t, ticks)}</p>}
        </SaveBar>
      </form>
    </>
  );
}

/** Enter goes down the column, as on an adding machine, and from the last field to Save. Shift goes back up. */
function onEnter(event: KeyboardEvent<HTMLFormElement>) {
  const from = event.target as HTMLElement;
  const column = from.dataset.col;
  if (event.key !== "Enter" || event.nativeEvent.isComposing || !(from instanceof HTMLInputElement)) return;
  event.preventDefault();
  if (column === undefined) return;
  const all = [...event.currentTarget.querySelectorAll<HTMLInputElement>(`[data-col="${column}"]`)];
  const next = all[all.indexOf(from) + (event.shiftKey ? -1 : 1)];
  if (next) {
    next.focus();
    if (next.type === "text") next.select();
  } else if (!event.shiftKey) event.currentTarget.querySelector<HTMLElement>("[data-save]")?.focus();
}

function OtherLines({ words, draft, saved, place }: { words: Words; draft: FiledDraft; saved: FiledDraft; place: (at: LineRef) => string }) {
  const { t } = words;
  // Amounts first: where one version has nothing at all, there is less to compare.
  const [amounts, others] = [true, false].map((has) => otherLines(draft, saved).filter(({ there }) => (there?.amount != null) === has));
  const rows = [...amounts!, ...others!];
  const status = (value: string) => (value ? t(keyOr(`q.filing_status.option.${value}`, "form.other")) : t("answer.none"));
  const said = ({ there: line, ...at }: (typeof rows)[number]) =>
    !line ? t("filed.lines.not_checked_short") : line.amount !== null ? words.amount(at, line.amount) : t(line.state === "blank" ? "results.lines.blank" : "filed.lines.unread_short");
  return (
    <div className="mt-2">
      <p>{t(saved.form === "" ? "filed.conflict.removed" : "doc.conflict.other")}</p>
      <ul className="list-disc pl-5">
        {saved.form !== "" && saved.form !== draft.form && <li>{t(keyOr(`form.${formKey(saved.form)}`, "form.other"))}</li>}
        {saved.form !== "" && saved.status !== draft.status && (
          <li>{t("answer.pair", { name: t("q.filing_status.name"), value: status(saved.status) })}</li>
        )}
        {saved.form !== "" &&
          rows.slice(0, LISTED).map((at) => (
            <li key={lineId(at)} className="break-words">
              {t("answer.pair", { name: place(at), value: said(at) })}
            </li>
          ))}
      </ul>
      {saved.form !== "" && rows.length > LISTED && <p>{t("filed.conflict.more", { count: rows.length - LISTED })}</p>}
    </div>
  );
}

function AddSchedule({ words, forms, onAdd }: { words: Words; forms: string[]; onAdd: (form: string) => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  if (forms.length === 0) return null;
  return (
    <div className="space-y-1">
      <Disclosure id="add-schedule" summary={t("filed.schedules.add")} open={open} onToggle={() => setOpen(!open)}>
        <p className="mb-2 max-w-[38rem] text-small text-muted">{t("filed.schedules.why")}</p>
        <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
          {forms.map((form) => (
            <li key={form}>
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  onAdd(form);
                }}
                className="flex min-h-12 w-full items-center gap-2.5 px-4 py-2 text-left text-small -outline-offset-2 hover:bg-sunken"
              >
                <Plus aria-hidden="true" className="size-4 shrink-0 text-accent" />
                {words.formTitle(form)}
              </button>
            </li>
          ))}
        </ul>
      </Disclosure>
    </div>
  );
}

function FormLines({
  form,
  draft,
  record,
  words,
  problemOf,
  setLine,
  setLines,
  wanted,
  only,
  onRemove,
  below,
  nested = false,
}: {
  form: string;
  draft: FiledDraft;
  record: FiledRecord;
  words: Words;
  problemOf: (at: LineRef) => string | undefined;
  setLine: (at: LineRef, line: LineDraft) => void;
  setLines: (form: string, names: string[], change: (line: LineDraft) => LineDraft) => void;
  /** The lines the person was sent here for, and whether nothing else is shown. */
  wanted: LineRef[];
  only: boolean;
  onRemove?: () => void;
  /** What belongs right under one of the lines. */
  below?: { line: string; content: ReactNode };
  /** Schedule A of Form 1040-NR, under line 12. */
  nested?: boolean;
}) {
  const { t } = useI18n();
  const after = useAfterDraw();
  const [marked, setMarked] = useState(0);
  const said = useRef<HTMLParagraphElement>(null);
  const [all, setAll] = useState(false);
  const [blanks, setBlanks] = useState(false);
  const keys = keyLinesOf(record, form);
  const labels = new Map(keys.map((key) => [key.line, key.label]));
  const rows = draft.lines[form] ?? {};
  const line = (name: string) => rows[name] ?? EMPTY_LINE;
  const asked = wanted.flatMap((at) => (at.form === form ? [at.line] : []));
  const names = inOrder([...new Set([...keys.map((key) => key.line), ...Object.keys(rows), ...asked])]);
  // By what was read, not by what is typed: a line must not move while someone is typing in it.
  const readBlank = only ? [] : names.filter((name) => rows[name]?.read?.confirm && rows[name].read.state === "blank");
  const others = names.filter((name) => !readBlank.includes(name));
  const visible = others.filter((name) =>
    only ? asked.includes(name) : all || name in rows || asked.includes(name) || keys.some((key) => key.line === name && key.first),
  );
  const hidden = others.length - visible.length;
  const empty = visible.filter((name) => isEmpty(line(name)));
  const open = readBlank.filter((name) => waits(line(name)));
  const blanksOpen = blanks || readBlank.some((name) => problemOf({ form, line: name }) !== undefined);
  const row = (name: string) => (
    <LineRow
      at={{ form, line: name }}
      line={line(name)}
      wanted={asked.includes(name)}
      name={words.name({ form, line: name }) ?? labels.get(name) ?? t("line.unnamed", { line: name, form: words.form(form) })}
      printed={labels.get(name)}
      count={record.count_lines[form]?.includes(name)}
      problem={problemOf({ form, line: name })}
      onChange={(next) => setLine({ form, line: name }, next)}
    />
  );
  const Heading = nested ? "h3" : "h2";
  return (
    <section aria-labelledby={`form-${form}`} className={cn("space-y-3", nested && "border-l-4 border-accent bg-accent-soft px-3 py-4 sm:px-4")}>
      <div className="flex flex-wrap items-center justify-between gap-x-4">
        <Heading id={`form-${form}`} tabIndex={-1} className={cn("font-semibold outline-none", !nested && "text-heading")}>
          {words.formTitle(form)}
        </Heading>
        {onRemove && (
          <Button variant="danger-ghost" className="-mx-3 px-3" aria-label={t("row.remove_label", { title: words.form(form) })} onClick={onRemove}>
            {t("row.remove")}
          </Button>
        )}
      </div>
      {nested && (
        <div className="space-y-1 text-small">
          {empty.length > 0 && <p>{t(empty.length === 1 ? "filed.itemized_one" : "filed.itemized", { count: empty.length })}</p>}
          <p className="text-muted">{t("filed.itemized_none")}</p>
        </div>
      )}
      <div className="divide-y divide-line rounded-2xl border border-line bg-surface">
        {visible.map((name) => (
          <Fragment key={name}>
            {row(name)}
            {below?.line === name && below.content}
          </Fragment>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        {empty.length > 0 ? (
          <Button
            variant="outline"
            onClick={() => {
              setLines(form, empty, (before) => ({ ...before, text: "", blank: true }));
              setMarked(empty.length);
              // The button is gone then, and the focus with it.
              after(() => said.current?.focus());
            }}
          >
            {t("filed.lines.rest_blank")}
          </Button>
        ) : (
          marked > 0 && (
            <p ref={said} tabIndex={-1} className="flex min-h-11 items-center text-small outline-none">
              {t("filed.lines.marked_blank", { count: marked })}
            </p>
          )
        )}
        {!only && (hidden > 0 || all) && keys.some((key) => !key.first) && (
          <Button variant="ghost" aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? t("filed.lines.fewer") : t("filed.lines.more", { count: hidden })}
          </Button>
        )}
      </div>
      {readBlank.length > 0 && (
        <div className="rounded-2xl border border-line bg-surface px-4 py-3 sm:px-5">
          <p className="font-medium">{t("filed.lines.read_blank", { count: readBlank.length })}</p>
          <p className="text-small text-muted">{t("filed.lines.read_blank_help", { lines: words.join(readBlank.map((name) => lineNumber(name) || (words.name({ form, line: name }) ?? name))) })}</p>
          <Disclosure
            id={`blank-${form}`}
            summary={t(blanksOpen ? "filed.lines.read_blank_hide" : "filed.lines.read_blank_show")}
            open={blanksOpen}
            onToggle={() => setBlanks(!blanksOpen)}
          >
            <div className="-mx-4 divide-y divide-line border-y border-line sm:-mx-5">
              {readBlank.map((name) => (
                <Fragment key={name}>{row(name)}</Fragment>
              ))}
            </div>
          </Disclosure>
          <Checkbox
            data-tick
            label={t("filed.lines.all_blank")}
            checked={open.length === 0}
            onChange={(event) => setLines(form, readBlank.filter((name) => needsLook(line(name))), (before) => ({ ...before, same: event.target.checked }))}
          />
        </div>
      )}
    </section>
  );
}

function LineRow({
  at,
  line,
  name,
  printed,
  count,
  wanted,
  problem,
  onChange,
}: {
  at: LineRef;
  line: LineDraft;
  name: string;
  /** The person was sent here for it. */
  wanted: boolean;
  /** What the form itself says, in English. */
  printed?: string;
  /** A number of children, not dollars. */
  count?: boolean;
  problem?: string;
  onChange: (line: LineDraft) => void;
}) {
  const { t } = useI18n();
  const id = lineId(at);
  const number = lineNumber(at.line);
  const unread = isUnread(line);
  const look = needsLook(line);
  const said = { line: number || name };
  const [left, setLeft] = useState(false);
  const wrong = problem ?? (left && isBad(line) ? t("doc.bad_money") : undefined);
  return (
    <div className="grid gap-x-4 gap-y-1 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_11rem_11.5rem] sm:px-5">
      <label htmlFor={id} className="flex min-w-0 gap-3 text-small sm:pt-1.5">
        <span className="w-12 shrink-0 font-semibold tabular-nums">
          {number && <span className="sr-only">{t("line.name", { line: number })} </span>}
          <span aria-hidden="true">{number}</span>
        </span>
        <span className="min-w-0">
          <span className="block">{name}</span>
          {printed && printed !== name && (
            <span lang="en" className="block text-fine text-muted">
              {printed}
            </span>
          )}
          {wanted && isEmpty(line) && <Badge className="mt-1">{t("filed.asked.mark")}</Badge>}
        </span>
      </label>
      <div>
        <MoneyInput
          id={id}
          data-col="amount"
          count={count}
          value={line.text}
          placeholder={t(line.blank ? "results.lines.blank" : unread ? "filed.lines.unread_short" : "filed.lines.not_checked_short")}
          onValue={(text) => onChange({ ...line, text, blank: text.trim() === "" && line.blank })}
          onFocus={() => setLeft(false)}
          onBlur={() => setLeft(true)}
          aria-invalid={wrong ? true : undefined}
          aria-describedby={[wrong && `${id}-problem`, unread && `${id}-unread`].filter(Boolean).join(" ") || undefined}
        />
      </div>
      {look ? (
        <Checkbox
          data-col="check"
          data-tick
          label={t("filed.lines.confirm")}
          aria-label={t("filed.lines.confirm_label", said)}
          checked={line.same}
          onChange={(event) => onChange({ ...line, same: event.target.checked })}
        />
      ) : (
        <Checkbox
          data-col="check"
          label={t("filed.lines.blank")}
          aria-label={t("filed.lines.blank_label", said)}
          checked={line.blank}
          onChange={(event) => onChange({ ...line, blank: event.target.checked, text: event.target.checked ? "" : line.text })}
        />
      )}
      {(wrong || unread) && (
        <div className="sm:col-span-2 sm:col-start-2">
          <Problem id={`${id}-problem`}>{wrong}</Problem>
          {unread && (
            <p id={`${id}-unread`} className="flex gap-1.5 text-small">
              <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-accent" />
              {t("filed.lines.unread")}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
