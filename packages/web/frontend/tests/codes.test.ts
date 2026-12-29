import { expect, test } from "vitest";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import { printedName } from "../src/i18n/zh/printed";
import { CHOICES } from "../src/lib/conclusion";
import { boxNumber, kindForYear, layout, payerBox, splitLabel } from "../src/lib/paper";
import { COUNTRIES, countries, STATES } from "../src/lib/places";
import { ERROR_CODES } from "../src/lib/text";
import { ACTIVITIES } from "../src/lib/visas";
import type { DocumentKind } from "../src/lib/api";
import backend from "./backend.fixture.json";
import states from "./states-routes.fixture.json";

// backend.fixture.json is every code the server can send; packages/web/tests/test_web_text_codes.py keeps it so. A
// code without words here would reach a person as a general sentence.
// With the names that the page shows: the days of a pay stub have a control of their own.
const kinds = (backend.document_kinds as DocumentKind[]).map((k) => (k.kind === "paystub" ? kindForYear(k, 2026, new Set(k.boxes.map((b) => b.key))) : k));
const without = (keys: string[]) => keys.filter((key) => !(key in en) || !(key in zh));

test("every step and question has a name, a prompt and a reason for asking", () => {
  expect(without(backend.steps.flatMap((s) => [`step.${s}`, `step.${s}.intro`]))).toEqual([]);
  const parts = backend.questions.flatMap((q) => ["name", "prompt", "why"].map((part) => `q.${q.id}.${part}`));
  expect(without(parts)).toEqual([]);
});

test("a question that is asked about both people has words for each", () => {
  const spouse = backend.questions.filter((q) => q.person === "spouse").map((q) => q.id);
  const both = backend.questions.filter((q) => q.person === "taxpayer" && spouse.includes(q.id)).map((q) => q.id);
  expect(both.length).toBeGreaterThan(5);
  expect(without(both.map((id) => `q.${id}.prompt.spouse`))).toEqual([]);
});

test("every option has words", () => {
  const area: Record<string, string> = { visa_periods: "visa.status", dependents: "dependents.relationship", state_periods: "state" };
  const keys = backend.questions.flatMap((q) =>
    q.options.map((code) =>
      q.control === "text" ? `q.${code}.option` : area[q.control] ? `${area[q.control]}.${code}` : `q.${q.id}.option.${code}`,
    ),
  );
  expect(keys.length).toBeGreaterThan(100);
  expect(without(keys)).toEqual([]);
});

test("visa activities, states and countries are the server's", () => {
  expect(ACTIVITIES).toEqual(backend.activities);
  expect(without(Object.values(backend.activities).flat().map((a) => `visa.activity.${a}`))).toEqual([]);
  expect([...COUNTRIES].sort()).toEqual(backend.countries);
  expect(countries("zh-CN").find((c) => c.code === "CN")?.name).toBe("中国");
  const states = backend.questions.find((q) => q.control === "state_periods")!.options;
  expect([...STATES, "ABROAD"].sort()).toEqual([...states].sort());
});

test("every code of the conclusion has words", () => {
  const said = backend.reasons.filter((code) => !(code in CHOICES)).map((code) => `reason.${code}`);
  const chosen = Object.values(CHOICES).flatMap((family) => [`choice.${family}.title`, `choice.${family}.body`]);
  expect(without([...said, ...chosen])).toEqual([]);
  expect(Object.keys(CHOICES).filter((code) => !backend.reasons.includes(code))).toEqual([]);
  expect(without(backend.limits.map((code) => `limits.${code}`))).toEqual([]);
  expect(without(backend.handled_later.map((code) => `later.${code}`))).toEqual([]);
});

test("every note, refusal, check and wanted paper has words", () => {
  expect(without(backend.notes.map((code) => `code.${code}`))).toEqual([]);
  expect(without(backend.presence_exceptions.map((code) => `code.exception.${code}`))).toEqual([]);
  expect(backend.errors.filter((code) => !(code in ERROR_CODES) && !(`code.${code}` in en))).toEqual([]);
  expect(without(backend.checks.map((code) => `check.${code}`))).toEqual([]);
  const entered = kinds.map((k) => k.kind);
  expect(without(backend.required.filter((kind) => !entered.includes(kind)).map((kind) => `need.${kind}`))).toEqual([]);
});

test("every document and every box on it has a Chinese name", () => {
  expect(without(kinds.flatMap((k) => [`kindname.${k.kind}`]))).toEqual([]);
  expect(without(kinds.slice(0, 5).map((k) => `kindname.${k.kind}.who`))).toEqual([]);
  const bare = kinds.flatMap((k) =>
    k.boxes.filter((b) => !/\p{Script=Han}/u.test(printedName(splitLabel(b.label).name) ?? "")).map((b) => `${k.kind}: ${b.label}`),
  );
  expect(bare).toEqual([]);
});

test("a sentence calls a pay stub's box as the page of the document does", () => {
  const [texts, chinese] = [en, zh] as Record<string, string>[];
  const stub = kinds.find((k) => k.kind === "paystub")!;
  for (const { key, label } of stub.boxes) {
    const [, what = key, when] = /^(\w+)_(current|ytd)$/.exec(key) ?? [];
    const called = (words: Record<string, string>) =>
      when ? words[`paystub.${when}`]!.replace("{name}", words[`paystub.${what}`]!) : words[`paystub.${what}`];
    expect(called(texts!), key).toBe(label);
    expect(called(chinese!), key).toBe(printedName(label));
  }
});

test("each paper form shows every box once, the payer's name apart", () => {
  for (const { kind, boxes } of kinds) {
    const shown = layout(kind, boxes).flat().map((b) => b.key);
    expect([...shown].sort(), kind).toEqual(boxes.map((b) => b.key).filter((key) => key !== payerBox(boxes)).sort());
  }
});

test("the country code of Form 1042-S is not asked for: no figure needs it", () => {
  const slip = kinds.find((k) => k.kind === "1042-S")!;
  const asked = (used: string[] = []) => kindForYear(slip, 2025, new Set(used)).boxes.map((b) => b.key);
  expect(slip.boxes.find((b) => b.key === "13b")?.label).toBe("Box 13b — Recipient's country code");
  expect(slip.boxes.map((b) => b.key)).not.toContain("13e"); // a tax number is never typed here
  expect(asked()).not.toContain("13b");
  expect(asked(["13b"])).toContain("13b"); // typed before: shown, so that saving keeps it
});

test("Form 1042-S asks for box 10, the credit of the return, after box 7a", () => {
  const slip = kindForYear(kinds.find((k) => k.kind === "1042-S")!, 2025, new Set());
  expect(slip.boxes.filter((b) => b.required).map((b) => b.key)).toEqual(["1", "2", "10"]);
  expect(layout("1042-S", slip.boxes).map((row) => row.map((b) => b.key))).toEqual([["1", "2"], ["3a", "3b"], ["4a", "7a"], ["10"]]);
});

test("the sentence for one box names a form and a box of the list", () => {
  const own = Object.keys(en).filter((key) => key.startsWith("problem.")).map((key) => key.split(".").slice(2)).filter((rest) => rest.length === 2);
  expect(own).toHaveLength(8);
  for (const [kind, box] of own) expect(kinds.find((k) => k.kind === kind)?.boxes.map((b) => b.key), `${kind} ${box}`).toContain(box);
});

test("a label is its place on the paper and its name", () => {
  expect(splitLabel("Box 1 — Wages, tips")).toEqual({ place: "Box 1", name: "Wages, tips" });
  expect(splitLabel("Gross pay — this period")).toEqual({ name: "Gross pay — this period" });
  expect(splitLabel("Part II line 14 (Offer of Coverage — enter required code) — Jan")).toEqual({
    place: "Part II line 14 (Offer of Coverage — enter required code)",
    name: "Jan",
  });
  expect(boxNumber("Box 14a (before 2026: box 14)")).toBe("14a");
  expect(boxNumber("Line 33A")).toBeUndefined();
  expect(printedName("Gross pay — this period")).toBe("税前工资总额（本期）");
  expect(printedName("Months of coverage: Sept")).toBe("有保险的月份：9 月");
  expect(printedName("Something new")).toBeUndefined();
});

// The number each year's paper prints for a box, 2019 to 2026, read off the forms on irs.gov (2026-12-23) and never off our
// labels: "." the box is there without a number, "-" that paper has no such box.
const PRINTED: Record<string, Record<string, string>> = {
  "K-1": {
    "16": "- - 16 16 16 16 16 16", "16_foreign_transactions": "16 16 - - - - - -", "21": "- - 21 21 21 21 21 21",
  },
  "K-1 (1120-S)": {
    "14": "- - 14 14 14 14 14 14", "14_foreign_transactions": "14 14 - - - - - -",
    d_shares_beginning: "- - D D D D D D", d_shares_end: "- - D D D D D D", shareholder_name: "E E F F F F1 F1 F1",
    f2_responsible_name: "- - - - - F2 F2 F2", f3_entity_type: "- - - - - F3 F3 F3", g_allocation_percentage: "F F G G G G G G",
    h_shares_beginning: "- G H H H H H H", h_shares_end: "- G H H H H H H",
    i_loans_beginning: "- H I I I I I I", i_loans_end: "- H I I I I I I",
  },
  "W-2": { "14a": "14 14 14 14 14 14 14 14a", "14b": "- - - - - - - 14b" },
  "1099-NEC": { // the form exists from 2020
    "1": "1 1 1 1 1 1 1 1a", "1b": "- - - - - - - 1b", "1c": "- - - - - - - 1c", "1d": "- - - - - - - 1d",
  },
  "1099-MISC": { "13a": "- - - - - - - 13a", "13b": "- - - - - - - 13b", "14": "- - - - - - - 14" },
  "1099-DIV": { "12": "11 11 11 12 12 12 12 12" },
  "1099-G": { "10": "- - - - - - - 10", "11": "11 11 11 11 11 11 11 12" },
  "1099-R": {
    "7": "7 7 7 7 7 7 7 7a", "7_ira_sep_simple": "7 7 7 7 7 7 7 7b", "7c": "- - - - - - - 7c", "7d": "- - - - - - - 7d",
    "8": "8 8 8 8 8 8 8 8a", "8b": "8 8 8 8 8 8 8 8b",
    "12": ". 12 12 12 12 12 12 12", "13": ". 13 13 13 13 13 13 13", "14": "12 14 14 14 14 14 14 14",
    "15": "13 15 15 15 15 15 15 15", "16": "14 16 16 16 16 16 16 16", "17": "15 17 17 17 17 17 17 17",
    "18": "16 18 18 18 18 18 18 18", "19": "17 19 19 19 19 19 19 19",
  },
  "1099-K": {
    "1c": "- - - - - - - 1c", "1d_ttoc_1": "- - - - - - - 1d", "1d_ttoc_2": "- - - - - - - 1d",
    "6": "8 8 8 8 8 8 8 6", "8": "6 6 6 6 6 6 6 8",
  },
  "1099-Q": {
    "4a": "4 4 4 4 4 4 4a 4a", "4b": "- - - - - - 4b 4b", "5a": "5 5 5 5 5 5 5a 5a", "5b": "5 5 5 5 5 5 5b 5b",
    "5c": "5 5 5 5 5 5 5c 5c", "7": ". . . . . . 7 7",
  },
};

test("the page prints the number that stands on that year's paper, and hides a box the paper does not have", () => {
  for (const kind of kinds) {
    for (let year = 2019; year <= 2026; year++) {
      const shown = new Map(kindForYear(kind, year, new Set()).boxes.map((b) => [b.key, splitLabel(b.label)]));
      for (const box of kind.boxes) {
        const printed = PRINTED[kind.kind]?.[box.key]?.split(" ")[year - 2019];
        const place = shown.get(box.key)?.place?.replace(/^(Box|Part \w+ item) /, "");
        const where = `${kind.kind} ${year}: ${box.label}`;
        if (printed === "-") expect(shown.has(box.key), where).toBe(false);
        else if (printed === ".") expect(shown.get(box.key), where).toEqual({ name: splitLabel(box.label).name });
        else if (printed !== undefined) expect(place, where).toBe(printed);
        // No other label carries a year.
        else expect(shown.get(box.key) ?? box.key, where).not.toMatchObject({ place: expect.stringMatching(/20\d\d/) as string });
      }
    }
  }
});

test("Form 1095-C asks for an age and for ZIP codes from 2020 on", () => {
  // f1095c--2019: Part II has no age and ends with line 16, and line 17 is the first covered individual.
  const slip = kinds.find((k) => k.kind === "1095-C")!;
  const asked = slip.boxes.map((b) => b.key).filter((key) => key === "employee_age_jan_1" || key.startsWith("17_"));
  expect(asked).toHaveLength(14);
  const paper = (year: number, used: string[] = []) =>
    new Map(kindForYear(slip, year, new Set(used)).boxes.map((b) => [b.key, splitLabel(b.label)]));
  expect(asked.filter((key) => paper(2019).has(key))).toEqual([]);
  expect(paper(2019, ["17_dec"]).get("17_dec")).toEqual({ place: "Part II line 17 (ZIP Code)", name: "Dec" });
  for (const year of [2020, 2025, 2026]) {
    expect(paper(year).get("employee_age_jan_1")).toEqual({ place: "Part II", name: "Employee's Age on January 1" });
    expect(paper(year).get("17_jan")).toEqual({ place: "Part II line 17 (ZIP Code)", name: "Jan" });
  }
  // Words in brackets that are no rule stay as they are.
  expect(paper(2019).get("14_jan")?.place).toBe("Part II line 14 (Offer of Coverage — enter required code)");
});

test("a box typed before stays, and boxes that swapped numbers stand in that year's order", () => {
  const paper = (name: string, year: number, used: string[] = []) =>
    kindForYear(kinds.find((k) => k.kind === name)!, year, new Set(used)).boxes.map((b) => splitLabel(b.label).place ?? "");
  expect(paper("1099-R", 2025)).not.toContain("Box 7c");
  expect(paper("1099-R", 2025, ["7c"])).toContain("Box 7c");
  expect(paper("1099-K", 2024).slice(-3)).toEqual(["Box 6", "Box 7", "Box 8"]);
  expect(paper("1099-K", 2026).slice(-3)).toEqual(["Box 6", "Box 7", "Box 8"]);
  const state = kindForYear(kinds.find((k) => k.kind === "1099-K")!, 2024, new Set()).boxes.at(-3)!;
  expect([state.key, state.type]).toEqual(["8", "state"]); // on that paper box 6 is the state
});

test("the W-2 has the boxes of its year's paper", () => {
  const w2 = kinds.find((k) => k.kind === "W-2")!;
  const places = (year: number, used: string[] = []) =>
    kindForYear(w2, year, new Set(used)).boxes.flatMap((b) => (b.key.startsWith("14") ? splitLabel(b.label).place : []));
  expect(places(2025)).toEqual(["Box 14"]);
  expect(places(2026)).toEqual(["Box 14a", "Box 14b"]);
  expect(places(2025, ["14b"])).toEqual(["Box 14", "Box 14b"]); // typed before: shown, so that saving keeps it
});

test("everything a state's return can say has words", () => {
  const { states } = backend;
  expect(without([...states.problems, "internal_check_failed"].map((code) => `st.p.${code}`))).toEqual([]);
  expect(without(states.notes.map((code) => `st.n.${code}`))).toEqual([]);
  expect(without(states.ops.filter((op) => op !== "count").map((op) => `st.op.${op}`))).toEqual([]);
  for (const [state, questions] of Object.entries(states.questions)) {
    expect(without([`st.name.${state}`, ...questions.map((q) => `st.q.${q.id}`)])).toEqual([]);
    expect(without(questions.flatMap((q) => q.options.map((name) => (q.id === "state_items" ? `st.item.${name}` : `st.q.${q.id}.${name}`))))).toEqual([]);
  }
  for (const [state, credits] of Object.entries(states.credits))
    expect(without(credits.map((name) => `st.credit.${state.toLowerCase()}.${name}`))).toEqual([]);
});

test("every line of a state's form that is worked out has a name", () => {
  const lines = Object.values(states).flatMap((view) =>
    view.states.flatMap((s) => Object.entries(s.result?.computed?.forms ?? {}).flatMap(([form, all]) => all.map(({ line }) => `st.l.${form}.${line}`))));
  expect(new Set(lines).size).toBeGreaterThan(60);
  expect(without(lines)).toEqual([]);
});
