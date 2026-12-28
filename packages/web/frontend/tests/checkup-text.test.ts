import { expect, test } from "vitest";
import { en } from "../src/i18n/en";
import { checkup as checkupEn } from "../src/i18n/en/checkup";
import { lines as linesEn } from "../src/i18n/en/lines";
import { returnCheck as returnCheckEn } from "../src/i18n/en/return-check";
import { results as resultsEn } from "../src/i18n/en/results";
import { returnQuestions as returnQuestionsEn } from "../src/i18n/en/return-questions";
import { formKey, lineName } from "../src/i18n/lines";
import { zh } from "../src/i18n/zh";
import { makeWords } from "../src/components/checkup/words";
import { cause } from "../src/components/checkup/headline";
import { translate, type MessageKey, type Params } from "../src/i18n";
import fixture from "./checkup.fixture.json";

// checkup.fixture.json is written from the engine by packages/web/tests/test_web_checkup_codes.py --write.
const texts = en as Record<string, string>;
const chinese = zh as Record<string, string>;
const placeholders = (key: string) => [...texts[key]!.matchAll(/\{(\w+)\}/g)].map((m) => m[1]!);
const mine = Object.keys({ ...checkupEn, ...linesEn, ...returnCheckEn, ...returnQuestionsEn });
const codes = fixture.codes as Record<string, Record<string, string[]>>;

/** What the page has besides a code's params: the fields of the finding the code is on. */
const BESIDE: Record<string, string[]> = {
  formcheck: ["filed", "expected", "last_day"],
  "formcheck.condition": ["filed_status", "expected_status", "test_met_on", "education_credit", "joint_reasons"],
  doccheck: ["difference"],
  fica: ["document_id"],
  deadline: ["amount_limit"],
  total: ["difference"],
};
/** Texts of an area that stand beside its codes and belong to none. */
const EXTRA: Record<string, RegExp> = {
  deadline: /\.(passed|unsure|ahead)$|^interest_from\.disaster$/,
  // the sentence of one box of one form, and of a box without a number, as on a pay stub
  // the pay days of a pay stub, behind its note; a form that shows no cost; a day that is not known, and a couple who did not choose
  note: /^pay_days(\.(passed|none))?$|^joint_return_not_(before\.open|open\.declined)$|^joint_return_can_be_changed_until\.date$|^share_cost\.(paid|pay|on_return|added|and|each|printed|no_cost)$|^share_pay_added\.paystub$|^fbar_accounts\.deposits$|^wash_sale_keep\.no_days$|^foreign_interest_counted\.dollars$|^long_deposit_part\.(last|dollars)$|^deposit_taxed_at_the_end\.short$|^form_8938_under_limits\.by_answer(_provisional)?$|^foreign_bank_tax_not_credited\.no_limit$|^foreign_interest_stays_low\.beside_deposits$|^foreign_interest_in_two_parts\.(none|all)$|^form_8938_due\.(open|at_least)$|^(fbar_not_due|form_8938_under_limits)\.provisional$/,
  problem: /^(document_box_missing|box_not_readable)\.[^.]+\.\w+$|\.(named|current|ytd)$|^document_kind_not_covered\.split_year$|^first_year_choice_waits\.(open|late|open_late)$|^share_pay_not_on_w2\.paystub$|^item_not_covered\.interest_or_dividends$|^deposit_money_not_entered\.long_deposit$|^deposit_counted_twice\.(ended|both)$/,
  unable: /^document_kind_not_compared\.(named|waits)$/,
  next: /^file_fbar\.(extended|late)$/,
  diff: /^(share_cost_as_printed\.added|documents_differ\.named|other|follows\.(unchecked|too)|age_or_blindness\.hint|child_credit_used|(state_tax_limit_reduced|itemized_over_state_tax_limit)\.half|seems)$/,
};

test.each(Object.keys(codes))("every code of %s has a text that uses only what is sent with it", (area) => {
  for (const [code, params] of Object.entries(codes[area]!)) {
    const key = `${area}.${code}`;
    expect(texts, key).toHaveProperty([key]);
    // What a cost is made of is put together from the parts that there are.
    const made = key === "note.share_cost" ? ["parts"] : [];
    for (const name of placeholders(key)) expect([...params, ...made, ...(BESIDE[area] ?? [])], `${key} {${name}}`).toContain(name);
  }
});

test.each(Object.keys(codes))("no text of %s is left without a code", (area) => {
  const inner = Object.keys(codes).filter((a) => a.startsWith(`${area}.`));
  const known = codes[area]!;
  for (const key of mine.filter((k) => k.startsWith(`${area}.`) && !inner.some((a) => k.startsWith(`${a}.`)))) {
    const code = key.slice(area.length + 1);
    if (code === "other" || code.startsWith("name.") || EXTRA[area]?.test(code)) continue;
    expect(Object.keys(known), key).toContain(code);
  }
});

/** These days hang on nothing that can be open, so they are over or they are not. */
const CERTAIN = ["refund_claim_joint", "filed_on_time", "fica_claim", "refund_claim_payment"];
test("a date says what is still possible, before it, after it, and while it can still be a later one", () => {
  for (const code of Object.keys(codes.deadline!))
    for (const when of ["passed", "ahead", ...(CERTAIN.includes(code) ? [] : ["unsure"])]) expect(texts).toHaveProperty([`deadline.${code}.${when}`]);
});

test("a last day says that it counts itself, and an open one never that all is over", () => {
  // The day that interest runs from is no last day.
  for (const code of Object.keys(codes.deadline!).filter((c) => !["filed_on_time", "interest_from"].includes(c))) {
    expect(texts[`deadline.${code}.ahead`], code).toMatch(/including that day/);
    expect(chinese[`deadline.${code}.ahead`], code).toMatch(/含当天/);
    if (CERTAIN.includes(code)) continue;
    expect(texts[`deadline.${code}.unsure`], code).toMatch(/one of the points below/);
    expect(chinese[`deadline.${code}.unsure`], code).toMatch(/符合下面某一条/);
    expect(texts[`deadline.${code}.unsure`], code).not.toMatch(/too late|no longer/);
    expect(chinese[`deadline.${code}.unsure`], code).not.toMatch(/太晚|不能/);
  }
  for (const key of ["results.next.pay_by", "amendment.step.pay_by", "results.form.joint_until"]) {
    expect(texts[key], key).toMatch(/\{date\}, including that day/);
    expect(chinese[key], key).toMatch(/\{date\}之前（含当天）/);
  }
});

test("the next working day after a weekend is no day to rely on for an amended return", () => {
  expect(texts["deadline.later.weekend"]).toMatch(/only for a first return.*nothing about an amended return, so do not rely on/);
  expect(chinese["deadline.later.weekend"]).toMatch(/只对.*第一次提交.*没有提到更正申报，所以不要依赖/);
});

test("every calculation step has a text", () => {
  for (const step of fixture.steps) expect(texts).toHaveProperty([`op.${step}`]);
  const known = [...fixture.steps, "other"];
  for (const key of mine.filter((k) => k.startsWith("op."))) expect(known).toContain(key.slice(3));
});

const ASKED_OF_DEPENDENTS = /^q\.(can_be_claimed|relation|lived_with_you|lived_with_you_in_us|permanently_disabled|has_itin_or_atin|has_ssn|care_expenses|care_paid_to_family|lived_all_year|placed_by_agency|supports_self|joint_return|income_under_limit|paid_most_support|released_to_other_parent|who_comes_first|multiple_support)\./;

// Pub. 596 (2025), Example 7: a parent whose own income is too high for the credit still comes before a person with a lower AGI.
test("a parent comes first for a stepchild also where that parent would get nothing", () => {
  const hint = "q.who_comes_first.option.other_parent_first.hint.not_a_parent";
  expect(texts[hint]).toContain("It does not matter whether that parent would get any of these");
  expect(texts[hint]).not.toContain("or could");
  expect(chinese[hint]).toContain("能不能拿到这些并不重要");
  expect(chinese[hint]).not.toContain("可以申请");
});

test("every question has its words", () => {
  for (const q of fixture.questions) {
    for (const part of ["name", "prompt", "why"]) expect(texts, q.id).toHaveProperty([`q.${q.id}.${part}`]);
    if (["money", "amounts"].includes(q.control) && q.stored) expect(texts, q.id).toHaveProperty([`q.${q.id}.help`]);
    for (const option of q.options) expect(texts, q.id).toHaveProperty([`q.${q.id}.option.${option}`]);
  }
  const options = (id: string) =>
    mine.filter((k) => k.startsWith(`q.${id}.option.`) && !k.endsWith(".hint")).map((k) => k.split(".")[3]);
  expect(options("other_items").sort()).toEqual([...fixture.other_items].sort());
  expect(options("itemized_amounts").sort()).toEqual([...fixture.itemized].sort());
  const known = [...fixture.questions.map((q) => q.id), "filing_status", "has_ssn"];
  for (const key of mine.filter((k) => k.startsWith("q."))) expect(known, key).toContain(key.split(".")[1]);
});

test("each rule about who can list a person has its own help, and none lets the first return decide", () => {
  for (const catalog of [texts, chinese])
    for (const rule of ["own_child", "other_child", "elsewhere", "no_parent_elsewhere", "relative"]) {
      const help = catalog[`q.can_be_claimed.help.${rule}`]!;
      expect(help, rule).toMatch(/\{name\}/);
      expect(help, rule).not.toMatch(/^Answer no if someone else lists|^如果别人把/);
    }
});

test("where the law and the words of a form differ for a married head of household, a stop names both", () => {
  // IRC 55(d)(1) against Form 6251, line 5, and 163(h)(3)(B)(ii) and (F) against Schedule A, line 8, and Pub. 936.
  for (const [catalog, half, whole] of [[texts, "$375,000", "$750,000"], [chinese, "37.5 万", "75 万"]] as const) {
    for (const key of ["problem.mortgage_interest_limit_while_married", "q.mortgage_fully_deductible.help"])
      for (const said of [half, whole, "936", "Schedule A"]) expect(catalog[key], key).toContain(said);
    for (const said of ["{exemption}", "{amount}", "Form 6251"]) expect(catalog["problem.alternative_minimum_tax_while_married"]).toContain(said);
  }
});

test("half of a limit is also for a head of household who is married", () => {
  // "A separate return includes a return claiming married filing separately, single, or head of household": Pub. 501 (2025), p. 8.
  for (const code of ["state_tax_limit_reduced", "itemized_over_state_tax_limit"]) {
    expect(texts[`diff.${code}.half`], code).toMatch(/married.*Head of household/);
    expect(chinese[`diff.${code}.half`], code).toMatch(/已婚.*户主/);
  }
});

test("time at home is counted from a birth or a placement and until a death", () => {
  // "or if the person was an eligible foster child placed with you during 2025 ... more than half the time since the person was
  // adopted or placed with you": Instructions for Form 1040 (2025), p. 21, and pp. 15 and 43.
  for (const id of ["lived_with_you", "lived_with_you_in_us", "lived_all_year"]) {
    expect(texts[`q.${id}.help`], id).toMatch(/born, adopted or died in \{year\}, or was placed with you in \{year\} as a foster child or for adoption/);
    expect(chinese[`q.${id}.help`], id).toMatch(/出生、被收养或去世的，或者是在 \{year\} 年作为寄养子女或待收养的孩子安置到你家/);
  }
  expect(texts["q.paid_home_cost.help.dependent"]).toMatch(/died/);
  expect(texts["q.lived_all_year.why.own_child"]).toMatch(/Qualifying surviving spouse/);
});

const OF_A_PAY_STUB = ["job_goes_on", "job_last_day", "pay_frequency", "usual_gross_pay", "last_pay_day"];

test("a question about a pay stub says which one", () => {
  for (const id of OF_A_PAY_STUB) {
    expect(fixture.questions.map((q) => q.id)).toContain(id);
    expect(placeholders(`q.${id}.prompt`), id).toContain("document");
  }
});

const OF_A_SALE = ["share_source", "share_price_paid", "adjusted_cost", "share_value", "share_count", "share_split", "taxed_as_pay", "plan_under_423",
  "section_83b_copy", "grant_work_abroad", "small_company_shares", "loss_in_a_lot", "replacement_shares", "replacement_in_ira", "split_in_the_year", "split_day", "wash_sale_in_cost", "earlier_wash_sale", "last_year_loss_in_every_share", "taken_last_year", "same_company"];

test("a question about one sale says which one, in its first words", () => {
  for (const id of OF_A_SALE) {
    expect(fixture.questions.map((q) => q.id)).toContain(id);
    for (const catalog of [texts, chinese]) expect(catalog[`q.${id}.prompt`], id).toContain("{document}");
  }
});

test("the question about other shares names what people forget: RSUs, the same day, the spouse and an IRA", () => {
  // Rev. Rul. 2008-5 for the IRA, Pub. 550 (2025), ch. 4, for the spouse.
  for (const word of [/RSU/, /spouse/, /IRA/, /vest/i, /together/]) expect(texts["q.replacement_shares.help"]).toMatch(word);
  for (const word of [/RSU/, /配偶/, /IRA/, /归属日历/, /同一批/]) expect(chinese["q.replacement_shares.help"]).toMatch(word);
  expect(texts["q.replacement_shares.prompt"]).toMatch(/30 days before.*30 days after/);
  expect(chinese["q.replacement_shares.prompt"]).toMatch(/前 30 天.*之后 30 天/);
});

test("what a cost is made of names only the parts that there are, and what a share cost", () => {
  for (const [language, t] of [["en", (key: MessageKey, params?: Params) => translate("en", key, params)], ["zh", (key: MessageKey, params?: Params) => translate("zh", key, params)]] as const) {
    const words = makeWords(t as never, language, { id: "r_1", year: 2025, documents: [] });
    const cost = (params: object) => words.say("note", { code: "share_cost", params: { document_id: "d", printed: "0.00", each: "120.00", on_return: "0.00", added: "0.00", ...params } });
    const plain = cost({ cost: "12000.00", paid: "0.00", pay: "12000.00" });
    expect(plain).toContain(t("note.share_cost.pay", { amount: "$12,000" }));
    expect(plain).toContain("$120");
    expect(plain).not.toMatch(/\$0 (that|of)|你付的/);
    // 150 of the pay stands on line 8k, and a loss of 200 came along.
    const moved = cost({ cost: "1350.00", paid: "850.00", pay: "300.00", on_return: "150.00", added: "200.00", printed: null });
    for (const [part, amount] of [["paid", "$850"], ["pay", "$150"], ["on_return", "$150"], ["added", "$200"]] as const)
      expect(moved).toContain(t(`note.share_cost.${part}`, { amount }));
    expect(moved).toContain(t("note.share_cost.no_cost"));
    const both = words.say("problem", { code: "facts_contradict", params: { document_id: "d", person: "d", boxes: ["1g"], questions: ["replacement_shares"] } });
    expect(both).toContain("1g");
    expect(both).toContain(t("q.replacement_shares.name"));
    // The same of a cost on a return that was sent: a loss that moved in has its own words.
    const printed = { documents: ["d"], printed: "3000.00", cost: "7360.00", pay: "3860.00" };
    for (const [added, area, key] of [["0.00", "diff", "diff.share_cost_as_printed"], ["500.00", "diff", "diff.share_cost_as_printed.added"]] as const)
      expect(words.say(area, { code: "share_cost_as_printed", params: { ...printed, added } })).toBe(words.fill(key, { ...printed, added }));
    const line = { form: "f1040", line: "7a", as_filed: "0.00", recomputed: "-500.00", difference: "500.00", refs: [] };
    const head = (added: string) => cause(words, { ...line, reasons: [{ code: "share_cost_as_printed", params: { ...printed, added } }] } as never);
    expect(head("500.00")).toContain("$500");
    expect(head("0.00")).not.toMatch(/\$0\b|wash|洗售/i);
    expect(words.say("note", { code: "wash_sale_keep", params: { document_id: "d", amount: "10.00", shares: "5", days: 0 } })).not.toMatch(/\b0\b/);
  }
});

test("a question names only what the page knows", () => {
  const special: Record<string, string[]> = {
    same_document: ["document", "other"],
    student_wages_on_w2: ["document"],
    ...Object.fromEntries(OF_A_SALE.map((id) => [id, ["document"]])),
    taxed_as_pay: ["document", "from_year", "limit"],
    same_company: ["document", "company", "others"],
    ...Object.fromEntries(["replacement_shares", "split_in_the_year", "split_day", "taken_last_year"].map((id) => [id, ["document", "first", "last"]])),
    ...Object.fromEntries(["interest_credits", "deposit_ended_early", "deposit_earlier_years", "deposit_money_after", "deposit_in_balance", "deposit_interest_in_account"].map((id) => [id, ["document"]])),
    foreign_interest_checked: ["document", "first", "last", "percent"],
    foreign_accounts_over_day_limit: ["limit"],
    loan_in_own_name: ["document"],
    student_arrival_in_time: ["from_year"],
    same_job: ["document", "other"],
    income_under_limit: ["limit"],
    ...Object.fromEntries(OF_A_PAY_STUB.map((id) => [id, ["document"]])),
  };
  for (const key of mine.filter((k) => k.startsWith("q."))) {
    const allowed = ["year", "next", ...(special[key.split(".")[1]!] ?? [])];
    if (key.includes(".dependent") || ASKED_OF_DEPENDENTS.test(key)) allowed.push("name");
    for (const name of placeholders(key)) expect(allowed, key).toContain(name);
  }
});

test("on a joint return the words name the spouse", () => {
  const joint = ["other_items", "itemized_amounts", "estimated_tax_paid", "overpayment_applied", "extension_paid", "foreign_account_income",
    "foreign_account_products", "foreign_accounts_all_entered", "foreign_interest_left_out",
    "foreign_accounts_over_10000", "foreign_trust", "capital_loss_carryover_short", "capital_loss_carryover_long"];
  const couple = ["foreign_accounts", "itemizable_items", "estimated_payments", "extension", "prior_year_overpayment_applied"];
  for (const key of [...joint.map((id) => `q.${id}.prompt.joint`), ...couple.map((id) => `q.${id}.prompt.couple`)]) {
    expect(texts[key], key).toMatch(/you.*spouse|either of you/);
    expect(chinese[key], key).toMatch(/配偶|两人/);
  }
});

const CHOICES = ["treaty_exemption", "treaty_standard_deduction", "treaty_investment_rates", "first_year_choice", "foreign_tax_credit", "joint_choice"];

test("an election or a treaty claim explains both sides evenly", () => {
  const twoWays = fixture.questions.filter((q) => q.options.some((o) => o.startsWith("do_not_"))).map((q) => q.id);
  expect(twoWays.sort()).toEqual([...CHOICES].sort());
  for (const q of fixture.questions.filter(({ id }) => CHOICES.includes(id))) {
    for (const catalog of [texts, chinese]) {
      const hints = q.options.map((o) => catalog[`q.${q.id}.option.${o}.hint`] ?? "");
      const [short, long] = hints.map((h) => h.length).sort((a, b) => a - b);
      expect(short, q.id).toBeGreaterThan(0);
      expect(long! / short!, q.id).toBeLessThan(4);
      for (const text of [...hints, catalog[`q.${q.id}.help`]!, catalog[`q.${q.id}.why`]!])
        expect(text, q.id).not.toMatch(/recommend|should|better|best|advis|建议|最好|应该|推荐|更划算/i);
    }
  }
});

test("the First-Year Choice comes with its conditions, its time limit and what each side gives up", () => {
  const says = (key: string, english: RegExp[], han: RegExp[]) => {
    for (const words of english) expect(texts[key], key).toMatch(words);
    for (const words of han) expect(chinese[key], key).toMatch(words);
  };
  says("q.first_year_choice.help",
    [/31 days in a row/, /75%/, /sent only after the day test for \{next\} is met/, /Form 4868/, /generally does not count/],
    [/连续待满 31 天/, /75%/, /等 \{next\} 年的天数达到要求以后才能寄出/, /Form 4868/, /一般不算数/]);
  says("q.first_year_choice.option.make.hint",
    [/lower rates/, /whole world/, /no standard deduction/, /signed statement/], [/税率较低/, /全世界/, /不能用标准扣除/, /签名的声明/]);
  says("q.first_year_choice.option.do_not_make.hint",
    [/only income from the US/, /fewer kinds of deductions/, /30%/], [/只为来自美国的收入/, /能扣的项目较少/, /30%/]);
  says("choice.first_year_choice.body", [/without the standard deduction/, /31 days/], [/不能用标准扣除/, /31 天/]);
  for (const [key, text] of [...Object.entries(texts), ...Object.entries(chinese)].filter(([key]) => key.includes("first_year_choice")))
    expect(text, key).not.toMatch(/both (choices )?are (allowed|fine)|either is fine|(两种|两个)(选择)?都(可以|行)/i);
});

test("the five years of a student are not said to be without exception", () => {
  expect(texts["reason.student_limit_reached"]).toMatch(/exception.+do not intend to live in the US permanently.+rules of the visa.+TaxFill does not decide/);
  expect(chinese["reason.student_limit_reached"]).toMatch(/例外.+不打算长期住在美国.+遵守签证规定.+TaxFill 不判断/);
});

test("the filing date asked for is the day the return was sent, not the day it was accepted", () => {
  expect(texts["history.filed_on_help"]).toMatch(/the day it was sent.+electronic postmark.+before the IRS accepted it/);
  expect(chinese["history.filed_on_help"]).toMatch(/发送的那天.+Electronic postmark.+比国税局接受的日期早/);
});

test("law that is not settled is the person's own position", () => {
  for (const key of ["note.treaty_student_work_is_your_position", "note.state_tax_on_exempt_wages_left_out", "note.wa_cares_not_deducted",
    "diff.wa_cares_deducted", "q.wages_while_student.help"]) {
    expect(texts[key], key).toMatch(/your own position/);
    expect(chinese[key], key).toMatch(/你自己的立场/);
  }
});

test("every line has a name in both languages, and no name is left over", () => {
  const used = new Set<string>();
  const forms = [[2025, fixture.lines], [2026, fixture.lines_2026]] as const;
  for (const [year, lines] of forms.flatMap(([year, all]) => Object.entries(all).map((entry) => [year, entry] as const)))
    for (const line of lines[1]) {
      const at = `${lines[0]}.${line} (${year})`;
      const found = lineName(lines[0], line, year);
      expect(found, at).toBeDefined();
      used.add(found!.name);
      if (found!.column) used.add(found!.column);
      expect(Object.keys(found!.params), at).toEqual(placeholders(found!.name));
    }
  for (const key of Object.keys(linesEn)) expect(used, key).toContain(key);
  for (const [form, lines] of Object.entries(fixture.key_lines)) for (const line of lines) expect(lineName(form, line, 2025)).toBeDefined();
});

test("a line that only got another number keeps its name", () => {
  // The engine's own table of the lines that moved. These hold something else than before, or name the lines that they add.
  const changed = ["sched_2.medicare_on_wages", "sched_2.other_additional", "f8959.for_schedule_2", "sched_a.gifts", "f1040.child_credit_income",
    "f1040nr.child_credit_income"];
  for (const [form, rows] of Object.entries(fixture.moved as Record<string, Record<string, string[]>>))
    for (const [name, [before, now]] of Object.entries(rows)) {
      const same = lineName(form, before!, 2025)!.name === lineName(form, now!, 2026)!.name;
      expect(same, `${form}.${name}`).toBe(!changed.includes(`${form}.${name}`));
    }
  expect(lineName("f1040", "13b", 2026)!.name).toBe("line.f1040.13a");
  expect(lineName("sched_2", "15", 2026)!.name).toBe("line.sched_2.income_taxes");
  expect(lineName("sched_1a", "16c.iii", 2026)).toEqual({ name: "line.sched_1a.16.iii", params: { n: 3 } });
});

test("a table's line has its column, and a second copy the names of the first", () => {
  expect(lineName("sched_nec", "2c.c", 2025)).toEqual({ name: "line.sched_nec.2c", column: "column.sched_nec.c", params: {} });
  expect(lineName("sched_nec", "9c", 2025)).toEqual({ name: "line.sched_nec.9", column: "column.sched_nec.c", params: {} });
  expect(lineName("sched_nec", "16.row2.f", 2025)).toEqual({ name: "line.sched_nec.16", column: "column.sched_nec.16.f", params: { n: 2 } });
  expect(lineName("sched_d", "8a.h", 2025)).toEqual({ name: "line.sched_d.8a", column: "column.h", params: {} });
  expect(lineName("f8949_2", "long_term.1.row03.h", 2025)).toEqual({ name: "line.f8949.long_term.1", column: "column.h", params: { n: 3 } });
  expect(lineName("sched_b", "interest_12.amount", 2025)).toEqual({ name: "line.sched_b.interest", params: { n: 12 } });
  expect(lineName("1040-NR", "25g", 2025)).toEqual({ name: "line.f1040nr.25g", params: {} });
  expect(lineName("f1040", "8b", 2025)).toBeUndefined();
  expect(lineName("f1040", "99", 2025)).toBeUndefined();
});

test("every form has a name", () => {
  for (const form of fixture.forms) {
    expect(texts).toHaveProperty([`form.${formKey(form)}`]);
    expect(texts).toHaveProperty([`form.short.${formKey(form)}`]);
    // The official English name stands in both languages.
    for (const catalog of [texts, chinese]) expect(catalog[`form.${form}`]).toContain(texts[`form.short.${form}`]);
  }
});

test("the results, the refusals and the draft have their words", () => {
  const all = (area: string, names: string[]) => {
    for (const name of names) expect(texts).toHaveProperty([`${area}.${name}`]);
  };
  all("results.summary", fixture.summary.flatMap((code) => [code, `${code}.body`]));
  all("results.fica", fixture.fica_summary);
  all("results.checked", fixture.checked);
  all("questions.place", fixture.places);
  all("questions.note", fixture.question_notes);
  all("about", fixture.about);
  all("oi_item", fixture.oi_items.map((item) => item.split(".")[0]!));
  all("amendment.role", fixture.roles);
  all("amendment.settlement", fixture.settlement);
  all("code", fixture.errors);
});

test("the words put into a sentence exist", () => {
  for (const kind of fixture.treaty_income) expect(texts).toHaveProperty([`treaty_income.${kind}`]);
  for (const status of ["resident", "nonresident", "dual_status"]) expect(texts).toHaveProperty([`residency.${status}`]);
});

test("no verdict on the checkup's texts (ADR-0003)", () => {
  for (const key of [...mine, ...Object.keys(resultsEn)]) {
    expect(texts[key], key).not.toMatch(/\b(correct|correctly|right|ready to file)\b|guarantee/i);
    expect(chinese[key], key).not.toMatch(/正确|可以提交|可以(直接)?报税了|保证|没有问题/);
  }
});

test("a person who is no dependent is told the rule behind the answer", () => {
  for (const [language, rule] of [["en", /Canada or Mexico/], ["zh", /加拿大或墨西哥/]] as const) {
    const words = makeWords((key, params) => translate(language, key, params), language, { id: "r_1", year: 2025, documents: [] });
    const said = (question: string) => words.packetNote({ code: "not_a_dependent", params: { person: "dependent_1", question } });
    expect(said("us_status")).toMatch(rule);
    const all = ["us_status", "supports_self", "joint_return", "lived_all_year", "lived_with_you", "income_under_limit", "paid_most_support", "relation", "can_be_claimed"];
    for (const question of all) expect(said(question), question).toContain(translate(language, `dependents.rule.${question}` as never));
  }
});
