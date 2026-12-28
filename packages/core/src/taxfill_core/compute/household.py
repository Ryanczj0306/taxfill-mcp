"""Who is on the return: the filers, the couple's own rules, and what each person on the list counts for. people.py has the
tests of a dependent; here are the credits.

Read 2026-12-22: Instructions for Form 1040 (2025), Who Qualifies as Your Dependent, Steps 1 to 5, pp. 17-20, and Lines 12b to 12e,
pp. 33-34; Instructions for Schedule 8812 (2025), pp. 1-2."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from taxfill_core.compute import joint_choice, people
from taxfill_core.compute.common import SEPARATE, Work
from taxfill_core.compute.models import Dependent

__all__ = ["Member", "can_be_claimed", "check_filers", "claimed_elsewhere", "considered_age", "couple", "dependent_taxpayer", "dependents",
           "filer_ssn", "for_credit", "note_the_law", "reached", "still_married", "tick_dependents",
           "why_married", "without_spouse"]

_CHILDREN = people.OWN_CHILD | {"grandchild", "sibling", "niece_or_nephew"}


@dataclass
class Member:
    """One person who counts for something. ``qualifying`` is Step 1's qualifying child; ``credit`` is the box in row (7).

    Not every member is a ``dependent``: a child the other parent claims by Form 8332 still counts for the home, the earned
    income credit and the cost of care (p. 20), a child who is no citizen or resident can for the first two, and one who pays
    for most of their own support for the credit alone (for_credit)."""

    person: str
    row: int  # among the dependents, as the form lists them; 0 for a child who is none
    age: int  # on December 31: a birthday on January 1 counts in the new year (Instructions for Schedule 8812, p. 2)
    born: date
    has_ssn: bool
    lived_with_you: bool
    qualifying: bool
    student: bool = False
    disabled: bool = False
    credit: str | None = None  # "child_tax_credit" or "credit_for_other_dependents"
    decided_by: str | None = None  # the answer that keeps the person out of the child tax credit
    dependent: bool = True
    released: bool = False  # to the other parent, by Form 8332
    of_a_parent: bool = False  # on the return of a parent of this child


def considered_age(born: date, year: int) -> int:
    """Instructions for Form 1040 (2025), p. 37: "A child born on January 1, 2008, is considered to be age 18 at the end of
    2025"."""
    return year + 1 - born.year - ((born.month, born.day) != (1, 1))


def check_filers(w: Work) -> None:
    for person in w.people:
        w.need("birth_date", person)
        w.need("blind", person)
        w.need("claimed_as_dependent", person)
    if w.joint and w.need("resident_all_year", "spouse") is False:
        w.refuse("spouse_not_resident_all_year")
    if w.facts.by_choice is not None:
        joint_choice.ask(w)
    for d in w.facts.documents:
        if d.owner not in w.people and not (w.joint and d.owner == "joint"):
            w.refuse("document_owner_not_covered", document_id=d.id, owner=d.owner)


def can_be_claimed(w: Work) -> list[str]:
    """The filers somebody else can claim as a dependent, claimed or not: line 12a."""
    return [p for p in w.people if w.says("claimed_as_dependent", p)]


def claimed_elsewhere(w: Work) -> bool:
    """Somebody does claim a filer. That, and not that they could, ends the student loan interest deduction, the education
    credits (Instructions for Form 1040 (2025), pp. 99 and 115) and the saver's credit."""
    return any([bool(w.need("claimed_on_another_return", p)) for p in can_be_claimed(w)])


def dependent_taxpayer(w: Work) -> bool:
    """Steps 2 and 4 of the dependents (pp. 18-19) and Step 4 of the earned income credit (p. 42) ask whether the filer could
    be claimed, and say to answer "No" when the one who could need not file, or files only for a refund of withheld tax."""
    return any([w.need("claimant_has_to_file", p) is not False for p in can_be_claimed(w)])


def couple(w: Work) -> bool:
    """The questions of a married person who files without the spouse. True when the filer is married."""
    if w.joint:
        return True
    married = w.status == SEPARATE or w.status == "head_of_household" and bool(w.need("married_at_year_end"))
    if married and w.says("resident_all_year", "spouse") is False and not any(
            d.kind.startswith("1099") for d in w.facts.documents):
        # Pay for work belongs to the one who did it where a spouse is a nonresident and no joint return is filed: IRC
        # 879(a)(1); Pub. 555 (12-2024), Nonresident alien spouse. Interest and the like can still be half the other's.
        return married
    # In a community property state half of the couple's income belongs on each return (Pub 555).
    if married and w.need("community_property_state"):
        w.refuse("community_property_not_covered")
    return married


def still_married(w: Work) -> bool:
    """Married for the deductions and credits that want a joint return, although no such return is filed. A nonresident
    spouse makes somebody "unmarried for head of household purposes" alone: Pub. 501 (2025), p. 8. For the others only IRC
    7703(b) does: apart for the last six months, with an own child in the home (people.own_child_at_home) and more than half of its
    cost paid. Asked once something hangs on it: who is head of household through a parent was not asked about the own home."""
    if w.joint:
        return False
    if w.status != "head_of_household":
        return w.status == SEPARATE
    return bool(w.says("married_at_year_end")) and not (
        w.home_child and w.need("apart_last_six_months") and w.need("paid_home_cost"))


def note_the_law(w: Work) -> None:
    """After six months apart a child whom several support makes the filer unmarried by IRC 7703(b) with 152(d)(3), and opens no
    Head of household (2(b)(3)(B)(ii)). No box of the form is for them: "Single" does not name them, and on a separate return the
    instructions leave out the standard deduction and loan interest by the box alone (Form 1040 (2025), pp. 33 and 98). The figures
    follow the form. Called where one of these rules takes something away."""
    if w.status == SEPARATE and w.shared_child and w.need("apart_last_six_months") and w.need("paid_home_cost"):
        w.note("unmarried_by_law_on_separate_return")


def why_married(answers: Mapping[str, Any]) -> list[str]:
    """The answers behind ``still_married``: the cost of the home where only that is missing."""
    if answers.get("taxpayer.apart_last_six_months") and answers.get("taxpayer.paid_home_cost") is False:
        return ["taxpayer.paid_home_cost"]
    return ["taxpayer.marital_status", "taxpayer.apart_last_six_months"]


def without_spouse(w: Work) -> bool:
    """A married person's return without the spouse, for a rule that does not refer to IRC 7703, so that living apart changes
    nothing. "A separate return includes a return claiming married filing separately, single, or head of household filing
    status", and "you may be considered unmarried for the purpose of using head of household status but not for other
    purposes": Pub. 501 (2025), p. 8."""
    return w.status == SEPARATE or w.status == "head_of_household" and bool(w.says("married_at_year_end"))


def reached(w: Work, person: str, age: int, *, day_before: bool = True) -> bool:
    """Whether somebody reached an age by the end of the year, or by the day of death: "A person is considered to reach age 65
    on the day before the person's 65th birthday" (Instructions for Form 1040 (2025), p. 33). The day of a spouse's death is
    asked only where the birthday was in that year."""
    born = w.says("birth_date", person)
    if born is None:
        return False
    year = born.year + age
    birthday = date(year, 3, 1) if (born.month, born.day) == (2, 29) and year % 4 else born.replace(year=year)
    on = date.fromordinal(birthday.toordinal() - day_before)
    if person != "spouse" or not w.facts.spouse_died_in_year or on.year != w.year:
        return on.year <= w.year
    died = w.need("spouse_died_on")
    if died is not None and died.year != w.year:
        w.check.add("missing", "facts_contradict", questions=["spouse_died_on"])
    return died is not None and on <= died


def filer_ssn(w: Work) -> dict[str, bool]:
    """Whose Social Security number is valid for work. Asked once a credit or deduction needs it."""
    return {person: bool(w.need("ssn_valid_for_work", person)) for person in w.people}


def dependents(w: Work) -> list[Member]:
    """The dependents, in their order, and after them the children who count although they are none."""
    if w.facts.dependents and can_be_claimed(w) and dependent_taxpayer(w):
        w.refuse("dependents_of_a_dependent_not_covered")  # "You can't claim any dependents"
    seen = w.listed = [_seen(w, i, d) for i, d in enumerate(w.facts.dependents, 1)]
    out: list[Member] = []
    for p in seen:
        if p.row.born is not None and w.year < p.row.born.year:
            w.check.add("missing", "facts_contradict", questions=["dependents"])
        elif p.elsewhere and p.dependent:
            w.refuse("child_elsewhere_not_covered", person=p.key)
        elif p.dependent:
            out.append(_member(w, p, sum(m.dependent for m in out) + 1))
            if p.shared:
                w.note("form_2120_needed", person=p.key)
            if p.kept:
                w.note("claim_stays_with_you", person=p.key)
        elif p.dependent is False:
            w.note("not_a_dependent", person=p.key, question=p.why.partition(".")[2])
    out += [_member(w, p, 0) for p in seen
            if p.unlisted and p.row.born.year <= w.year]
    w.home_child = bool(people.own_child_at_home(seen)) and w.says("paid_home_cost") is not False
    w.shared_child = not w.facts.spouse_died_in_year and people.keeps_home_for(seen, w.says) is False and any(
        p.shared and p.dependent and p.lived and p.relation in people.OWN_CHILD for p in seen)
    if not any(m.credit for m in out) and not any(m.age < 17 and m.qualifying and m.has_ssn and m.dependent for m in out):
        return out
    if w.need("credits_disallowed_before"):
        w.refuse("credit_after_disallowance_not_covered")  # Form 8862
    # "If you are filing a joint return, only one filer must have a valid SSN": Instructions for Schedule 8812, p. 1.
    if any(m.credit == "child_tax_credit" for m in out) and not any(filer_ssn(w).values()):
        for m in out:
            if m.credit == "child_tax_credit":
                m.credit, m.decided_by = "credit_for_other_dependents", "taxpayer.ssn_valid_for_work"
    # "If you, or your spouse if filing jointly, don't have an SSN or ITIN issued on or before the due date of your 2025 return
    # (including extensions), you can't claim either credit": Step 3, question 1, and Step 5, question 1, pp. 18-19.
    for p in w.people:  # any number does, so it is asked of nobody with a Social Security number, and not while that is open
        if w.need("ssn_valid_for_work", p) is False and w.need("has_itin_or_atin", p) is False:
            for m in out:
                m.credit, m.decided_by = None, f"{p}.has_itin_or_atin"
            w.note("credits_need_a_tax_number", person=p)
    return out


def for_credit(w: Work, members: list[Member], ask: people.Ask | None = None) -> list[people.Person]:
    """Those on the list who are no dependents because of their citizenship or their own support, held against the tests of
    the earned income credit, which asks for neither: IRC 32(c)(3)(A); Instructions for Form 1040 (2025), Line 27a, Step 3,
    p. 41. ``ask``: for a look that asks nothing yet."""
    counted, out = {m.person for m in members}, []
    for p in w.listed:
        if p.key in counted or p.dependent is not False or p.why.partition(".")[2] not in ("us_status", "supports_self"):
            continue
        if ask is None:
            for question, value in (("birth_date", p.row.born), ("has_ssn", p.row.has_ssn)):
                if value is None:
                    w.check.add("missing", "question_open", question=question, person=p.key)
        elif p.row.born is not None and p.row.born.year > w.year:
            continue
        out.append(people.look(w.year, p.key, p.row, _filers(w), ask or w.need, joint=w.joint, for_credit=True))
    return out


def as_member(w: Work, p: people.Person) -> Member:
    return _member(w, p, 0)


def _filers(w: Work) -> list[date]:
    return [born for p in w.people if (born := w.says("birth_date", p)) is not None]


def _seen(w: Work, i: int, d: Dependent) -> people.Person:
    person = f"dependent_{i}"
    if d.us_status is not False:
        for question, value in (("birth_date", d.born), ("has_ssn", d.has_ssn), ("us_status", d.us_status)):
            if value is None:
                w.check.add("missing", "question_open", question=question, person=person)
        if d.us_status and d.only_canada_or_mexico is None:  # the row held both answers in one until 2026-12-25
            w.check.add("missing", "question_open", question="us_status", person=person)
    # A child who is no citizen or resident matters where a filing status can hang on it. The earned income credit looks again.
    return people.look(w.year, person, d, _filers(w), w.need, joint=w.joint, separate=without_spouse(w), married=True,
                       for_home=not w.joint and w.status != SEPARATE and w.form == "f1040")


def _member(w: Work, p: people.Person, row: int) -> Member:
    d, person = p.row, p.key
    age = w.year - d.born.year
    m = Member(person, row, age, d.born, bool(d.has_ssn), bool(p.lived), qualifying=bool(p.qualifying), student=p.student,
               disabled=p.disabled, dependent=bool(p.dependent), released=p.released, of_a_parent=p.of_a_parent)
    if not m.dependent:
        m.decided_by = p.why
        return m
    related = d.us_status and not d.only_canada_or_mexico  # Step 3, question 2, and Step 5, question 3: not Canada or Mexico
    if related:
        if m.qualifying and age < 17 and d.has_ssn:
            # "a social security number (SSN) valid for employment and issued ... on or before the due date": Step 3, question 3
            m.has_ssn = w.need("ssn_valid_for_work", person) is not False
        if m.qualifying and age < 17 and m.has_ssn:
            m.credit = "child_tax_credit"
        elif d.has_ssn and m.has_ssn or d.has_ssn is not None and w.need("has_itin_or_atin", person):
            m.credit = "credit_for_other_dependents"
    if m.credit != "child_tax_credit":
        m.decided_by = f"{person}." + (
            "us_status" if not related else "lived_with_you" if p.with_others and age < 17 else
            "birth_date" if age >= 17 or p.relation in _CHILDREN and not m.qualifying else
            "relation" if not m.qualifying else "ssn_valid_for_work" if d.has_ssn else "has_ssn")
    return m


def tick_dependents(w: Work, members: list[Member]) -> None:
    """Rows (5) to (7) of the Dependents section. Four people fit; the others go on a statement. "And in the U.S." on row (5)
    decides the earned income credit alone (p. 41), so it is asked for that credit, and ticked whenever it is known. Form
    1040-NR prints neither that box nor row (6)."""
    f, members = w.form, [m for m in members if m.dependent]
    if len(members) > 4:
        w.s.tick(f, "dependents.more_than_four")
        w.note("dependents_statement_needed")
    for m in members[:4]:
        for name, on in (("lived_with_you", m.lived_with_you),
                         ("lived_with_you_in_us", m.lived_with_you and w.says("lived_with_you_in_us", m.person)),
                         ("full_time_student", m.student), ("permanently_disabled", m.disabled)):
            if on and w.s.prints(f, f"dependent_{m.row}.{name}"):
                w.s.tick(f, f"dependent_{m.row}.{name}")
        if m.credit:
            w.s.tick(f, f"dependent_{m.row}.{m.credit}")
