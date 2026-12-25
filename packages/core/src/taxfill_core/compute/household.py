"""Who is on the return: the filers, the couple's own rules, and what each dependent counts for.

Read 2026-12-22: Instructions for Form 1040 (2025), Who Qualifies as Your Dependent, Steps 1 to 5, pp. 17-20, and Lines 12b to 12e,
pp. 33-34; Instructions for Schedule 8812 (2025), pp. 1-2."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from taxfill_core.compute.common import SEPARATE, Work
from taxfill_core.compute.models import Dependent

__all__ = ["Member", "can_be_claimed", "check_filers", "claimed_elsewhere", "considered_age", "couple", "dependent_taxpayer", "dependents",
           "filer_ssn", "tick_dependents"]

# "Son, daughter, stepchild, foster child, brother, sister, stepbrother, stepsister, half brother, half sister, or a
# descendant of any of them (for example, your grandchild, niece, or nephew)": Step 1, p. 17.
_CHILD_LINE = frozenset({"child", "stepchild", "foster_child", "grandchild", "sibling", "niece_or_nephew"})
_YOUNGER = frozenset({"sibling", "niece_or_nephew"})  # the others are younger by nature, or the test says nothing more
_OTHER_LINE = frozenset({"parent", "grandparent", "other"})


@dataclass
class Member:
    """One dependent. ``qualifying`` is Step 1's qualifying child; ``credit`` is the box in row (7)."""

    person: str
    row: int
    age: int  # on December 31: a birthday on January 1 counts in the new year (Instructions for Schedule 8812, p. 2)
    born: date
    has_ssn: bool
    lived_with_you: bool
    qualifying: bool
    student: bool = False
    disabled: bool = False
    credit: str | None = None  # "child_tax_credit" or "credit_for_other_dependents"
    decided_by: str | None = None  # the answer that keeps the person out of the child tax credit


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
    # In a community property state half of the couple's income belongs on each return (Pub 555).
    if married and w.need("community_property_state"):
        w.refuse("community_property_not_covered")
    return married


def filer_ssn(w: Work) -> dict[str, bool]:
    """Whose Social Security number is valid for work. Asked once a credit or deduction needs it."""
    return {person: bool(w.need("ssn_valid_for_work", person)) for person in w.people}


def dependents(w: Work) -> list[Member]:
    if w.facts.dependents and can_be_claimed(w) and dependent_taxpayer(w):
        w.refuse("dependents_of_a_dependent_not_covered")  # "You can't claim any dependents"
    out = [m for i, d in enumerate(w.facts.dependents, 1) if (m := _member(w, f"dependent_{i}", i, d)) is not None]
    if not any(m.age < 17 and m.qualifying and m.has_ssn for m in out) and not any(m.credit for m in out):
        return out
    if w.need("credits_disallowed_before"):
        w.refuse("credit_after_disallowance_not_covered")  # Form 8862
    # "If you are filing a joint return, only one filer must have a valid SSN": Instructions for Schedule 8812, p. 1.
    if any(m.credit == "child_tax_credit" for m in out) and not any(filer_ssn(w).values()):
        for m in out:
            if m.credit == "child_tax_credit":
                m.credit, m.decided_by = "credit_for_other_dependents", "taxpayer.ssn_valid_for_work"
    return out


def _member(w: Work, person: str, row: int, d: Dependent) -> Member | None:
    for question, value in (("birth_date", d.born), ("has_ssn", d.has_ssn), ("us_status", d.us_status)):
        if value is None:
            w.check.add("missing", "question_open", question=question, person=person)
    if w.need("can_be_claimed", person) is False:
        w.refuse("dependent_cannot_be_claimed", person=person)
    lived = w.need("lived_with_you", person)
    if d.born is None:
        return None
    age = w.year - d.born.year
    if age < 0:
        w.check.add("missing", "facts_contradict", questions=["dependents"])
        return None
    relation = (d.relationship or "").strip().casefold().replace(" ", "_")
    if relation not in _CHILD_LINE | _OTHER_LINE:
        relation = w.need("relation", person)
    m = Member(person, row, age, d.born, bool(d.has_ssn), bool(lived), qualifying=False)
    if relation in _CHILD_LINE:
        m.student = 19 <= age < 24 and bool(w.need("full_time_student", person))
        m.disabled = age >= 19 and not m.student and bool(w.need("permanently_disabled", person))
        filers = [born for p in w.people if (born := w.says("birth_date", p)) is not None]
        younger = relation not in _YOUNGER or not filers or d.born > min(filers)
        if m.disabled or (age < 19 or m.student) and younger:
            m.qualifying = bool(lived)
            if lived is False:  # a child of parents who live apart has rules of its own (p. 20)
                w.refuse("child_elsewhere_not_covered", person=person)
    if d.us_status:  # Step 3, question 2, and Step 5, question 3; without it a dependent brings no credit
        if m.qualifying and age < 17 and d.has_ssn:
            m.credit = "child_tax_credit"
        elif d.has_ssn or d.has_ssn is False and w.need("has_itin_or_atin", person):
            m.credit = "credit_for_other_dependents"
    if m.credit != "child_tax_credit":
        m.decided_by = f"{person}." + (
            "us_status" if not d.us_status else "relation" if relation not in _CHILD_LINE else
            "birth_date" if age >= 17 or not m.qualifying else "has_ssn")
    return m


def tick_dependents(w: Work, members: list[Member]) -> None:
    """Rows (5) to (7) of the Dependents section. Four people fit; the others go on a statement. "And in the U.S." on row (5)
    decides the earned income credit alone (p. 41), so it is asked for that credit, and ticked whenever it is known. Form
    1040-NR prints neither that box nor row (6)."""
    f = w.form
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
