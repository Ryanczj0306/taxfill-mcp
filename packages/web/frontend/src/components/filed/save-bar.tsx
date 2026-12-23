import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";

/** Save and Discard, in view however long the form is. Fields keep clear of it with `CLEAR`. */
export const CLEAR = "scroll-mt-6 scroll-mb-40";
export function SaveBar({
  busy,
  unsaved,
  save,
  onDiscard,
  children,
}: {
  busy: boolean;
  unsaved: boolean;
  /** What the button says. */
  save: string;
  onDiscard: () => void;
  children?: ReactNode;
}) {
  const { t } = useI18n();
  return (
    <div className="sticky bottom-0 z-10 -mx-4 border-t border-line bg-bg px-4 py-3 sm:-mx-8 sm:px-8">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Button type="submit" disabled={busy} data-save>
          {busy ? t("doc.saving") : save}
        </Button>
        {unsaved && (
          <Button variant="outline" onClick={onDiscard} disabled={busy}>
            {t("doc.discard")}
          </Button>
        )}
        <div className="min-w-0 flex-1 basis-48 text-small">
          <p role="status" className="font-medium empty:hidden">
            {unsaved && !busy && t("doc.unsaved")}
          </p>
          {children}
        </div>
      </div>
    </div>
  );
}
