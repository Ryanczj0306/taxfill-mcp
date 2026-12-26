import { useEffect, useState } from "react";
import { ArrowText, ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { Amounts, Disclosure } from "@/components/checkup/parts";
import { makeWords, type Words } from "@/components/checkup/words";
import { EstimateBadge, ReturnListSkeleton } from "@/components/return-list";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { keyOr, useI18n, type MessageKey } from "@/i18n";
import { formatMoney, isZero } from "@/lib/format";
import { formsApi, type HistoryEvent, type HistoryRow } from "@/lib/forms";
import { Link, returnPath } from "@/lib/router";
import { pageName } from "@/components/export/hand";
import { returnTitle, type T } from "@/lib/text";

/** Events before "show all". */
const FEW = 5;

/** What happened to each return, the newest first, and the amounts of each, never added up. */
export function HistoryPage() {
  const { t } = useI18n();
  const [rows, setRows] = useState<HistoryRow[]>();
  const [error, setError] = useState<unknown>();
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let current = true;
    setError(undefined);
    formsApi.history().then(
      (next) => current && setRows(next),
      (problem: unknown) => current && setError(problem),
    );
    return () => {
      current = false;
    };
  }, [turn]);
  return (
    <>
      <PageHeader title={t("nav.history")} intro={t("past.page.intro")} />
      {error !== undefined ? (
        <ErrorNote error={error} title={t("past.page.load_failed")} onRetry={() => setTurn((n) => n + 1)} />
      ) : !rows ? (
        <>
          <LoadingText />
          <ReturnListSkeleton />
        </>
      ) : rows.length === 0 ? (
        <Card className="space-y-4">
          <h2 className="text-heading font-semibold">{t("past.page.none.title")}</h2>
          <p>{t("past.page.none.body")}</p>
          <Button asChild>
            <Link to="/">
              <ArrowText>{t("past.page.none.action")}</ArrowText>
            </Link>
          </Button>
        </Card>
      ) : (
        <ul className="space-y-6">
          {rows.map((row) => (
            <li key={row.return.id}>
              <Row row={row} />
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function Row({ row: { return: of, events, amounts, problems } }: { row: HistoryRow }) {
  const { t, locale } = useI18n();
  const words = makeWords(t, locale, { id: of.id, year: of.year, documents: [] });
  const [all, setAll] = useState(false);
  const title = returnTitle(t, of);
  const id = `past-${of.id}`;
  const rows = amountRows(t, amounts);
  return (
    <Card role="group" aria-labelledby={id} className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 id={id} className="flex flex-wrap items-center gap-2 text-heading font-semibold">
          {title}
          <EstimateBadge year={of.year} />
        </h2>
        <Button asChild variant="outline">
          <Link to={returnPath(of.id)} aria-label={t("answer.pair", { name: t("past.page.open"), value: title })}>
            <ArrowText>{t("past.page.open")}</ArrowText>
          </Link>
        </Button>
      </div>
      {problems.length > 0 && (
        <Alert>
          <p>{t(problems.includes("newer_schema") ? "past.page.problem.newer" : "past.page.problem")}</p>
        </Alert>
      )}
      {events.length > 0 && (
        <div>
          <h3 className="mb-2 font-semibold">{t("past.page.events")}</h3>
          <Events words={words} events={events.slice(0, FEW)} />
          {events.length > FEW && (
            <Disclosure id={`${id}-all`} summary={t("past.page.more", { count: events.length })} open={all} onToggle={() => setAll(!all)}>
              <Events words={words} events={events.slice(FEW)} />
            </Disclosure>
          )}
        </div>
      )}
      {rows.length > 0 && (
        <div>
          <h3 className="mb-1 font-semibold">{t("past.page.amounts")}</h3>
          <Amounts rows={rows} className="max-w-[34rem]" />
          <p className="mt-1 text-fine text-muted">{t("past.page.amounts.note")}</p>
        </div>
      )}
    </Card>
  );
}

function Events({ words, events }: { words: Words; events: HistoryEvent[] }) {
  return (
    <ul className="space-y-1.5">
      {events.map((event, i) => (
        <li key={event.code + event.at + i} className="grid gap-x-4 sm:grid-cols-[8.5rem_minmax(0,1fr)]">
          <time dateTime={event.at} className="text-small text-muted">
            {words.day(event.at)}
          </time>
          <span>{eventText(words, event)}</span>
        </li>
      ))}
    </ul>
  );
}

function eventText(words: Words, { code, params }: HistoryEvent): string {
  const { t, join } = words;
  const key = keyOr(`past.${code}`, "code.other");
  if (key === "code.other") return t(key, { code });
  const list = (value: unknown) => (Array.isArray(value) ? (value as string[]) : []);
  switch (code) {
    case "exported": {
      const stamp = list(params.stamp);
      const kind = stamp.length === 0 ? "none" : stamp.some((reason) => reason === "comparison" || reason === "estimate") ? "not_for_filing" : "draft";
      const made = t(key, { goal: t(keyOr(`past.goal.${String(params.goal)}`, "past.goal.file")), stamp: t(`past.stamp.${kind}`), sheets: join(list(params.sheets).map((sheet) => pageName(words, sheet))) });
      return params.outdated === true ? words.sentences([made, t("past.outdated")]) : made;
    }
    case "paid": {
      const paid = t(key, { amount: formatMoney(String(params.amount)), kind: t(keyOr(`past.kind.${String(params.kind)}`, "past.kind.after_filing")) });
      const interest = typeof params.interest === "string" && !isZero(params.interest) ? params.interest : undefined;
      return interest ? t("past.page.with_interest", { paid, interest: formatMoney(interest) }) : paid;
    }
    default:
      return t(key, Object.fromEntries(Object.entries(params).map(([name, value]) => [name, String(value)])));
  }
}

function amountRows(t: T, amounts: HistoryRow["amounts"]) {
  if (!amounts) return [];
  const { as_filed, irs_adjusted, recomputed } = amounts;
  const outcome = (label: MessageKey, side: { outcome: { kind: "refund" | "owed" | "even"; amount: string } } | null) =>
    side ? [{ label: t(label), value: t(`past.page.outcome.${side.outcome.kind}`, { amount: formatMoney(side.outcome.amount) }) }] : [];
  const moved = (label: MessageKey, amount: string | null) => (amount === null || isZero(amount) ? [] : [{ label: t(label), value: formatMoney(amount) }]);
  return [
    ...outcome("past.page.as_filed", as_filed),
    ...outcome("past.page.irs_adjusted", irs_adjusted),
    // Of a new return there is nothing to work out again.
    ...outcome(as_filed ? "past.page.recomputed" : "past.page.worked_out", recomputed),
    ...moved("past.page.paid", amounts.paid),
    ...moved("past.page.interest", amounts.interest),
    ...moved("past.page.received", amounts.refund_received),
    ...moved("past.page.offset", amounts.refund_offset),
  ];
}
