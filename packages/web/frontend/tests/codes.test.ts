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

// backend.fixture.json is every code the server can send; packages/web/tests/test_web_text_codes.py keeps it so. A
// code without words here would reach a person as a general sentence.
const kinds = backend.document_kinds as DocumentKind[];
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
    const plain = (text?: string) => text?.replace(/ ?[(（][^()（）]*(MM|如)[^()（）]*[)）]$/, "");
    expect(called(texts!), key).toBe(plain(label));
    expect(called(chinese!), key).toBe(plain(printedName(label)));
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

test("the W-2 has the boxes of its year's paper", () => {
  const w2 = kinds.find((k) => k.kind === "W-2")!;
  const places = (year: number, used: string[] = []) =>
    kindForYear(w2, year, new Set(used)).boxes.flatMap((b) => (b.key.startsWith("14") ? splitLabel(b.label).place : []));
  expect(places(2025)).toEqual(["Box 14"]);
  expect(places(2026)).toEqual(["Box 14a", "Box 14b"]);
  expect(places(2025, ["14b"])).toEqual(["Box 14", "Box 14b"]); // typed before: shown, so that saving keeps it
});
