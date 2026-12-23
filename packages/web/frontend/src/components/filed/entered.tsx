import { CircleAlert } from "lucide-react";
import { keyOr, useI18n } from "@/i18n";
import type { FiledRecord } from "@/lib/api";

/** What is entered of the return, and what does not count yet. */
export function Entered({ record: { filed } }: { record: FiledRecord }) {
  const { t } = useI18n();
  if (!filed) return null;
  const lines = Object.values(filed.lines).flatMap((rows) => Object.values(rows));
  const count = lines.filter((line) => line.state !== "unread").length;
  const unread = lines.length - count;
  const notes = [
    ...(filed.to_confirm.length > 0 ? [t(filed.to_confirm.length === 1 ? "filed.lines.open_one" : "filed.lines.open", { count: filed.to_confirm.length })] : []),
    ...(unread > 0 ? [t(unread === 1 ? "filed.lines.unread_one" : "filed.lines.unread_count", { count: unread })] : []),
    ...(filed.filing_status === null ? [t("filed.status_missing")] : []),
  ];
  return (
    <div className="space-y-1 text-small">
      <p className="text-muted">
        {t(count === 1 ? "filed.lines.count_one" : "filed.lines.count", { count })}
        {filed.filing_status && `${t("list.separator")}${t(keyOr(`q.filing_status.option.${filed.filing_status}`, "form.other"))}`}
      </p>
      {notes.map((note) => (
        <p key={note} className="flex gap-1.5">
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-accent" />
          {note}
        </p>
      ))}
    </div>
  );
}
