import { ArrowLeft, ChevronDown, RotateCcw } from "lucide-react";
import { Fragment, useCallback, useEffect, useState, type ReactNode } from "react";
import { useApp, useReturns } from "@/app-context";
import { ArrowText, ErrorNote, LoadingText, PageHeader, Sources } from "@/components/common";
import { checkupYear } from "@/components/only-checkup";
import { ReturnButton, useCreateReturn } from "@/components/return-dialogs";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { keyOr, useI18n, type MessageKey } from "@/i18n";
import { api, type Outcome, type Practice, type PracticeLine } from "@/lib/api";
import { formatMoney, isZero, subtract } from "@/lib/format";
import { Link, navigate, PRACTICE_STEPS } from "@/lib/router";
import { cn } from "@/lib/utils";

const STEPS = [1, 2, 3, 4] as const;

export function PracticePage({ step }: { step: number }) {
  const { t } = useI18n();
  const [data, setData] = useState<Practice>();
  const [error, setError] = useState<unknown>();
  const load = useCallback(async () => {
    setError(undefined);
    try {
      setData(await api.practice());
    } catch (caught) {
      setError(caught);
    }
  }, []);
  useEffect(() => void load(), [load]);

  const titles = STEPS.map((n) => t(`practice.step${n}`));
  return (
    <>
      <div className="sticky top-0 z-10 -mx-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 bg-bg px-4 py-3 sm:mx-0 sm:px-0">
        <p className="rounded-md bg-accent px-2.5 py-1 text-fine font-semibold text-on-accent">{t("practice.banner")}</p>
        <p className="text-fine text-muted">{t("practice.step_of", { step, total: PRACTICE_STEPS })}</p>
      </div>
      <nav aria-label={t("practice.steps")} className="mb-8">
          <ol className="grid grid-cols-4 gap-2">
            {STEPS.map((n) => (
              <li key={n}>
                <Link
                  to={`/practice/${n}`}
                  aria-current={n === step ? "step" : undefined}
                  className={cn(
                    "block border-t-4 pt-1.5 text-fine",
                    n <= step ? "border-accent" : "border-line",
                    n === step ? "font-semibold text-ink" : "text-muted hover:text-ink",
                  )}
                >
                  {titles[n - 1]}
                </Link>
              </li>
            ))}
          </ol>
      </nav>

      <PageHeader title={titles[step - 1] ?? t("practice.title")} />
      {error !== undefined ? (
        <ErrorNote error={error} title={t("practice.load_failed")} onRetry={() => void load()} />
      ) : data === undefined ? (
        <div className="space-y-4">
          <LoadingText />
          <Skeleton className="h-6 w-3/4" />
          <Skeleton className="h-56 rounded-2xl" />
        </div>
      ) : (
        <div className="-mt-5 space-y-6">
          {step === 1 && <Person data={data} />}
          {step === 2 && <Documents data={data} />}
          {step === 3 && <Comparison data={data} />}
          {step === 4 && <Result data={data} />}
        </div>
      )}

      <div className="mt-10 flex flex-wrap items-center gap-3 border-t border-line pt-6">
        {step > 1 && (
          <Button asChild variant="outline">
            <Link to={`/practice/${step - 1}`}>
              <ArrowLeft aria-hidden="true" />
              {t("practice.back")}
            </Link>
          </Button>
        )}
        {step > 1 && (
          <Button variant="ghost" onClick={() => navigate("/practice/1")}>
            <RotateCcw aria-hidden="true" />
            {t("practice.restart")}
          </Button>
        )}
        {step < PRACTICE_STEPS ? (
          <Button asChild className="ml-auto">
            <Link to={`/practice/${step + 1}`}>
              <ArrowText>{t("practice.next", { title: titles[step] ?? "" })}</ArrowText>
            </Link>
          </Button>
        ) : (
          <Finish />
        )}
      </div>
    </>
  );
}

/** From the practice person to one's own return: the part of TaxFill that does the same with real papers. */
function Finish() {
  const { t } = useI18n();
  const year = checkupYear(useApp().app);
  const creating = useCreateReturn();
  useReturns();
  if (year === undefined)
    return (
      <Button asChild className="ml-auto">
        <Link to="/">{t("common.back_home")}</Link>
      </Button>
    );
  return (
    <>
      <ReturnButton year={year} kind="checkup" creating={creating} className="ml-auto">
        {() => <ArrowText>{t("practice.finish", { year })}</ArrowText>}
      </ReturnButton>
      {creating.error !== undefined && (
        <div className="w-full">
          <ErrorNote error={creating.error} />
        </div>
      )}
    </>
  );
}

const Prose = ({ children }: { children: ReactNode }) => <p className="max-w-[42rem] text-lead">{children}</p>;

function Person({ data }: { data: Practice }) {
  const { t } = useI18n();
  const { answers, result } = data.identity;

  const question = (id: string): string => {
    const [, topic, year] = /^(status|days)_(\d{4})$/.exec(id) ?? [];
    if (topic && year) return t(topic === "status" ? "p1.q.status" : "p1.q.days", { year });
    return t(keyOr(`p1.q.${id}`, "p1.q.other"));
  };
  const answer = (id: string, value: string | number): string => {
    if (id.startsWith("days_")) return t("p1.days", { days: value });
    const key = keyOr(`p1.v.${value}`, "p1.q.other");
    return key === "p1.q.other" ? String(value) : t(key);
  };
  const outcome: MessageKey = result.definitive ? keyOr(`p1.result.${result.status}`, "p1.result.other") : "p1.result.other";

  return (
    <>
      <Prose>{t("p1.intro", { name: data.person.name, year: data.year })}</Prose>
      <p className="max-w-[42rem]">{t("p1.first")}</p>
      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardTitle className="mb-2">{t("p1.answers")}</CardTitle>
          <dl className="divide-y divide-line">
            {answers.map(({ id, value }) => (
              <div key={id} className="flex flex-wrap justify-between gap-x-4 py-2.5 text-small">
                <dt className="text-muted">{question(id)}</dt>
                <dd className="font-medium tabular-nums">{answer(id, value)}</dd>
              </div>
            ))}
          </dl>
        </Card>
        <section className="space-y-3 rounded-2xl bg-accent-soft p-5 sm:p-6">
          <h2 className="text-small text-muted">{t("p1.result")}</h2>
          <p className="text-heading font-semibold">{t(outcome, { form: result.return_form })}</p>
          {result.reason_codes.map((code) => (
            <p key={code} className="text-small">
              {t(keyOr(`p1.reason.${code}`, "p1.reason.other"))}
            </p>
          ))}
          <Sources citations={result.citations} />
        </section>
      </div>
      <Alert>{t("p1.note")}</Alert>
    </>
  );
}

function Documents({ data }: { data: Practice }) {
  const { t } = useI18n();
  return (
    <>
      <Prose>{t("p2.intro")}</Prose>
      {data.documents.map((doc) => (
        <Card key={doc.id} className="max-w-[42rem] p-0 sm:p-0">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 border-b border-line px-5 py-4 sm:px-6">
            <h2 className="text-heading font-semibold tabular-nums">
              {doc.type} {data.year}
            </h2>
            <p className="text-small text-muted">{t("p2.from", { issuer: doc.issuer })}</p>
          </div>
          <dl className="divide-y divide-line">
            {doc.boxes.map(({ box, amount }) => {
              const known = box === "1" || box === "2";
              return (
                <div key={box} className="grid gap-x-6 gap-y-1 px-5 py-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:px-6">
                  <dt>
                    <span className="block text-fine font-semibold text-accent">{t("p2.box", { box })}</span>
                    <span className="block font-medium">{t(known ? `p2.box.${box}` : "p2.box.other")}</span>
                    {known && <span className="block text-small text-muted">{t(`p2.box.${box}_hint`)}</span>}
                  </dt>
                  <dd className="text-figure font-semibold tabular-nums sm:text-right">{formatMoney(amount)}</dd>
                </div>
              );
            })}
          </dl>
        </Card>
      ))}
      <section className="max-w-[42rem]">
        <h2 className="mb-1 text-heading font-semibold">{t("p2.why")}</h2>
        <p>{t("p2.why_body")}</p>
        <p className="mt-3 text-muted">{t("p2.next")}</p>
      </section>
    </>
  );
}

const isCopy = (line: PracticeLine) => line.source.formula?.length === 1 && line.source.formula[0]?.op === "copy";
const differs = (line: PracticeLine) => !isZero(line.difference);

function Comparison({ data }: { data: Practice }) {
  const { t } = useI18n();
  const [all, setAll] = useState(false);
  const [opened, setOpened] = useState<string>();
  const total = data.lines.length;
  const count = data.lines.filter(differs).length;
  const shown = all ? data.lines : data.lines.filter((line) => !isCopy(line) || differs(line));

  return (
    <>
      <Prose>{t("p3.intro")}</Prose>
      <p className="font-medium">
        {count === 0 ? t("p3.summary_same", { total }) : t("p3.summary", { differ: count, total })}
      </p>
      <div className="overflow-hidden rounded-2xl border border-line bg-surface">
        <table className="w-full border-collapse text-small">
          <caption className="sr-only">{t("p3.caption", { year: data.year })}</caption>
          <thead>
            <tr className="border-b border-line text-fine text-muted">
              <th scope="col" className="py-3 pl-3 pr-1 text-left font-medium sm:pl-5">
                {t("p3.line")}
              </th>
              <th scope="col" className="px-1 py-3 text-right font-medium sm:px-4">
                {t("p3.as_filed")}
              </th>
              <th scope="col" className="py-3 pl-1 pr-3 text-right font-medium sm:pl-4 sm:pr-5">
                {t("p3.recomputed")}
              </th>
            </tr>
          </thead>
          <tbody>
            {shown.map((line) => {
              const open = opened === line.line;
              const panel = `source-${line.line}`;
              return (
                <Fragment key={line.line}>
                  <tr className={cn("relative border-t border-line first:border-t-0", differs(line) && "bg-accent-soft")}>
                    <th scope="row" className="py-1 pl-1 pr-1 text-left font-normal sm:pl-3">
                      <button
                        type="button"
                        aria-expanded={open}
                        aria-controls={open ? panel : undefined}
                        onClick={() => setOpened(open ? undefined : line.line)}
                        className="flex min-h-11 w-full items-center gap-1.5 rounded-lg px-1 py-1.5 text-left hover:text-accent sm:gap-2.5 sm:px-2"
                      >
                        <ChevronDown
                          aria-hidden="true"
                          className={cn("size-4 shrink-0 text-muted transition-transform", open && "rotate-180")}
                        />
                        <span className="min-w-0">
                          <span className="block text-fine text-muted">{t("line.name", { line: line.line })}</span>
                          <span className="block">{t(keyOr(`line.${line.key}`, "line.other"))}</span>
                          {differs(line) && (
                            <span className="block text-fine font-semibold text-accent tabular-nums">
                              {t("p3.differs", { amount: formatMoney(line.difference.replace("-", "")) })}
                            </span>
                          )}
                        </span>
                      </button>
                    </th>
                    <td className="px-1 py-3 text-right tabular-nums sm:px-4">{formatMoney(line.as_filed)}</td>
                    <td
                      className={cn(
                        "py-3 pl-1 pr-3 text-right tabular-nums sm:pl-4 sm:pr-5",
                        differs(line) && "font-semibold",
                      )}
                    >
                      {formatMoney(line.recomputed)}
                    </td>
                  </tr>
                  {open && (
                    <tr id={panel}>
                      <td colSpan={3} className="bg-sunken px-4 py-4 sm:px-6">
                        <Source line={line} data={data} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button variant="outline" aria-pressed={all} onClick={() => setAll(!all)}>
          {all ? t("p3.show_key") : t("p3.show_all", { total })}
        </Button>
        {!all && <p className="text-small text-muted">{t("p3.hidden")}</p>}
      </div>
    </>
  );
}

function Source({ line, data }: { line: PracticeLine; data: Practice }) {
  const { t } = useI18n();
  const { source } = line;
  const steps = source.formula ?? [];
  const find = (name: string | undefined) => data.lines.find((l) => l.line === name);
  const nameOf = (name: string | undefined) => {
    const found = find(name);
    return found ? t(keyOr(`line.${found.key}`, "line.other")) : "";
  };
  const doc = data.documents.find((d) => d.id === source.document_id);

  let text = t("p3.op.other");
  let sum: string | undefined;
  if (source.kind === "document" && doc) {
    text = t("p3.source.document", { document: doc.type, box: source.box ?? "", issuer: doc.issuer });
  } else if (source.kind === "law") {
    text = t("p3.source.law");
  } else if (steps[0]?.op === "subtract" && steps.length === 2) {
    const [first, second] = [find(steps[0].line), find(steps[1]?.line)];
    text = t("p3.op.subtract", { first: steps[0].line ?? "", second: steps[1]?.line ?? "" });
    if (first && second) {
      const difference = subtract(first.recomputed, second.recomputed);
      const amounts = {
        first: formatMoney(first.recomputed),
        second: formatMoney(second.recomputed),
        result: formatMoney(line.recomputed),
      };
      sum = difference?.startsWith("-")
        ? t("p3.calculation_below_zero", { ...amounts, difference: formatMoney(difference) })
        : t("p3.calculation", amounts);
    }
  } else if (steps.length === 1 && (steps[0]?.op === "copy" || steps[0]?.op === "tax_table")) {
    text = t(`p3.op.${steps[0].op}`, { line: steps[0].line ?? "", name: nameOf(steps[0].line) });
  }
  return (
    <div className="space-y-2">
      <p>{text}</p>
      {sum && <p className="font-medium tabular-nums">{sum}</p>}
      <Sources citations={source.citations} />
    </div>
  );
}

function Result({ data }: { data: Practice }) {
  const { t } = useI18n();
  const byLine = (name: string) => data.lines.find((l) => l.line === name);
  const tax = data.lines.find((l) => l.key === "total_tax");
  const paid = data.lines.find((l) => l.key === "total_withholding");
  const { as_filed, recomputed, difference } = data.totals;

  const column = (title: string, outcome: Outcome, side: "as_filed" | "recomputed") => (
    <div className={cn("rounded-2xl border p-5 sm:p-6", side === "recomputed" ? "border-accent bg-accent-soft" : "border-line bg-surface")}>
      <h2 className="mb-3 font-semibold">{title}</h2>
      <dl className="space-y-1.5 text-small">
        {tax && (
          <div className="flex justify-between gap-4">
            <dt className="text-muted">{t("p4.total_tax")}</dt>
            <dd className="tabular-nums">{formatMoney(tax[side])}</dd>
          </div>
        )}
        {paid && (
          <div className="flex justify-between gap-4">
            <dt className="text-muted">{t("p4.paid")}</dt>
            <dd className="tabular-nums">{formatMoney(`-${paid[side]}`)}</dd>
          </div>
        )}
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 border-t border-field pt-3">
          <dt className="font-semibold">{t(keyOr(`p4.${outcome.kind}`, "p4.even"))}</dt>
          <dd className="text-figure font-semibold tabular-nums">{formatMoney(outcome.amount)}</dd>
        </div>
      </dl>
    </div>
  );

  return (
    <>
      <Prose>{data.findings.length > 0 ? t("p4.intro") : t("p4.intro_same")}</Prose>
      {data.findings.map((finding) => {
        const line = byLine(finding.line);
        const amount = data.documents
          .find((d) => d.id === finding.document_id)
          ?.boxes.find((b) => b.box === finding.box)?.amount;
        const known = finding.code === "withholding_mismatch" && line && amount !== undefined;
        return (
          <p key={finding.code + finding.line} className="max-w-[42rem]">
            {known
              ? t("p4.finding.withholding_mismatch", {
                  line: finding.line,
                  box: finding.box ?? "",
                  filed: formatMoney(line.as_filed),
                  document: formatMoney(amount),
                  difference: formatMoney(line.difference.replace("-", "")),
                })
              : t("p4.finding.other", { line: finding.line })}
          </p>
        );
      })}
      <div className="grid gap-4 sm:grid-cols-2">
        {column(t("p4.as_filed"), as_filed, "as_filed")}
        {column(t("p4.recomputed"), recomputed, "recomputed")}
      </div>
      <div className="max-w-[42rem] space-y-1">
        {!isZero(difference) && (
          <p className="font-semibold tabular-nums">
            {t(difference.startsWith("-") ? "p4.difference_against" : "p4.difference", {
              amount: formatMoney(difference.replace("-", "")),
            })}
          </p>
        )}
        <p className="text-small text-muted">{t("p4.paid_note")}</p>
        {data.totals.federal_only && <p className="text-small text-muted">{t("p4.federal")}</p>}
      </div>
      <section className="max-w-[42rem] pt-2">
        <h2 className="mb-4 text-heading font-semibold">{t("p4.next")}</h2>
        <ol className="space-y-5">
          {STEPS.map((n) => (
            <li key={n} className="flex gap-4">
              <span
                aria-hidden="true"
                className="flex size-8 shrink-0 items-center justify-center rounded-full border border-accent text-small font-semibold text-accent"
              >
                {n}
              </span>
              <div>
                <h3 className="font-semibold">{t(`p4.do${n}.title`)}</h3>
                <p className="text-muted">{t(`p4.do${n}.body`)}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>
      <p className="font-medium">{t("p4.end")}</p>
    </>
  );
}
