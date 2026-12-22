import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// The type scale is our own, so tailwind-merge must be told these are sizes and not colours.
const twMerge = extendTailwindMerge({
  extend: { classGroups: { "font-size": [{ text: ["fine", "small", "body", "lead", "heading", "title", "figure"] }] } },
});

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
