"""The official family tests on the people the profile lists, for the refund estimate.

The return calculator asks each part of the tests (compute/people.py). Here the same look reads what the profile records and
takes the likely answer for the rest: somebody listed as a dependent is one until a recorded fact speaks against it. Read
2026-12-25: Instructions for Form 1040 (2025), pp. 14-21; Pub. 501 (2025), Table 4, p. 10, and the tiebreaker rules, pp. 15-18."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from taxfill_core.compute import people
from taxfill_core.compute.models import Dependent as Row
from taxfill_core.compute.w2 import same_name
from taxfill_core.schemas.profile import Dependent, Household, Profile

__all__ = ["Member", "apart_with_a_child", "can_be_a_child", "counted_birth", "death_year", "dependents_of", "family", "is_foster_child",
           "is_housemate", "is_own_child", "kept_home", "lived_apart", "open_questions", "opens_head", "spouses_home", "untold"]


def _words(*words: str) -> frozenset[str]:
    return frozenset(map(same_name, words))


def _of(owners: Iterable[str], people: Iterable[str]) -> frozenset[str]:
    """Somebody else's people: "partner's child", "child of partner", "child of my partner"."""
    people = tuple(people)
    return _words(*(text for a in owners for b in people for text in (f"{a}'s {b}", f"{b} of {a}", f"{b} of my {a}")))


# The recorded relationship, one word by itself (same_name takes out spaces and signs), as the look names it. A parent, a
# grandparent, an aunt, an uncle or an in-law cannot be a qualifying child (IRC 152(c)(2): a child, a brother or sister, or a
# descendant of one), so they bring the credit for other dependents only. Such a relative may live elsewhere (152(d)(2)(C), (D),
# (F), (G)); the housemates are dependents only as members of the household (152(d)(2)(H)). So is a partner's child, who is no
# child, stepchild or relative of the filer (Instructions for Form 1040 (2025), p. 17, Step 1, and p. 19, Step 4), and "other",
# as the return calculator takes it. A word that is not here decides nothing (untold).
_CHILD_WORDS = ("child", "son", "daughter", "kid", "baby")
_SPOUSES = ("spouse", "wife", "husband")
_PARENTS = _words("parent", "mother", "father", "mom", "mum", "dad", "stepparent", "stepmother", "stepfather")
_GRANDPARENTS = _words("grandparent", "grandmother", "grandfather", "grandma", "grandpa", "great-grandparent", "great-grandmother",
                       "great-grandfather")
_AUNTS = _words("aunt", "uncle", "parent-in-law", "mother-in-law", "father-in-law", "son-in-law", "daughter-in-law", "brother-in-law",
                "sister-in-law", "aunt_uncle_or_in_law") | _of(_SPOUSES, ("mother", "father", "parent", "brother", "sister"))
_RELATIVES = _PARENTS | _GRANDPARENTS | _AUNTS
_MATES = ("cousin", "friend", "partner", "unmarried partner", "domestic partner", "life partner", "girlfriend", "boyfriend", "fiance",
          "fiancee", "fiancé", "significant other", "roommate", "housemate", "flatmate")
_HOUSEMATES = _words(*_MATES, "foster parent", "distant_relative", "other", "not related", "unrelated", "no relation", "godchild", "godson",
                     "goddaughter") | _of(_MATES, (*_CHILD_WORDS, "mother", "father", "parent", "brother", "sister"))
# Of those who can be a qualifying child, who is no son or daughter: IRC 7703(b)(1) asks for a child of 152(f)(1).
_SIBLINGS = _words("sibling", "brother", "sister", "half-brother", "half-sister", "half-sibling", "stepbrother", "stepsister",
                   "stepsibling")
_NIECES = _words("nephew", "niece", "niece_or_nephew")
_GRANDCHILDREN = _words("grandchild", "grandson", "granddaughter", "grandkid", "great-grandchild", "great-grandson",
                        "great-granddaughter")
_KIN = _SIBLINGS | _NIECES | _GRANDCHILDREN
# A child for every rule here but one: the qualifying surviving spouse needs "a son, stepson, daughter, or stepdaughter" (IRC
# 2(a)(1)(B)(i); Instructions for Form 1040: "a child or stepchild (not a foster child)").
_FOSTER = _words("foster", "foster child", "foster son", "foster daughter")
_STEP = _words("stepchild", "stepson", "stepdaughter") | _of(_SPOUSES, _CHILD_WORDS)
_CHILDREN = _words(*_CHILD_WORDS, *(f"{how} {what}" for how in ("adopted", "adoptive", "biological", "natural", "own", "newborn")
                                    for what in _CHILD_WORDS))
_AS = ((_PARENTS, "parent"), (_GRANDPARENTS, "grandparent"), (_AUNTS, "aunt_uncle_or_in_law"), (_HOUSEMATES, "distant_relative"),
       (_SIBLINGS, "sibling"), (_NIECES, "niece_or_nephew"), (_GRANDCHILDREN, "grandchild"), (_FOSTER, "foster_child"),
       (_STEP, "stepchild"), (_CHILDREN, "child"))
_TOLD = frozenset().union(*(words for words, _ in _AS))

# The answer to a question of the look that nobody recorded. The others are "no": no student, no Form 8332, no joint return.
_LIKELY = {"lived_with_you": True, "placed_by_agency": True, "lived_all_year": True, "income_under_limit": True,
           "paid_most_support": True, "can_be_claimed": True, "paid_home_cost": True, "who_comes_first": "other_parent_first"}


def _value(holder: Any, field: str) -> Any:
    return getattr(getattr(holder, field, None), "value", None)


def _word(d: Dependent) -> str:
    return same_name((d.relationship or "").strip().casefold().removeprefix("my "))


def is_housemate(d: Dependent) -> bool:
    """A dependent only as a member of the household all year."""
    return _word(d) in _HOUSEMATES or is_foster_child(d) and d.placed_by_agency is False


def can_be_a_child(d: Dependent) -> bool:
    """The recorded relationship allows a qualifying child."""
    return _word(d) not in _RELATIVES and not is_housemate(d)


def untold(d: Dependent) -> bool:
    """What the person is to the filer is not recorded, or in a word that leaves it open, like "relative"."""
    return _word(d) not in _TOLD


def is_own_child(d: Dependent) -> bool:
    """A son, a daughter, a stepchild or a foster child, as far as the recorded relationship tells (IRC 152(f)(1))."""
    return can_be_a_child(d) and _word(d) not in _KIN


def is_foster_child(d: Dependent) -> bool:
    return _word(d) in _FOSTER


def _taken(d: Dependent, *, joint: bool = False, nobodys: bool = False) -> bool:
    """Somebody else claims this person, and by right. Of your own child alone two more answers count: the other parent has them by
    Form 8332, which is another matter, or nobody comes first. The second is a parent's: a stepparent alone comes after the
    child's parents (Instructions for Form 1040 (2025), p. 21), and on a ``joint`` return one of the two is a parent.
    Form 8332 is a parent's too, and explains no stepparent's no about a child who is ``nobodys`` dependent anyway. Of any other
    stepchild it leaves the stepparent the rest only where nobody comes first (IRC 152(c)(4))."""
    own = is_own_child(d) and not is_foster_child(d)
    parent = own and (joint or _word(d) not in _STEP)
    released = (parent or own and not nobodys and d.who_comes_first == "neither") and d.released_to_other_parent
    # A form for the other parent says no by itself where nobody recorded the answer, as in _look: of a grandchild too.
    no = d.can_be_claimed is False or d.can_be_claimed is None and not nobodys and bool(d.released_to_other_parent)
    return no and not (released or parent and d.who_comes_first == "neither")


@dataclass(frozen=True)
class Member:
    """One person of the list with what the tests make of them."""

    row: Dependent
    seen: people.Person
    year: int
    joint: bool = False

    @property
    def unborn(self) -> bool:
        return self.row.dob is not None and self.row.dob.year > self.year

    @property
    def dependent(self) -> bool:
        return bool(self.seen.dependent) and not self.unborn and not self.relative_open

    @property
    def relative_at_most(self) -> bool:
        """A stepchild, on the return of the stepparent alone, or a foster child, of the age of a child, who lived elsewhere: no
        qualifying child without a home in common (IRC 152(c)(1)(B)), and no parent for whom Form 8332 counts (152(e))."""
        return self.seen.with_others and self.row.dob is not None

    @property
    def through_the_spouse(self) -> bool:
        """A stepchild who is a relative at most, on the return of a married person without the spouse: what the filer paid counts as
        paid by the spouse, the child's parent (IRC 152(d)(5)(A)(ii))."""
        return self.seen.why.endswith(".relation") and not self.unborn

    @property
    def spouse_open(self) -> bool:
        """Such a stepchild whom no other recorded fact rules out: a dependent after all if the spouse is not the child's parent."""
        d = self.row
        claimable = d.can_be_claimed if d.can_be_claimed is not None else not d.released_to_other_parent
        return (self.through_the_spouse and claimable and not d.joint_return
                and d.income_under_limit is not False and (d.paid_most_support is not False or bool(d.multiple_support)))

    @property
    def counts_with_the_parent(self) -> bool:
        """A stepchild whom a couple's joint return has, and a return without the child's parent has not."""
        return self.joint and self.dependent and self.seen.relation == "stepchild" and self.seen.qualifying is False

    @property
    def relative_unsaid(self) -> tuple[str, ...]:
        """The tests of a qualifying relative that nobody recorded for such a child (IRC 152(d)(1)(B) to (D))."""
        d = self.row
        return tuple(name for name, open_ in (
            ("can_be_claimed", d.can_be_claimed is None), ("income_under_limit", d.income_under_limit is None),
            ("paid_most_support", d.paid_most_support is None and not d.multiple_support)) if open_)

    @property
    def relative_open(self) -> bool:
        """Such a child counts only with all of them recorded: a child of this age as a rule lives with somebody whose qualifying
        child they are. Until then the child brings nothing, and the range holds the other case."""
        return self.relative_at_most and bool(self.seen.dependent) and not self.unborn and bool(self.relative_unsaid)

    @property
    def released(self) -> bool:
        """The other parent has the child tax credit by Form 8332, and the rest stays with you, where the child lived."""
        return self.seen.released and self.row.lived_with_you is not False

    @property
    def released_by_you(self) -> bool:
        """The same of a parent, who alone keeps the credit for care (IRC 21(e)(5), the custodial parent)."""
        return self.released and self.seen.of_a_parent

    @property
    def stepparent_open(self) -> bool:
        """A stepchild whom one parent released to the other, on the return of the stepparent alone, and nobody recorded whether
        a parent or somebody else comes first (IRC 152(c)(4)). Until then the child brings nothing."""
        d, seen = self.row, self.seen
        return (seen.claim == "other_child" and is_own_child(d) and not is_foster_child(d) and seen.dependent is False
                and not self.unborn and bool(d.released_to_other_parent) and d.who_comes_first is None)

    @property
    def nobodys(self) -> bool:
        """Nobody can list this person: no U.S. citizen, national or resident, or somebody who pays most of their own support."""
        return self.seen.why.endswith((".us_status", ".supports_self"))

    @property
    def taken(self) -> bool:
        return _taken(self.row, joint=self.joint, nobodys=self.nobodys)

    @property
    def makes_a_surviving_spouse(self) -> bool:
        """A son, a daughter or a stepchild who can have lived in the home all year, as far as the record tells, and "whom you can
        claim as a dependent or could claim as a dependent except that" the child had too much income or files a joint return
        (Instructions for Form 1040 (2025), p. 15, item 2; IRC 2(a)(1)(B)). Not one released by Form 8332, nor one who pays most
        of their own support."""
        d, why = self.row, self.seen.why.rpartition(".")[2]
        if not is_own_child(d) or is_foster_child(d) or False in (d.lived_with_you, d.lived_all_year) or self.unborn:
            return False
        but_for = why == "joint_return" or why == "income_under_limit" and (d.paid_most_support is not False or bool(d.multiple_support))
        return self.dependent or but_for and not self.taken and not d.released_to_other_parent

    @property
    def of_credit_age(self) -> bool:
        """The child tax credit needs a qualifying child: a grandchild or a sister who lived elsewhere is none, nor is a stepchild
        or a foster child without a parent on the return."""
        return can_be_a_child(self.row) and (
            self.row.lived_with_you is not False or is_own_child(self.row) and not self.relative_at_most)

    @property
    def income_open(self) -> bool:
        """A dependent only with an income under the limit and most of the support from you, and that is not recorded."""
        d = self.row
        return self.dependent and self.seen.qualifying is False and not self.seen.elsewhere and (
            d.income_under_limit is None or d.paid_most_support is None and not d.multiple_support)

    @property
    def claim_open(self) -> bool:
        """An own child who lived elsewhere, and nobody said whether the other parent signed Form 8332."""
        return self.seen.elsewhere and self.dependent and self.row.can_be_claimed is None


def _look(place: int, d: Dependent, year: int, filers: list[date], joint: bool, separate: bool, asked: list[str] | None = None, *,
          for_credit: bool = False) -> Member:
    """``for_credit``: the tests of the earned income credit alone, as in people.look."""
    relation = next((name for words, name in _AS if _word(d) in words), "child")
    child = relation in ("child", "stepchild", "foster_child", "sibling", "niece_or_nephew", "grandchild")
    row = Row(name=d.name, relationship=relation, us_status=d.is_us_citizen_national_or_resident is not False,
              born=d.dob or date(year - (10 if child else 40), 6, 1))

    def ask(question: str, _person: str) -> Any:
        if question == "married_at_year_end":  # the profile has only the joint return
            question = "joint_return"
        said = getattr(d, question)
        if question == "can_be_claimed" and d.released_to_other_parent and (for_credit or row.us_status is False) and (
                said is None or relation == "child" or joint and relation == "stepchild"):
            # The form gives the other parent the tax credits of a dependent, which this child brings nobody. The child counts for
            # head of household and the earned income credit "without regard to section 152(e)" (IRC 2(b)(1)(A)(i), 32(c)(3)(A)).
            # Only a parent can sign it, and a stepparent alone is none ("biological or adoptive": Instructions for Form 1040 (2025),
            # p. 21), so their recorded no has another reason: one of the child's parents comes first (IRC 152(c)(4)).
            return True
        if said is None and asked is not None:
            asked.append(question)
        if question == "can_be_claimed" and said is None and d.released_to_other_parent:
            return False
        return _LIKELY.get(question, False) if said is None else said

    return Member(d, people.look(year, str(place), row, filers, ask, for_home=True, joint=joint, separate=separate,
                                 for_credit=for_credit), year, joint)


def _filers(profile: Profile, year: int) -> tuple[list[date], bool, bool]:
    """The birth dates of the couple, whether it is their return, and whether it is one of a married person alone. Theirs: on
    it a stepchild is the child of one of the two. A joint return is also that of the year of a spouse's death, and of the
    year before a death that came before filing (Instructions for Form 1040 (2025), p. 13)."""
    household = profile.household
    born = [b for p in (profile.identity, household.spouse if household else None) if (b := _value(p, "dob")) is not None]
    status, marital, died = _value(household, "filing_status"), _value(household, "marital_status"), death_year(household)
    married = marital == "married" or marital == "widowed" and died is not None and died >= year
    joint = status == "married_filing_jointly" or not status and married
    return born, joint, not joint and (married or status == "married_filing_separately")


def family(profile: Profile, year: int) -> list[Member]:
    """Everybody listed, in the order of the list."""
    household = profile.household
    if household is None:
        return []
    return [_look(i, d, year, *_filers(profile, year)) for i, d in enumerate(household.dependents)]


def open_questions(profile: Profile, year: int) -> list[list[str]]:
    """For everybody listed, the parts of the test that the look asks and nobody recorded, in its order. A person without a birth
    date has none yet, one without a clear relationship only the home: those two say which part comes next."""
    household, out = profile.household, []
    for i, d in enumerate(household.dependents if household is not None else []):
        asked: list[str] = []
        if d.dob is not None and d.dob.year <= year and not untold(d):
            seen = _look(i, d, year, *_filers(profile, year), asked)
            # The look at a dependent ends with a child who pays most of their own support. The earned income credit does not mind
            # who pays (IRC 32(c)(3)(A)), only whether somebody else comes first: 152(c)(4). Form 8332 has no effect on such a
            # child, who has to get over half of the support from the parents for it (152(e)(1)(A)).
            if seen.nobodys:
                more: list[str] = []
                _look(i, d, year, *_filers(profile, year), more, for_credit=True)
                asked += [question for question in more if question not in asked]
        elif d.dob is not None and d.dob.year <= year and d.lived_with_you is None:
            asked.append("lived_with_you")
        out.append(asked)
    return out


def dependents_of(profile: Profile, year: int) -> list[Dependent]:
    """The people who can be the filer's dependents, as far as the record goes: nobody who is not a U.S. citizen, national or
    resident or a resident of Canada or Mexico (IRC 152(b)(3)), no friend or cousin recorded as living elsewhere (152(d)(2)(H)),
    and nobody whom another recorded fact rules out. The one list for every place that names a dependent by its position."""
    return [m.row for m in family(profile, year) if m.dependent]


# ── the home ─────────────────────────────────────────────────────────────────
def _keeps(members: Iterable[Member], *, own_child: bool = False) -> bool:
    """Somebody of the list opens head of household, if you paid for the home: only a recorded no speaks against that."""
    rows = {m.seen.key: m.row for m in members if not (m.taken or m.unborn)}

    def ask(_question: str, person: str) -> bool:
        return person not in rows or rows[person].paid_home_cost is not False

    return bool(people.keeps_home_for([m.seen for m in members if m.seen.key in rows], ask, own_child=own_child))


def opens_head(profile: Profile, year: int, *, own_child: bool = False, other_than_spouses_child: bool = False) -> bool | None:
    """Whether somebody listed opens head of household for you (Instructions for Form 1040 (2025), pp. 14-15). None: nobody is
    listed. ``own_child``: for a married person who lived apart from the spouse. ``other_than_spouses_child``: without the
    children who open the status of a qualifying surviving spouse."""
    members = family(profile, year)
    counted = [m for m in members if not (other_than_spouses_child and m.makes_a_surviving_spouse)]
    return _keeps(counted, own_child=own_child) if members else None


def kept_home(profile: Profile, year: int) -> bool | None:
    """The test of head of household: hoh_qualifying_person, the whole test in one answer, or the cost of the home with
    somebody who is recorded as living there. None: open."""
    household = profile.household
    said, paid = _value(household, "hoh_qualifying_person"), _value(household, "paid_home_cost")
    if said is not None or household is None:
        return said
    members = family(profile, year)
    parents = [m for m in members if _word(m.row) in _PARENTS and _keeps([m])]
    if paid and _keeps([m for m in members if m.row.lived_with_you]) or any(m.row.paid_home_cost for m in parents):
        return True
    # The own home of a father or mother (Test 1, p. 14) is another one than yours only for one who did not live with you.
    elsewhere = any(m.row.lived_with_you is not True and m.row.paid_home_cost is not False for m in parents)
    return False if paid is False and not elsewhere else None


def spouses_home(profile: Profile, year: int) -> bool | None:
    """The same for a qualifying surviving spouse: maintained_home_for_dependent_child, or the cost of the home with a child of
    yours who is recorded as living there all year. False also where nobody listed can be that child."""
    household = profile.household
    said, paid = _value(household, "maintained_home_for_dependent_child"), _value(household, "paid_home_cost")
    if said is not None or household is None:
        return said
    members = family(profile, year)
    children = [m.row for m in members if m.makes_a_surviving_spouse]
    if paid is False or members and not children:
        return False
    return paid and any(d.lived_with_you and d.lived_all_year for d in children) or None


# ── the spouse ───────────────────────────────────────────────────────────────
def lived_apart(profile: Profile) -> bool | None:
    """The spouse did not live in your home in the last six months of the year (IRC 7703(b)(3))."""
    half, all_year = (_value(profile.household, f) for f in ("apart_last_six_months", "spouses_lived_apart_all_year"))
    return True if half or all_year else half


def apart_with_a_child(profile: Profile, year: int) -> bool | None:
    """IRC 7703(b), for somebody who is married: a child of theirs, a dependent or released to the other parent, lived with
    them for more than half of the year, and the spouse did not in its last six months. None: one of the two is not recorded."""
    at_home = {m.row.lived_with_you for m in family(profile, year) if is_own_child(m.row) and (m.dependent or m.released)} - {False}
    apart = lived_apart(profile)
    return bool(at_home) and apart is not False and (True if apart and True in at_home else None)


def death_year(household: Household | None) -> int | None:
    """The year of the spouse's death, from either answer."""
    died = _value(household, "spouse_died_on")
    return _value(household, "spouse_death_year") or (died.year if died is not None else None)


def counted_birth(born: date | None, died: date | None, year: int) -> date | None:
    """The birth date for the tests of age at the end of ``year``. Who died in it before the birthday did not get older any
    more, and counts as born a year later. "A person is considered to reach age 65 on the day before the person's 65th
    birthday" (Instructions for Form 1040 (2025), p. 33)."""
    if born is None or died is None or died.year != year:
        return born
    birthday = date(year, 3, 1) if (born.month, born.day) == (2, 29) and year % 4 else born.replace(year=year)
    return born if birthday - timedelta(days=1) <= died else date(born.year + 1, 7, 1)
