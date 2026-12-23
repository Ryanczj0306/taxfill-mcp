import { CircleAlert, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useApp } from "@/app-context";
import { Disclosure } from "@/components/checkup/parts";
import type { LineRef } from "@/components/checkup/types";
import { makeWords, type Words } from "@/components/checkup/words";
import { BulletList, ErrorNote, NextPart, PageHeader } from "@/components/common";
import { problemsOf } from "@/components/documents/document-form";
import { Checkbox, Choices, MoneyInput, Problem } from "@/components/fields";
import { CLEAR, SaveBar } from "@/components/filed/save-bar";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { keyOr, useI18n } from "@/i18n";
import { formKey } from "@/i18n/lines";
import { api, type FiledRecord, type MainForm } from "@/lib/api";
import {
  baseOf, DRAFT, draftFrom, EMPTY_LINE, filedDrafts, inOrder, isBad, isEmpty, isMain, isRead, isUnread, keyLinesOf, lineNumber,
  MAIN_FORMS, needsLook, otherLines, sameReturn, saveHalf, statusWaits, toInput, waiting, waits, type FiledDraft, type LineDraft,
} from "@/lib/filed";
import { printMoney, readMoney } from "@/lib/money";
import { filedPath } from "@/lib/router";
import { cn } from "@/lib/utils";

export type HalfProps = {
  id: string;
  year: number;
  record: FiledRecord;
  onRecord: (record: FiledRecord) => void;
  reload: () => Promise<FiledRecord>;
};
const lineId = ({ form, line }: LineRef) => `line-${form}-${line}`;
/** More differences than this are counted, not listed. */
const LISTED = 12;

/** The key lines of the filed return, typed or read from a PDF. Saved with a button: half a return is not one. */
export function LinesForm({ id, year, record, onRecord, reload }: HalfProps) {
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
  const [done, setDone] = useState(false);
  const top = useRef<HTMLDivElement>(null);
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
    setDone(false);
    if (refused.length > 0) setError(undefined);
  };
  const setLine = (at: LineRef, line: LineDraft) =>
    edit({ ...draft, lines: { ...draft.lines, [at.form]: { ...draft.lines[at.form], [at.line]: line } } });
  const setLines = (form: string, names: string[], change: (line: LineDraft) => LineDraft) => {
    const rows = draft.lines[form] ?? {};
    edit({ ...draft, lines: { ...draft.lines, [form]: { ...rows, ...Object.fromEntries(names.map((name) => [name, change(rows[name] ?? EMPTY_LINE)])) } } });
  };

  const main = draft.form ? formKey(draft.form) : undefined;
  const schedules = Object.keys(record.key_lines).filter((form) => !(MAIN_FORMS as string[]).includes(form));
  const shown = [...(main ? [main] : []), ...schedules.filter((form) => form in draft.lines),
    // A schedule from a PDF that TaxFill does not ask for when it is typed.
    ...Object.keys(draft.lines).filter((form) => !isMain(form) && !schedules.includes(form))];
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
  const open = waiting(draft).length + (statusWaits(draft) ? 1 : 0);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setTried(true);
    const show = () => setTimeout(() => top.current?.focus());
    if (bad.length > 0 || draft.form === "") return void show();
    setBusy(true);
    setError(undefined);
    try {
      const next = await saveHalf(record, baseOf, base, (revision) => api.saveFiled(id, revision, input), reload);
      if (next) {
        onRecord(next);
        setDraft(draftFrom(next.filed, baseOf(next)));
        filedDrafts.drop(id, DRAFT);
        setRestored(false);
        setTried(false);
        setDone(true);
        announce(t("filed.saved"));
      }
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
      show();
    }
  };
  const discard = () => {
    filedDrafts.drop(id, DRAFT);
    setDraft(saved);
    setRestored(false);
    setError(undefined);
    setTried(false);
    announce(t("doc.discarded"));
    setTimeout(() => document.querySelector<HTMLElement>("main h1")?.focus());
  };

  const statuses = record.filing_statuses[draft.form] ?? [];
  const read = isRead(draft);
  // Amounts from the fields of a filled form are what the PDF says. Those read by their place on the page need a tick each.
  const ticks = Object.values(draft.lines).some((rows) => Object.values(rows).some(needsLook));
  return (
    <>
      <PageHeader
        title={t(read ? "filed.lines.title" : "filed.typed.title")}
        intro={t(!read ? "filed.typed.how" : ticks ? "filed.lines.intro" : "filed.lines.intro_fields")}
      />
      <form onSubmit={submit} onKeyDown={onEnter} noValidate className="-mt-3 space-y-6">
        <div ref={top} tabIndex={-1} className="space-y-4 outline-none empty:hidden">
          {done && !changed && (
            <Alert>
              <p className="font-semibold">{t("filed.saved")}</p>
              {open > 0 && <p>{t(open === 1 ? "filed.lines.open_one" : "filed.lines.open", { count: open })}</p>}
              <NextPart to={filedPath(id, "history")} part="history.title" />
            </Alert>
          )}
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

        {draft.notices.length > 0 && (
          <Alert>
            <p className="mb-2 font-semibold">{t("filed.notices")}</p>
            <BulletList items={draft.notices.map((note) => words.say("read", note))} />
          </Alert>
        )}

        <section id="filed-form" tabIndex={-1} className={cn("space-y-3 outline-none", CLEAR)}>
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

        {main && (
          <>
            <section id="filed-status" tabIndex={-1} className={cn("space-y-3 outline-none", CLEAR)}>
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
            draft={draft}
            record={record}
            words={words}
            problemOf={problemOf}
            setLine={setLine}
            setLines={setLines}
            onRemove={
              isMain(form)
                ? undefined
                : () => {
                    const { [form]: _, ...lines } = draft.lines;
                    const { [form]: __, ...boxes } = draft.boxes;
                    edit({ ...draft, lines, boxes, copies: draft.copies.filter((copy) => copy !== form) });
                    setTimeout(() => document.getElementById("add-schedule")?.focus());
                  }
            }
          />
        ))}
        {main && <AddSchedule words={words} forms={schedules.filter((form) => !(form in draft.lines))} onAdd={(form) => {
          edit({ ...draft, lines: { ...draft.lines, [form]: {} } });
          setTimeout(() => document.getElementById(`form-${form}`)?.focus());
        }} />}

        <SaveBar busy={busy} unsaved={changed} save={t("filed.save")} onDiscard={discard}>
          {open > 0 && <p className="text-muted">{t(open === 1 ? "filed.lines.open_one" : "filed.lines.open", { count: open })}</p>}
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
  onRemove,
}: {
  form: string;
  draft: FiledDraft;
  record: FiledRecord;
  words: Words;
  problemOf: (at: LineRef) => string | undefined;
  setLine: (at: LineRef, line: LineDraft) => void;
  setLines: (form: string, names: string[], change: (line: LineDraft) => LineDraft) => void;
  onRemove?: () => void;
}) {
  const { t } = useI18n();
  const { announce } = useApp();
  const [all, setAll] = useState(false);
  const [blanks, setBlanks] = useState(false);
  const keys = keyLinesOf(record, form);
  const labels = new Map(keys.map((key) => [key.line, key.label]));
  const rows = draft.lines[form] ?? {};
  const line = (name: string) => rows[name] ?? EMPTY_LINE;
  const names = inOrder([...new Set([...keys.map((key) => key.line), ...Object.keys(rows)])]);
  // By what was read, not by what is typed: a line must not move while someone is typing in it.
  const readBlank = names.filter((name) => rows[name]?.read?.confirm && rows[name].read.state === "blank");
  const others = names.filter((name) => !readBlank.includes(name));
  const visible = others.filter((name) => all || name in rows || keys.some((key) => key.line === name && key.first));
  const hidden = others.length - visible.length;
  const empty = visible.filter((name) => isEmpty(line(name)));
  const open = readBlank.filter((name) => waits(line(name)));
  const blanksOpen = blanks || readBlank.some((name) => problemOf({ form, line: name }) !== undefined);
  const row = (name: string) => (
    <LineRow
      key={name}
      at={{ form, line: name }}
      line={line(name)}
      name={words.name({ form, line: name }) ?? labels.get(name) ?? t("line.unnamed", { line: name, form: words.form(form) })}
      printed={labels.get(name)}
      count={record.count_lines[form]?.includes(name)}
      problem={problemOf({ form, line: name })}
      onChange={(next) => setLine({ form, line: name }, next)}
    />
  );
  return (
    <section aria-labelledby={`form-${form}`} className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4">
        <h2 id={`form-${form}`} tabIndex={-1} className={cn("text-heading font-semibold outline-none", CLEAR)}>
          {words.formTitle(form)}
        </h2>
        {onRemove && (
          <Button variant="danger-ghost" className="-mx-3 px-3" aria-label={t("row.remove_label", { title: words.form(form) })} onClick={onRemove}>
            {t("row.remove")}
          </Button>
        )}
      </div>
      <div className="divide-y divide-line rounded-2xl border border-line bg-surface">{visible.map(row)}</div>
      <div className="flex flex-wrap gap-2">
        {empty.length > 0 && (
          <Button
            variant="outline"
            onClick={() => {
              setLines(form, empty, (before) => ({ ...before, text: "", blank: true }));
              announce(t("filed.lines.marked_blank", { count: empty.length }));
            }}
          >
            {t("filed.lines.rest_blank")}
          </Button>
        )}
        {(hidden > 0 || all) && keys.some((key) => !key.first) && (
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
            <div className="-mx-4 divide-y divide-line border-y border-line sm:-mx-5">{readBlank.map(row)}</div>
          </Disclosure>
          <Checkbox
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
  problem,
  onChange,
}: {
  at: LineRef;
  line: LineDraft;
  name: string;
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
          onBlur={() => {
            setLeft(true);
            const amount = readMoney(line.text);
            if (amount && printMoney(amount) !== line.text) onChange({ ...line, text: printMoney(amount) });
          }}
          aria-invalid={wrong ? true : undefined}
          aria-describedby={[wrong && `${id}-problem`, unread && `${id}-unread`].filter(Boolean).join(" ") || undefined}
          className={CLEAR}
        />
      </div>
      {look ? (
        <Checkbox
          data-col="check"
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
