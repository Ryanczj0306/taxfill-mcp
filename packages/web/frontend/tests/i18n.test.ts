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
  const same = new Set(["app.name", "lang.en", "start.command", "kind.numbered", "money.sign", "list.separator", "answer.pair", "aid.part.amount", "states.option", "answer.separator", "line.with_column", "visa.activity.opt",
    // Only brackets: the sentences around it are written without spaces.
    "results.paper", "results.payer.abroad", "results.paper.sale", "results.paper.sale_alone", "results.line",
    // A name and an amount, both filled in.
    "head.not_deducted.item",
    // A day and an amount, and the letters and the name of a currency.
    "credits.credit", "doc.currency",
    // How a line came about, and what from.
    "st.from"]);
  for (const key of keys) {
    expect(en[key].trim(), key).not.toBe("");
    // A form's short name is its official English one in both languages.
    if (!same.has(key) && !key.startsWith("form.short.")) expect(zh[key], key).toMatch(HAN);
    if (key !== "lang.zh") expect(en[key], key).not.toMatch(HAN);
  }
});

test("nothing promises that a return is right (ADR-0003)", () => {
  for (const key of keys) {
    expect(en[key], key).not.toMatch(/ready to file|is correct|looks correct|guarantee/i);
    expect(zh[key], key).not.toMatch(/可以(直接)?报税了|完全正确|保证/);
  }
});

/** The one Chinese name of an official English one. Next to its form, a person has to find the same word each time. */
const TERMS: Record<string, string> = {
  "Tax Table": "税额表",
  "Saver’s credit": "退休储蓄抵免",
  Royalties: "版税",
  "Additional Medicare Tax": "额外医疗保险税",
  "Net investment income tax": "净投资收入税",
  "Married filing separately": "夫妻分报",
  "Married filing jointly": "夫妻合报",
  "Head of household": "户主",
  "Standard deduction": "标准扣除",
  "Itemized deductions": "分项扣除",
  "First-Year Choice": "首年选择",
  "Substantial presence test": "实际居留测试",
  "Foreign tax credit": "外国税收抵免",
};
/** Names these and other terms went by, one text here and another there. */
const FORMER = /刊物|特许权使用费|(?<!退休)储蓄(者)?抵免|税率表|医疗保险附加税|已婚(分开|单独)报税/;

test("an official name has one Chinese name everywhere", () => {
  for (const [name, one] of Object.entries(TERMS)) {
    const pattern = new RegExp(`([^（(]*)[（(]${name}[）)]`, "giu");
    const uses = keys.flatMap((key) => [...zh[key].matchAll(pattern)].map((use) => ({ key, before: use[1]!.replace(/[“”]/g, "") })));
    expect(uses.length, name).toBeGreaterThan(0);
    for (const { key, before } of uses) expect(before.endsWith(one), `${key}: ${before}`).toBe(true);
  }
  for (const key of keys) {
    expect(zh[key], key).not.toMatch(FORMER);
    for (const [, after] of zh[key].matchAll(/第 [\d-]+[A-Z]? ?号(.{0,3})/g)) expect(after, key).toBe("出版物");
  }
});

test("one thing has one word: what an employer sends to the IRS, the return that was sent, and the pages", () => {
  for (const key of keys) {
    expect(en[key], key).not.toMatch(/held back|two totals|identity (page|step)|tax advis/i);
    expect(zh[key], key).not.toMatch(/预估|合并申报|报税专业人士|说明页|无法加载|寄出的(那份)?报税表|残障|主要住所|^回到(?!美国)/);
    // A scholarship is taken off what the studies cost, which is something else.
    expect(zh[key], key).not.toMatch(/代扣|(?<!预)扣(了|掉(?!奖学金))|两个总数/);
  }
  // Said once where it first matters: on the line, the paper and the practice run.
  for (const key of ["line.f1040.25a", "line.f1040nr.25a", "p2.intro"] as const) {
    expect(en[key], key).toMatch(/withheld.*\bIRS\b/);
    expect(zh[key], key).toMatch(/预扣.*国税局/);
  }
  // The menu, the list of parts and the page itself.
  for (const words of [en, zh])
    for (const part of ["identity", "documents"] as const) expect(words[`checkup.part.${part}`]).toBe(words[`nav.${part}`]);
});

test("a question's name says what it is about, because it also stands alone in a list", () => {
  for (const key of keys.filter((k) => /^q\..+\.name/.test(k))) expect(zh[key], key).not.toMatch(/那天|那时|当时/);
});

test("a placeholder with no value stays visible instead of vanishing", () => {
  expect(translate("en", "kind.new", {})).toBe("{year} return");
});

test("an English apostrophe is the curly one, everywhere", () => {
  for (const key of keys) expect(en[key], key).not.toMatch(/\p{L}'|'\p{L}/u);
});

test("in Chinese a space stands between the characters and a name or number, and none between two sentences", () => {
  // "把Maya Iyer报成" and "几分钟。 有些情况" were on the page.
  for (const key of keys) {
    const text = zh[key];
    expect(text, key).not.toMatch(/[。；：，！？] /);
    const filled = translate("zh", key, Object.fromEntries(placeholders(text).map((name) => [name!, "Maya 2"])));
    expect(filled, key).not.toMatch(/\p{Script=Han}(?=Maya 2)|(?<=Maya 2)\p{Script=Han}/u);
    expect(filled, key).not.toMatch(/ {2}/);
  }
  expect(translate("en", "kind.new", { year: 2025 })).toBe("2025 return");
});

test("every line and answer of the practice run has its own text", () => {
  for (const line of practice.lines) expect(en, line.key).toHaveProperty([`line.${line.key}`]);
  for (const code of practice.identity.result.reason_codes) expect(en).toHaveProperty([`p1.reason.${code}`]);
  for (const finding of practice.findings) expect(en).toHaveProperty([`p4.finding.${finding.code}`]);
});

test("the number of a person or an employer has one name", () => {
  for (const key of keys) {
    expect(en[key], key).not.toMatch(/tax number/i);
    expect(zh[key], key).not.toMatch(/报税号码|报税识别号|纳税人识别号/);
  }
});

test("the ages asked about for a spouse who died are named", () => {
  expect(en["q.spouse_died_on.help"]).toMatch(/\b65\b.*day before that birthday/);
  expect(zh["q.spouse_died_on.help"]).toMatch(/65.*前一天/);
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
