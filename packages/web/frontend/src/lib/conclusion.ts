import type { Conclusion } from "@/lib/api";

export type Outcome = "resident" | "nonresident" | "dual_status" | "unsupported" | "undetermined" | "choice_continues";

/** What the page may say. An answer that could still change is never shown as one (ADR-0003). */
export function outcomeOf(c: Conclusion): Outcome {
  // Nothing has to be missing here: the answers name no form because of an earlier choice (section 6013).
  if (c.reason_codes.includes("section_6013_election_continues")) return "choice_continues";
  if (!c.definitive || c.status === "undetermined" || c.return_form === "undetermined") return "undetermined";
  if (c.status === "dual_status" || c.return_form === "dual_status") return "dual_status";
  if (!c.supported) return "unsupported";
  if (c.status === "resident" && c.return_form === "1040") return "resident";
  if (c.status === "nonresident" && c.return_form === "1040-NR") return "nonresident";
  return "undetermined";
}

/** Reason codes that name something the person may choose. They are explained apart, and never chosen here. */
export const CHOICES: Record<string, "first_year_choice" | "section_6013"> = {
  first_year_choice_possible: "first_year_choice",
  first_year_choice_waits: "first_year_choice",
  election_6013g_possible: "section_6013",
  election_6013h_possible: "section_6013",
  election_6013_possible: "section_6013",
};
