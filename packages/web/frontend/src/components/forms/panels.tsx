import { useEffect, useId, useRef, useState } from "react";
import { ErrorNote, Sources, useAfterDraw } from "@/components/common";
import { GoLink, LINK } from "@/components/checkup/parts";
import { handText } from "@/components/export/hand";
import { detailName } from "@/components/export/details";
import { Button } from "@/components/ui/button";
import { keyOr } from "@/i18n";
import { isFiling, type Blank, type Cell, type CheckState, type Statement } from "@/lib/forms";
import { exportPath, Link } from "@/lib/router";
import { cn } from "@/lib/utils";
import { Changed, Failed, Notes, Origin, Part } from "./explain";
import type { Facts } from "./facts";
import { addressOf } from "./order";
import { StateMark } from "./state";

/** All words and ticks of a sheet, each with what it says and where it comes from. */
export function WordsPanel({ f, sheet, cells, state, chosen }: { f: Facts; sheet: string; cells: Cell[]; state: CheckState; chosen?: string }) {
  const { t } = f;
  const here = useRef<HTMLLIElement>(null);
  useEffect(() => here.current?.scrollIntoView?.({ block: "nearest" }), [chosen]);
  return (
    <div className="space-y-6">
      <Failed f={f} sheet={sheet} cells={cells} />
      <p>{t("forms.words.body")}</p>
      <ul className="divide-y divide-line border-y border-line">
        {cells.map((cell) => (
          <li key={cell.line} ref={cell.line === chosen ? here : undefined} data-line={cell.line} className={cn("space-y-1 py-3", cell.line === chosen && "-mx-3 rounded-lg bg-accent-soft px-3")}>
            <div className="flex flex-wrap items-start justify-between gap-x-4">
              <h2 className="min-w-0 font-medium">{f.called(sheet, cell.line)}</h2>
              {/* The heading says it for all of them. */}
              {cell.state !== state && <StateMark state={cell.state} className="mt-1" />}
            </div>
            {/* What a tick says is its name. */}
            {cell.kind !== "box" && (
              <p lang="en" className="wrap-anywhere">
                {f.show(cell.kind, cell.value)}
              </p>
            )}
            <Changed f={f} kind={cell.kind} now={cell.value} item={cell} />
            <div className="text-small text-muted">
              <Origin f={f} sheet={sheet} cell={cell} />
            </div>
          </li>
        ))}
      </ul>
      <Notes f={f} sheet={sheet} cells={cells} />
      <Sources citations={[...new Map(cells.flatMap(({ source }) => source.citations).map((c) => [c.url + c.title, c])).values()]} />
    </div>
  );
}

/** Why a page of ours is there, and what to do with it. The page itself stands beside it, as a form does. */
export function StatementPanel({ f, pages }: { f: Facts; pages: Statement[] }) {
  const { t } = f;
  const filing = isFiling(f.view.goal);
  const why = keyOr(`forms.statement.${pages[0]?.code}`, "forms.statement.body");
  return (
    <div className="space-y-4">
      {pages.map((page) => (
        <Changed key={page.title} f={f} item={page} />
      ))}
      {why !== "forms.statement.body" && <p>{t(why, { year: f.year })}</p>}
      <p>{t("forms.statement.body")}</p>
      {filing && pages.some(({ text }) => text.some((line) => line.includes("____"))) && <p>{t("forms.statement.lines")}</p>}
      {filing && pages.some(({ signed }) => signed) && <p>{t("forms.statement.signed")}</p>}
      <Sources citations={pages.flatMap(({ citations }) => citations).filter((one, i, all) => all.findIndex(({ url, title }) => url === one.url && title === one.title) === i)} />
    </div>
  );
}
/** Pages of our own, in English as they are printed. */
export function StatementPages({ pages }: { pages: Statement[] }) {
  return (
    <div className="space-y-4">
      {pages.map((page) => (
        <article key={page.title} lang="en" aria-label={page.title} className="space-y-2 rounded-lg border border-line bg-surface p-4 text-small xl:p-8">
          <h2 className="font-semibold">{page.title}</h2>
          {page.text.map((line, i) => (
            <p key={i} className="whitespace-pre-line wrap-anywhere">
              {line.replace(/_{12,}/g, "____________")}
            </p>
          ))}
        </article>
      ))}
    </div>
  );
}

/** What an empty place is called: a detail, a question, or its line. */
export function blankName(f: Facts, sheet: string, { why, what, line }: Blank): string {
  if (why === "personal") return f.t(detailName(what));
  if (why === "question") return f.ask(what).name;
  return f.called(sheet, line);
}
const handOf = (f: Facts, sheet: string, { what, line }: Blank) =>
  f.view.by_hand.find(({ code, at }) => code === what && at.some((place) => place.sheet === sheet && place.line === line)) ?? f.view.by_hand.find(({ code }) => code === what);

export function BlankPanel({ f, sheet, blank, onGo }: { f: Facts; sheet: string; blank: Blank; onGo: () => void }) {
  const { t } = f;
  const estimate = f.view.goal === "estimate";
  if (blank.why !== "question" && !isFiling(f.view.goal) && !(estimate && blank.why === "by_hand")) return <p>{t("forms.blank.not_filed")}</p>;
  if (blank.why === "personal")
    return (
      <div className="space-y-3">
        <p>{t("forms.blank.personal")}</p>
        <GoLink go={{ to: exportPath(f.id, f.goal), text: t("forms.export") }} />
      </div>
    );
  if (blank.why === "question") {
    const fact = f.fact({ question: blank.what });
    return (
      <div className="space-y-3" onClick={(event) => (event.target as HTMLElement).closest("a") && onGo()}>
        <p>{t("forms.blank.question")}</p>
        {fact.to && <GoLink go={{ to: fact.to, text: t("questions.place.named", { question: fact.name }) }} />}
      </div>
    );
  }
  const entry = handOf(f, sheet, blank);
  return (
    <div className="space-y-3">
      <p>{t(estimate ? "forms.blank.by_hand.estimate" : "forms.blank.by_hand")}</p>
      {entry && <p>{handText(f.words, entry)}</p>}
    </div>
  );
}

/** Part II of Form 1040-X in the person's own words. */
export function PartTwo({ f, onSave }: { f: Facts; onSave: (text: string | null) => Promise<unknown> }) {
  const { t } = f;
  const now = f.view.explanation;
  const [draft, setDraft] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [saved, setSaved] = useState(false);
  const id = useId();
  const field = useRef<HTMLTextAreaElement>(null);
  const edit = useRef<HTMLButtonElement>(null);
  const after = useAfterDraw();
  if (!now) return null;
  const send = async (text: string | null) => {
    if (busy) return;
    setBusy(true);
    setError(undefined);
    const refused = await onSave(text);
    setBusy(false);
    if (refused !== undefined) return setError(refused);
    setDraft(undefined);
    setSaved(true);
    after(() => edit.current?.focus());
  };
  return (
    <Part title={t("forms.part2.title")}>
      {draft === undefined ? (
        <>
          <p lang="en" className="whitespace-pre-line rounded-xl border border-line bg-surface p-4 text-small wrap-anywhere">
            {now.text}
          </p>
          {now.own && <p className="text-small text-muted">{t("forms.part2.own")}</p>}
          <p role="status" className="text-small text-muted empty:hidden">
            {saved && t("forms.part2.saved")}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              ref={edit}
              variant="outline"
              onClick={() => {
                setDraft(now.text);
                setSaved(false);
                after(() => field.current?.focus());
              }}
            >
              {t("forms.part2.edit")}
            </Button>
            {now.own && (
              <Button variant="ghost" disabled={busy} onClick={() => void send(null)}>
                {t("forms.part2.draft")}
              </Button>
            )}
          </div>
        </>
      ) : (
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void send(draft.trim() === "" ? null : draft);
          }}
        >
          <label htmlFor={id} className="block text-small">
            {t("forms.part2.hint")}
          </label>
          <textarea
            id={id}
            ref={field}
            lang="en"
            rows={12}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            className="w-full rounded-lg border border-field bg-surface px-3 py-2 text-small"
          />
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={busy}>
              {t(busy ? "forms.saving" : "forms.part2.save")}
            </Button>
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => {
                setDraft(undefined);
                setError(undefined);
                after(() => edit.current?.focus());
              }}
            >
              {t("common.cancel")}
            </Button>
          </div>
        </form>
      )}
      {error !== undefined && <ErrorNote error={error} />}
    </Part>
  );
}

const ROW = "flex min-h-11 items-center justify-between gap-4 py-2 underline-offset-4 hover:underline";

/** Every place of a sheet, in the order of the paper: what is to be looked at, what follows, and what stays empty. */
export function SheetList({ f, sheet }: { f: Facts; sheet: string }) {
  const { t, view } = f;
  const cells = [...(view.cells[sheet] ?? [])];
  const look = cells.filter(({ state }) => state !== "follows" && state !== "waits");
  const sums = cells.filter(({ state }) => state === "follows" || state === "waits");
  const blanks = view.blanks[sheet] ?? [];
  const row = (cell: Cell) => (
    <li key={cell.line}>
      <Link to={f.path(addressOf(sheet, cell.line))} className={ROW}>
        <span className="min-w-0">
          <span className="block text-fine text-muted">{f.at(sheet, cell.line)}</span>
          {f.called(sheet, cell.line)}
          <StateMark state={cell.state} className="mt-0.5 flex" />
        </span>
        <span lang={cell.kind === "text" ? "en" : undefined} className={cn("max-w-[45%] shrink-0 text-right tabular-nums", cell.kind === "amount" ? "font-semibold" : "text-small line-clamp-2 wrap-anywhere")}>
          {f.show(cell.kind, cell.value)}
        </span>
      </Link>
    </li>
  );
  const others = blanks.filter(({ why }) => why !== "personal");
  const filing = isFiling(view.goal);
  const byHand = filing ? "forms.by_hand" : view.goal === "estimate" ? "forms.by_hand.estimate" : "forms.blank";
  return (
    <div className="space-y-6">
      {look.length > 0 && (
        <Part title={t("forms.lines.items")}>
          <ul className="divide-y divide-line border-y border-line">{look.map(row)}</ul>
        </Part>
      )}
      {sums.length > 0 && (
        <details>
          <summary className="min-h-11 content-center font-semibold">{t("forms.lines.sums", { count: sums.length })}</summary>
          <ul className="divide-y divide-line border-y border-line">{sums.map(row)}</ul>
        </details>
      )}
      {blanks.length > 0 && (
        <Part title={t("forms.lines.blank")}>
          {others.length > 0 && (
            <ul>
              {others.map((blank) => (
                <li key={blank.line}>
                  <Link to={f.path(addressOf(sheet, blank.line))} className={LINK}>
                    {blankName(f, sheet, blank)}
                  </Link>
                  <p className="text-fine text-muted">{t(blank.why === "question" ? "forms.open_question" : byHand)}</p>
                </li>
              ))}
            </ul>
          )}
          {others.length < blanks.length && <p className="text-small text-muted">{t(filing ? "forms.lines.personal" : "forms.lines.not_filed")}</p>}
        </Part>
      )}
    </div>
  );
}
