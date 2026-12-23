import type { Interview, Question } from "@/lib/api";
import { outcomeOf, type Outcome } from "@/lib/conclusion";

/** The last page of the questionnaire. It has no questions. */
export const RESULT = "result";

/** Where someone who comes back goes on: the first step with an unsaved edit, or with a question that matters and has
 *  no answer. */
export const openStep = (interview: Interview, stuck: Question[] = []): string | undefined =>
  interview.steps.find(
    (step) =>
      stuck.some((q) => q.step === step.id) ||
      interview.questions.some((q) => q.step === step.id && q.needed && q.state === "open"),
  )?.id;

/** A step with an answer that is not saved is not done, whatever the server has. */
export const stepsNow = (interview: Interview, stuck: Question[]): Interview["steps"] =>
  interview.steps.map((step) =>
    step.state === "done" && stuck.some((q) => q.step === step.id) ? { ...step, state: "started" } : step,
  );

const FEEDS = new Set(["status", "presence", "earlier"]);
/** Of the unsaved edits, those the conclusion is drawn from. */
export const unsettling = (stuck: Question[]): Question[] =>
  stuck.filter((q) => FEEDS.has(q.step) || q.id === "marital_status");

/** What the page may say now: no form while an answer behind it is being changed. */
export const outcomeNow = (interview: Interview, stuck: Question[]): Outcome =>
  unsettling(stuck).length > 0 ? "undetermined" : outcomeOf(interview.conclusion);

export const isMarried = (interview: Interview) =>
  interview.questions.some((q) => q.person === "spouse" || (q.id === "marital_status" && q.value === "married"));
