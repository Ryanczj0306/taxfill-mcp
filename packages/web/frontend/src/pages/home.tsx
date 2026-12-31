import { useState, type ReactNode } from "react";
import { ArrowText, BulletList, ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { checkupYear } from "@/components/only-checkup";
import { CreateReturnDialog, ReturnButton, useCreateReturn } from "@/components/return-dialogs";
import { EstimateBadge, ReturnList, ReturnListSkeleton } from "@/components/return-list";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useApp, useReturns } from "@/app-context";
import { useI18n } from "@/i18n";
import type { ReturnKind } from "@/lib/api";
import { Link, returnPath } from "@/lib/router";
import { returnTitle, stageText } from "@/lib/text";
import { cn } from "@/lib/utils";

function PracticePicture() {
  // A filed form beside its W-2: the third line is the one that does not match.
  return (
    <svg viewBox="0 0 220 132" aria-hidden="true" className="h-auto w-full max-w-60">
      <g fill="none" strokeLinecap="round" strokeWidth="5">
        <rect x="6" y="8" width="96" height="116" rx="9" className="fill-surface stroke-line" strokeWidth="2" />
        <path d="M22 32h38M22 56h30M22 80h42M22 104h26" className="stroke-line" />
        <path d="M76 32h10M76 56h10M76 104h10" className="stroke-field" />
        <path d="M72 80h14" className="stroke-accent" />
        <rect x="136" y="38" width="78" height="66" rx="9" className="fill-surface stroke-line" strokeWidth="2" />
        <path d="M150 58h24" className="stroke-line" />
        <path d="M188 58h10" className="stroke-field" />
        <path d="M150 82h18" className="stroke-line" />
        <path d="M180 82h18" className="stroke-accent" />
        <path d="M104 80.5 134 82" className="stroke-accent" strokeWidth="2" strokeDasharray="1 6" />
      </g>
    </svg>
  );
}

function StartCard({ title, badge, texts, action }: { title: string; badge?: string; /** What it is, and what to have at hand. */ texts: string[]; action: ReactNode }) {
  return (
    <Card className="flex flex-col items-start gap-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <CardTitle>{title}</CardTitle>
        {badge && <Badge>{badge}</Badge>}
      </div>
      {texts.map((text, i) => (
        <p key={text} className={i === 0 ? "text-small text-muted" : "text-small"}>
          {text}
        </p>
      ))}
      <div className="mt-auto pt-2">{action}</div>
    </Card>
  );
}

export function HomePage() {
  const { t, locale } = useI18n();
  const { app } = useApp();
  const { rows, error, reload } = useReturns();
  // The newest comes first. Whoever has begun something wants to go on with it.
  const last = rows?.[0];
  const creating = useCreateReturn();
  const [choosing, setChoosing] = useState(false);
  const latest = checkupYear(app);
  // What can be worked out comes first. A year that is only open for the questions says so.
  const years = app.years.filter((y) => y.goal || y.status === "planning_only").sort((a, b) => Number(!a.goal) - Number(!b.goal) || b.year - a.year);
  const start = (year: number, kind: ReturnKind, primary = false) => {
    const title = t(`kind.${kind}`, { year });
    return (
      <ReturnButton
        year={year}
        kind={kind}
        creating={creating}
        variant={primary ? "primary" : "outline"}
        label={(there) => t(there ? "home.continue_label" : "home.start_label", { title })}
      >
        {(there) => t(there ? "home.continue" : "home.start")}
      </ReturnButton>
    );
  };
  const cards = years.map(({ year, goal }) => (
    <StartCard
      key={year}
      title={t("kind.new", { year })}
      badge={goal === "estimate" ? t("badge.estimate") : undefined}
      texts={[
        t(goal === "file" ? "home.new.body" : "home.new.body_ahead", { year, next: year + 1 }),
        t(goal === "file" ? "home.new.ready" : goal ? "home.new.estimate" : "home.new.no_figures", { year }),
      ]}
      action={start(year, "new")}
    />
  ));

  return (
    <>
      <PageHeader title={t("home.title")} intro={t("home.intro")} />
      {creating.error !== undefined && (
        <div className="mb-6">
          <ErrorNote error={creating.error} />
        </div>
      )}
      {last && (
        <section className="mb-4 rounded-2xl bg-accent-soft p-6 sm:p-8">
          <h2 className="flex flex-wrap items-center gap-x-3 gap-y-1 text-heading font-semibold">
            {t("home.go_on", { title: returnTitle(t, last) })}
            <EstimateBadge year={last.year} />
          </h2>
          <p className="mt-2">{stageText(t, locale, last)}</p>
          <Button asChild className="mt-5">
            <Link to={returnPath(last.id)}>
              <ArrowText>{t("home.continue")}</ArrowText>
            </Link>
          </Button>
        </section>
      )}
      {latest !== undefined && (
        <section className={cn("grid items-center gap-6 rounded-2xl p-6 sm:grid-cols-[minmax(0,1fr)_auto] sm:p-8", last ? "border border-line bg-surface" : "bg-accent-soft")}>
          <div className="max-w-[38rem]">
            <h2 className="text-heading font-semibold">{t("kind.checkup", { year: latest })}</h2>
            <p className="mt-2">{t("home.checkup.body", { year: latest })}</p>
            <div className="mt-3">
              <BulletList items={(["form", "amount", "fica", "fix"] as const).map((what) => t(`home.checkup.${what}`))} />
            </div>
            <p className="mt-4 text-small">{t("home.checkup.ready")}</p>
            <p className="mt-2 text-small text-muted">{t("home.checkup.private")}</p>
            <div className="mt-5">{start(latest, "checkup", !last)}</div>
          </div>
          <div className="hidden w-56 sm:block">
            <PracticePicture />
          </div>
        </section>
      )}
      <h2 className="mt-12 mb-3 text-heading font-semibold">{t("home.more")}</h2>
      <div className="grid gap-4 md:grid-cols-2">
        <StartCard
          title={t("home.practice.title")}
          texts={[t("home.practice.body")]}
          action={
            <Button asChild variant="outline">
              <Link to="/practice/1">
                <ArrowText>{t("home.practice.action")}</ArrowText>
              </Link>
            </Button>
          }
        />
        {latest !== undefined && (
          <StartCard
            title={t("home.amend.title")}
            texts={[t("home.amend.body"), t("home.amend.ready")]}
            action={
              <Button variant="outline" aria-haspopup="dialog" onClick={() => setChoosing(true)}>
                {t("home.choose_year")}
              </Button>
            }
          />
        )}
        {cards}
      </div>
      <CreateReturnDialog open={choosing} onClose={() => setChoosing(false)} initialKind="amend" />

      <section className="mt-12">
        <div className="mb-3 flex items-center justify-between gap-4">
          <h2 className="text-heading font-semibold">{t("home.recent")}</h2>
          {rows && rows.length > 0 && (
            <Link to="/returns" className="py-2 text-small text-accent underline underline-offset-4">
              {t("home.see_all")}
            </Link>
          )}
        </div>
        {rows ? (
          rows.length > 0 ? (
            <ReturnList rows={rows.slice(0, 4)} />
          ) : (
            <p className="rounded-2xl border border-dashed border-field px-5 py-6 text-small text-muted">
              {t("home.recent_empty")}
            </p>
          )
        ) : error !== undefined ? (
          <ErrorNote error={error} title={t("returns.load_failed")} onRetry={() => void reload()} />
        ) : (
          <>
            <LoadingText />
            <ReturnListSkeleton />
          </>
        )}
      </section>
    </>
  );
}
