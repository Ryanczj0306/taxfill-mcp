import "./print.css";
import type { ReactNode } from "react";
import { useApp } from "@/app-context";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

/** What goes on paper as it stands on the page; `screen-only` stays behind. */
export const PrintSheet = ({ className, children }: { className?: string; children: ReactNode }) => (
  <div className={cn("print-sheet", className)}>{children}</div>
);

export function PrintButton({ text }: { text: string }) {
  return <Button onClick={() => window.print()}>{text}</Button>;
}

/** The day and the program's version: a sheet of paper outlives both. */
export function useMade() {
  const { locale } = useI18n();
  const { app } = useApp();
  return { date: formatDate(new Date().toISOString(), locale), version: app.version };
}
