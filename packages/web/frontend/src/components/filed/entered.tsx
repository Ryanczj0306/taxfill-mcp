import { CircleAlert } from "lucide-react";
import { keyOr, useI18n } from "@/i18n";
import type { FiledRecord } from "@/lib/api";
import { baseOf, draftFrom, ticksOf } from "@/lib/filed";
import type { T } from "@/lib/text";

/** The ticks still to make, in words; undefined once there are none. */
export function ticksText(t: T, { count, entries, blank }: ReturnType<typeof ticksOf>): string | undefined {
  if (count === 0) return undefined;
  if (blank === 0) return t(count === 1 ? "filed.ticks.entry" : "filed.ticks.entries", { count });
  const how = t(count - entries === 1 ? "filed.ticks.together" : "filed.ticks.by_form");
  return entries === 0 ? t("filed.ticks.blank", { blank, how }) : t(entries === 1 ? "filed.ticks.both_one" : "filed.ticks.both", { count, entries, blank, how });
}

/** What is entered of the return, and what does not count yet. */
export function Entered({ record }: { record: FiledRecord }) {
  const { t } = useI18n();
  const { filed } = record;
  if (!filed) return null;
  const lines = Object.values(filed.lines).flatMap((rows) => Object.values(rows));
  const count = lines.filter((line) => line.state !== "unread").length;
  const unread = lines.length - count;
  const ticks = ticksText(t, ticksOf(draftFrom(filed, baseOf(record))));
  const notes = [
    ...(ticks ? [ticks] : []),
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
