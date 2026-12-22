import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";
import { expect, test } from "vitest";
import { translate } from "../src/i18n";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import practice from "./practice.fixture.json";

const SRC = join(import.meta.dirname, "../src");
const keys = Object.keys(en) as (keyof typeof en)[];
const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
const HAN = /\p{Script=Han}/u;

test("both languages have the same keys", () => {
  expect(Object.keys(zh).sort()).toEqual([...keys].sort());
});

test("both languages use the same placeholders", () => {
  for (const key of keys) expect(placeholders(zh[key]), key).toEqual(placeholders(en[key]));
});

test("no text is empty or left in the other language", () => {
  const same = new Set(["app.name", "lang.en", "start.command", "kind.numbered", "money.sign", "list.separator", "answer.pair", "answer.separator", "visa.activity.opt"]);
  for (const key of keys) {
    expect(en[key].trim(), key).not.toBe("");
    if (!same.has(key)) expect(zh[key], key).toMatch(HAN);
    if (key !== "lang.zh") expect(en[key], key).not.toMatch(HAN);
  }
});

test("nothing promises that a return is right (ADR-0003)", () => {
  for (const key of keys) {
    expect(en[key], key).not.toMatch(/ready to file|is correct|looks correct|guarantee/i);
    expect(zh[key], key).not.toMatch(/可以(直接)?报税了|完全正确|保证/);
  }
});

test("a placeholder with no value stays visible instead of vanishing", () => {
  expect(translate("en", "kind.new", {})).toBe("{year} return");
});

test("every line and answer of the practice run has its own text", () => {
  for (const line of practice.lines) expect(en, line.key).toHaveProperty([`line.${line.key}`]);
  for (const code of practice.identity.result.reason_codes) expect(en).toHaveProperty([`p1.reason.${code}`]);
  for (const finding of practice.findings) expect(en).toHaveProperty([`p4.finding.${finding.code}`]);
});

// ── no visible text outside the catalogs ───────────────────────────────────
const TEXT_PROPS = new Set(["aria-label", "aria-description", "title", "alt", "placeholder", "label", "legend", "intro"]);
const isWord = (text: string) => /\p{L}/u.test(text);

export function literals(source: string): string[] {
  const file = ts.createSourceFile("x.tsx", source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const found: string[] = [];
  // Strings that end up on the page: through ?:, && and templates, but not a call's arguments.
  const shown = (node: ts.Node): void => {
    if (ts.isStringLiteralLike(node)) {
      if (isWord(node.text)) found.push(node.text);
    } else if (ts.isTemplateExpression(node)) {
      for (const part of [node.head, ...node.templateSpans.map((s) => s.literal)])
        if (isWord(part.text)) found.push(part.text);
    } else if (ts.isConditionalExpression(node)) {
      shown(node.whenTrue);
      shown(node.whenFalse);
    } else if (ts.isBinaryExpression(node)) {
      shown(node.right);
      if (node.operatorToken.kind !== ts.SyntaxKind.AmpersandAmpersandToken) shown(node.left);
    } else if (ts.isParenthesizedExpression(node)) shown(node.expression);
  };
  const visit = (node: ts.Node): void => {
    if (ts.isJsxText(node) && isWord(node.text)) found.push(node.text.trim());
    if (ts.isJsxExpression(node) && node.expression && !ts.isJsxAttribute(node.parent)) shown(node.expression);
    if (ts.isJsxAttribute(node) && TEXT_PROPS.has(node.name.getText()) && node.initializer) {
      const value = node.initializer;
      if (ts.isJsxExpression(value)) value.expression && shown(value.expression);
      else shown(value);
    }
    if (ts.isStringLiteralLike(node) && HAN.test(node.text)) found.push(node.text);
    ts.forEachChild(node, visit);
  };
  visit(file);
  return found;
}

test("no component holds visible text", () => {
  const files = readdirSync(SRC, { recursive: true, encoding: "utf8" }).filter(
    (name) => /\.tsx?$/.test(name) && !/^i18n[\\/](en|zh)(\.ts$|[\\/])/.test(name),
  );
  expect(files.length).toBeGreaterThan(15);
  for (const name of files) expect(literals(readFileSync(join(SRC, name), "utf8")), name).toEqual([]);
});

test("the check above sees text in each place it can hide", () => {
  expect(literals(`<p>Hello</p>`)).toEqual(["Hello"]);
  expect(literals(`<p>{open ? "Yes" : t("no")}</p>`)).toEqual(["Yes"]);
  expect(literals(`<p>{open && "Yes"}</p>`)).toEqual(["Yes"]);
  expect(literals("<p>{`Line ${n}`}</p>")).toEqual(["Line "]);
  expect(literals(`<img alt="A cat" className="ok" />`)).toEqual(["A cat"]);
  expect(literals(`const x = "你好"`)).toEqual(["你好"]);
  expect(literals(`<p className="a">{t("nav.home")}</p>`)).toEqual([]);
});
