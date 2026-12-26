import { ChevronRight } from "lucide-react";
import { useState, type ReactNode } from "react";
import { ArrowText, PageHeader } from "@/components/common";
import { Disclosure, GoLink, Section } from "@/components/checkup/parts";
import { NoFigures } from "@/components/calculation/no-figures";
import { HandEntry, handKey, sheetName } from "@/components/export/hand";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { isFiling, STATEMENT_LINE, type Goal, type Sheet } from "@/lib/forms";
import { formatMoney } from "@/lib/format";
import { amendPath, backTo, exportPath, formsPath, Link, paperPath, stepsPath, withBack } from "@/lib/router";
import type { Facts } from "./facts";
import { addressOf, itemsAt, leftAt, nextLeft, type Stop } from "./order";
import { StateMark } from "./state";

const INTRO = { file: "forms.intro", amend: "forms.intro.amend", compare: "forms.intro.compare", estimate: "forms.intro.estimate" } as const;
const DONE = { file: "export.open.none", amend: "export.open.none", compare: "forms.done.compare", estimate: "forms.done.estimate" } as const;

/** All forms of the return: how far the person is, what each sheet is for, and what is still open. */
export function Overview({ f, stops, note }: { f: Facts; stops: Stop[]; note?: ReactNode }) {
  const { t, view } = f;
  const { progress } = view;
  const next = nextLeft(stops);
  const failed = stops.filter(({ state }) => state === "failed");
  const broken = view.checks.filter(({ status }) => status === "FAIL");
  const other = view.goals.find((goal): goal is "compare" | "amend" => goal !== view.goal && (goal === "compare" || goal === "amend"));
  const [unchecked, setUnchecked] = useState(false);
  const hand = view.by_hand;
  const estimate = view.goal === "estimate";
  // What is still open comes before what is done.
  const open = estimate ? 0 : view.questions_open;
  const bad = failed.length + broken.length > 0;
  const drafts = view.notes.find(({ code }) => code === "drafts_used")?.params.forms;
  const questions = { to: withBack(paperPath(f.id, undefined, f.goal), backTo("forms", f.goal)), text: t("forms.questions.go") };
  const actions = [
    ...(open > 0 ? [questions] : []),
    ...(next ? [{ to: f.path(next.at), text: t(progress.checked > 0 ? "forms.go_on" : "forms.start") }] : []),
    // An estimate can be saved as it is.
    ...(!next || progress.checked > 0 || estimate ? [{ to: exportPath(f.id, f.goal), text: t(estimate ? "nav.export.estimate" : view.goal === "compare" ? "forms.export.compare" : "forms.export") }] : []),
    ...(!next && estimate ? [{ to: stepsPath(f.id), text: t("steps.title.estimate") }] : []),
  ];
  return (
    <>
      <PageHeader title={t("nav.forms")} intro={view.sheets.length > 0 ? t(INTRO[view.goal], { year: view.year }) : undefined} />
      {note && <div className="mb-6 empty:hidden">{note}</div>}
      {view.sheets.length === 0 ? (
        <div className="space-y-6">
          <p className="text-lead font-semibold">{t("forms.none.title")}</p>
          <NoFigures words={f.words} problems={view.problems} form8843={view.form_8843} />
          {other && <Other id={f.id} other={other} t={t} />}
        </div>
      ) : (
        <div className="space-y-10">
          <Card className="space-y-4">
            {next ? (
              <p className="text-lead font-semibold">{t("forms.progress", { done: progress.checked, total: progress.items })}</p>
            ) : (
              <>
                <h2 className="text-heading font-semibold">
                  {bad ? t("forms.failed.title") : open === 1 ? t("forms.done.open_one") : open > 0 ? t("forms.done.open", { count: open }) : t("forms.done.title")}
                </h2>
                {(bad || open === 0) && <p className="max-w-[42rem]">{t(bad ? "forms.done.failed" : DONE[view.goal])}</p>}
              </>
            )}
            <div aria-hidden="true" className="h-1.5 overflow-hidden rounded-full bg-sunken">
              <div className="h-full bg-accent" style={{ width: `${progress.items === 0 ? 100 : (progress.checked / progress.items) * 100}%` }} />
            </div>
            {progress.changed > 0 && <p>{progress.changed === 1 ? t("forms.progress.changed_one") : t("forms.progress.changed", { count: progress.changed })}</p>}
            {view.goal === "amend" && view.outcome && <p>{t(`forms.outcome.${view.outcome.kind}`, { amount: formatMoney(view.outcome.amount) })}</p>}
            {estimate && (
              <p className="max-w-[42rem]">
                {f.sentences([
                  ...(next ? [t("forms.estimate.optional")] : []),
                  t(view.notes.some(({ code }) => code === "projected_from_paystub") ? "forms.estimate.w2" : "forms.estimate.later"),
                ])}
              </p>
            )}
            {/* An answer can bring new places to look at, so the open questions come first. */}
            {open > 0 && (next || bad) && <p>{view.questions_open === 1 ? t("forms.questions.one") : t("forms.questions", { count: view.questions_open })}</p>}
            <div className="flex flex-wrap gap-3">
              {actions.map(({ to, text }, i) => (
                <Button key={to} asChild variant={i === 0 ? "primary" : "outline"}>
                  <Link to={to}>{i === 0 ? <ArrowText>{text}</ArrowText> : text}</Link>
                </Button>
              ))}
            </div>
            {view.questions_open > 0 && estimate && (
              <div>
                <p>{t(view.questions_open === 1 ? "forms.questions.estimate_one" : "forms.questions.estimate", { count: view.questions_open })}</p>
                <GoLink go={questions} />
              </div>
            )}
          </Card>

          {broken.length > 0 && (
            <Section id="forms-failed" title={t("forms.failed.title")}>
              <ul className="space-y-3">
                {broken.map((check, i) => (
                  <li key={i} className="border-l-2 border-danger pl-4">
                    <p>{f.check(check)}</p>
                    {check.lines[0] && view.cells[check.form]?.some(({ line }) => line === check.lines[0]) && (
                      <GoLink go={{ to: f.path(addressOf(check.form, check.lines[0])), text: f.called(check.form, check.lines[0]) }} />
                    )}
                  </li>
                ))}
              </ul>
            </Section>
          )}

          <Section id="forms-sheets" title={t("forms.sheets")}>
            <p className="max-w-[42rem] text-muted">{t("forms.sheets.hint")}</p>
            <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
              {view.sheets.map((sheet) => (
                <SheetRow key={sheet.key} f={f} sheet={sheet} draft={Array.isArray(drafts) && drafts.includes(sheet.form)} stops={stops.filter((stop) => stop.sheet === sheet.key)} />
              ))}
            </ul>
          </Section>

          {view.statements.length > 0 && (
            <Section id="forms-pages" title={t("forms.pages.own")}>
              <p className="max-w-[42rem] text-muted">{t("forms.pages.own.hint")}</p>
              <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
                {stops.filter(({ pages }) => pages.length > 0).map((stop) => (
                  <Row key={stop.at} to={f.path(addressOf(stop.sheet, STATEMENT_LINE))} title={f.title(stop.sheet)}>
                    <StateMark state={stop.state} />
                  </Row>
                ))}
              </ul>
            </Section>
          )}

          {hand.length > 0 && (isFiling(view.goal) || estimate) && (
            <Section id="forms-hand" title={t(estimate ? "forms.hand.title.estimate" : "forms.hand.title")}>
              {estimate && <p className="max-w-[42rem] text-muted">{t("forms.hand.body.estimate")}</p>}
              <ul className="space-y-3">
                {hand.map((entry) => (
                  <li key={handKey(entry)} className="border-l-2 border-line pl-4">
                    <HandEntry words={f.words} entry={entry} />
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {view.notes.length > 0 && (
            <Section id="forms-notes" title={t("forms.notes.title")}>
              <ul className="space-y-3">
                {view.notes.map((one) => (
                  <li key={one.code + JSON.stringify(one.params)} className="border-l-2 border-line pl-4">
                    {f.packetNote(one)}
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {view.not_checked.length > 0 && (
            <Disclosure id="forms-unchecked" summary={t("forms.unchecked", { count: view.not_checked.length })} open={unchecked} onToggle={() => setUnchecked(!unchecked)}>
              <ul className="space-y-2 text-small">
                {view.not_checked.map((check, i) => (
                  <li key={i}>{f.unchecked(check)}</li>
                ))}
              </ul>
            </Disclosure>
          )}
          {other && <Other id={f.id} other={other} t={t} />}
        </div>
      )}
    </>
  );
}

const Other = ({ id, other, t }: { id: string; other: Extract<Goal, "compare" | "amend">; t: Facts["t"] }) => (
  <GoLink go={{ to: other === "compare" ? amendPath(id) : formsPath(id, undefined, other), text: t(`forms.other.${other}`) }} />
);

function Row({ to, title, sub, children }: { to: string; title: string; sub?: string; children: ReactNode }) {
  return (
    <li>
      <Link to={to} className="flex min-h-16 items-center justify-between gap-4 px-5 py-3 underline-offset-4 first:rounded-t-2xl last:rounded-b-2xl hover:underline">
        <span className="min-w-0">
          <span className="block font-medium">{title}</span>
          {sub && <span className="block text-small text-muted">{sub}</span>}
          <span className="mt-0.5 flex flex-wrap gap-x-4">{children}</span>
        </span>
        <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-muted" />
      </Link>
    </li>
  );
}

function SheetRow({ f, sheet, draft, stops }: { f: Facts; sheet: Sheet; draft: boolean; stops: Stop[] }) {
  const { t, view } = f;
  const left = stops.reduce((sum, stop) => sum + leftAt(stop).length, 0);
  const failed = stops.flatMap(({ cells }) => cells).filter(({ state }) => state === "failed").length;
  const items = stops.reduce((sum, stop) => sum + itemsAt(stop), 0);
  const role =
    sheet.role === "statement" ? t("forms.role.statement")
    : view.goal === "amend" && sheet.role === "return" ? t("forms.role.behind")
    : undefined;
  const sub = [role, draft && t("forms.role.draft")].filter(Boolean).join(" · ");
  const title = f.whose(sheet.key, f.formTitle(sheet.form).replace(f.form(sheet.form), sheetName(f.words, f.view, sheet.key)));
  return (
    <Row to={f.path(sheet.key)} title={title} sub={sub}>
      {failed > 0 && <StateMark state="failed" text={t("forms.sheet.failed", { count: failed })} />}
      {left > 0 ? (
        <StateMark state="open" text={t("forms.sheet.left", { count: left })} />
      ) : failed > 0 ? null : (
        <StateMark state={items > 0 ? "checked" : "follows"} text={t(items > 0 ? "forms.sheet.done" : "forms.sheet.nothing")} />
      )}
    </Row>
  );
}
