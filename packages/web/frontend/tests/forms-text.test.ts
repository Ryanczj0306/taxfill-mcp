import { shortTitle } from "@/components/common";
import { expect, test } from "vitest";
import { meaningOf } from "../src/components/paper-questions/card";
import { en } from "../src/i18n/en";
import { lineName } from "../src/i18n/lines";
import { zh } from "../src/i18n/zh";
import { ERROR_CODES } from "../src/lib/text";
import fixture from "./forms.fixture.json";

// forms.fixture.json is written from the engine and the server by packages/web/tests/test_web_forms_codes.py --write.
const texts = en as Record<string, string>;
const chinese = zh as Record<string, string>;
const placeholders = (key: string) => [...texts[key]!.matchAll(/\{(\w+)\}/g)].map((m) => m[1]!);
const without = (keys: string[]) => keys.filter((key) => !(key in texts) || !(key in chinese));

test("every refusal has words", () => {
  expect(without(fixture.errors.filter((code) => !(code in ERROR_CODES)).map((code) => `code.${code}`))).toEqual([]);
});

const AREAS: Record<string, Record<string, string[]>> = {
  by_hand: fixture.by_hand,
  statement: fixture.statements,
  packet_note: fixture.packet_notes,
  paper_step: fixture.steps,
  past: fixture.events,
};
/** What the page fills in besides a code's params. `line`: the number of the place it stands at. */
const BESIDE: Record<string, string[]> = { by_hand: ["year", "line"], statement: ["year"], packet_note: ["year"], paper_step: ["year", "next"], past: [] };

for (const [area, codes] of Object.entries(AREAS))
  test(`every code of ${area} has a text that uses only what is sent with it`, () => {
    expect(without(Object.keys(codes).map((code) => `${area}.${code}`))).toEqual([]);
    for (const [code, params] of Object.entries(codes))
      for (const name of placeholders(`${area}.${code}`)) expect([...params, ...BESIDE[area]!], `${area}.${code} {${name}}`).toContain(name);
  });

const LISTS: Record<string, string[]> = {
  stamp: fixture.stamp,
  cell_state: fixture.states,
  scope: fixture.scope,
  detail: fixture.personal.map((name) => name.replace(/^.*\./, "")),
  step_value: Object.entries(fixture.step_values).flatMap(([name, values]) => values.map((value) => `${name}.${value}`)),
};
for (const [area, codes] of Object.entries(LISTS))
  test(`every code of ${area} has a text`, () => {
    expect(without([...new Set(codes)].map((code) => `${area}.${code}`))).toEqual([]);
  });

test("every question of the paper has its words, and each of its columns a name", () => {
  const parts = fixture.paper_questions.flatMap((q) => [
    ...["name", "prompt", "why"].map((part) => `pq.${q.id}.${part}`),
    ...q.columns.map((column) => `pq.${q.id}.column.${column.id}`),
  ]);
  expect(without(parts)).toEqual([]);
  for (const q of fixture.paper_questions)
    for (const name of placeholders(`pq.${q.id}.prompt`)) expect([...q.params, "next", "name"], `${q.id} {${name}}`).toContain(name);
});

test("every ready-made answer in English says what it means", () => {
  const ready = [...fixture.reasons, ...fixture.paper_questions.filter((q) => q.control === "text").flatMap((q) => q.options)];
  expect(ready.length).toBeGreaterThan(5);
  expect(ready.filter((text) => !meaningOf(text))).toEqual([]);
});

test("no words are left for a code that nobody sends", () => {
  const { past, ...sent } = AREAS; // the words of the page of the history stand beside its events
  const known: Record<string, string[]> = { ...LISTS, ...Object.fromEntries(Object.entries(sent).map(([name, found]) => [name, Object.keys(found)])) };
  known.packet_note!.push(...fixture.calculator_notes); // some of them have other words beside the forms
  for (const [area, codes] of Object.entries(known))
    expect(Object.keys(texts).filter((key) => key.startsWith(`${area}.`) && !codes.includes(key.slice(area.length + 1)))).toEqual([]);
});

const YEARS = Object.entries(fixture.forms).map(([year, forms]) => [Number(year), forms] as const);

test.each(YEARS)("every cell of %i that can be looked at has a name", (year, forms) => {
  const bare = Object.entries(forms).flatMap(([form, { cells, pen }]) =>
    [...cells, ...pen].filter((line) => lineName(form, line, year) === undefined).map((line) => `${form} ${line}`));
  expect(bare).toEqual([]);
});

test("a long source is named by what comes before its details", () => {
  const cut = {
    "IRS Publication 1040 (2026), final Tax Table. The numeric table entries match the draft checked against all 8,248 calculated cells.":
      "IRS Publication 1040 (2026), final Tax Table",
    "Rev. Proc. 2025-32, Section 4.14(1), standard deduction amounts for taxable years that begin in 2026": undefined,
    'Instructions for Form 1040-NR (2025), Schedule A (Form 1040-NR), Line 1a, p. 39 ("Don\'t include state tax")':
      "Instructions for Form 1040-NR (2025), Schedule A (Form 1040-NR), Line 1a, p. 39",
    "DRAFT Instructions for Form 1040 (2026), Nov 24, 2026, Line 1a, p. 26: 'Enter the total amount from Form(s) W-2, box 1.'":
      "DRAFT Instructions for Form 1040 (2026), Nov 24, 2026, Line 1a, p. 26",
    "Instructions for Form 1040-X (Rev. December 2025), Assembling Your Return, p. 11, and Where To File, p. 12": undefined,
    '26 CFR 1.6081-5, two more months abroad: for "United States citizens or residents", with a statement; IRS Pub. 54 (12-2025), ch. 1, p. 6':
      "26 CFR 1.6081-5, two more months abroad",
    "IRC 224(b) (qualified tips), 225(b) (qualified overtime), 163(h)(4) (car loan interest), 151(d)(5)(C)": undefined,
    "IRS Pub. 519 (2025), ch. 1 'Days of Presence in the United States' and 'First Year of Residency'": undefined,
  };
  for (const [title, short] of Object.entries(cut)) expect(shortTitle(title)).toBe(short ?? title);
});
