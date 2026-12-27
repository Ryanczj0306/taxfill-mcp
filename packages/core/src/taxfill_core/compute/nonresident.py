"""Form 1040-NR for one person who was a nonresident all of the year: the rules shared by ``nonresident_wages`` and
``nonresident_income``.

Read 2026-12-22. "i1040nr" is the Instructions for Form 1040-NR (2025). The draft for 2026 (Dec 10, 2026), read 2026-12-23,
keeps these rules; what it adds is under "From 2026 on".

* Wages: i1040nr pp. 17-18, line 1a. Wages a treaty exempts are left off line 1a and go on line 1k and Schedule OI item L
  (p. 19), with the part on Form 1042-S first (Example 1) and the rest taken out of Form W-2, box 1 (Example 2).
* Deductions: itemized only (Schedule A (Form 1040-NR), pp. 39-42). A student from India may take the standard deduction
  instead (Article 21(2); i1040nr pp. 20-21, Pub. 519 (2025) Worksheet 5-1, pp. 39-40).
* Investments. A nonresident whose only U.S. business is a job does not have effectively connected dividends, interest or
  gains (Pub. 519 (2025) pp. 26-27: work in the U.S. is a business, trading for one's own account is not). So a
  1099-DIV or 1099-B given to a nonresident belongs on Schedule NEC (i1040nr pp. 19-20, lines 3b and 7a, Exceptions), not
  on lines 3b and 7a. The payer used a 1099 because it took the person for a U.S. person; that changes neither the source
  nor the kind of the income. The tax is a flat rate on the gross dividend, qualified or not.
* Bank interest and portfolio interest are not taxed (i1040nr p. 43, Lines 2a Through 2c, Exceptions).
* Gains are taxed only when the person was in the U.S. at least 183 days in the year (i1040nr p. 43, category 4; IRC
  871(a)(2)). Every day of presence counts, also the days of a student that the residency test leaves out: a student can be
  a nonresident with 365 days. And the gain must be from U.S. sources, which for securities depends on the seller's tax
  home (Pub. 519 (2025) p. 20; IRC 865(g)). Losses count against gains and nothing is carried over.
* Treaties: a benefit is applied only when the person claims it. One that is available and not claimed, or not decided yet,
  is a note. Only income that a Form 1042-S already shows as exempt by treaty needs the answer: without one there is no
  telling how to report it.
* The education credits are not open: "Persons filing Form 1040-NR cannot claim education credits" (i1040nr p. 37), nor can
  somebody who was a nonresident for a part of the year (p. 14, Tax credits; Pub. 970 (2025) pp. 11 and 22). So a Form
  1098-T, tuition paid and the answers about both change no figure, and a note says why.
* A student who changed status in the year: China's Article 20 is for a person present "solely for the purpose of his
  education, training", "only for such period of time as is reasonably necessary to complete" it, and Korea's Article 21(1)
  is alike. So only the pay for work done as a student counts toward the yearly limit, and only the person knows it.
  Neither the treaties nor Pub. 901 say whether optional practical training counts: that is the person's position, and a
  note. No source says how India's standard deduction works in such a year, so that claim refuses.
* From 2026 on, gifts of money have two ways (Public Law 119-21; the draft for 2026, line 12b, p. 22, and pp. 44-47): in
  Schedule A, less 0.5% of the income, or on line 12b without Schedule A, up to $1,000 and beside India's standard
  deduction. The return takes the way that deducts more. Schedule A's total is cut for an income in the 37% bracket.
* From 2026 on, codes 02 and 04 in box 3a of Form 1042-S also stand beside a rate that is only reduced, so box 3b says
  whether a payment was exempt (Instructions for Form 1042-S (2026), pp. 1 and 27-28).
* Dependents, and with them the child tax credit, belong to residents of Canada and Mexico as on Form 1040 (the draft for
  2026, pp. 18, 23 and 24). They are worked for the forms from 2026 on. Residents of South Korea and
  students from India have them on narrower terms (Pub. 519 (2025), ch. 5), which refuse; everybody else has none.

Alternative minimum tax is not figured because it cannot apply here: the only add-back is state tax within its limit, and
the regular tax is higher everywhere in reach (test_compute_nonresident.py scans it)."""
from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from taxfill_core import calc
from taxfill_core.compute import common, credits, deductions, employer_stock, foreign_interest, household, shared, w2
from taxfill_core.compute.engine import ANY_BOX, YEARS, Check, block, law, money, source
from taxfill_core.compute.lines import printed
from taxfill_core.compute.models import ComputedReturn, FactDocument, Note, Outcome, Problem, Ref, ReturnFacts
from taxfill_core.compute.questions import SHARE_ANSWERS, Question
from taxfill_core.compute.shared import PAYMENTS, boxes, check_words, entered
from taxfill_core.compute.sheet import Sheet, answer, box, line
from taxfill_core.knowledge import Citation, list_treaty_countries, load_treaty, normalize_treaty_country
from taxfill_core.schedule_a import salt_limit, work_schedule_a

__all__ = [
    "ANSWERS", "INCOME_DOCUMENTS", "ON_W2", "QUESTIONS", "STUDENT_WAGES", "WAGE_DOCUMENTS", "as_family", "as_student", "ask_arrival", "check", "check_investments",
    "SCHOOL_ANSWERS", "SCHOOL_COSTS", "SCHOOL_FORM", "compute", "has_investments", "investment_rates", "is_nonresident_return", "offer", "pay_slip",
    "schedule_nec", "school_notes", "slip_kind", "statuses", "total_itemized",
]

ME = "taxpayer"
F, NEC, OI, SA = "f1040nr", "sched_nec", "sched_oi", "sched_a_nr"
STATUSES = ("single", "married_filing_separately")

# Form 1042-S, box 1 (income) and box 3a (chapter 3 exemption), 2025 and 2026.
_NEC_CODES = {"01": "interest", "06": "dividends", "10": "royalties_industrial", "11": "royalties_film_tv",
              "12": "royalties_copyright"}
_WAGE_CODES = ("18", "20")  # dependent personal services; studying and training
_ROYALTIES = {"industrial": "royalties_industrial", "film_tv": "royalties_film_tv", "copyright": "royalties_copyright"}
# Schedule NEC: the line of each kind, without its column.
_LINES = {"dividends": "1a.", "interest": "2c.", "royalties_industrial": "3", "royalties_film_tv": "4",
          "royalties_copyright": "5", "capital_gains": "9"}
_COLUMNS = {Decimal("0.10"): "a", Decimal("0.15"): "b", Decimal("0.30"): "c"}

_SLIP = frozenset({"1", "2", "3a", "3b", "4a", "7a", "10", "13b"})
WAGE_DOCUMENTS: dict[str, frozenset[str] | None] = {
    "W-2": w2.BOXES | {"7", "14b"}, "1042-S": _SLIP, "1098-E": frozenset({"lender_name", "1"}), "1095-B": ANY_BOX, "1095-C": ANY_BOX,
    "paystub": ANY_BOX, "1098-T": ANY_BOX, **shared.INFORMING, "1099-G": frozenset({"payer_name", "2"}),
    **dict.fromkeys(foreign_interest.DOCUMENTS, ANY_BOX),  # not taxed here
}
# What a nonresident, for all of the year or a part, tells about school in vain.
SCHOOL_FORM, SCHOOL_COSTS = "1098-T", "education_costs"
SCHOOL_ANSWERS = frozenset({"education_expenses", "aotc_claimed_four_years", "half_time_toward_degree", "finished_four_years",
                            "drug_felony", "credits_disallowed_before"})
# Left out, so a filled box refuses: capital gain distributions, returned capital, foreign tax, other boxes of a 1099.
_INVESTMENTS: dict[str, frozenset[str] | None] = {
    "1099-DIV": frozenset({"payer_name", "1a", "1b", "4", "5", "7"}),  # 7 brings no credit: Pub. 519 (2025), p. 42
    "1099-INT": frozenset({"payer_name", "1", "3", "4"}),
    "1099-MISC": frozenset({"payer_name", "2", "4"}),
    "1099-B": frozenset({"payer_name", "applicable_8949_checkbox", "1a", "1b", "1c", "1d", "1e", "2_short_term",
                         "2_long_term", "4", "5", "6_gross_proceeds", "6_net_proceeds", "12", "1g"}),
}
INCOME_DOCUMENTS = {**WAGE_DOCUMENTS, **_INVESTMENTS}

_CHOICE = ("claim", "do_not_claim")
STUDENT_WAGES = "wages_while_student"
ON_W2 = "student_wages_on_w2"
HOMES = ("canada", "mexico", "korea", "india", "other")
QUESTIONS = (
    Question("worked_outside_us", "yes_no"),            # any of these wages for work done outside the U.S.
    # In a year with a change of status: the part of W-2 box 1 and of Form 1042-S wages for work done while a student.
    Question(STUDENT_WAGES, "money", (Decimal("0.00"),)),
    Question(ON_W2, "money", (Decimal("0.00"),)),       # of that, the part in box 1 of one Form W-2; the person is its id
    Question("treaty_standard_deduction", "choice", ("do_not_claim",), _CHOICE, without="treaty_not_claimed"),
    Question("spouse_itemizes", "yes_no"),               # also asked by resident_common, as are the next two
    Question("charity_not_cash", "money", (Decimal("0.00"),)),
    Question("charity_not_public", "money", (Decimal("0.00"),)),  # of the gifts, what line 12b leaves out: IRC 170(p)
    Question("treaty_investment_rates", "choice", ("do_not_claim",), _CHOICE, without="treaty_not_claimed"),
    Question("dividends_from_us_companies", "yes_no", (True, False)),
    Question("interest_from_bank_deposits", "yes_no", (True, False)),
    Question("foreign_status_certified", "yes_no", (True, False)),   # Form W-8BEN given to the payer
    Question("royalty_type", "choice", (), (*_ROYALTIES, "other")),  # for use in the U.S.
    Question("tax_home_in_us", "yes_no", (True, False)),
    Question("stay_over_a_year", "yes_no", (True, False)),  # of somebody who sold shares of an employer in the first year here
    # Only of somebody with dependents: where the home is, whatever the passport says. Pub. 519 (2025), ch. 5, Dependents.
    Question("home_country", "choice", HOMES, HOMES),
    Question("first_year_choice", "choice", ("do_not_make",), ("make", "do_not_make")),
)
# Asked by dual_status_wages after the First-Year Choice. They only divide income that is on the documents, so once the
# choice is taken back their answers change nothing here. "Yes" to first_year_choice_last_year is not among them and
# refuses: that choice made the person a resident last year.
_OF_THE_CHOICE = (
    "nonresident_period_wages", "nonresident_period_withholding", "nonresident_period_state_tax",
    "nonresident_period_interest", "nonresident_period_dividends", "nonresident_period_qualified_dividends",
    "nonresident_period_other_withholding")
ANSWERS = frozenset({
    "any_job", "any_w2", "birth_date", "blind", "claimed_as_dependent", "other_items", "marketplace_insurance", "foreign_accounts",
    "itemizable_items", "itemized_amounts", *PAYMENTS, *PAYMENTS.values(), "w2_box14", "full_time_student",
    "treaty_exemption", *(q.id for q in QUESTIONS), "student_arrival_in_time", "ssn_valid_for_work", "main_home_in_us", "eic_child_of_another", "eic_other_has_to_file",
    "eic_disallowed_before", "citizen_or_work_authorized", "citizen_or_qualified_alien", *_OF_THE_CHOICE, *SCHOOL_ANSWERS,
    "qualified_overtime", "qualified_tips", "itemized_refund_year", "foreign_pay_for_us_work", "loan_in_own_name",
    "sold_employer_stock", "incentive_shares_kept", *SHARE_ANSWERS, *foreign_interest.ANSWERS,
})


# ── treaty data ──────────────────────────────────────────────────────────────
class Rate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rate: Decimal | None  # None: the treaty has no single rate for this kind
    article: str


class InvestmentIncome(BaseModel):
    """``investment_income`` of a treaty file: the highest U.S. rate for an individual."""

    model_config = ConfigDict(extra="forbid")
    dividends: Rate
    interest: Rate
    royalties_industrial: Rate
    royalties_film_tv: Rate
    royalties_copyright: Rate
    capital_gains: Rate
    notes: str
    citation: Citation


def _shipped(facts: ReturnFacts) -> str | None:
    """The key of the person's treaty file, or None when there is none here."""
    if facts.residency.country is None:
        return None
    key = normalize_treaty_country(facts.residency.country)
    return key if key in list_treaty_countries() else None


def investment_rates(country: str, base_dir: Path | None = None) -> InvestmentIncome:
    return InvestmentIncome.model_validate((load_treaty(country, base_dir=base_dir).model_extra or {})["investment_income"])


# ── reading the facts ────────────────────────────────────────────────────────
def _of(facts: ReturnFacts, *kinds: str) -> list[FactDocument]:
    return [d for d in facts.documents if d.kind in kinds]


def _says(facts: ReturnFacts, question: str) -> Any:
    return facts.answers.get(f"{ME}.{question}")


def _sum(amounts: Iterable[Decimal]) -> Decimal:
    return sum(amounts, Decimal(0))


def _rule(facts: ReturnFacts) -> dict[str, Any]:
    return block(facts.year, "nonresident_income")


def _new_list(year: int, key: str, name: str) -> list[str]:
    """What a rule covers that the forms of 2025 do not have. Empty for that year."""
    return [] if printed(F, "gifts", year) is None else block(year, "nonresident_new_rules")[key][name]


def _new_source(year: int, key: str) -> Citation:
    """Where a rule is printed that the forms of 2025 have no line for."""
    return Citation.model_validate(block(year, "nonresident_new_rules")[key])


def _statutory(facts: ReturnFacts) -> Decimal:
    return Decimal(str(_rule(facts)["statutory_rate"]))


def _inputs(facts: ReturnFacts) -> dict[str, Any]:
    """What the residency was settled on."""
    return (facts.residency.result or {}).get("inputs") or {}


def _days(facts: ReturnFacts, year: int) -> int | None:
    """Days actually present, those of an exempt student or scholar included."""
    days = _inputs(facts).get("days_by_year") or {}
    return days.get(str(year), days.get(year))


def _exempt_kinds(facts: ReturnFacts) -> list[str]:
    """'student' or 'teacher_trainee' when the residency test left days of this year out."""
    records = ((facts.residency.result or {}).get("exempt_years") or {}).get("records") or ()
    return [c for r in records if r["year"] == facts.year and r["exempt"] for c in r["categories"]]


def statuses(facts: ReturnFacts) -> list[str]:
    return [s.strip().upper() for s in facts.residency.statuses_in_year]


def as_student(status: str) -> bool:
    return status.startswith(("F-1", "M-1")) or status.startswith(("J-1", "Q-1")) and "STUDENT" in status


def as_family(status: str) -> bool:
    """F-2, J-2, M-2 or Q-3: the residency test leaves their days out like the student's, but a treaty's student article is
    for the student."""
    return calc.FICA_DEPENDANT_STATUS_RE.match(status) is not None


def _changed_status(facts: ReturnFacts) -> bool:
    """Whether the person was something else than a student for a part of the year."""
    return any(not as_student(s) for s in statuses(facts))


def _two_digits(document: FactDocument, name: str) -> str:
    return str(document.boxes.get(name) or "").strip().zfill(2)


def _withheld_at(document: FactDocument) -> Decimal | None:
    """Form 1042-S, box 3b, in percent. None when it is blank or no number."""
    try:
        rate = Decimal(str(document.boxes.get("3b") or "").strip().rstrip("% "))
    except InvalidOperation:
        return None
    return rate if rate.is_finite() else None


def _exemption(year: int, document: FactDocument) -> str:
    """Form 1042-S, box 3a. "" when the payment was not exempt: no code, or one that the year's form also has beside a
    reduced rate."""
    code = _two_digits(document, "3a")
    reduced = code in _codes_beside_a_rate(year) and (_withheld_at(document) or 0) > 0
    return "" if code == "00" or reduced else code


def _codes_beside_a_rate(year: int) -> list[str]:
    return _new_list(year, "exemption_codes_beside_a_rate", "codes") if year in YEARS else []  # an earlier year's papers are only kept


def _exempt_or_reduced(year: int, document: FactDocument) -> bool:
    """Whether box 3a leaves open what the payer did, because it needs box 3b and that is blank or no number."""
    return _two_digits(document, "1") in _NEC_CODES and _exemption(year, document) == "04" and (
        "04" in _codes_beside_a_rate(year) and _withheld_at(document) is None)


def slip_kind(facts: ReturnFacts, document: FactDocument) -> str | None:
    """What a Form 1042-S reports: 'wages' or 'scholarship' (exempt by treaty), 'untaxed' interest, a Schedule NEC kind, or
    None for a combination with no rule here (income connected with a U.S. business, teaching, prizes, pensions)."""
    code, exemption = _two_digits(document, "1"), _exemption(facts.year, document)
    if exemption == "04" and (code in _WAGE_CODES or code == "16"):
        return "scholarship" if code == "16" else "wages"
    if exemption in ("02", "05") and code in ("01", "29"):
        return "untaxed"
    if exemption == "" or exemption == "04" and (code != "06" or _exempt_or_reduced(facts.year, document)):
        return _NEC_CODES.get(code)
    return None


def taxed_scholarship(year: int, document: FactDocument) -> bool:
    """A Form 1042-S with a scholarship that no treaty exempts: no return is worked out with one."""
    return document.kind == "1042-S" and _two_digits(document, "1") == "16" and _exemption(year, document) != "04"


def pay_slip(year: int, document: FactDocument) -> bool:
    """A Form 1042-S with pay from an employer that no treaty exempts: codes 18 to 20. Code 17 is work on one's own account, and
    what a treaty exempts is not subject to withholding on wages (26 CFR 31.3401(a)(6)-1(f))."""
    return document.kind == "1042-S" and _two_digits(document, "1") in ("18", "19", "20") and _exemption(year, document) != "04"


def _slips(facts: ReturnFacts, kind: str) -> list[FactDocument]:
    return [d for d in _of(facts, "1042-S") if slip_kind(facts, d) == kind]


def school_notes(facts: ReturnFacts) -> list[Note]:
    """Why Form 1098-T and tuition bring nothing, and a grant above the tuition: the rest can be taxable income, for a
    nonresident on Form 1042-S (Pub. 970 (2025) ch. 1, Worksheet 1-1)."""
    forms = _of(facts, SCHOOL_FORM)
    if not forms and SCHOOL_COSTS not in (_says(facts, "other_items") or ()) and not _says(facts, "education_expenses"):
        return []
    return [Note(code="education_credit_not_open"), *(
        Note(code="scholarship_above_tuition", params={"document_id": d.id}) for d in forms
        if (money(d, "5") or 0) > (money(d, "1") or 0))]


def has_investments(facts: ReturnFacts) -> bool:
    return bool(_of(facts, *_INVESTMENTS)) or any(
        slip_kind(facts, d) in ("untaxed", *_NEC_CODES.values()) for d in _of(facts, "1042-S"))


def _w2_wages(facts: ReturnFacts) -> Decimal:
    return _sum(boxes(_of(facts, "W-2"), "1").values())


def _slip_wages(facts: ReturnFacts) -> Decimal:
    return _sum(boxes(_slips(facts, "wages"), "2").values())


def offer(facts: ReturnFacts) -> str | None:
    """The treaty benefit for wages within reach. 'wages': an amount calc.treaty_benefit works (students from China and
    Korea, Canada's $10,000). 'standard': the standard deduction of students from India. 'teacher': a teacher or
    researcher article, which is not worked here. 'unread': a country without a treaty file here. None also when the
    years a treaty gives a student are over (Korea)."""
    if facts.residency.country is None:
        return None
    country = _shipped(facts)
    if country is None:
        return "unread"
    treaty, held, kinds = load_treaty(country), statuses(facts), _exempt_kinds(facts)
    student = any(as_student(s) for s in held) or "student" in kinds and not any(as_family(s) for s in held)
    if student and treaty.student is not None:
        if treaty.student.compensation_limit is not None and shared.student_time(facts) != "past":
            return "wages"
        if treaty.student.special_rule is not None:
            return "standard"
    small = treaty.employment_de_minimis
    if small is not None and small.amount is not None:
        deferred = _sum(a or Decimal(0) for d in _of(facts, "W-2") for _, c, a in w2.box12(d) if c in w2.DEFERRALS)
        if 0 < _w2_wages(facts) + deferred + _slip_wages(facts) <= small.amount:
            return "wages"
    if treaty.teacher_researcher is not None and any(s.startswith(("J-1", "Q-1")) for s in held) and not student:
        return "teacher"
    return None


@dataclass(frozen=True)
class _Exempt:
    """Wages a treaty exempts: ``slips`` of them on Forms 1042-S, ``from_w2`` inside Form W-2, box 1."""

    slips: int = 0
    from_w2: int = 0
    article: str = ""
    citations: tuple[Citation, ...] = ()

    @property
    def total(self) -> int:
        return self.slips + self.from_w2


def _by_student_article(facts: ReturnFacts) -> bool:
    """Whether the exemption on offer is the yearly amount of a student (China, Korea), not Canada's $10,000."""
    return offer(facts) == "wages" and load_treaty(_shipped(facts)).student.compensation_limit is not None


def _treaty_wages(facts: ReturnFacts) -> Decimal:
    """The wages a treaty amount is worked on: in a year with a change of status only those earned as a student."""
    if _by_student_article(facts) and _changed_status(facts):
        return _says(facts, STUDENT_WAGES) or Decimal(0)
    return _w2_wages(facts) + _slip_wages(facts)


def _exempt_wages(facts: ReturnFacts) -> _Exempt:
    if offer(facts) != "wages" or _says(facts, "treaty_exemption") != "claim":
        return _Exempt()
    wages, slips = _w2_wages(facts), _slip_wages(facts)
    done = calc.treaty_benefit(facts.residency.country, "student_wages", _treaty_wages(facts), year=facts.year,
                               resident_alien=False)
    on_slips = calc.irs_round(slips)
    return _Exempt(on_slips, max(0, min(done.exempt_amount - on_slips, calc.irs_round(wages))), done.article or "",
                   (done.citation, source(facts.year, "nonresident_wages")))


def _taxed_wages(facts: ReturnFacts) -> int:
    """Form 1040-NR line 1a, the only income in the effectively connected part."""
    return calc.irs_round(_w2_wages(facts)) - _exempt_wages(facts).from_w2


def _own_loans(facts: ReturnFacts) -> list[FactDocument]:
    """Who pays for somebody else's loan has no deduction: Pub. 970 (2025), p. 33."""
    return [d for d in _of(facts, "1098-E") if facts.answers.get(f"{d.id}.loan_in_own_name") is not False]


def _loan_interest(facts: ReturnFacts) -> calc.StudentLoanInterestResult | None:
    paid = _sum(boxes(_own_loans(facts), "1").values())
    if not paid or not _of(facts, "W-2"):  # nothing on lines 1 to 9 to take it from, and Schedule NEC has no deductions
        return None
    return calc.student_loan_interest_deduction(paid, _taxed_wages(facts) + _share_pay(facts), facts.filing_status, facts.year)


def _share_pay(facts: ReturnFacts) -> int:
    """Schedule 1 line 8k: pay in shares of an employer that no Form W-2 has."""
    return calc.irs_round(_shares(facts).off_w2)


def _agi(facts: ReturnFacts) -> int:
    loan = _loan_interest(facts)
    return _taxed_wages(facts) + _share_pay(facts) - (loan.deduction if loan else 0)


# ── state tax ────────────────────────────────────────────────────────────────
def _state_boxes(facts: ReturnFacts) -> dict[tuple[str, str], Decimal]:
    """State and local income tax withheld in the year. Line 1a of Schedule A (Form 1040-NR) names no fund. A contribution to a
    state's fund belongs there as box 17 does: it is a payment "of State income tax" (Rev. Rul. 2025-4, holding 1), allocated to
    the wages it is taken from (26 CFR 1.861-8(e)(6)(i))."""
    return shared.state_tax_boxes(_of(facts, "W-2"))


def _student_wages(facts: ReturnFacts) -> dict[str, Decimal] | None:
    """The part of box 1 of each Form W-2 that a treaty amount is worked on, or None when only the person can say which
    form it is on."""
    paid = {d.id: money(d, "1") or Decimal(0) for d in _of(facts, "W-2")}
    earned = _treaty_wages(facts) - _slip_wages(facts)
    if earned >= sum(paid.values()):
        return paid
    if sum(amount > 0 for amount in paid.values()) == 1:
        return {id_: earned if amount else amount for id_, amount in paid.items()}
    said = {id_: facts.answers.get(f"{id_}.{ON_W2}") if amount else amount for id_, amount in paid.items()}
    return None if None in said.values() else said


def _asks_by_w2(facts: ReturnFacts) -> bool:
    return bool(_exempt_wages(facts).from_w2 and _state_boxes(facts)) and _student_wages(facts) is None


def state_tax_left_out(facts: ReturnFacts) -> Fraction:
    """The state tax that belongs to wages a treaty exempts.

    i1040nr p. 39 leaves out deductions "that relate to exempt income" (IRC 265(a)(1)) and gives no method. 26 CFR
    1.265-1(c): what is "directly allocable" to one kind of income goes there, so each Form W-2 is taken by itself; an amount
    that belongs to both kinds is shared in "a reasonable proportion". The proportion is a reading: the exempt amount is
    spread over the student pay of the forms, and the state wages (box 16) of a form above its taxed federal wages are taken
    to be the exempt ones. A state that follows the treaty taxes none of them, and all of its tax counts. Return 0 here to
    deduct all of box 17 always."""
    exempt, out = _exempt_wages(facts), Fraction(0)
    if not exempt.total:
        return out
    student = (_student_wages(facts) or {}) if exempt.from_w2 else {}
    earned, slips = sum(student.values()), Fraction(exempt.slips)
    # Pay on Form 1042-S is looked for last in the state wages of a job that was not a student's.
    for d in sorted(_of(facts, "W-2"), key=lambda d: bool(money(d, "1") and not student.get(d.id))):
        state = Fraction(money(d, "16") or 0)
        if not state:
            continue
        here = Fraction(exempt.from_w2) * Fraction(student[d.id]) / Fraction(earned) if earned else Fraction(0)
        taxed_by_state = min(max(state - (Fraction(money(d, "1") or 0) - here), Fraction(0)), here + slips)
        slips -= max(taxed_by_state - here, Fraction(0))
        out += sum(map(Fraction, shared.state_tax_boxes([d]).values())) * taxed_by_state / state
    return out


def _state_tax_told(facts: ReturnFacts) -> Decimal:
    """What was paid in the year beside Form W-2, as with last year's state return: "income taxes you paid or that were withheld
    from your salary" (i1040nr (2025) p. 39, line 1a)."""
    return (_says(facts, "itemized_amounts") or {}).get("state_local_tax") or Decimal(0)


def _state_tax(facts: ReturnFacts) -> int:
    kept = Fraction(_sum(_state_boxes(facts).values()) + _state_tax_told(facts)) - state_tax_left_out(facts)
    return calc.irs_round(Decimal(kept.numerator) / Decimal(kept.denominator))


# ── investment income ────────────────────────────────────────────────────────
@dataclass(frozen=True)
class _Row:
    kind: str
    document: FactDocument
    box: str
    amount: Decimal


def _rows(facts: ReturnFacts) -> list[_Row]:
    """Dividends, interest and royalties that Schedule NEC taxes or a treaty exempts."""
    out = [_Row("dividends", d, "1a", money(d, "1a") or Decimal(0)) for d in _of(facts, "1099-DIV")]
    royalty = _ROYALTIES.get(_says(facts, "royalty_type"))
    if royalty:
        out += [_Row(royalty, d, "2", money(d, "2") or Decimal(0)) for d in _of(facts, "1099-MISC")]
    for d in _of(facts, "1042-S"):
        kind = slip_kind(facts, d)
        if kind in _NEC_CODES.values():
            out.append(_Row(kind, d, "2", money(d, "2") or Decimal(0)))
    return [r for r in out if r.amount]


def _rate(facts: ReturnFacts, kind: str) -> Rate:
    """The rate that applies: the treaty's when the person claims it."""
    statutory = Rate(rate=_statutory(facts), article="")
    country = _shipped(facts)
    if country is None or _says(facts, "treaty_investment_rates") != "claim":
        return statutory
    return getattr(investment_rates(country), kind)


def _tax_free(facts: ReturnFacts, row: _Row) -> bool:
    """Exempt by treaty and nothing was withheld: line 1k and Schedule OI item L. With tax withheld it goes on Schedule NEC,
    column (d), at 0% (i1040nr p. 19, Line 2b)."""
    withheld = any(money(row.document, name) for name in (("7a", "10") if row.document.kind == "1042-S" else ("4",)))
    return _rate(facts, row.kind).rate == 0 and not withheld


def _sales(facts: ReturnFacts) -> list[tuple[FactDocument, int, int]]:
    """The price and the cost of each sale. Of shares of an employer the cost is the right one."""
    found = _shares(facts).sales
    return [(d, calc.irs_round(money(d, "1d") or 0), calc.irs_round(found[d.id].cost if d.id in found else money(d, "1e") or 0))
            for d in _of(facts, "1099-B")]


def _shares(facts: ReturnFacts, check: Check | None = None) -> employer_stock.Shares:
    """What a wrong cost can change is asked: the pay that no Form W-2 has, and the gain only where it can be taxed. A cost can only
    go up, so without a gain by the broker's cost there is none, unless a loss that a wash sale takes away has hidden one."""
    sales = _of(facts, "1099-B")
    gains = [calc.irs_round(money(d, "1d") or 0) - calc.irs_round(money(d, "1e") or 0) for d in sales]
    own_plan = facts.answers.get("taxpayer.sold_employer_stock") or employer_stock.paper_names_a_plan(facts.documents)
    return employer_stock.work(check or Check(facts), sales, gains=_long_presence(facts) and (
        sum(gains) > 0 or bool(own_plan) and max(gains, default=0) > 0))


def _not_allowed(facts: ReturnFacts, d: FactDocument) -> int:
    """Of a loss on Schedule NEC, what a wash sale takes away (IRC 1091(a))."""
    sale = _shares(facts).sales.get(d.id)
    return calc.irs_round(sale.disallowed) if sale else 0


def _long_presence(facts: ReturnFacts) -> bool:
    return (_days(facts, facts.year) or 0) >= _rule(facts)["capital_gain_days"]


def _net_gain(facts: ReturnFacts) -> int:
    return sum(price - cost + _not_allowed(facts, d) for d, price, cost in _sales(facts))


def _gain_taxed(facts: ReturnFacts) -> bool:
    return bool(_sales(facts)) and _long_presence(facts) and _net_gain(facts) > 0 and _says(facts, "tax_home_in_us") is True


# ── what keeps the return out ────────────────────────────────────────────────
def is_nonresident_return(facts: ReturnFacts) -> list[Problem]:
    """What both scopes ask of the person. A person who makes the First-Year Choice files as dual_status_wages."""
    out: list[tuple[str, dict[str, Any]]] = []
    if facts.residency.status != "nonresident" or facts.form != "1040-NR":
        out.append(("residency_not_covered", {"residency": facts.residency.status}))
    if _says(facts, "first_year_choice") == "make":
        out.append(("first_year_choice_made", {}))
    return [Problem(code=code, params=params, kind="out_of_scope") for code, params in out]


def check(c: Check, *, investments: bool) -> None:
    facts, documents = c.facts, _of(c.facts, "W-2")
    if facts.filing_status not in STATUSES:  # here and not in ``matches``: the reason to give a nonresident
        c.refuse("filing_status_not_covered", filing_status=facts.filing_status)
        return
    born = c.need("birth_date")
    if shared.born_65(facts.year, born):
        c.refuse("age_65_not_covered")  # Schedule 1-A Part V, line 13c
    for d in facts.documents:
        if d.owner != ME and d.kind not in foreign_interest.DOCUMENTS:
            c.refuse("document_owner_not_covered", document_id=d.id, owner=d.owner)
    if facts.residency.country is None:
        c.need("citizenship")
    elif facts.dependents and c.need("home_country") not in (None, "other"):
        if _claims_dependents(facts):
            c.need("claimed_as_dependent")
            household.dependents(_work(facts, c))
        else:
            c.refuse("dependents_not_covered")  # p. 17: only for these residents, and U.S. nationals
    if not documents and not _slips(facts, "wages"):
        # Investments or a scholarship can be all there was, unless the person has told of pay.
        paid = _says(facts, "any_w2") or _says(facts, "any_job") or {"tip_income", "overtime_pay"} & {*(_says(facts, "other_items") or ())}
        if paid or not investments and not _of(facts, "1042-S"):  # else the refusal of its income code says why
            shared.ask_for_w2(c, job=True)
    shared.check_documents(c, unused=(SCHOOL_FORM, *foreign_interest.DOCUMENTS))
    shared.check_paystubs(c)
    w2.check_w2s(c, documents, born, w2.OVERTIME, frozenset({"TT", "TP"}))  # overtime and tips, for Schedule 1-A
    if c.need("marketplace_insurance"):
        c.refuse("answer_not_covered", question="marketplace_insurance", person=ME)
    for item in c.need("other_items") or ():
        if item == "student_loan_interest":  # worked from Form 1098-E
            if not _of(facts, "1098-E"):
                c.add("missing", "document_missing", document_kind="1098-E", owner=ME)
        elif item == "foreign_income":  # pay for work in the U.S. counts, whoever paid it
            if c.need("foreign_pay_for_us_work"):
                c.refuse("item_not_covered", item=item)
        elif item not in (SCHOOL_COSTS, "overtime_pay", "tip_income") and not (item == "car_loan_interest" and facts.year == 2025):
            shared.refuse_item(c, item)  # Instructions for Form 1040-NR (2025), Part IV: no deduction for car loan interest
    shared.check_state_refund(c)
    shared.check_payments(c)
    shared.check_box14_told(c, documents)
    shared.check_box14_state(c, documents)
    shared.work_authorization(Sheet(facts.year), F, c, (ME,))
    if documents and worked_abroad(c):
        c.refuse("answer_not_covered", question="worked_outside_us", person=ME)
    for d in _of(facts, "1098-E"):
        if money(d, "1") is None:
            c.need_box(d, "1")
        elif money(d, "1") and c.need("claimed_as_dependent"):
            c.refuse("claimed_as_dependent_not_covered")
        elif (loan := _loan_interest(facts)) and loan.deduction or d not in _own_loans(facts):
            c.need("loan_in_own_name", d.id)
    items = check_words(c, "itemizable_items", "itemized_amounts") or {}
    if items.get("other"):  # line 6 and 7 items
        c.refuse("item_not_covered", item="other")
    if items.get("state_local_tax") and _exempt_wages(facts).total:  # which pay it belongs to: a treaty exempts a part of it
        c.refuse("item_not_covered", item="state_local_tax")
    if items.get("charity") and c.need("charity_not_cash"):
        c.refuse("item_not_covered", item="charity")  # property: Form 8283, Pub. 526
    _check_slips(c, investments)
    if facts.residency.country is not None:
        _check_treaty(c)
    if investments:
        check_investments(c)
    if not _of(facts, "1099-B"):
        employer_stock.kept_options(c, [])
    if any(money(d, "1") is None for d in documents) or any(p.code in _UNSETTLED for p in c.problems) or (
            offer(facts) in ("wages", "standard") and any(
                p.params.get("question") in ("treaty_exemption", "treaty_standard_deduction", STUDENT_WAGES, ON_W2)
                for p in c.problems)):
        return  # nothing below can be judged without these
    _check_figures(c, items)


_UNSETTLED = ("treaty_claim_not_covered", "treaty_status_changed", "income_code_not_covered", "taxable_scholarship_not_covered",
              "facts_contradict")


def worked_abroad(c: Check) -> bool | None:
    """Whether a part of the pay is for work done abroad. The stays say it of somebody who was here on every day of the year."""
    given, year = (c.facts.residency.result or {}).get("inputs") or {}, c.facts.year
    whole = any(str(a) <= f"{year}-01-01" and str(b) >= f"{year}-12-31" for a, b in given.get("stays") or ())
    return False if whole and _says(c.facts, "worked_outside_us") is None else c.need("worked_outside_us")


def _check_slips(c: Check, investments: bool) -> None:
    for d in _of(c.facts, "1042-S"):
        if not d.boxes.get("1"):
            c.need_box(d, "1")
        elif (kind := slip_kind(c.facts, d)) is None or not investments and kind not in ("wages", "scholarship"):
            if taxed_scholarship(c.facts.year, d):
                c.refuse("taxable_scholarship_not_covered", document_id=d.id)
            else:
                c.refuse("income_code_not_covered", document_id=d.id, income_code=str(d.boxes["1"]))
        elif _exempt_or_reduced(c.facts.year, d):
            if d.boxes.get("3b"):
                c.add("missing", "box_not_readable", document_id=d.id, box="3b")
            else:
                c.need_box(d, "3b")
        for name in ("2", "10"):
            if money(d, name) is None:
                c.need_box(d, name)
        for name in ("2", "7a", "10"):
            if (money(d, name) or 0) < 0:
                c.refuse("negative_amount", document_id=d.id, box=name)


def _check_treaty(c: Check) -> None:
    facts, found = c.facts, offer(c.facts)
    exempt_slips = [*_slips(facts, "wages"), *_slips(facts, "scholarship")]
    student = found == "standard" or _by_student_article(facts)
    asked = found in ("wages", "teacher") and (_w2_wages(facts) or _slips(facts, "wages")) or (
        _slips(facts, "scholarship") and found not in (None, "unread"))
    if asked:
        said = (c.need if exempt_slips else c.offer)("treaty_exemption")
        if said == "claim" and found == "teacher":
            c.refuse("treaty_claim_not_covered")
        elif said == "do_not_claim" and exempt_slips:
            c.add("missing", "facts_contradict", questions=["treaty_exemption"])
        elif said == "claim" and student and shared.student_time(facts) == "open":
            ask_arrival(c)
    elif exempt_slips or _says(facts, "treaty_exemption") == "claim":
        c.refuse("treaty_time_limit_over" if shared.student_time(facts) == "past" else "treaty_claim_not_covered")
    if found == "standard":
        if _w2_wages(facts) and c.offer("treaty_standard_deduction") == "claim":
            c.need("blind")
            if c.need("claimed_as_dependent"):
                c.refuse("claimed_as_dependent_not_covered")  # its own worksheet, p. 21
            if facts.filing_status == "married_filing_separately" and c.need("spouse_itemizes"):
                c.refuse("treaty_claim_not_covered")  # "You can't claim the standard deduction if your spouse itemizes"
    elif _says(facts, "treaty_standard_deduction") == "claim":
        c.refuse("treaty_claim_not_covered")
    claimed = "claim" in (_says(facts, "treaty_exemption"), _says(facts, "treaty_standard_deduction"))
    if student and claimed and _changed_status(facts):
        if found == "standard" or _slips(facts, "scholarship"):
            c.refuse("treaty_status_changed")  # no rule for a part of the year, and a grant has no date here
        elif _says(facts, "treaty_exemption") == "claim":
            earned = c.need(STUDENT_WAGES)
            if earned is not None and not _slip_wages(facts) <= earned <= _w2_wages(facts) + _slip_wages(facts):
                c.add("missing", "facts_contradict", questions=[STUDENT_WAGES])
            elif earned is not None:
                _check_by_w2(c)
    if _slips(facts, "scholarship") and asked:
        for d in _slips(facts, "scholarship"):
            done = calc.treaty_benefit(facts.residency.country, "scholarship", money(d, "2") or 0, year=facts.year)
            if done.taxable_remainder:
                c.refuse("treaty_claim_not_covered")
    if found == "wages" and _exempt_wages(facts).slips:
        limit = calc.treaty_benefit(facts.residency.country, "student_wages", _w2_wages(facts) + _slip_wages(facts),
                                    year=facts.year).exempt_amount
        if _exempt_wages(facts).slips > limit:
            c.refuse("treaty_amount_over_limit")


def _check_by_w2(c: Check) -> None:
    """Which Form W-2 the student pay is on, asked only when the state tax to leave out depends on it."""
    facts, paid = c.facts, [d for d in _of(c.facts, "W-2") if money(d, "1")]
    if _asks_by_w2(facts):
        for d in paid:
            c.need(ON_W2, d.id)
    elif _exempt_wages(facts).from_w2 and _state_boxes(facts):
        on_forms = _student_wages(facts)
        if sum(on_forms.values()) != min(_treaty_wages(facts) - _slip_wages(facts), _w2_wages(facts)) or any(
                on_forms[d.id] > money(d, "1") for d in paid):
            c.add("missing", "facts_contradict", questions=[STUDENT_WAGES, ON_W2])


def ask_arrival(c: Check) -> None:
    """Whether this stay began early enough in the years the treaty counts. ``year``: the first arrival that still does."""
    question = "student_arrival_in_time"
    limit = load_treaty(_shipped(c.facts)).student.time_limit_taxable_years
    known = f"{ME}.{question}" not in c.facts.unknown
    c.add("missing" if known else "unknown", "question_open" if known else "question_unknown", question=question, person=ME,
          year=c.facts.year - limit + 1)


def check_investments(c: Check) -> None:
    facts = c.facts
    for d in _of(facts, *_INVESTMENTS):
        for name, value in d.boxes.items():
            if name in ("1", "1a", "1b", "1d", "1e", "2", "3", "4") and d.kind != "1099-B" or name in ("1d", "1e", "4"):
                if isinstance(value, str) and value and Decimal(value) < 0:
                    c.refuse("negative_amount", document_id=d.id, box=name)
    for d in _of(facts, "1099-DIV"):
        if money(d, "1a") is None:
            c.need_box(d, "1a")
        elif money(d, "1a") and c.need("dividends_from_us_companies") is False:
            c.refuse("dividend_source_not_covered")
    for d in _of(facts, "1099-INT"):
        if money(d, "1") is None and money(d, "3") is None:
            c.need_box(d, "1")
        if money(d, "1") and c.need("interest_from_bank_deposits") is False:
            c.refuse("interest_not_covered", document_id=d.id)
        if money(d, "3") and c.need("foreign_status_certified") is False:
            c.refuse("interest_not_covered", document_id=d.id)  # portfolio interest needs it, Pub. 519 p. 22
    for d in _of(facts, "1099-MISC"):
        if money(d, "2") is None:
            c.need_box(d, "2")
        elif money(d, "2") and c.need("royalty_type") == "other":
            c.refuse("royalty_not_covered")
    _check_sales(c)
    if facts.residency.country is None:
        return
    country, kinds = _shipped(facts), list(dict.fromkeys(r.kind for r in _rows(facts)))
    if _gain_taxed(facts):
        kinds.append("capital_gains")
    if country is None:
        if _says(facts, "treaty_investment_rates") == "claim":
            c.refuse("treaty_claim_not_covered")
        return
    rates = investment_rates(country)
    if any(getattr(rates, kind).rate != _statutory(facts) for kind in kinds):
        exempt = [slip_kind(facts, d) for d in _of(facts, "1042-S")
                  if slip_kind(facts, d) in kinds and _exemption(facts.year, d) == "04" and not _exempt_or_reduced(facts.year, d)]
        said = (c.need if exempt else c.offer)("treaty_investment_rates")
        if said == "claim":
            for kind in kinds:
                if getattr(rates, kind).rate is None:
                    c.refuse("treaty_rate_not_covered", income=kind)
            if "capital_gains" in kinds and rates.capital_gains.rate == 0:
                c.refuse("treaty_gain_exemption_not_covered")  # each treaty keeps some gains, and the form has no rule
        if said is not None and any(_rate(facts, kind).rate != 0 for kind in exempt):
            c.add("missing", "facts_contradict", questions=["treaty_investment_rates"])  # the payer says exempt by treaty


def _check_sales(c: Check) -> None:
    facts, sales = c.facts, _of(c.facts, "1099-B")
    if not sales:
        return
    sold = {d.id: shared.sale_day(c, d) for d in sales}
    if _days(facts, facts.year) is None:
        c.add("missing", "question_open", question="presence", person=ME, year=facts.year)
        return
    shares = _shares(facts, c)
    if not _long_presence(facts):
        return
    for d in sales:  # line 16 column (c); only the gains of this year are taxed
        if not d.boxes.get("1c"):
            c.need_box(d, "1c")
        elif not (sold[d.id] or "")[:1].isdigit():
            c.add("missing", "box_not_readable", document_id=d.id, box="1c")
    missing = [d for d in sales if money(d, "1d") is None or money(d, "1e") is None and d.id in shares.plain]
    for d in missing:
        c.need_box(d, "1d" if money(d, "1d") is None else "1e")
    for d in sales:
        if money(d, "1g") and d.id in shares.plain:
            c.refuse("box_not_covered", document_id=d.id, document_kind=d.kind, box="1g")
    if any(p.params.get("question") in SHARE_ANSWERS for p in c.problems):
        return  # the gain rests on the right cost
    first_year = not missing and shares.sales and _net_gain(facts) > 0 and _in_first_year(facts, sold.values())
    if first_year and c.need("stay_over_a_year") is False:
        c.refuse("stay_under_a_year_not_covered")
    if not missing and _net_gain(facts) > 0 and c.need("tax_home_in_us") and len(sales) > 5:
        c.refuse("too_many_sales")  # line 16 has five rows


def _in_first_year(facts: ReturnFacts, days: Iterable[str | None]) -> bool:
    """Who came less than a year before the sale can have the tax home abroad still, if the stay was never meant to be longer: a
    person "who intends to be away" for longer than 1 year has shifted it "upon his arrival" (the page of the IRS on
    The Taxation of Capital Gains of Nonresident Alien Students, Scholars and Employees; IRC 865(g)(1)(A))."""
    given = _inputs(facts)
    first = str(given.get("first_us_entry") or min((str(p["start"]) for p in given.get("visa_periods") or ()), default=""))
    return bool(first) and any(
        day and day[0].isdigit() and (date.fromisoformat(day) - date.fromisoformat(first)).days < 365 for day in days)


def _schedule_1a(facts: ReturnFacts, documents: list[FactDocument]) -> str:
    """The item, overtime or tips, that can bring Schedule 1-A, whose own questions come up only when it is worked."""
    ticked = _says(facts, "other_items") or ()
    if "overtime_pay" in ticked or any(w2.box14_labels(d) & w2.OVERTIME or w2.box12_amounts([d], frozenset({"TT"})) for d in documents):
        return "overtime_pay"
    return "tip_income" if "tip_income" in ticked or any(
        money(d, "7") or w2.box12_amounts([d], frozenset({"TP"})) for d in documents) else ""


def _check_figures(c: Check, items: dict[str, Decimal]) -> None:
    facts, documents = c.facts, _of(c.facts, "W-2")
    agi, status = _agi(facts), facts.filing_status
    if _exempt_wages(facts).total and _state_boxes(facts):
        for d in documents:
            if not money(d, "16") and any(key[0] == d.id for key in _state_boxes(facts)):
                c.need_box(d, "16")
    # Above the half limit of a separate return, or one that a high income lowers, the schedule is not worked here.
    limit, reduced, _ = salt_limit(law(facts.year).tax.salt_cap, agi, status)
    if (reduced or status != "single") and _state_tax(facts) > limit:
        c.refuse("state_tax_limit_not_covered")
    if items.get("charity"):
        form = Sheet(facts.year)
        # Pub. 526 has further limits above 20% of income, for Schedule A. Line 12b has the one of 60% alone.
        over = items["charity"] > shared.schedule_a_figures(facts.year).charitable_lowest_limit_rate * max(0, agi)
        if over and not form.prints(F, "gifts"):
            c.refuse("charity_limit_not_covered")
        else:
            itemized, not_public = _schedule_a(form, facts), Decimal(0)
            if _way(form, facts, itemized, not_public).gifts:
                not_public = c.need("charity_not_public") or not_public
                if not_public > items["charity"]:
                    c.add("missing", "facts_contradict", questions=["itemized_amounts", "charity_not_public"])
            if over and form.amount(SA, "2") and _way(form, facts, itemized, not_public).itemizes:
                c.refuse("charity_limit_not_covered")
    if agi > 0:
        shared.check_savers_credit(c, documents, ME, agi)
    extra = _schedule_1a(facts, documents)
    if extra and _exempt_wages(facts).total:  # whether the exempt pay is the pay with the overtime cannot be told
        c.refuse("item_not_covered", item=extra)
    if (_claims_dependents(facts) or extra) and not c.problems:
        _fill(_work(facts, c))  # what Schedule 3-A asks depends on the amounts


# ── the forms ────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class _TreatyItem:
    article: str
    amount: int
    inputs: list[Ref]
    citations: list[Citation]


def _claims_dependents(facts: ReturnFacts) -> bool:
    return bool(facts.dependents) and _says(facts, "home_country") in _new_list(facts.year, "dependents_as_on_form_1040", "countries")


def _work(facts: ReturnFacts, check: Check) -> common.Work:
    w = common.Work(facts)
    w.check = check
    return w


def compute(facts: ReturnFacts, scope_id: str) -> ComputedReturn:
    w = _work(facts, Check(facts))
    outcome = _fill(w)
    return ComputedReturn(
        year=facts.year, form="1040-NR", filing_status=facts.filing_status, scope_id=scope_id, forms=w.s.forms,
        boxes=w.s.boxes, entries=w.entries, not_due=w.s.not_due, notes=w.notes, outcome=outcome)


def _fill(w: common.Work) -> Outcome:
    facts, s, notes, entries = w.facts, w.s, w.notes, w.entries
    documents, exempt = _of(facts, "W-2"), _exempt_wages(facts)
    members = household.dependents(w) if _claims_dependents(facts) else []
    s.tick(F, f"filing_status.{facts.filing_status}")
    s.tick(F, "digital_assets.no")
    shared.work_authorization(s, F, w.check, (ME,))
    s.forms[F] = {}

    # income connected with work in the U.S.
    if documents:
        wages = boxes(documents, "1")
        if exempt.from_w2:
            s.put(F, "1a", _taxed_wages(facts), "document", "wages_less_treaty_exemption",
                  [*(box(*key) for key in wages), line(OI, "1e")], exempt.citations)
            notes.append(Note(code="treaty_statement_for_w2_wages"))  # Example 2, p. 18
        else:
            s.add_boxes(F, "1a", wages)
            s.forms[F]["1a"].source.citations.append(source(facts.year, "nonresident_wages"))
        s.derive(F, "1z")
    if share_pay := _share_pay(facts):  # "See Line 8k under Instructions for Schedule 1" (Instructions for Form 1040-NR (2025), p. 30)
        shares = _shares(facts)
        s.put("sched_1", "8k", share_pay, "calculation", "share_pay", shares.off_w2_inputs, employer_stock.CITATIONS[1:])
        for name in ("9", "10"):
            s.derive("sched_1", name)
        s.copy(F, "8", "sched_1", "10")
    if documents or share_pay:
        s.derive(F, "9")
    treaty = _treaty_items(facts, exempt)
    if treaty:
        for i, item in enumerate(treaty, 1):
            s.put(OI, f"treaty_{i}.exempt_amount", item.amount, "law", "treaty_exemption", item.inputs, item.citations)
        s.derive(OI, "1e")
        s.copy(F, "1k", OI, "1e")

    # adjustments and deductions
    loan = _loan_interest(facts)
    if loan and loan.deduction:
        s.put("sched_1", "21", loan.deduction, "document", "calculate",
              [box(*key) for key in boxes(_own_loans(facts), "1")], [loan.citation])
        s.derive("sched_1", "26")
        s.copy(F, "10", "sched_1", "26")
    elif _sum(boxes(_own_loans(facts), "1").values()) and (
            not documents or facts.filing_status == "married_filing_separately"):
        notes.append(Note(code="student_loan_interest_not_allowed"))
    if len(_own_loans(facts)) < len(_of(facts, "1098-E")):
        notes.append(Note(code="student_loan_of_another"))
    if documents or share_pay:
        for name in ("11a", "11b"):
            s.derive(F, name)
        _deductions(s, facts, notes)
        deductions.schedule_1a(w, documents)
        for name in ("14", "15"):
            s.derive(F, name)
        tax = calc.tax_from_taxable_income(s.amount(F, "15"), facts.filing_status, facts.year)
        s.put(F, "16", tax.tax, "law", "tax_table" if tax.method == "tax_table" else "tax_schedule", [line(F, "15")],
              [tax.citation])
        s.derive(F, "18")
        if members:
            credits.child_credit(w, members)
            if s.amount(F, "19"):
                s.derive(F, "21")
        s.derive(F, "22")

    # other taxes
    medicare_withheld = shared.taxes_on_wages(s, facts, documents)
    if "sched_2" in s.forms:
        s.derive("sched_2", "21")
        s.copy(F, "23b", "sched_2", "21")
    schedule_nec(s, facts, entries, notes)
    notes += _shares(facts).notes
    _not_on_the_front(s, facts)
    if s.amount(F, "23a") or s.amount(F, "23b"):
        s.derive(F, "23d")
    s.derive(F, "total_tax")

    _payments(s, facts, documents, medicare_withheld, notes)
    if members:
        credits.additional_child_credit(w, documents)
        household.tick_dependents(w, members)
    shared.refundable_credits(s, F, w.check, notes)
    s.derive(F, "33")
    outcome = shared.refund_or_owed(s, F)
    _schedule_oi(s, facts, treaty, entries, notes)
    s.finish()
    for form, texts in entries.items():
        known = {f.line for f in s.pack(form).fields if f.type == "text"}
        if not set(texts) <= known:
            raise ValueError(f"{form} has no text line {sorted(set(texts) - known)}")

    notes += shared.underpayment_notes(s, F, outcome)
    _more_notes(facts, notes)
    return outcome


def _treaty_items(facts: ReturnFacts, exempt: _Exempt) -> list[_TreatyItem]:
    """Schedule OI item L, one row an article."""
    out = []
    if exempt.total:
        inputs = [box(*key) for key in boxes(_slips(facts, "wages"), "2")]
        if exempt.from_w2:
            inputs += [box(*key) for key in boxes(_of(facts, "W-2"), "1")]
        asked = ["treaty_exemption", *([STUDENT_WAGES] if _by_student_article(facts) and _changed_status(facts) else [])]
        out.append(_TreatyItem(exempt.article, exempt.total, [*inputs, *(answer(f"{ME}.{q}") for q in asked)],
                               [*exempt.citations]))
    grants = boxes(_slips(facts, "scholarship"), "2")
    if grants and _sum(grants.values()):
        done = calc.treaty_benefit(facts.residency.country, "scholarship", _sum(grants.values()), year=facts.year,
                                   resident_alien=False)
        out.append(_TreatyItem(done.article or "", done.exempt_amount,
                               [*(box(*key) for key in grants), answer(f"{ME}.treaty_exemption")], [done.citation, source(facts.year, "nonresident_wages")]))
    free: dict[str, list[_Row]] = {}
    for row in _rows(facts):
        if _tax_free(facts, row):
            free.setdefault(row.kind, []).append(row)
    for kind, rows in free.items():
        out.append(_TreatyItem(
            _rate(facts, kind).article, calc.irs_round(_sum(r.amount for r in rows)),
            [*(box(r.document.id, r.box) for r in rows), answer(f"{ME}.treaty_investment_rates")],
            [investment_rates(_shipped(facts)).citation, source(facts.year, "nonresident_exempt_income")]))
    return out


def _schedule_a(s: Sheet, facts: ReturnFacts) -> int:
    """Schedule A (Form 1040-NR): state tax and gifts of money. Its total, or 0 when there is nothing to put on it."""
    year, state, gifts = facts.year, _state_boxes(facts), (_says(facts, "itemized_amounts") or {}).get("charity")
    if _state_tax(facts):
        if not state_tax_left_out(facts):
            told = [answer(f"{ME}.itemized_amounts")] if _state_tax_told(facts) else []
            s.put(SA, "1a", _state_tax(facts), "document" if state else "answer", "sum_boxes" if state else "entered",
                  [*(box(*key) for key in state), *told], [source(year, "nonresident_state_tax")])
        else:
            s.put(SA, "1a", _state_tax(facts), "calculation", "state_tax_on_taxed_wages",
                  [*(box(*key) for key in state), *(box(*key) for key in boxes(_of(facts, "W-2"), "16")), line(F, "1a"),
                   line(OI, "1e"), *(answer(key) for key in facts.answers if key.endswith(f".{ON_W2}"))], [source(year, "nonresident_state_tax")])
        state_tax_within_limit(s, facts.filing_status, _agi(facts))
    if gifts and s.prints(F, "gifts"):  # above 60% of the income nothing counts, and above 20% the most it could be is worked
        gifts = min(gifts, Decimal(math.floor(_most_gifts(facts))))  # here, to compare: ``_check_figures`` lets no such schedule go out
    if gifts:
        s.put(SA, "2", calc.irs_round(gifts), "answer", "entered", [answer(f"{ME}.itemized_amounts")], [source(year, "nonresident_gifts")])
    return total_itemized(s, facts.filing_status, _agi(facts)) if SA in s.forms else 0


def _most_gifts(facts: ReturnFacts) -> Decimal:
    """60% of the income, the limit for money given to public charities: IRC 170(b)(1)(G)(i)."""
    return shared.schedule_a_figures(facts.year).charitable_cash_limit_rate * max(0, _agi(facts))


def state_tax_within_limit(s: Sheet, status: str, income: int) -> int:
    """Schedule A (Form 1040-NR) line 1b: "Enter the smaller of line 1a or" the limit of the year. ``income``: line 11b. The
    pack's relation is an upper bound only, because the limit depends on the filing status and the income."""
    paid, limit = s.amount(SA, "1a"), salt_limit(law(s.year).tax.salt_cap, income, status)[0]
    return s.put(SA, "1b", min(paid, limit), "calculation", "copy" if paid <= limit else "smaller_of", [line(SA, "1a")])


def total_itemized(s: Sheet, status: str, income: int) -> int:
    """Schedule A (Form 1040-NR) from the gifts on: its total. ``income``: Form 1040-NR line 11b.

    From 2026 on worksheets of the instructions give lines 4 and 9, the same ones as for Schedule A (Form 1040): gifts less
    0.5% of the income, and the cut in the 37% bracket. Lines 13a to 13c of the return are not covered, so 0."""
    gifts = s.amount(SA, "2")
    if not s.prints(SA, "8z"):
        if gifts:
            s.derive(SA, "gifts")
        return s.derive(SA, "total")
    done = work_schedule_a(
        law(s.year), income, status, state_local_income_taxes=s.amount(SA, "1b"), gifts_cash=gifts,
        cash_gifts_all_to_60_percent_organizations=True,  # not asked: ``_check_figures`` refuses above the lowest limit
        standard_deduction_amount=0, schedule_1a_deduction=0, qbi_deduction=0)
    if gifts:
        s.put(SA, "4", done.lines.get(printed("sched_a", "gifts", s.year), 0), "law", "gifts_floor",
              [line(SA, "2"), line(F, "11b")], [source(s.year, "nonresident_gifts")])
        s.derive(SA, "gifts")
    limited = done.lines.get(f"{printed('sched_a', 'total', s.year)}.may_be_limited", False)
    s.tick(SA, "9.may_be_limited" if limited else "9.not_limited")
    parts = [line(SA, name) for name in ("1b", "gifts") if s.number(SA, name) in s.forms[SA]]
    if done.itemized_total < sum(s.amount(SA, name) for name in ("1b", "gifts")):
        return s.put(SA, "total", done.itemized_total, "law", "itemized_deductions", [*parts, line(F, "11b")],
                     [_new_source(s.year, "itemized_limit")])
    return s.put(SA, "total", done.itemized_total, "calculation", "add" if len(parts) > 1 else "copy", parts)


@dataclass(frozen=True)
class _Way:
    """How the return deducts: Schedule A, or without it the standard deduction of a student from India and, from 2026 on,
    gifts of money on line 12b."""
    itemizes: bool
    standard: calc.StandardDeductionResult | None = None  # claimed, also when Schedule A is larger
    gifts: int = 0


def _way(s: Sheet, facts: ReturnFacts, itemized: Decimal | int, not_public: Decimal) -> _Way:
    """One or the other (i1040nr p. 21; IRC 170(p)): the one that deducts more. ``not_public``: gifts that line 12b leaves
    out. The 0.5% does not come off there, but the limit of 60% of the income holds."""
    standard, gifts = None, 0
    if offer(facts) == "standard" and _says(facts, "treaty_standard_deduction") == "claim":
        standard = calc.standard_deduction(facts.filing_status, facts.year, 0, int(bool(_says(facts, "blind"))))
    if s.prints(F, "gifts"):
        given = calc.irs_round((_says(facts, "itemized_amounts") or {}).get("charity", Decimal(0)) - not_public)
        gifts = min(given, law(facts.year).charitable_contributions.nonitemizer.cap.for_status(facts.filing_status),
                    calc.irs_round(_most_gifts(facts)))
    elif standard is None:
        return _Way(itemizes=True)
    if (standard.amount if standard else 0) + gifts < itemized:
        return _Way(itemizes=True, standard=standard)
    return _Way(itemizes=False, standard=standard, gifts=gifts)


def _deductions(s: Sheet, facts: ReturnFacts, notes: list[Note]) -> None:
    itemized = _schedule_a(s, facts)
    not_public = _says(facts, "charity_not_public") or Decimal(0)
    way = _way(s, facts, itemized, not_public)
    if state_tax_left_out(facts) and (way.itemizes or not itemized):
        notes.append(Note(code="state_tax_on_exempt_wages_left_out"))
    items = _says(facts, "itemized_amounts") or {}
    if any(items.get(k) for k in ("real_estate_tax", "personal_property_tax", "mortgage_interest", "medical")) or (
            "car_loan_interest" in (_says(facts, "other_items") or ())):
        notes.append(Note(code="deductions_not_allowed_for_nonresident"))
    # Said where Schedule A is the way, or would be with these amounts.
    if _way(s, facts, itemized + sum(a for *_, a in shared.no_state_tax(_of(facts, "W-2"))), not_public).itemizes:
        notes += shared.no_state_tax_notes(_of(facts, "W-2"))
    if way.itemizes:
        if way.standard:
            notes.append(Note(code="itemized_larger_than_standard"))
        if itemized:
            s.copy(F, "deduction", SA, "total")
        return
    if way.gifts and s.amount(SA, "1b") + s.amount(SA, "2") > way.gifts:
        notes.append(Note(code="gifts_without_itemizing"))
    s.forms.pop(SA, None)
    s.boxes.pop(SA, None)
    if way.standard:
        s.put(F, "deduction", way.standard.amount, "law", "standard_deduction",
              [answer(f"{ME}.{q}") for q in ("treaty_standard_deduction", "birth_date", "blind")],
              [way.standard.citation, source(facts.year, "nonresident_india")])
    if way.gifts:
        income = [line(F, "11b")] if way.gifts == calc.irs_round(_most_gifts(facts)) else []
        s.put(F, "gifts", way.gifts, "law", "smaller_of",
              [*(answer(f"{ME}.{q}") for q in ("itemized_amounts", "charity_not_public")), *income],
              [law(facts.year).charitable_contributions.citation, _new_source(facts.year, "gifts_without_itemizing")])


def schedule_nec(s: Sheet, facts: ReturnFacts, entries: dict[str, dict[str, str]], notes: list[Note]) -> None:
    cells: dict[tuple[str, Decimal], dict[tuple[str, str], Decimal]] = {}
    for row in _rows(facts):
        if not _tax_free(facts, row):
            cells.setdefault((row.kind, _rate(facts, row.kind).rate), {})[(row.document.id, row.box)] = row.amount
    if _of(facts, "1099-B"):
        if _gain_taxed(facts):
            _gains(s, facts, entries)
            cells[("capital_gains", _rate(facts, "capital_gains").rate)] = {}
        else:
            code = ("gains_not_taxed_under_183_days" if not _long_presence(facts) else
                    "no_net_gain" if _net_gain(facts) <= 0 else "gains_not_from_us_sources")
            notes.append(Note(code=code))
    if not cells:
        return
    used = sorted({rate for _, rate in cells})
    others = [rate for rate in used if rate not in _COLUMNS]
    if len(others) > 2:  # pragma: no cover - no shipped treaty has three more rates
        raise ValueError("Schedule NEC has two columns for other rates")
    columns = {**_COLUMNS, **dict(zip(others, "de"))}
    treaty = _says(facts, "treaty_investment_rates") == "claim" and _shipped(facts)
    law_ = Citation.model_validate(_rule(facts)["citation"])
    source = [investment_rates(treaty).citation, law_] if treaty else [law_]
    for (kind, rate), amounts in cells.items():
        name = f"{_LINES[kind]}{columns[rate]}"
        if kind == "capital_gains":
            s.copy(NEC, name, NEC, "18")
        else:
            s.add_boxes(NEC, name, amounts)
        s.forms[NEC][name].source.citations.extend(source)
    for rate in used:
        column = columns[rate]
        s.derive(NEC, f"13{column}")
        if rate in _COLUMNS:
            s.derive(NEC, f"14{column}")
        else:
            s.put(NEC, f"14{column}", calc.irs_round(s.amount(NEC, f"13{column}") * rate), "law", "times_rate",
                  [line(NEC, f"13{column}"), answer(f"{ME}.treaty_investment_rates")], source)
            entries.setdefault(NEC, {})[f"{column}.rate"] = f"{(rate * 100).normalize():f}"
    s.derive(NEC, "15")
    s.copy(F, "23a", NEC, "15")


def _not_on_the_front(s: Sheet, facts: ReturnFacts) -> None:
    """Form 1040-NR lines 2b, 3a, 3b and 7a are for income connected with a business in the U.S. What the documents show has
    its place on Schedule NEC, or is not taxed at all."""
    def of(kind: str) -> list[Ref]:
        return [box(r.document.id, r.box) for r in _rows(facts) if r.kind == kind]

    free = [box(*key) for key, amount in {**boxes(_of(facts, "1099-INT"), "1", "3"), **boxes(_slips(facts, "untaxed"), "2")}.items()
            if amount]
    sold = [box(d.id, "1d") for d, *_ in _sales(facts)]
    for names, inputs in ((["2b"], [*free, *of("interest")]), (["3a", "3b"], of("dividends")), (["7a"], sold)):
        if inputs:
            s.blank(F, names, inputs, [source(facts.year, "nonresident_exempt_income")], op="not_taxed")


def _gains(s: Sheet, facts: ReturnFacts, entries: dict[str, dict[str, str]]) -> None:
    """Schedule NEC lines 16 to 18, a row a sale."""
    total, shares = {"f": 0, "g": 0}, _shares(facts)
    for i, (d, price, cost) in enumerate(_sales(facts), 1):
        row = f"16.row{i}"
        s.put(NEC, f"{row}.d", price, "document", "sum_boxes", [box(d.id, "1d")])
        if sale := shares.sales.get(d.id):  # no column takes a code: the right cost stands here at once
            shown = [box(d.id, "1e")] if sale.paid and d.boxes.get("1e") else []
            s.put(NEC, f"{row}.e", cost, "calculation", "share_cost", [*shown, *sale.inputs], employer_stock.CITATIONS[:1])
        else:
            s.put(NEC, f"{row}.e", cost, "document", "sum_boxes", [box(d.id, "1e")])
        if price != cost:
            less = _not_allowed(facts, d)
            gain = price - cost + less  # above 0 also where some of the shares had a loss that does not count
            column = "g" if gain > 0 else "f"
            s.put(NEC, f"{row}.{column}", abs(gain), "calculation", "share_cost_adjustment" if less else "subtract",
                  [line(NEC, f"{row}.d"), line(NEC, f"{row}.e"), *(sale.inputs if less else ())])
            total[column] += abs(gain)
        for column, name in (("a", "1a"), ("b", "1b"), ("c", "1c")):
            if d.boxes.get(name):
                entries.setdefault(NEC, {})[f"{row}.{column}"] = str(d.boxes[name])
    for column, amount in total.items():
        if amount:
            s.put(NEC, f"17{column}", amount, "calculation", "add",
                  [line(NEC, name) for name in s.forms[NEC] if name.startswith("16.") and name.endswith(f".{column}")])
    s.derive(NEC, "18")
    s.forms[NEC]["18"].source.citations.append(source(facts.year, "nonresident_gains"))


def _payments(
    s: Sheet, facts: ReturnFacts, documents: list[FactDocument], medicare_withheld: int, notes: list[Note],
) -> None:
    if documents:
        s.add_boxes(F, "25a", boxes(documents, "2"))
    # Form 1042-S, box 10: "The withholding credit should be shown in box 10" (i1040nr p. 22, Line 25g). Box 7a is what this
    # payer withheld, before box 8 (withheld by others) and box 9 (repaid to the person).
    for name, kinds, box_ in (("25b", tuple(_INVESTMENTS), "4"), ("25g", ("1042-S",), "10")):
        withheld = {key: amount for key, amount in boxes(_of(facts, *kinds), box_).items() if amount}
        if withheld:
            s.add_boxes(F, name, withheld)
            s.forms[F][name].source.citations.append(source(facts.year, "nonresident_withholding"))
    if medicare_withheld:
        s.copy(F, "25c", "f8959", "24")
    if any(name in s.forms[F] for name in ("25a", "25b", "25c")):
        s.derive(F, "25d")
    entered(s, facts, F, "26", ("estimated_tax_paid", "overpayment_applied"))
    entered(s, facts, "sched_3", "10", ("extension_paid",))
    notes += shared.excess_social_security(s, facts, documents, (ME,))
    if "sched_3" in s.forms:
        s.derive("sched_3", "15")
        s.copy(F, "31", "sched_3", "15")


# ── Schedule OI ──────────────────────────────────────────────────────────────
def _us_date(s: Sheet, iso: str) -> str:
    """As item G asks for it: mm/dd/yy in the eight places of 2025's form, mm/dd/yyyy in the ten of 2026's."""
    places = next(f.maxlen for f in s.pack(OI).fields if f.line == "g.visit_1.entered")
    return date.fromisoformat(iso).strftime("%m/%d/%Y" if places == 10 else "%m/%d/%y")


# What the note ``schedule_oi_open`` can name. A treaty's own item comes as "treaty_1.months_claimed".
OI_OPEN = ("b", "c", "d1", "d2", "e", "f", "g", "h", "i", "j", "k.alt_method", "months_claimed", "l2", "l3")


def _schedule_oi(
    s: Sheet, facts: ReturnFacts, treaty: list[_TreatyItem], entries: dict[str, dict[str, str]], notes: list[Note],
) -> None:
    """Schedule OI from what is recorded (i1040nr pp. 44-46). An item nobody was asked is left open and named in the note
    ``schedule_oi_open``: a blank there is not a "No"."""
    year, given = facts.year, _inputs(facts)
    out: dict[str, str] = entries.setdefault(OI, {})
    still_open = ["b", "c", "d1", "d2", "j"]
    out["a"] = facts.residency.country or ""
    periods = sorted((p for p in given.get("visa_periods") or () if str(p["start"]) <= f"{year}-12-31"),
                     key=lambda p: str(p["start"]))
    last = [p for p in periods if not p.get("end") or str(p["end"]) >= f"{year}-12-31"]
    if last:
        out["e"] = last[-1]["status"]
    else:
        still_open.append("e")
    changes = [(a["status"], b["status"], str(b["start"])) for a, b in zip(periods, periods[1:]) if a["status"] != b["status"]]
    if changes:
        s.tick(OI, "f.yes")
        out["f.details"] = "; ".join(f"Changed status from {a} to {b} on {_us_date(s, day)}" for a, b, day in changes)
    elif periods:
        s.tick(OI, "f.no")
    else:
        still_open.append("f")
    stays = [(max(str(a), f"{year}-01-01"), str(b)) for a, b in given.get("stays") or ()
             if str(a) <= f"{year}-12-31" and str(b) >= f"{year}-01-01"]
    if stays and len(stays) <= 8:
        for i, (arrived, left) in enumerate(stays, 1):
            out[f"g.visit_{i}.entered"] = _us_date(s, arrived)
            if left < f"{year}-12-31":
                out[f"g.visit_{i}.departed"] = _us_date(s, left)
    else:
        still_open.append("g")
    days = {y: _days(facts, y) for y in (year - 2, year - 1, year)}
    for y, n in days.items():
        if n is not None:
            out[f"h.{y}"] = str(n) if n else "-0-"
    if None in days.values():
        still_open.append("h")
    filed = given.get("prior_year_return_form")
    if filed in ("1040", "1040-NR"):
        s.tick(OI, "i.yes")
        out["i.details"] = f"{year - 1}, Form {filed}"
    else:
        still_open.append("i")
    if _w2_wages(facts) + _slip_wages(facts) >= _rule(facts)["oi_total_compensation"]:
        s.tick(OI, "k.yes")
        still_open.append("k.alt_method")
    else:  # foreign pay would be in other_items, which is empty here
        s.tick(OI, "k.no")
    for i, item in enumerate(treaty, 1):
        out[f"treaty_{i}.country"] = facts.residency.country or ""
        out[f"treaty_{i}.article"] = item.article.partition(" (")[0].removeprefix("Art. ")
        if str(given.get("first_us_entry") or "") >= f"{year}-01-01":
            out[f"treaty_{i}.months_claimed"] = "0"
        else:
            still_open.append(f"treaty_{i}.months_claimed")
    if treaty:
        still_open += ["l2", "l3"]
    notes.append(Note(code="schedule_oi_open", params={"items": still_open}))


def _more_notes(facts: ReturnFacts, notes: list[Note]) -> None:
    def add(code: str) -> None:
        notes.append(Note(code=code))

    if _exempt_kinds(facts):  # Pub. 519 (2025) ch. 1: "If you exclude days of presence"
        add("form_8843_goes_with_it")
    found = offer(facts)
    if found == "unread":
        add("treaty_not_checked")
    if found in ("wages", "teacher") and _says(facts, "treaty_exemption") == "do_not_claim" or (
            found == "standard" and _says(facts, "treaty_standard_deduction") == "do_not_claim"):
        add("treaty_exemption_not_claimed")
    if facts.residency.practical_training and (_by_student_article(facts) and _exempt_wages(facts).total or (
            found == "standard" and _says(facts, "treaty_standard_deduction") == "claim")):
        add("treaty_student_work_is_your_position")
    if _rows(facts) and _says(facts, "treaty_investment_rates") == "do_not_claim":
        add("treaty_rates_not_claimed")
    if _of(facts, *_INVESTMENTS):
        # A resident gives Form W-9: Instructions for Form W-8BEN (Rev. October 2021), "Do not use Form W-8BEN if", and "Change
        # in circumstances" for somebody who became one.
        add({"nonresident": "payer_treated_as_us_person", "resident": "payer_form_fits_now"}.get(
            facts.residency.next_year or "", "payer_form_depends_on_status"))
    if _of(facts, "1099-INT") or _slips(facts, "untaxed"):
        add("interest_not_taxed")
    if facts.dependents and not _claims_dependents(facts):
        add("dependents_not_allowed_for_nonresident")
    notes += [*school_notes(facts), *shared.item_notes(facts)]
    if any(money(d, "7") for d in _of(facts, "1099-DIV")):
        add("foreign_tax_credit_not_for_nonresident")
    if "foreign_income" in (_says(facts, "other_items") or ()):
        add("foreign_income_not_taxed_here")
    notes += foreign_interest.nonresident_notes(facts)
    choice = (facts.residency.result or {}).get("first_year_choice") or {}
    if choice.get("available") and _says(facts, "first_year_choice") is None:
        add("first_year_choice_available")
    held = statuses(facts)
    if held and all(s.startswith(("F-1", "J-1", "M-1", "Q-1")) for s in held) and any(
            money(d, b) for d in _of(facts, "W-2") for b in ("4", "6")):
        add("social_security_withheld_while_exempt")  # IRC 3121(b)(19): the employer or Form 843, never this return
