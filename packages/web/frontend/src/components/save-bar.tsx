import { Check } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { WayText, type Way } from "@/components/common";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import { Link } from "@/lib/router";

/**
 * Save and Discard, in view however long the form is. Once all is saved, the answer and the way on stand here in their
 * place: this is where the person looks after pressing Save.
 */
export function SaveBar({
  busy,
  unsaved,
  save,
  onDiscard,
  saved,
  turn,
  first,
  children,
}: {
  busy: boolean;
  unsaved: boolean;
  /** What the button says. */
  save: string;
  onDiscard: () => void;
  /** What is said once it is saved, and the way on; undefined while nothing has ever been saved. */
  saved: { text: string; way: Way; more?: ReactNode } | undefined;
  /** Goes up with every save: the focus then goes to the way on. */
  turn: number;
  /** What has to come before Save or the way on. With `beside` the way on stays open next to it. */
  first?: { text: string; onClick: () => void; beside?: true };
  children?: ReactNode;
}) {
  const { t } = useI18n();
  const id = useId();
  const buttons = useRef<HTMLDivElement>(null);
  const done = unsaved ? undefined : saved;
  useEffect(() => {
    // Somebody who has typed on meanwhile stays where they are.
    if (turn > 0 && !unsaved) buttons.current?.querySelector<HTMLElement>("[data-next]")?.focus();
  }, [turn]);
  return (
    <div data-save-bar className="sticky bottom-0 z-10 -mx-4 border-t border-line bg-bg px-4 py-3 sm:-mx-8 sm:px-8">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2.5">
        <div id={id} className="min-w-0 flex-1 basis-64 text-small empty:hidden">
          <div role="status">
            {done
              ? // What was read from a PDF is stored too, but the person has not saved anything yet.
                (!first || first.beside || turn > 0) && (
                  <p className="flex items-center gap-1.5 font-semibold">
                    <Check aria-hidden="true" className="size-4 shrink-0 text-accent" />
                    {done.text}
                  </p>
                )
              : unsaved && !busy && <p className="font-medium">{t("doc.unsaved")}</p>}
          </div>
          {children}
        </div>
        <div ref={buttons} className="flex flex-wrap items-center gap-3">
          {first && (
            <Button data-next onClick={first.onClick} aria-describedby={id}>
              {first.text}
            </Button>
          )}
          {!done && (
            <Button type="submit" variant={first ? "outline" : "primary"} disabled={busy} data-save>
              {busy ? t("doc.saving") : save}
            </Button>
          )}
          {unsaved && (
            <Button variant="outline" onClick={onDiscard} disabled={busy}>
              {t("doc.discard")}
            </Button>
          )}
          {done && (!first || first.beside) && (
            <>
              {done.more}
              <Button asChild variant={first ? "outline" : "primary"}>
                <Link
                  to={done.way.to}
                  data-next
                  aria-describedby={id}
                  // The second click of a double click on Save lands here.
                  onClick={(event) => event.detail > 1 && event.preventDefault()}
                >
                  <WayText way={done.way} />
                </Link>
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
