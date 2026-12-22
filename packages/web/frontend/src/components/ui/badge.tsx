import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function Badge({ className, ...props }: ComponentProps<"span">) {
  return (
    <span
      className={cn(
        "inline-flex items-center whitespace-nowrap rounded-md border border-field px-2 py-0.5 text-fine font-medium text-muted",
        className,
      )}
      {...props}
    />
  );
}
