import { Info, TriangleAlert } from "lucide-react";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function Alert({
  tone = "note",
  className,
  children,
  ...props
}: ComponentProps<"div"> & { tone?: "note" | "error" }) {
  const Icon = tone === "error" ? TriangleAlert : Info;
  return (
    <div
      className={cn(
        "flex gap-3 rounded-xl border px-4 py-3 text-small",
        tone === "error" ? "border-danger text-ink" : "border-line bg-sunken text-ink",
        className,
      )}
      {...props}
    >
      <Icon aria-hidden="true" className={cn("mt-0.5 size-5 shrink-0", tone === "error" ? "text-danger" : "text-accent")} />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
