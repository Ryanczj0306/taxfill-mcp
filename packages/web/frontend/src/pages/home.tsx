import { useState, type ReactNode } from "react";
import { ArrowText, ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { canCheck } from "@/components/only-checkup";
import { CreateReturnDialog, useCreateReturn } from "@/components/return-dialogs";
import { ReturnList, ReturnListSkeleton } from "@/components/return-list";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useApp, useReturns } from "@/app-context";
import { useI18n } from "@/i18n";
import type { ReturnKind } from "@/lib/api";
import { Link, returnPath } from "@/lib/router";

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

function StartCard({ title, body, badge, later = false, action }: { title: string; body: string; badge?: string; later?: boolean; action: ReactNode }) {
  const { t } = useI18n();
  return (
    <Card className="flex flex-col items-start gap-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <CardTitle>{title}</CardTitle>
        {badge && <Badge>{badge}</Badge>}
      </div>
      <p className="text-small text-muted">{body}</p>
      {later && <p className="text-small font-medium">{t("home.not_built")}</p>}
      <div className="mt-auto pt-2">{action}</div>
    </Card>
  );
}

export function HomePage() {
  const { t } = useI18n();
  const { app } = useApp();
  const { rows, error, reload } = useReturns();
  const { create, busy, error: createError } = useCreateReturn();
  const [choosing, setChoosing] = useState(false);

  // A second press goes back to the return already started; My returns can still make another one.
  const start = (year: number, kind: ReturnKind, title: string) => {
    const existing = rows?.find((row) => row.year === year && row.kind === kind);
    return existing ? (
      <Button asChild variant="outline">
        <Link to={returnPath(existing.id)} aria-label={t("home.continue_label", { title })}>
          {t("home.continue")}
        </Link>
      </Button>
    ) : (
      <Button
        variant="outline"
        disabled={busy || (rows === undefined && error === undefined)}
        aria-label={t("home.start_label", { title })}
        onClick={() => void create(year, kind)}
      >
        {t("home.start")}
      </Button>
    );
  };

  return (
    <>
      <PageHeader title={t("home.title")} intro={t("home.intro")} />
      {createError !== undefined && (
        <div className="mb-6">
          <ErrorNote error={createError} />
        </div>
      )}
      <div className="grid gap-4 md:grid-cols-3">
        <section className="grid items-center gap-6 rounded-2xl bg-accent-soft p-6 sm:grid-cols-[minmax(0,1fr)_auto] sm:p-8 md:col-span-3">
          <div className="max-w-[34rem]">
            <h2 className="text-heading font-semibold">{t("home.practice.title")}</h2>
            <p className="mt-2">{t("home.practice.body")}</p>
            <Button asChild className="mt-5">
              <Link to="/practice/1">
                <ArrowText>{t("home.practice.action")}</ArrowText>
              </Link>
            </Button>
          </div>
          <div className="hidden w-56 sm:block">
            <PracticePicture />
          </div>
        </section>
        <StartCard
          title={t("home.new.title")}
          badge={t("badge.estimate")}
          later
          body={t("home.new.body")}
          action={start(2026, "new", t("home.new.title"))}
        />
        <StartCard
          title={t("home.checkup.title")}
          later={!canCheck(app, { kind: "checkup", year: 2025 })}
          body={t("home.checkup.body")}
          action={start(2025, "checkup", t("home.checkup.title"))}
        />
        <StartCard
          title={t("home.amend.title")}
          later
          body={t("home.amend.body")}
          action={
            <Button variant="outline" aria-haspopup="dialog" onClick={() => setChoosing(true)}>
              {t("home.choose_year")}
            </Button>
          }
        />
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
