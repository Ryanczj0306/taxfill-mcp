import { useId, useRef, useState } from "react";
import { ErrorNote, Sources, useAfterDraw } from "@/components/common";
import { GoLink, LINK } from "@/components/checkup/parts";
import { handText } from "@/components/export/hand";
import { Button } from "@/components/ui/button";
import { keyOr } from "@/i18n";
import { penLine, penName } from "@/i18n/lines";
import { isFiling, STATEMENT_LINE, type Blank, type Cell, type CheckState, type Statement } from "@/lib/forms";
import { exportPath, Link } from "@/lib/router";
import { cn } from "@/lib/utils";
import { Changed, Failed, Notes, OnPage, Origin, Part } from "./explain";
import type { Facts } from "./facts";
import { addressOf, cellAt, PART_II } from "./order";
import { readingOf } from "./reading";
import { StateMark } from "./state";

/** Why one word or tick stands there. */
export function WordReasons({ f, sheet, cell }: { f: Facts; sheet: string; cell: Cell }) {
  const about = f.about(sheet, cell);
  return (
    <>
      <OnPage f={f} cell={cell} />
      <Changed f={f} kind={cell.kind} now={cell.value} item={cell} />
      <div className="text-small text-muted">
        {about && <p>{about}</p>}
        <Origin f={f} sheet={sheet} cell={cell} />
      </div>
    </>
  );
}

/** All words and ticks of a sheet, page by page, each with what it says and where it comes from. A name shows its place.
 *  `above`: the one that the head of the page already shows. */
export function WordsPanel({ f, sheet, cells, state, chosen, above }: { f: Facts; sheet: string; cells: Cell[]; state: CheckState; chosen?: string; above?: string }) {
  const { t } = f;
  const listed = cells.filter(({ line }) => line !== above);
  const pages = [...new Set(listed.map(({ page }) => page))];
  const row = (cell: Cell) => (
      <li key={cell.line} data-line={cell.line} aria-current={cell.line === chosen || undefined} className={cn("scroll-my-4 space-y-1 py-3", cell.line === chosen && "rounded-lg bg-accent-soft px-3")}>
        <div className="flex flex-wrap items-start justify-between gap-x-4">
          <h3 className="min-w-0 font-medium">
            <Link to={f.path(addressOf(sheet, cell.line))} className="underline decoration-line underline-offset-4 hover:decoration-current">
              {f.called(sheet, cell.line)}
            </Link>
          </h3>
          {/* The heading says it for all of them. */}
          {cell.state !== state && <StateMark state={cell.state} className="mt-1" />}
        </div>
        {/* What a tick says is its name. */}
        {cell.kind !== "box" && (
          <p lang="en" className="wrap-anywhere">
            {f.show(cell.kind, cell.value)}
          </p>
        )}
        <WordReasons f={f} sheet={sheet} cell={cell} />
      </li>
  );
  return (
    <div className="space-y-6">
      <Failed f={f} sheet={sheet} cells={cells} />
      <p>{t("forms.words.body")}</p>
      {pages.map((page) => (
        <section key={page}>
          <h2 className={pages.length > 1 ? "mb-1 font-semibold" : "sr-only"}>{page === null ? f.title(sheet) : t("forms.page.alone", { page: f.pageNo(sheet, page) })}</h2>
          <ul className="divide-y divide-line border-y border-line">{listed.filter((cell) => cell.page === page).map(row)}</ul>
        </section>
      ))}
      <Notes f={f} sheet={sheet} lines={cells.map(({ line }) => line)} />
      <Sources citations={[...new Map(cells.flatMap(({ source }) => source.citations).map((c) => [c.url + c.title, c])).values()]} />
    </div>
  );
}

/** Why a page of ours is there, and what to do with it. The page itself stands beside it, as a form does. */
export function StatementPanel({ f, pages }: { f: Facts; pages: Statement[] }) {
  const { t } = f;
  const filing = isFiling(f.view.goal);
  const whose = [...new Set(pages.filter(({ signed }) => signed).flatMap(({ people }) => people))];
  const why = keyOr(`forms.statement.${pages[0]?.code}${pages.length > 1 || pages[0]?.people.includes("spouse") ? ".each" : ""}`, keyOr(`forms.statement.${pages[0]?.code}`, "forms.statement.body"));
  return (
    <div className="space-y-4">
      {pages.map((page) => (
        <Changed key={page.title + page.people.join()} f={f} item={page} />
      ))}
      {why !== "forms.statement.body" && <p>{t(why, { year: f.year })}</p>}
      <p>{t("forms.statement.body")}</p>
      <Notes f={f} sheet={pages[0]?.code ?? ""} lines={[STATEMENT_LINE]} />
      {filing && pages.some(({ text }) => text.some((line) => line.includes("____"))) && <p>{t("forms.statement.lines")}</p>}
      {filing && whose.length > 0 && (
        <p>{t(whose.length > 1 ? (pages.length > 1 ? "forms.statement.signed_each" : "forms.statement.signed_both") : whose[0] === "spouse" ? "forms.statement.signed_spouse" : "forms.statement.signed")}</p>
      )}
      <Sources citations={pages.flatMap(({ citations }) => citations).filter((one, i, all) => all.findIndex(({ url, title }) => url === one.url && title === one.title) === i)} />
    </div>
  );
}
/** English of the paper, line by line, with what it says below where the page is in another language. */
function OnPaper({ f, lines }: { f: Facts; lines: string[] }) {
  const said = f.locale === "en" ? [] : lines.map((text) => text.split("\n").map((one) => readingOf(f, one)));
  return (
    <>
      {said.some((all) => all.some(Boolean)) && <p className="text-muted">{f.t("forms.reading")}</p>}
      {lines.map((text, i) => (
        <div key={i}>
          {text.split("\n").map((one, n) => (
            <div key={n}>
              <p lang="en" className="whitespace-pre-line wrap-anywhere">
                {one.replace(/_{12,}/g, "____________")}
              </p>
              {said[i]?.[n] && <p className="mb-1 text-muted">{said[i][n]}</p>}
            </div>
          ))}
        </div>
      ))}
    </>
  );
}

/** Pages of our own, in English as they are printed. */
export function StatementPages({ f, pages }: { f: Facts; pages: Statement[] }) {
  return (
    <div className="space-y-4">
      {pages.map((page) => (
        // Its title is no heading: that of the page can come after it.
        <article key={page.title + page.people.join()} aria-label={page.title} className="space-y-2 rounded-lg border border-line bg-surface p-4 text-small xl:p-8">
          <p lang="en" className="font-semibold">{page.title}</p>
          <OnPaper f={f} lines={page.text} />
        </article>
      ))}
    </div>
  );
}

/** What an empty place is called: a detail, a question, or its line. */
export function blankName(f: Facts, sheet: string, { why, what, line }: Blank): string {
  if (why === "personal") return f.detail(what);
  if (why === "question") return f.ask(what).name;
  return penName(f.t, f.view.sheets.find(({ key }) => key === sheet)?.form ?? sheet, line, f.view.year) ?? f.called(sheet, line);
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

/** Part II of Form 1040-X in the person's own words. `draft`: what is being typed and not saved yet. */
export function PartTwo({ f, draft, setDraft, onSave }: { f: Facts; draft?: string; setDraft: (text?: string) => void; onSave: (text: string | null) => Promise<unknown> }) {
  const { t } = f;
  const now = f.view.explanation;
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
          <div className="space-y-1 rounded-xl border border-line bg-surface p-4 text-small">
            <OnPaper f={f} lines={now.text.split("\n")} />
          </div>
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

const PAPER_PROCEDURE = { title: "Instructions for Form 1040-X (Rev. December 2025), p. 2", url: "https://www.irs.gov/pub/irs-pdf/i1040x.pdf" };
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
        <span lang={cell.kind === "text" ? "en" : undefined} className={cn("max-w-[45%] shrink-0 text-right tabular-nums", cell.kind === "amount" ? "font-semibold" : "text-small")}>
          {/* Cut inside a box of its own: in a row of a flex box the dots would be missing. */}
          <span className={cn(cell.kind === "text" && "line-clamp-2 text-left wrap-anywhere")}>{f.show(cell.kind, cell.value)}</span>
        </span>
      </Link>
    </li>
  );
  // The two boxes of one open question are one thing to do, and so are the boxes for the digits of one number.
  const thing = (blank: Blank) => `${blank.why} ${blank.why === "question" ? blankName(f, sheet, blank) : penLine(blank.line)}`;
  const others = blanks.filter((blank, i) => blank.why !== "personal" && !blanks.slice(0, i).some((before) => thing(before) === thing(blank)));
  const filing = isFiling(view.goal);
  // To or from Form 1040-NR, page 1 of Form 1040-X takes the name and nothing else, and Part I stays empty.
  const byPaper = sheet === PART_II.sheet && !cellAt(view, { form: sheet, line: "amended_year" });
  const behind = view.sheets.find(({ role }) => role === "return")?.form ?? "f1040nr";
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
          {byPaper && (
            <div>
              <p>{t("forms.lines.by_paper", { form: f.form(behind) })}</p>
              <Sources citations={[PAPER_PROCEDURE]} />
            </div>
          )}
          {others.length < blanks.length && <p className="text-small text-muted">{t(filing ? "forms.lines.personal" : "forms.lines.not_filed")}</p>}
        </Part>
      )}
    </div>
  );
}
