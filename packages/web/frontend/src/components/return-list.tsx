import { ChevronRight, Trash2 } from "lucide-react";
import { useState } from "react";
import { useApp } from "@/app-context";
import { DeleteReturnDialog } from "@/components/return-dialogs";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/i18n";
import type { ReturnRow } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { Link, returnPath } from "@/lib/router";
import { returnTitle, stageText } from "@/lib/text";

export function EstimateBadge({ year }: { year: number }) {
  const { t } = useI18n();
  const { app } = useApp();
  const only = app.years.some((y) => y.year === year && y.status === "planning_only");
  return only ? <Badge>{t("badge.estimate")}</Badge> : null;
}

export function ReturnListSkeleton() {
  return (
    <div className="space-y-2">
      <Skeleton className="h-[4.5rem] rounded-xl" />
      <Skeleton className="h-[4.5rem] rounded-xl" />
    </div>
  );
}

export function ReturnList({
  rows,
  canDelete = false,
  pathOf = ({ id }) => returnPath(id),
}: {
  rows: ReturnRow[];
  canDelete?: boolean;
  /** Where a row leads: the return itself, unless the page asks for one of its parts. */
  pathOf?: (row: ReturnRow) => string;
}) {
  const { t, locale } = useI18n();
  const [target, setTarget] = useState<ReturnRow>();
  return (
    <>
      {rows.length > 0 && (
        <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
          {rows.map((row) => {
            const title = returnTitle(t, row);
            return (
              <li key={row.id} className="flex items-center gap-1 pr-2">
                <Link
                  to={pathOf(row)}
                  className="group flex min-w-0 flex-1 items-center gap-3 px-4 py-3.5 -outline-offset-2 hover:bg-sunken sm:px-5"
                >
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className="font-medium">{title}</span>
                      <EstimateBadge year={row.year} />
                    </span>
                    <span className="flex flex-wrap gap-x-3 text-fine text-muted">
                      <span>{stageText(t, locale, row)}</span>
                      {row.documents > 0 && (
                        <span>{t(row.documents === 1 ? "return.documents.one" : "return.documents.count", { n: row.documents })}</span>
                      )}
                      {row.updated && <span>{t("returns.updated", { date: formatDate(row.updated, locale) })}</span>}
                    </span>
                  </span>
                  <ChevronRight aria-hidden="true" className="size-5 shrink-0 text-muted" />
                </Link>
                {canDelete && (
                  <Button
                    variant="danger-ghost"
                    size="icon"
                    aria-label={t("returns.delete_label", { title })}
                    title={t("returns.delete")}
                    onClick={() => setTarget(row)}
                  >
                    <Trash2 aria-hidden="true" />
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {canDelete && (
        <DeleteReturnDialog
          row={target}
          onClose={() => setTarget(undefined)}
          // The row that had focus is gone.
          onDeleted={() => setTimeout(() => document.querySelector<HTMLElement>("main h1")?.focus())}
        />
      )}
    </>
  );
}
