import type {
  AnswerChange, Conclusion, DocumentCheck, DocumentKind, Interview, Question, RequiredDocument, TaxDocument,
} from "../src/lib/api";
import backend from "./backend.fixture.json" with { type: "json" };
import { FakeFiled } from "./fake-filed";
import { FakePaper } from "./fake-paper";

export type Reply = { status: number; body?: unknown; headers?: Record<string, string>; type?: string };
type Stored = { state: "answered" | "unknown"; value: unknown };
const refuse = (status: number, code: string, params: object = {}): Reply => ({ status, body: { error: { code, params } } });

const PUB_519 = { title: "IRS Pub. 519 (2025), U.S. Tax Guide for Aliens", url: "https://www.irs.gov/publications/p519" };
const EXCEPTIONS = { code: "exceptions_not_applied", params: { exceptions: backend.presence_exceptions } };

/**
 * One return's questionnaire and documents in memory, in the contract's shapes, for the page's own tests. It holds no
 * tax rule: a citizen is a resident, a visa with days is a nonresident, anything else is not settled.
 */
export class FakeReturn {
  answers = new Map<string, Stored>();
  documents: TaxDocument[] = [];
  /** The parts only a checkup has. */
  checkup = new FakeFiled();
  /** The figures of a new return, and the paper. */
  paper = new FakePaper();
  /** Lay something over the conclusion, to look at one the rules above never reach. */
  conclusion: Partial<Interview["conclusion"]> = {};
  /** The days so far in the year after, which the server sends once that year has begun. */
  later?: number;
  private turn = 1;

  constructor(readonly year = 2025) {}

  /** As another window would: the revision moves on. */
  write(key: string, value: unknown) {
    this.answers.set(key, { state: "answered", value });
    this.turn += 1;
  }

  handle(method: string, rest: string, body: unknown): Reply | undefined {
    if (rest === "/interview") return { status: 200, body: this.interview() };
    if (rest === "/answers" && method === "PUT") return this.answer(body as AnswerChange);
    if (rest === "/documents" && method === "GET")
      return { status: 200, body: { documents: this.documents, required: this.required(), replaced: [], not_covered: [] } };
    if (rest === "/documents") return this.save(undefined, body as TaxDocument);
    const found = this.documents.find((d) => rest === `/documents/${d.id}`);
    if (!found) return this.paper.handle(method, rest, body) ?? this.checkup.handle(method, rest, body);
    if (method === "DELETE") {
      this.documents = this.documents.filter((d) => d !== found);
      return { status: 204 };
    }
    return found.revision === (body as TaxDocument).revision ? this.save(found, body as TaxDocument) : refuse(409, "changed_elsewhere");
  }

  private value = (key: string) => this.answers.get(key)?.value;

  private answer(change: AnswerChange): Reply {
    const key = `${change.person}.${change.question}`;
    if (change.revision !== `rev${this.turn}`) return refuse(409, "changed_elsewhere");
    const question = this.interview().questions.find((q) => q.id === change.question && q.person === change.person);
    if (!question) return refuse(422, "question_not_available");
    const value = change.value as { trips?: { left: string; returned: string | null }[] };
    const entry = this.value("taxpayer.first_entry") as string | undefined;
    const early = question.control === "presence" && entry ? (value?.trips ?? []).findIndex((t) => t.left < entry) : -1;
    if (early >= 0) return refuse(422, "trip_before_first_entry", { trip: early });
    if (change.state === "clear") this.answers.delete(key);
    else this.answers.set(key, { state: change.state, value: change.value ?? null });
    this.turn += 1;
    return { status: 200, body: this.interview() };
  }

  private shown(q: (typeof backend.questions)[number]): boolean {
    const us = this.value(`${q.person}.us_status`);
    if (q.person === "spouse" && this.value("taxpayer.marital_status") !== "married") return false;
    if (["citizenship", "visa_periods", "first_entry", "presence"].includes(q.id)) return us === "neither";
    if (q.id === "ever_in_us") return us === "neither";
    if (q.id === "green_card_since") return us === "green_card";
    if (["spouse_death_year", "home_for_child"].includes(q.id)) return this.value("taxpayer.marital_status") === "widowed";
    if (["home_for_relative", "other_filers"].includes(q.id)) return this.value("taxpayer.marital_status") === "unmarried";
    if (q.id === "lived_apart") return this.value("taxpayer.marital_status") === "married";
    if (q.id === "child_care") return ((this.value("taxpayer.dependents") as unknown[] | undefined) ?? []).length > 0;
    if (q.step === "documents") return ["marketplace_insurance", "foreign_accounts", "w2_box14"].includes(q.id);
    return q.id !== "first_day_present";
  }

  interview(): Interview {
    const missing = this.missing();
    const questions = backend.questions.filter((q) => this.shown(q)).map((q): Question => {
      const stored = this.answers.get(`${q.person}.${q.id}`);
      const wanted = ["name", "citizenship"].includes(q.id) ? false : !stored;
      return {
        ...(q as Pick<Question, "id" | "person" | "step" | "control">),
        ...(q.options.length > 0 && { options: q.options }),
        state: stored?.state ?? "open",
        value: stored?.value ?? null,
        needed: wanted,
        ...(q.control === "filed_forms" && { years: [this.year - 1, this.year - 2, this.year - 3] }),
        ...(q.control === "presence" && this.presence(`${q.person}.presence`)),
      };
    });
    const steps = (backend.steps as Interview["steps"][number]["id"][]).map((id) => {
      const mine = questions.filter((q) => q.step === id);
      const begun = mine.some((q) => q.state !== "open");
      return { id, state: !begun ? ("todo" as const) : mine.some((q) => q.needed) ? ("started" as const) : ("done" as const) };
    });
    return {
      revision: `rev${this.turn}`,
      year: this.year,
      steps,
      questions,
      conclusion: { ...this.outcome(missing), spouse: null, form_8843: null, ...this.conclusion },
      handled_later: ["tax_id", "address", "bank_account"],
    };
  }

  private missing(): Conclusion["missing"] {
    const us = this.value("taxpayer.us_status");
    if (us === undefined) return [{ question: "us_status", person: "taxpayer" }];
    if (us === "citizen") return [];
    if (us === "green_card") return this.value("taxpayer.green_card_since") ? [] : [{ question: "green_card_since", person: "taxpayer" }];
    return ["visa_periods", "first_entry", "presence"]
      .filter((id) => !this.value(`taxpayer.${id}`))
      .map((question) => ({ question, person: "taxpayer" as const, ...(question === "presence" && { year: this.year }) }));
  }

  private outcome(missing: Conclusion["missing"]): Conclusion {
    const us = this.value("taxpayer.us_status");
    const base = { supported: true, citations: [PUB_519], limits: null, facts: { year: this.year } };
    if (missing.length > 0) {
      const codes: Record<string, string> = {
        us_status: "us_status_missing", visa_periods: "visa_periods_missing", first_entry: "first_entry_missing",
        presence: "days_missing", green_card_since: "green_card_start_missing",
      };
      const reason_codes = missing.map((m) => codes[m.question]!);
      return { ...base, status: "undetermined", return_form: "undetermined", definitive: false, reason_codes, missing };
    }
    if (us !== "neither")
      return { ...base, status: "resident", return_form: "1040", definitive: true, missing,
        reason_codes: [us === "citizen" ? "us_citizen" : "green_card_test_met"] };
    return { ...base, status: "nonresident", return_form: "1040-NR", definitive: true, missing,
      reason_codes: ["substantial_presence_not_met", "student_days_exempt"],
      facts: { year: this.year, counted: 0, counted_last: 0, counted_before_last: 0, weighted_days: "0", exempt_years: [this.year] } };
  }

  private presence(key: string): Pick<Question, "years" | "optional_years" | "computed" | "notes"> {
    const years = [this.year, this.year - 1, this.year - 2];
    const saved = this.value(key) as { trips: { left: string; returned: string | null }[]; day_counts: Record<string, number> } | undefined;
    const computed: NonNullable<Question["computed"]> = Object.fromEntries(
      years.map((year) => {
        const stated = saved?.day_counts[year];
        const away = (saved?.trips ?? []).filter((t) => t.left.startsWith(String(year)));
        const out = away.reduce((n, t) => n + Math.max(0, (Date.parse(t.returned ?? t.left) - Date.parse(t.left)) / 86_400_000 - 1), 0);
        const days = saved ? (stated ?? 365 - out) : null;
        const source = saved ? (stated === undefined ? ("trips" as const) : ("stated" as const)) : null;
        return [year, { days, first_day: null, source, from_trips: saved ? 365 - out : null, through: null }];
      }),
    );
    if (this.later !== undefined)
      computed[this.year + 1] = { days: this.later, first_day: null, source: "trips", from_trips: this.later, through: `${this.year + 1}-12-21` };
    return { years, optional_years: this.later === undefined ? [] : [this.year + 1], computed, notes: [EXCEPTIONS, ...(saved ? [] : [{ code: "trips_not_answered", params: {} }])] };
  }

  private required(): RequiredDocument[] {
    if (this.value("taxpayer.us_status") !== "neither") return [];
    const have = (kind: string) => this.documents.some((d) => d.kind === kind);
    return ["passport_id_page", "I-94", "W-2", "1098-T"].map((kind) => ({ kind, status: have(kind) ? "have" : "missing" }));
  }

  private save(old: TaxDocument | undefined, body: Pick<TaxDocument, "kind" | "owner" | "payer" | "boxes">): Reply {
    const kind = old?.kind ?? body.kind;
    const boxes = body.boxes;
    const looksLikeId = Object.entries(boxes).filter(([, value]) => /^\d{3}-\d{2}-\d{4}$/.test(String(value)));
    if (looksLikeId.length > 0) {
      const problems = looksLikeId.map(([box]) => ({ code: "looks_like_tax_id", params: { box } }));
      return refuse(422, problems[0]!.code, { ...problems[0]!.params, problems });
    }
    const spec = (backend.document_kinds as DocumentKind[]).find((k) => k.kind === kind)!;
    const checks: DocumentCheck[] = [];
    if (kind === "W-2" && boxes["3"] && boxes["4"] && Number(boxes["4"]) !== Number(boxes["3"]) * 0.062)
      checks.push({ code: "ss_tax_off_rate", boxes: ["4", "3"],
        params: { expected: (Number(boxes["3"]) * 0.062).toFixed(2), entered: String(boxes["4"]), rate: "0.062" } });
    this.turn += 1;
    const saved: TaxDocument = {
      id: old?.id ?? `d_${this.turn}`, kind, owner: body.owner, payer: body.payer, boxes, revision: `doc${this.turn}`,
      missing: spec.boxes.filter((b) => b.required && boxes[b.key] === undefined).map((b) => b.key), checks,
    };
    this.documents = old ? this.documents.map((d) => (d === old ? saved : d)) : [...this.documents, saved];
    return { status: old ? 200 : 201, body: saved };
  }
}

/** A student whose questionnaire is answered as far as the conclusion needs, with a W-2 that has something to look at. */
export function studentReturn(year = 2025): FakeReturn {
  const fake = new FakeReturn(year);
  const put = (id: string, value: unknown) => fake.write(`taxpayer.${id}`, value);
  put("us_status", "neither");
  put("citizenship", "CN");
  put("visa_periods", [
    { status: "F-1", activity: "student", start: "2022-08-15", end: "2025-05-31" },
    { status: "F-1", activity: "opt", start: "2025-07-01", end: null },
  ]);
  put("first_entry", "2022-08-15");
  put("presence", { trips: [{ left: "2025-06-03", returned: "2025-06-25" }], no_trips: false, day_counts: { [year - 1]: 300 } });
  put("marital_status", "married");
  put("state_periods", { lived: [{ state: "CA", start: `${year}-01-01`, end: `${year}-12-31` }], worked: [], no_us_home: false, no_us_work: true });
  put("filed_forms", { [year - 1]: "1040-NR" });
  put("dependents", [{ name: "Robin Example", relationship: "child", born: "2024-02-03", has_ssn: true, us_status: "yes" }]);
  fake.handle("POST", "/documents", {
    kind: "W-2", owner: "taxpayer", payer: "Example LLC",
    boxes: { "1": "68000.00", "2": "6800.00", "3": "68000.00", "4": "6800.00", "13_retirement": true, "12a": "D 5000.00" },
  });
  return fake;
}
