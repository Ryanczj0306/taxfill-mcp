import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * A modal on the browser's own <dialog>: it traps focus, closes on Escape and gives focus back.
 * Radix's dialog is not used because it adds a <style> tag, which the CSP refuses.
 */
export function Dialog({
  open,
  onClose,
  title,
  label,
  side = "center",
  children,
}: {
  open: boolean;
  onClose: () => void;
  title?: string;
  label?: string;
  side?: "center" | "left";
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      // Otherwise the browser takes the first control, which may be an option that is not the chosen one.
      dialog.querySelector<HTMLElement>("[data-focus-first]")?.focus();
    }
    if (!open && dialog.open) dialog.close();
  }, [open]);
  // The page it stands on goes away while it is open. WebKit then lets nothing else have the focus until it has worked the
  // styles out again, and the heading of the next page asks for it before that.
  useLayoutEffect(
    () => () => {
      if (!ref.current?.open) return;
      ref.current.close();
      ref.current.getBoundingClientRect();
    },
    [],
  );

  return (
    <dialog
      ref={ref}
      aria-labelledby={title ? titleId : undefined}
      aria-label={title ? undefined : label}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      // The event comes late: by then the dialog may be open again.
      onClose={() => open && !ref.current?.open && onClose()}
      onMouseDown={(event) => event.target === event.currentTarget && onClose()}
      className={cn(
        "bg-surface text-ink",
        side === "center"
          ? "m-auto max-h-[calc(100dvh-2rem)] w-[min(30rem,calc(100vw-2rem))] max-w-none overflow-y-auto rounded-2xl border border-line"
          : "m-0 h-dvh max-h-none w-[min(18rem,85vw)] max-w-none overflow-y-auto border-r border-line",
      )}
    >
      {open && (
        <div className={side === "center" ? "p-5 sm:p-6" : "h-full"}>
          {title && (
            <h2 id={titleId} className="mb-4 text-heading font-semibold">
              {title}
            </h2>
          )}
          {children}
        </div>
      )}
    </dialog>
  );
}
