import { EMPTY_VISA, type VisaRow } from "@/lib/answers";

/** What a person can be doing on a status, where that matters: the same pairs as ACTIVITIES in taxfill_web/questions.py.
 *  Every other status has no second question. A test compares the two through tests/backend.fixture.json. */
export const ACTIVITIES: Record<string, readonly string[]> = {
  "F-1": ["student", "opt", "stem_opt", "cap_gap"],
  "M-1": ["student", "opt"],
  "J-1": [
    "student", "student_intern", "research_scholar", "short_term_scholar", "professor", "teacher", "trainee", "intern",
    "specialist", "physician", "au_pair", "camp_counselor", "summer_work_travel",
  ],
  "J-2": ["dependent_of_student", "dependent_of_scholar"],
  "Q-1": ["trainee"],
};
/** A J or Q program decides how Pub 519 counts the year, so these cannot be left open. */
export const mustSay = (status: string) => /^[JQ]-/.test(status) && status in ACTIVITIES;

const row = (status: string, activity = ""): VisaRow => ({ ...EMPTY_VISA, status, activity });
const last = (rows: VisaRow[]) => rows.map((r, i) => (i === rows.length - 1 ? { ...r, ongoing: true } : r));

/** Common histories: the rows are filled in, the dates never are. */
export const PATHS = {
  f1: () => last([row("F-1", "student")]),
  f1_opt: () => last([row("F-1", "student"), row("F-1", "opt")]),
  f1_stem: () => last([row("F-1", "student"), row("F-1", "opt"), row("F-1", "stem_opt")]),
  f1_h1b: () => last([row("F-1", "student"), row("F-1", "opt"), row("H-1B")]),
  f1_stem_h1b: () => last([row("F-1", "student"), row("F-1", "opt"), row("F-1", "stem_opt"), row("H-1B")]),
  j1: () => last([row("J-1")]),
  h1b: () => last([row("H-1B")]),
  h4: () => last([row("H-4")]),
  f2: () => last([row("F-2")]),
  j2: () => last([row("J-2")]),
};
export type PathId = keyof typeof PATHS;
/** The visas of a family are offered for a spouse, and first there. */
const FAMILY: PathId[] = ["h4", "f2", "j2"];
export const pathsFor = (person: string): PathId[] => {
  const others = (Object.keys(PATHS) as PathId[]).filter((id) => !FAMILY.includes(id));
  return person === "spouse" ? [...FAMILY, ...others] : others;
};
