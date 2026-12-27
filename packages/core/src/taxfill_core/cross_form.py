"""The ``cross_form`` rules of the form packs, and what such a rule cannot say.

A rule holds a line of one form against a line of another: ``31 == sched_1.3``. That is true for the usual return. The
forms themselves know more cases: a part that stays blank, a form filed in several copies, the statement of a year with two
residencies, a couple that files apart in its state. The table at the end of this module names them, each with the official
text it rests on. A rule without an entry is held as it stands.

What cannot be held is SKIPPED, with the reason and what to look at. It is never left out, and it is never a FAIL.
:func:`taxfill_core.verify.verify_filing` reports the results in its cross_form section, under the text of the pack's rule.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from decimal import Decimal
from functools import cached_property
from itertools import combinations, product
from typing import NamedTuple

from taxfill_core.schemas.formpack import FormPack
from taxfill_core.verify import (
    _DUAL_RETURN,
    _DUAL_STMT,
    FAIL,
    PASS,
    SKIPPED,
    CrossFormCheck,
    FilingItem,
    _amount,
    _checkbox_member_selected,
    _lookup_raw,
    _other_entry,
    irs_round,
)

__all__ = ["of_two_returns", "pack_rule_checks", "returns_apart", "usual_key"]

_OTHER_MAIN = {"f1040": "f1040nr", "f1040nr": "f1040"}
_NAME = {"f1040": "Form 1040", "f1040nr": "Form 1040-NR"}
# The main forms, and the schedules that go with a Form 1040-NR whether it is the return or the statement.
_OF_EITHER_PART = frozenset({"f1040", "f1040nr", "sched_a_nr", "sched_nec", "sched_oi"})


def of_two_returns(relation: str, form_key: str, statements: Collection[str]) -> bool:
    """Whether a relation on ``form_key`` holds a form that is only a statement against a form that goes with the return.

    ``statements``: the keys of the forms that are statements. In a year with a change of status one main form is the return
    and the other one shows the income of the other part: "Attach a statement to your return to show the income for the part of
    the year you are a nonresident. You can use Form 1040-NR as the statement" (Pub. 519 (2025), chapter 6). Everything else is
    attached to the return, except the three schedules that only a nonresident has."""
    forms = {form_key, *re.findall(r"\b([a-z]\w*)\.\w", relation)}
    return bool(forms & set(statements)) and not forms <= _OF_EITHER_PART


def usual_key(pack: FormPack) -> str:
    """The key by which the rules of other packs call a form, the name of its folder: 'f1040nr', 'sched_1a', 'dr0104'."""
    name = pack.form.removeprefix("Form ")
    if pack.jurisdiction == "federal" and (schedule := re.search(r"Schedule ([0-9A-Z-]+)", name)):
        key = "sched_" + schedule[1].replace("-", "").lower()
        return f"{key}_nr" if key == "sched_a" and "1040-NR" in name else key
    key = re.sub(r"\W", "", name).lower()
    return f"f{key}" if pack.jurisdiction == "federal" else key


def _status_of(line: str) -> str | None:
    """The filing status that a box stands for; None for a box beside them ("different from your federal filing status")."""
    if re.search("election|different|differs|not_same|changed|amended", line):
        return None
    if re.search("same_return|combined", line):
        return "columns"  # two spouses who file apart on one form
    if re.search("joint|mfj", line):
        return "joint"
    if re.search("separat|mfs", line):
        return "separate"
    return "head" if re.search("head|hoh", line) else "single"


class _Form:
    """A form of the filing with its amounts. Blank and 0 are alike, as on paper."""

    def __init__(
        self, item: FilingItem, fields: Mapping[str, str], values: Mapping[str, float | int | Decimal],
    ) -> None:
        self.key, self.pack, self.year = item.form_key, item.pack, item.pack.tax_year
        self.usual = usual_key(item.pack)
        self.federal = item.pack.jurisdiction == "federal"
        # What the caller added to the usual key: '_2' in 'sched_c_2'. None: another name altogether.
        self.ending = self.key.removeprefix(self.usual) if self.key.startswith(self.usual) else None
        self.fields, self.values = fields, values

    def amount(self, line: str) -> Decimal:
        found = _amount(self.values, line) or Decimal(0)
        return -abs(found) if line in self.losses else found

    def says(self, line: str, entry: str = "") -> bool:
        """Whether a box is ticked, or a line for text has this entry."""
        field = next((f for f in self.pack.fields if f.line == line), None)
        if field is None:
            return False
        if field.type == "checkbox":
            return _checkbox_member_selected(self.pack, field, self.fields)
        return (_lookup_raw(self.pack, field, self.fields) or "").strip().upper() == entry

    def is_zero(self, line: str) -> bool:
        """Whether a line for a rate says 0: '0', '0%', '0.0 %'."""
        field = next((f for f in self.pack.fields if f.line == line), None)
        return field is not None and bool(re.fullmatch(r"0*\.?0+\s*%?", (_lookup_raw(self.pack, field, self.fields) or "").strip()))

    @cached_property
    def losses(self) -> frozenset[str]:
        """The lines with a mark for a loss beside the amount, which some states want in place of a minus sign: "if minus, enter
        amount and fill in oval" (D.C., Form D-40, 2023-2025), "place a “-“ in the box" (Ohio, Form IT 1040, 2023-2025)."""
        marks = [(f.line, re.fullmatch(r"(?:line)?(\w+?)[._](?:loss|neg|negative)(?:::yes)?", f.line))
                 for f in self.pack.fields if f.type != "money"]
        return frozenset(mark[1] for line, mark in marks if mark and self.says(line, "-"))

    def blank(self, *lines: str) -> bool:
        return not any(self.amount(line) for line in lines)

    def has(self, line: str) -> bool:
        return any(f.line == line and f.type == "money" for f in self.pack.fields)

    def number(self, *numbers: str) -> str:
        """The number that this year's form gives to a line that has moved, the newest one first."""
        return next((n for n in numbers if self.has(n)), numbers[-1])

    @cached_property
    def statuses(self) -> dict[str, bool]:
        """The filing statuses that this form can state, and whether it does."""
        line, codes = _STATUS_CODES.get(self.pack.form, ("", {}))
        marks = [(line, code, status) for code, status in codes.items()] or [
            (f.line, "", _status_of(f.line)) for f in self.pack.fields if f.type == "checkbox" and "filing_status" in f.line]
        found: dict[str, bool] = {}
        for line, entry, status in marks:
            if status:
                found[status] = found.get(status, False) or self.says(line, entry)
        return found

    @cached_property
    def status(self) -> str | None:
        """'joint', 'columns', 'separate', 'head' or 'single'; None when no box is ticked, or boxes that say different things."""
        ticked = [status for status, on in self.statuses.items() if on]
        return ticked[0] if len(ticked) == 1 else None


class _Rule(NamedTuple):
    """``<line> == <other>.<theirs>`` on one form."""

    text: str
    line: str
    other: str
    theirs: str


def _hold(form: _Form, relation: str, left: Decimal, right: Decimal, what: str, slack: int = 0) -> CrossFormCheck:
    lhs, rhs = irs_round(left), irs_round(right)
    if abs(lhs - rhs) <= slack:
        detail = f"{lhs} == {rhs} (whole dollars): {what}" if lhs == rhs else (
            f"{lhs} and {rhs} differ by no more than rounding: {what}")
        return CrossFormCheck(form_key=form.key, relation=relation, status=PASS, lhs=lhs, rhs=rhs, detail=detail)
    return CrossFormCheck(
        form_key=form.key, relation=relation, status=FAIL, lhs=lhs, rhs=rhs,
        detail=(f"cross_form rule '{relation}' failed on '{form.key}': left side = {lhs}, right side = {rhs} ({what}) — the "
                f"two forms disagree; recompute with calc, refill the wrong form, and re-verify"))


def _skip(form: _Form, relation: str, why: str) -> CrossFormCheck:
    return CrossFormCheck(form_key=form.key, relation=relation, status=SKIPPED,
                          detail=f"cross_form rule '{relation}' on '{form.key}' not checked: {why}")


_Side = tuple[str | None, str]  # (form key, line); no key: a line of the form that has the rule


def _sides(text: str, form_key: str) -> list[_Side]:
    sides = [side.strip() for side in text.split("==")]
    if len(sides) != 2 or not all(sides):
        raise ValueError(
            f"cross_form rule '{text}' on form '{form_key}' must be "
            f"'<ref> == <ref>' with exactly one '==', where each ref is a local line "
            f"id or '<form_key>.<line>' — fix the rule in pack.yaml"
        )
    return [(side.partition(".")[0], side.partition(".")[2]) if "." in side else (None, side) for side in sides]


def _plain(form: _Form, text: str, sides: Sequence[_Side], owners: Sequence[_Form]) -> CrossFormCheck:
    """The rule as it stands: both amounts in whole dollars, a blank read as 0 and named."""
    pairs = [(owner, line) for owner, (_, line) in zip(owners, sides, strict=True)]
    lhs, rhs = (irs_round(owner.amount(line)) for owner, line in pairs)
    blanks = [f"{owner.key}.{line}" for owner, line in pairs if _amount(owner.values, line) is None]
    blank_note = f"; blank-as-zero: {', '.join(blanks)}" if blanks else ""
    # Named when the filing calls the form by another key than the rule does.
    found = "".join(f" ({owner.key}.{line})" for owner, (key, line) in zip(owners, sides, strict=True)
                    if key not in (None, owner.key))
    if lhs == rhs:
        return CrossFormCheck(form_key=form.key, relation=text, status=PASS, lhs=lhs, rhs=rhs, blank_as_zero=blanks,
                              detail=f"{lhs} == {rhs}{found} (whole dollars){blank_note}")
    return CrossFormCheck(
        form_key=form.key, relation=text, status=FAIL, lhs=lhs, rhs=rhs, blank_as_zero=blanks,
        detail=(
            f"cross_form rule '{text}' failed on '{form.key}': left side = "
            f"{lhs}, right side = {rhs}{found}{blank_note} — the two forms "
            f"disagree; recompute with calc, refill the wrong form, and re-verify"
        ),
    )


def _as_it_stands(form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck:
    return _plain(form, rule.text, [(None, rule.line), (rule.other, rule.theirs)], [form, other])


class _Filing:
    """All forms of the filing, and the rules of their packs."""

    def __init__(self, forms: Sequence[_Form]) -> None:
        self.forms = forms
        # The years with several federal returns, as of two spouses who file apart, and those returns.
        self.several: dict[int, list[_Form]] = {}
        for year in {f.year for f in forms}:
            mains = [f for f in forms if f.year == year and f.usual in _OTHER_MAIN]
            if len(mains) > len({f.usual for f in mains}):
                self.several[year] = mains
        self.roles = self._roles()

    def named(self, key: str, form: _Form) -> list[_Form]:
        """The forms that a rule of ``form`` can mean by ``key``. A return goes with the schedules of its own year. The key
        the caller gave comes first, then the usual one: a filing of two years has to call one Schedule 2 something else."""
        same_year = [f for f in self.forms if f.year == form.year]
        if form.federal and form.year in self.several:
            named = [f for f in same_year if key in (f.usual, f.key)]
            return [f for f in named if f.ending == form.ending] if self.of_one_return(form) else named
        return [f for f in same_year if f.key == key] or [f for f in same_year if f.usual == key]

    def only(self, key: str, form: _Form) -> _Form | None:
        named = self.named(key, form)
        return named[0] if len(named) == 1 else None

    def copies(self, form: _Form) -> list[_Form]:
        """The form and its further copies: a second business, the other spouse's schedule."""
        copies = [f for f in self.forms
                  if (f.usual, f.pack.jurisdiction, f.year) == (form.usual, form.pack.jurisdiction, form.year)]
        if form.federal and self.of_one_return(form):
            return [f for f in copies if f.ending == form.ending]
        return copies

    def of_one_return(self, form: _Form) -> bool:
        """Among several federal returns of one year: whether the ending of the key says to which one a form belongs, as
        'sched_c_2' does beside 'f1040_2'."""
        return form.ending is not None and form.ending in {f.ending for f in self.several.get(form.year, [])}

    def copy_with(self, form: _Form, *lines: str) -> _Form | None:
        """The copy that has an amount on one of the lines, when ``form`` leaves all of them blank."""
        return next((f for f in self.copies(form) if not f.blank(*lines)), None) if form.blank(*lines) else None

    def _roles(self) -> dict[str, str]:
        """'return', 'statement' or 'unlabelled' for a Form 1040 and a Form 1040-NR of one year. The forms have a line for the
        label since 2025, and one label tells both."""
        roles: dict[str, str] = {}
        opposite = {"return": "statement", "statement": "return"}
        for year in {f.year for f in self.forms}:
            pair = [f for f in self.forms if f.year == year and f.usual in _OTHER_MAIN]
            if sorted(f.usual for f in pair) != ["f1040", "f1040nr"]:
                continue
            first, second = (_label(f) for f in pair)
            if not (first or second) and any(f.usual == "f1040x" and f.year == year for f in self.forms):
                continue  # an amended return that changes from one main form to the other
            if first == second:
                first = second = "unlabelled"
            else:
                first, second = first or opposite[second], second or opposite[first]
            roles |= {pair[0].key: first, pair[1].key: second}
        return roles

    def beside(self, main: _Form) -> _Form | None:
        """The other main form of the year."""
        return self.only(_OTHER_MAIN[main.usual], main)

    def nonresident_return(self, form: _Form) -> _Form | None:
        """The Form 1040-NR of the year when it is the federal return: alone, or beside a Form 1040 that is its statement."""
        found = self.only("f1040nr", form)
        if found and (not self.named("f1040", form) or self.roles.get(found.key) == "return"):
            return found
        return None

    def check(self, form: _Form, text: str) -> CrossFormCheck:
        """One rule of a pack."""
        sides = _sides(text, form.key)
        if form.year in self.several and sides[0][0] is None and sides[1][0] is not None:
            rule = _Rule(text, sides[0][1], *sides[1])
            if not form.federal and rule.other == "f1040":
                if found := _beside_several_returns(self, form, rule):
                    return found
            elif form.federal and self.named(rule.other, form):
                return self._of_several_returns(form, rule)
        owners = [form if key is None else self.only(key, form) for key, _ in sides]
        if sides[1][0] == "f1040" and form.pack.form in _ANY_FEDERAL_RETURN:
            owners[1] = self.nonresident_return(form) or owners[1]
        if None in owners:
            return self._absent(form, text, sides, owners)
        if sides[0][0] is not None or sides[1][0] is None:
            return _plain(form, text, sides, owners)
        return self._of_one_part(form, _Rule(text, sides[0][1], *sides[1]), owners[1])

    def _of_several_returns(self, form: _Form, rule: _Rule) -> CrossFormCheck:
        """A schedule goes with its own return. The keys tell which one that is, but a further copy of one person's schedule
        can have the same ending as the other person's return, so a failure that another order would explain is none."""
        other = self.only(rule.other, form) if self.of_one_return(form) else None
        check = other and self._of_one_part(form, rule, other)
        if check and (check.status != FAIL or not self._fits_another_way(form, rule)):
            return check
        return _skip(form, rule.text, f"this filing has several federal returns of {form.year}, and the form_keys do not tell "
                                      f"which forms belong together. Verify each federal return in a call of its own, with its "
                                      f"own schedules")

    def _fits_another_way(self, form: _Form, rule: _Rule) -> bool:
        """Whether the amounts agree when the forms are given to the returns in some other way than the keys say."""
        forms, others = ([f for f in self.forms if f.year == form.year and f.federal and f.usual == usual]
                         for usual in (form.usual, rule.other))
        forms = [f for f in forms if not f.blank(rule.line)]
        added = _LINES.get((form.pack.form, rule.line)) is _sum_of_copies
        if len(others) ** len(forms) > 5000:
            return True

        def agree(mine: Sequence[_Form], other: _Form) -> bool:
            theirs = irs_round(other.amount(rule.theirs))
            if not mine:  # a return without this schedule; the amount of a schedule has no other source
                return other.usual in _OTHER_MAIN or not theirs
            total = sum((f.amount(rule.line) for f in mine), Decimal(0))
            return (added or len(mine) == 1) and abs(irs_round(total) - theirs) < len(mine)

        return any(all(agree([f for f, owner in zip(forms, owners, strict=True) if owner is other], other) for other in others)
                   for owners in product(others, repeat=len(forms)))

    def _of_one_part(self, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck:
        """In a year with two residencies, the rule holds for the return and not for its statement."""
        main = next((f for f in (form, other) if f.key in self.roles), None)
        if main is None or self.roles[main.key] == "return" or not of_two_returns(rule.text, form.usual, {main.usual}):
            return self._held(form, rule, other)
        beside = self.beside(main)
        assert beside is not None  # a role is given to a pair
        if self.roles[main.key] == "statement":
            return self._with_the_other(form, rule, beside, f"'{main.key}' is only the statement for a part of the year. The "
                                                            f"other forms go with the return, '{beside.key}'")
        check = self._held(form, rule, other)
        if check.status == FAIL and self._holds_with(form, rule, main, beside):
            return _skip(form, rule.text, f"it holds with '{beside.key}', so '{main.key}' looks like the statement for a part of "
                                          f"the year. The other forms go with the return")
        return check

    def _with_the_other(self, form: _Form, rule: _Rule, main: _Form, why: str) -> CrossFormCheck:
        """A rule that names the main form which is not the return here. Schedule B has no rule for Form 1040-NR, although its
        lines have the same place there: equal amounts are right, and others are named."""
        if form.pack.form == "Schedule B (Form 1040)" and (theirs := _same_line(form, rule, main)):
            check = self._held(form, rule._replace(other=main.usual, theirs=theirs), main)
            if check.status == PASS:
                check.detail += f": line {theirs} of '{main.key}'"
                return check
        return _skip(form, rule.text, f"{why}{_look(form, rule, main)}")

    def _holds_with(self, form: _Form, rule: _Rule, main: _Form, beside: _Form) -> bool:
        """Whether the rule that fails with one main form holds with the other one."""
        if main is form:  # '23 == sched_2.21' on Form 1040 is '23b == sched_2.21' on Form 1040-NR
            against = f" == {rule.other}.{rule.theirs}"
            text = next((r for r in beside.pack.cross_form if r.endswith(against)), None)
            other = self.only(rule.other, form)
            if text is None or other is None:
                return False
            return self._held(beside, rule._replace(text=text, line=text.removesuffix(against)), other).status != FAIL
        theirs = _leg(form, rule, beside) or _same_line(form, rule, beside)
        return theirs is not None and self._held(
            form, rule._replace(other=beside.usual, theirs=theirs), beside).status != FAIL

    def _held(self, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck:
        for entry in (_income_of_a_couple, _LINES.get((form.pack.form, rule.line))):
            if entry and (special := entry(self, form, rule, other)):
                return special
        return _as_it_stands(form, rule, other)

    def _absent(
        self, form: _Form, text: str, sides: Sequence[_Side], owners: Sequence[_Form | None],
    ) -> CrossFormCheck:
        """A form of the rule is not in the filing. A return leaves out the schedules it does not need, so this is no FAIL; an
        amount that usually comes from the missing form is named."""
        key = next(key for (key, _), owner in zip(sides, owners, strict=True) if owner is None and key)
        if form.year in self.several and not form.federal and key == "f1040" and self.named(key, form):
            return _skip(form, text, f"this filing has several federal returns of {form.year}. Compare line {sides[0][1]} with the "
                                     f"one of the same person, or with both together if this return is for two people")
        if several := self.named(key, form):
            return _skip(form, text, f"{' and '.join(repr(f.key) for f in several)} can both be '{key}'; give the one that "
                                     f"belongs to '{form.key}' the form_key '{key}' and re-verify")
        main = self.only(_OTHER_MAIN[key], form) if key in _OTHER_MAIN else None
        if main is not None and sides[0][0] is None:
            # Somebody with a Form 1040-NR is not missing a Form 1040, and the other way round.
            return self._with_the_other(form, _Rule(text, sides[0][1], *sides[1]), main,
                                        f"form_key '{key}' is not part of this filing, which has {_NAME[main.usual]} ('{main.key}')")
        why = f"form_key '{key}' is not part of this filing (normal when the schedule is not required)"
        if other_year := next((f for f in self.forms if key in (f.key, f.usual)), None):
            why = f"'{other_year.key}' is for {other_year.year}, and '{form.key}' for {form.year}"
        caution = ""
        for (own, line), owner in zip(sides, owners, strict=True):
            if owner is not None and (present := owner.amount(line)):
                caution = (f" — caution: '{line if own is None else f'{own}.{line}'}' is {irs_round(present)} (nonzero); if that "
                           f"amount flows through '{key}', attach that form to the filing and re-verify")
        return CrossFormCheck(form_key=form.key, relation=text, status=SKIPPED,
                              detail=f"cross_form rule '{text}' not checked: {why}{caution}")


def _label(form: _Form) -> str:
    """What the entry line at the top of a main form says in a year with two residencies."""
    text = _other_entry(form.pack, form.fields)[1]
    if _DUAL_RETURN in text:
        return "return"
    return "statement" if any(word in text for word in _DUAL_STMT) else ""


def _leg(form: _Form, rule: _Rule, main: _Form) -> str | None:
    """The line of a main form that the pack itself holds the same line against, if it does."""
    start = f"{rule.line} == {main.usual}."
    return next((r.removeprefix(start) for r in form.pack.cross_form if r.startswith(start)), None)


def _same_line(form: _Form, rule: _Rule, main: _Form) -> str | None:
    """The line of the other main form with the same amount, where the pack names only one of the two. The numbers are not
    alike everywhere: line 29 is a credit for students on Form 1040 and another credit on Form 1040-NR."""
    if form.pack.jurisdiction == "federal" and rule.theirs not in ("2b", "3b", "22"):
        return None
    return rule.theirs if main.has(rule.theirs) else None


def _look(form: _Form, rule: _Rule, main: _Form) -> str:
    """What to look at when a rule does not reach the main form at hand; nothing when another rule does."""
    if form.usual in _OF_EITHER_PART or _leg(form, rule, main):
        return ""
    theirs = _same_line(form, rule, main)
    if theirs is None and form.pack.jurisdiction == "federal":
        return ""
    if theirs is None:
        return f"; compare line {rule.line} with the same amount on {_NAME[main.usual]} yourself"
    return (f"; compare line {rule.line} with line {theirs} of {_NAME[main.usual]} yourself "
            f"({irs_round(form.amount(rule.line))} and {irs_round(main.amount(theirs))})")


# ---------------------------------------------------------------------------
# What is held in place of a rule, or why it is not held. None: the rule as it stands.
# ---------------------------------------------------------------------------


def _sum_of_copies(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    copies = filing.copies(form)
    if len(copies) == 1:
        return None
    # "include cents when adding the amounts and round off only the total" (Instructions for Form 1040 (2025), p. 23), while
    # each copy is rounded on its own: a dollar for each further copy.
    return _hold(form, rule.text, sum((f.amount(rule.line) for f in copies), Decimal(0)), other.amount(rule.theirs),
                 f"line {rule.line} of {', '.join(repr(f.key) for f in copies)} together", slack=len(copies) - 1)


def _total_on_one_copy(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    if filled := filing.copy_with(form, rule.line):
        return _skip(form, rule.text, f"line {rule.line} is blank on this copy; '{filled.key}' has the total")
    return None


def _foreign_tax_credit(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    mine, credit = irs_round(form.amount(rule.line)), irs_round(other.amount(rule.theirs))
    copies = filing.copies(form)
    kept = next((f for f in copies if irs_round(f.amount(rule.line)) == credit != 0), None)
    if not mine:
        return _total_on_one_copy(filing, form, rule, other)
    if kept is None:
        check = _as_it_stands(form, rule, other)
        if any(not f.blank(rule.line) for f in copies if f is not form):
            check.detail += f". {_ONE_SUMMARY}"
        return check
    if kept is form:
        return None
    category, line = _category(form)
    own = irs_round(kept.amount("24"))
    if (category not in (None, _category(kept)[0]) and _category(kept)[0] and kept.blank(line) and own >= credit
            and [_category(f)[0] for f in copies].count(category) == 1):
        check = _hold(form, rule.text, Decimal(mine + credit), Decimal(credit),
                      f"line {rule.line} of '{kept.key}' and of '{form.key}' together")
        check.detail += (f". The two forms are for different categories of income, and line {line} of '{kept.key}' leaves the "
                         f"credit of '{form.key}' out. {_ONE_SUMMARY}")
        return check
    if mine == credit:
        return None
    return _skip(form, rule.text, f"'{kept.key}' has the credit that is on Schedule 3. {_ONE_SUMMARY}. A second one with Part IV "
                                  f"is right only for the alternative minimum tax; then compare its {mine} with Form 6251, "
                                  f"line 8, yourself")


_ONE_SUMMARY = "Part IV belongs on one Form 1116 only, the one with the largest line 24, and adds up the credits of all of them"
# The box for the category of income, and the line of Part IV with its credit.
_CATEGORIES = {"section_951a": "25", "foreign_branch": "26", "passive": "27", "general": "28", "section_901j": "29",
               "resourced_by_treaty": "30", "lump_sum": "31"}


def _category(form: _Form) -> tuple[str | None, str]:
    """The one category that is ticked on a Form 1116, and its line in Part IV."""
    ticked = [(name, line) for name, line in _CATEGORIES.items() if form.says(f"category.{name}")]
    return ticked[0] if len(ticked) == 1 else (None, "")


def _part_two_of_2441(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    if form.blank("3", "6", "7", "9a", "31") and not form.blank("12", "13"):
        return _skip(form, rule.text, "Part II is blank, as it is when the employer's benefits have used up the costs. Look at "
                                      "line 31: only with an amount there are lines 3 to 11 filled in")
    return None


def _rentals_alone(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    if filled := filing.copy_with(form, "26", rule.line):
        return _skip(form, rule.text, f"lines 26 and {rule.line} are blank on this copy; '{filled.key}' has the totals")
    if form.blank(rule.line, "32", "37", "39", "40") and not form.blank("26"):
        return _hold(form, rule.text, form.amount("26"), other.amount(rule.theirs),
                     f"line 26 in place of line {rule.line}, because Parts II, III and IV and line 40 are blank")
    return None


def _schedule_b(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    if further_copy := _total_on_one_copy(filing, form, rule, other):
        return further_copy
    rows, totals = ("interest_", ("2", "3", "4")) if rule.line == "4" else ("dividend_", ("6",))
    part = [f.line for f in form.pack.fields if f.type == "money" and (f.line in totals or f.line.startswith(rows))]
    amount = irs_round(other.amount(rule.theirs))
    if form.blank(*part) and 0 < amount <= 1500:
        return _skip(form, rule.text, f"this part of Schedule B is blank, and line {rule.theirs} has {amount}, which is not over "
                                      f"$1,500. That can be right when the schedule is there for a foreign account or for its "
                                      f"other part")
    return None


def _statement_leaves_it_out(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    role = filing.roles.get(other.key, "return")
    if role == "return" or form.blank(rule.line) or not other.blank(rule.theirs):
        return None
    if role == "unlabelled" and not other.blank("24", "24a"):  # the total tax is on the return only
        return None
    return _skip(form, rule.text, f"'{other.key}' is only the statement for a part of the year, and its line {rule.theirs} is "
                                  f"blank. Look for the {irs_round(form.amount(rule.line))} on the return")


# A cell of Schedule NEC, lines 1a to 12, in one of the two columns for another rate: "2c.d", "7d", "11d". Lines 13 and 14 add them up.
_NEC_INCOME = re.compile(r"(1[abc]\.|2[abc]\.|[3-9]|10c\.|1[12])([de])")


def _treaty_income_at_zero(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    """Item L of Schedule OI has more than line 1k by exactly what Schedule NEC shows at 0%, on one line or on several together. Other
    income at 0% can stand beside it: what the law itself exempts is not in item L."""
    nec = filing.only("sched_nec", form)
    rest = irs_round(other.amount(rule.theirs)) - irs_round(form.amount(rule.line))
    if nec is None or rest <= 0:
        return None
    at_zero = [(line, amount) for field in nec.pack.fields if (cell := _NEC_INCOME.fullmatch(line := field.line))
               and nec.is_zero(f"{cell[2]}.rate") and (amount := irs_round(nec.amount(line))) > 0]
    named = next((some for n in range(len(at_zero), 0, -1) for some in combinations(at_zero, n) if sum(a for _, a in some) == rest), None)
    if named is None:
        return None
    lines = ", ".join(f"line {line}: {amount}" for line, amount in named)
    # The instructions send two kinds there; line 1k asks for "all your income that is exempt from tax by an income tax treaty".
    notes = [f"Interest goes there only if tax was withheld from it, and else on line {rule.line}"] * any(
        line.startswith("2") for line, _ in named)
    notes += ["Gambling winnings that a treaty exempts go there"] * any(line.startswith("11") for line, _ in named)
    if others := [line for line, _ in named if not line.startswith(("2", "11"))]:
        notes.append(f"Check {'line' if len(others) == 1 else 'lines'} {' and '.join(others)}: the instructions for line {rule.line} ask there "
                     f"for all income that a treaty exempts, also if it is not effectively connected with a business in the US")
    return _skip(form, rule.text, f"item L has {rest} more than line {rule.line}, and '{nec.key}' has {rest} at 0% ({lines}). "
                                  + ". ".join(notes))


def _itemized_by_a_nonresident(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    if left_out := _statement_leaves_it_out(filing, form, rule, other):
        return left_out
    mine, deduction = form.amount(rule.line), other.amount(rule.theirs)
    rest = irs_round(deduction) - irs_round(mine)
    if filing.roles.get(other.key, "statement") == "statement" or rest <= 0:
        return None
    # The return of somebody who left has the deductions of both parts of the year.
    resident = [(f, f.number(*numbers)) for f, numbers in (
        (filing.only("sched_a", form), ("18", "17")), (filing.beside(other), ("12e", "12"))) if f]
    checks = [_hold(form, rule.text, mine + f.amount(line), deduction,
                    f"line {rule.line} and {f.key}.{line}, the deductions of the resident part")
              for f, line in resident if not f.blank(line)]
    if not checks:
        return _skip(form, rule.text, f"line {rule.theirs} has the deductions of both parts of the year, and no form of this "
                                      f"filing shows those of the resident part. They have to be {rest}")
    return next((check for check in checks if check.status == PASS), checks[0])


class _State(NamedTuple):
    """How the income on a state's form can differ from the federal return in the filing."""

    apart: bool = False  # spouses with a joint federal return can file apart in the state
    together: bool = False  # spouses with separate federal returns can file one return in the state
    partners: bool = False  # registered partners are a couple in the state, and two single persons for the IRS
    spouse: str = ""  # the line of the spouse's column, when a couple files apart on one form
    # A box, or a line and its entry, that says the amount comes from another paper, and that paper. In a state that lets a
    # couple file apart or registered partners file, they have to say so with the first one.
    elsewhere: tuple[tuple[str, str, str], ...] = ()


def _income_of_a_couple(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    """The federal income on a state's form, when the state return and the federal one are not for the same persons."""
    state = _STATES.get(form.pack.jurisdiction)
    if state is None or other.usual not in _OTHER_MAIN:
        return None
    for_two, federal_for_two = (f.status in ("joint", "columns") for f in (form, other))
    condition, since = _APART_ONLY_IF.get(form.pack.jurisdiction, ("", 0))
    allowed = "" if not condition or form.year < since else (
        f"After a joint federal return this state takes a separate one only if {condition}. If that is not so, file jointly there "
        f"too")
    for line, entry, paper in state.elsewhere:
        if form.says(line, entry):
            return _skip(form, rule.text, f"{_mark(line, entry)} says that line {rule.line} comes from {paper}. Compare the two "
                                          f"yourself" + (f". {allowed}" if allowed and federal_for_two and not for_two else ""))
    if form.status == "columns" and state.spouse:
        return _two_columns(form, rule, other, state.spouse)
    plain = _as_it_stands(form, rule, other)
    if form.status is None:
        if plain.status == PASS or not (federal_for_two and state.apart or other.status == "separate" and state.together):
            return None
        if not form.statuses:
            return _skip(form, rule.text, f"line {rule.line} has {plain.lhs} and line {rule.theirs} {plain.rhs}. That is right only "
                                          f"if one of the two returns is joint and the other is not, and the filing status of this "
                                          f"form cannot be read here. Compare it with '{other.key}' yourself")
        plain.detail += (". This form does not say its filing status. The amounts can differ when only one of the two returns is "
                         "joint, so tick the status and verify again before you change an amount")
        return plain
    if federal_for_two and not for_two and state.apart:
        why = f"'{other.key}' is a joint return, and this one is for one person"
        if allowed:
            why += f". {allowed}. If it is so"
        then = (f"Line {rule.line} should have the income of that person alone, which the joint return does not show. The "
                f"state's instructions for couples who file apart say how to figure it")
    elif for_two and other.status and not federal_for_two and (
            state.together and other.status != "single" or state.partners and other.status != "separate"):
        why = f"this return is for two people, and '{other.key}' for one of them"
        then = (f"Line {rule.line} should have the income of both. Add line {rule.theirs} of both federal returns, and look up in "
                f"the state's instructions whether anything else changes")
    else:
        return None
    if not state.elsewhere:
        return _skip(form, rule.text, f"{why}: {then[0].lower()}{then[1:]}")
    if plain.status == FAIL:
        line, entry, paper = state.elsewhere[0]
        plain.detail += f". Here {why}: line {rule.line} comes from {paper}, and the form has to say so with {_mark(line, entry)}"
    return plain


def _beside_several_returns(filing: _Filing, form: _Form, rule: _Rule) -> CrossFormCheck | None:
    """A state's form beside the federal returns of two persons: it takes the income of both, or of the one it belongs to."""
    mains = [f for f in filing.several[form.year]
             if f.usual == "f1040" or f.usual == "f1040nr" and form.pack.form in _ANY_FEDERAL_RETURN]
    state = _STATES.get(form.pack.jurisdiction, _State())
    if len(mains) < 2 or any(form.says(line, entry) for line, entry, _ in state.elsewhere):
        return None
    mine, theirs = irs_round(form.amount(rule.line)), {f.key: irs_round(f.amount(rule.theirs)) for f in mains}
    if form.status in ("joint", "columns"):
        statuses = {f.status for f in mains} - {None}
        if state.elsewhere or len(mains) > 2 or not (
                state.together and statuses <= {"separate", "head"} or state.partners and statuses <= {"single", "head"}):
            return None
        two_columns = bool(state.spouse) and form.status == "columns"
        if two_columns:
            mine += irs_round(form.amount(state.spouse))
        total = sum(theirs.values())
        what = f"line {rule.theirs} of {' and '.join(repr(key) for key in theirs)} together"
        if two_columns or abs(mine - total) <= 1 or mine in (0, *theirs.values()):
            return _hold(form, rule.text, Decimal(mine), Decimal(total), what, slack=1)
        return _skip(form, rule.text, f"this return is for two people. L{what[1:]} is {total}, and line {rule.line} has {mine}. "
                                      f"Look up in the state's instructions whether anything else changes")
    own = max((f for f in mains if f.ending is not None and form.key.endswith(f.ending)), key=lambda f: len(f.ending or ""), default=None)
    if own is None or theirs[own.key] != mine:
        # The key does not have to name the return: the amount of the other one is right too, unless a second state form has it.
        elsewhere = [irs_round(f.amount(rule.line)) for f in filing.copies(form) if f is not form]
        own = next((f for f in mains if theirs[f.key] == mine and mine not in elsewhere), own)
    return filing._held(form, rule, own) if own else None


def _two_columns(form: _Form, rule: _Rule, other: _Form, column: str) -> CrossFormCheck | None:
    """A couple that files apart on one form: the spouse's column belongs to the income as well."""
    spouse, mine, theirs = form.amount(column), form.amount(rule.line), other.amount(rule.theirs)
    if not spouse:
        check = _as_it_stands(form, rule, other)
        if check.status == FAIL:
            check.detail += (f". This is a separate filing on one form, and line {column}, the column of the spouse, is blank. Each "
                             f"column has the income of one person, and the two together have to be {irs_round(theirs)}"
                             if other.status == "joint" else f". Line {column}, the column of the spouse, is blank")
        return check
    if other.status != "joint" and irs_round(spouse) == irs_round(theirs):
        return _hold(form, rule.text, spouse, theirs, f"line {column}, the column of the person with '{other.key}'")
    if other.status == "joint" or other.status is None and irs_round(mine) != irs_round(theirs):
        return _hold(form, rule.text, mine + spouse, theirs, f"lines {column} and {rule.line}, the two columns of the couple, "
                                                             f"together")
    return None


def _mark(line: str, entry: str) -> str:
    return f"'{entry}' on line {line}" if entry else f"the box '{line}'"


def _partners_worksheet(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    if form.status != "separate" or other.status not in ("single", "head") or (
            irs_round(form.amount(rule.line)) == irs_round(other.amount(rule.theirs))):
        return None
    return _skip(form, rule.text, f"this return is for a registered partner. Line {rule.line} then comes from the California RDP "
                                  f"Adjustments Worksheet (FTB Pub. 737), line 27, column D, or from a pro forma federal return, "
                                  f"and can differ from line {rule.theirs}. Compare it with that paper yourself")


def _never_below_zero(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    if other.amount(rule.theirs) >= 0:
        return None
    return _hold(form, rule.text, form.amount(rule.line), Decimal(0), f"line {rule.theirs} is below zero, and this form then has 0")


def _loss_used_in_other_years(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    mine, theirs = irs_round(form.amount(rule.line)), irs_round(other.amount(rule.theirs))
    if theirs >= 0 or mine <= theirs:
        return None
    return _skip(form, rule.text, f"line {rule.theirs} is {theirs}, and line {rule.line} has {mine}. That is right only if the rest "
                                  f"of a net operating loss goes to other years; see the instructions for line {rule.line}")


def _iowa_taxable_income(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    if other.amount(rule.theirs) > 0:
        return None
    lines = [(form, "1c"), (form, "1d"), (form, "1e"), *([(other, "13b")] if other.has("13b") else [])]
    income, *deductions = (f.amount(line) for f, line in lines)
    return _hold(form, rule.text, form.amount(rule.line), income - sum(deductions),
                 f"line {rule.theirs} is 0, and line {rule.line} is then line 1c less lines 1d and 1e"
                 + (f" and {other.key}.13b" if other.has("13b") else ""))


def _colorado_taxable_income(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    mine = irs_round(form.amount(rule.line))
    income = other.number("11b", "11")
    below = irs_round(other.amount(income)) - irs_round(other.amount("14"))
    if below >= 0 or not other.blank(rule.theirs):
        return None
    if mine not in (0, below):
        return _hold(form, rule.text, Decimal(mine), Decimal(below),
                     f"line {income} less line 14 of '{other.key}', because line {rule.theirs} stops at 0")
    if mine == 0:
        return _skip(form, rule.text, f"line {income} less line 14 of '{other.key}' is {below}, and line {rule.line} has 0. The "
                                      f"state takes the amount below zero; see its instructions for line {rule.line}")
    return _skip(form, rule.text, f"line {rule.theirs} stops at 0, and line {rule.line} has {mine}, which is line {income} less "
                                  f"line 14 of '{other.key}'. The state takes the amount below zero; see its instructions for line "
                                  f"{rule.line}")


def _colorado_refund_lines(filing: _Filing, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck | None:
    first = int(rule.line)
    if not other.amount(rule.theirs) or not form.blank(*(str(line) for line in range(first, first + 5))):
        return None
    return _skip(form, rule.text, f"lines {first} to {first + 3} and the TABOR refund on line {first + 4} are blank. The lines are "
                                  f"for that refund only; fill them in if you claim it")


# ---------------------------------------------------------------------------
# Relations of a schedule that its pack cannot write down
# ---------------------------------------------------------------------------


def _state_tax_limit(filing: _Filing, form: _Form) -> Iterable[CrossFormCheck]:
    """Schedule A (Form 1040-NR), line 1b: "Enter the smaller of line 1a or $10,000 ($5,000 if married filing separately)"
    (2023, 2024); $40,000 ($20,000) in 2025, with "If Form 1040-NR, line 11b is more than $500,000 ($250,000 if married filing
    separately), see instructions", and $40,400 ($20,200) in the draft for 2026. The pack only knows the larger limit, because
    its relations cannot read the filing status."""
    from taxfill_core.compute.engine import law  # noqa: PLC0415
    from taxfill_core.schedule_a import salt_limit  # noqa: PLC0415

    if form.blank("1a", "1b"):
        return
    paid, taken = irs_round(form.amount("1a")), irs_round(form.amount("1b"))
    main = filing.only("f1040nr", form)
    income = irs_round(main.amount(main.number("11b", "11"))) if main else 0
    limits = law(form.year).tax.salt_cap
    whole, half = (salt_limit(limits, income, status)[0] for status in ("single", "married_filing_separately"))
    if main is None or main.status is None:
        relation = f"{form.key}.1b == min({form.key}.1a, {whole} or {half})"
        if taken in (min(paid, whole), min(paid, half)) and min(paid, whole) != min(paid, half):
            yield _skip(form, relation, f"the limit is {half} for a married person who files a separate return and {whole} for "
                                        f"everybody else, and no Form 1040-NR of this filing says which")
        else:
            yield _hold(form, relation, Decimal(taken), Decimal(min(paid, whole)), "the limit of the year")
        return
    separate = main.status == "separate"
    limit = half if separate else whole
    want = min(paid, limit)
    relation = f"{form.key}.1b == min({form.key}.1a, {limit})"
    lowest = (limits.get("phase_down") or {}).get("floor_mfs" if separate else "floor", limit)
    if min(paid, lowest) <= taken < want and limit < limits["cap_mfs" if separate else "cap"]:
        yield _skip(form, relation, f"the limit goes down with the modified adjusted gross income; for line 11b of '{main.key}' it "
                                    f"is {limit}. Line 1b has {taken}, which is right only if the modified amount is higher than "
                                    f"line 11b")
    elif taken < want and main.key in filing.roles:
        yield _skip(form, relation, f"one limit holds for both parts of the year. Line 1b has {taken}, which is right if the rest "
                                    f"went to the state taxes of the resident part")
    else:
        yield _hold(form, relation, Decimal(taken), Decimal(want),
                    "the limit for a married person who files a separate return" if separate else "the limit of the year")


def _least_standard_deduction(main: _Form) -> int:
    """The basic standard deduction of the filing status on Form 1040, or 0 when a box beside it can make it smaller: somebody who
    is a dependent, whose spouse itemizes on a separate return, or who had two residencies in the year."""
    from taxfill_core.compute.engine import law  # noqa: PLC0415

    smaller = [f.line for f in main.pack.fields if re.match(r"standard_deduction\.|12[abc]\b", f.line) and f.type == "checkbox"]
    status = {"filing_status.single": "single", "filing_status.mfj": "married_filing_jointly", "filing_status.hoh": "head_of_household",
              "filing_status.mfs": "married_filing_separately", "filing_status.qss": "married_filing_jointly"}
    ticked = [name for line, name in status.items() if main.says(line)]
    if len(ticked) != 1 or any(main.says(line) for line in smaller):
        return 0
    return int(law(main.year).tax.standard_deduction.amounts[ticked[0]])


def _itemized_deductions(filing: _Filing, form: _Form) -> Iterable[CrossFormCheck]:
    """Schedule A (Form 1040), line 2: "Enter amount from Form 1040 or 1040-SR, line 11" (11b from 2025), blank without medical
    expenses; the last line: "Also, enter this amount on Form 1040 or 1040-SR, line 12" (12e from 2025). The second is no rule,
    because the schedule can go with a return that takes the standard deduction: "If you did not itemize deductions on your
    federal income tax return but will itemize deductions for your Form 540, first complete federal Schedule A (Form 1040)"
    (California, booklets for Form 540, 2023-2025)."""
    total = form.number("18", "17")
    if form.blank("1", "2", total):
        return
    main = filing.only("f1040", form)
    if form.year in filing.several:
        # The amounts tell which of the returns it is when the key does not.
        def agrees(f: _Form) -> bool:
            pairs = [("2", f.number("11b", "11")), (total, f.number("12e", "12"))]
            return all(irs_round(form.amount(mine)) == irs_round(f.amount(theirs)) for mine, theirs in pairs if not form.blank(mine))

        main = next((f for f in filing.several[form.year] if f.usual == "f1040" and agrees(f)), main)
    if main is None:
        why = ("this filing has several federal returns, and the form_keys do not tell which one it goes with"
               if form.year in filing.several else "form_key 'f1040' is not part of this filing")
        yield _skip(form, f"{form.key}.{total} == f1040.{'12e' if form.year >= 2025 else '12'}",
                    f"{why}. Compare line 2 with the adjusted gross income on Form 1040 and "
                    f"line {total} with the deduction there yourself")
        return
    income, deduction = main.number("11b", "11"), main.number("12e", "12")
    two_parts = main.key in filing.roles
    if not form.blank("1", "2"):
        text = f"{form.key}.2 == {main.key}.{income}"
        check = _plain(form, text, [(None, "2"), (main.key, income)], [form, main])
        if check.status == FAIL and two_parts:
            check = _skip(form, text, f"line 2 has {check.lhs} and line {income} {check.rhs}. No official text says which income "
                                      f"line 2 takes in a year with two residencies")
        yield check
    text = f"{form.key}.{total} == {main.key}.{deduction}"
    check = _plain(form, text, [(None, total), (main.key, deduction)], [form, main])
    if check.status == FAIL and two_parts and (nonresident := filing.only("sched_a_nr", form)):
        line = nonresident.number("9", "8")
        check = _hold(form, text, form.amount(total) + nonresident.amount(line), main.amount(deduction),
                      f"line {total} and {nonresident.key}.{line}, the deductions of the nonresident part")
    if check.status == FAIL and not two_parts and irs_round(main.amount(deduction)) < _least_standard_deduction(main):
        check.detail += (f". Line {deduction} is less than the standard deduction, so it can only be the total of Schedule A")
    elif check.status == FAIL:
        check = _skip(form, text, f"line {total} has {irs_round(form.amount(total))} and line {deduction} of Form 1040 {check.rhs}, "
                                  f"so Schedule A is not the deduction of this return. That is right only if you took the standard "
                                  f"deduction and the schedule is there for a state return, as in California, or in a year with "
                                  f"two residencies")
    yield check


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------

_LINES: dict[tuple[str, str], Callable[[_Filing, _Form, _Rule, _Form], CrossFormCheck | None]] = {
    # Form 2441 (2023-2026), p. 2: "To claim the child and dependent care credit, complete lines 27 through 31 below."; line
    # 29: "If zero or less, stop. You can't take the credit."; line 31: "enter this amount on line 3 on page 1 of this form
    # and complete lines 4 through 11".
    ("2441", "7"): _part_two_of_2441,
    # Schedule E (2023-2026), line 26: "If Parts II, III, and IV, and line 40 on page 2 [2026: page 3] do not apply to you,
    # also enter this amount on Schedule 1 (Form 1040), line 5. Otherwise, include this amount in the total on line 41". Its
    # instructions: "attach as many Schedules E as you need to list them. But fill in lines 23a through 26 on only one
    # Schedule E."
    ("Schedule E (Form 1040)", "41"): _rentals_alone,
    # Instructions for Schedule SE (2023-2026), Joint Returns: "If both spouses have self-employment income, each must file a
    # separate Schedule SE."; "Enter the combined SE tax on Schedule 2 (Form 1040), line 4."
    ("Schedule SE (Form 1040)", "12"): _sum_of_copies,
    ("Schedule SE (Form 1040)", "13"): _sum_of_copies,
    # Instructions for Schedule C (2022-2026), on more than one business: "complete a separate Schedule C for each business";
    # line 31: "include it on Schedule 1 (Form 1040), line 3".
    ("Schedule C (Form 1040)", "31"): _sum_of_copies,
    # Instructions for Form 1116 (2023-2025): "complete Part IV on only one Form 1116 (the one with the largest amount entered
    # on line 24)"; "File the other Forms 1116 as attachments." Form 6251, line 8, takes a line 35 of its own.
    ("1116", "35"): _foreign_tax_credit,
    # Form 8863 (2023-2026), p. 2: "Use additional copies of page 2 as needed for each student."
    ("Form 8863", "8"): _total_on_one_copy,
    ("Form 8863", "19"): _total_on_one_copy,
    # Instructions for Form 1040 (2026, draft), Schedule 1-A, for more than five employers: "complete additional Schedule(s)
    # 1-A, Part II, line 4, and include the amounts ... in the total on line 5 of your main Schedule 1-A".
    ("Schedule 1-A (Form 1040)", "1"): _total_on_one_copy,
    ("Schedule 1-A (Form 1040)", "44"): _total_on_one_copy,
    # Instructions for Schedule B (2023-2026): "over $1,500 of taxable interest or ordinary dividends" is one reason for the
    # schedule and a foreign account another. They do not say that Parts I and II can stay blank for the account.
    ("Schedule B (Form 1040)", "4"): _schedule_b,
    ("Schedule B (Form 1040)", "6"): _schedule_b,
    # Schedule NEC (2023-2026), line 15: "Enter the total here and on Form 1040-NR, line 23a". No text says whether a Form
    # 1040-NR that is only the statement repeats the tax.
    ("Schedule NEC (Form 1040-NR)", "15"): _statement_leaves_it_out,
    # Instructions for Form 1040-NR (2023-2025), line 2b, Exception 2: "If the interest is tax exempt under a treaty but the
    # withholding agent withheld tax, report the interest on Schedule NEC (Form 1040-NR), line 2. Use column d and show 0%", and
    # line 1k: "Report on line 1k the total of all your income that is exempt from tax by an income tax treaty, including both
    # effectively connected income and not effectively connected income. Do not include this exempt income on any other line".
    # Schedule NEC, line 11: "If your gambling winnings are exempt by treaty, enter all gambling winnings on line 11, column (d),
    # specifying 0%", and for every line of it: "Use column (d) if the income is subject to a 0% rate". So only interest and
    # gambling winnings are named for the schedule, and any other line is one to check. Item L lists every amount that is exempt.
    ("1040-NR", "1k"): _treaty_income_at_zero,
    # Schedule A (Form 1040-NR), last line: "Also, enter this amount on Form 1040-NR, line 12" (12a in 2026). No text lays out
    # line 12 for a year with two residencies; that the return has the deductions of both parts is how dual_status.py reads
    # chapter 6 of Pub. 519.
    ("Schedule A (Form 1040-NR)", "8"): _itemized_by_a_nonresident,
    ("Schedule A (Form 1040-NR)", "9"): _itemized_by_a_nonresident,
    # California, booklets for Form 540 and 540NR (2023-2025), line 13: "RDPs filing as married/RDP filing separately, former
    # RDPs filing single, and RDPs with RDP adjustments will use the California RDP Adjustments Worksheet in FTB Pub. 737".
    ("540", "13"): _partners_worksheet,
    ("540NR", "13"): _partners_worksheet,
    # Colorado, Form DR 0104: "Lines 31 through 34 are only used to calculate your TABOR amount and do not affect your Colorado
    # tax liability" (2024; lines 34 through 37 in 2025). That line 1 can be negative is what the pack of 2024 reports from Book
    # 104; the state's site did not give the booklets out for a second reading.
    ("Form DR 0104", "1"): _colorado_taxable_income,
    ("Form DR 0104", "31"): _colorado_refund_lines,
    ("Form DR 0104", "34"): _colorado_refund_lines,
    # Illinois, booklets for Form IL-1040 (2023-2025), line 1: "If you have a federal NOL this year, you may enter a negative
    # amount on Line 1. However, you must reduce the amount you enter ... by any NOL that you carry back to prior years."
    ("Form IL-1040", "1"): _loss_used_in_other_years,
    # Iowa, expanded instructions for the IA 1040 (2024, 2025), line 2: "If the amount of federal taxable income is zero,
    # subtract the amount reported on IA 1040, lines 1d and 1e, from the amount reported on IA 1040, line 1c and report this
    # amount (this amount can be negative)"; in 2025 also "federal form 1040 line 13b".
    ("IA 1040", "2"): _iowa_taxable_income,
    # Louisiana, instructions for Form IT-540 (2023-2025), line 7: "If your Federal AGI is less than zero, enter “0.”"
    ("IT-540", "7"): _never_below_zero,
}

# Delaware, Massachusetts and Maine rest on their statutes and forms: the sites of the three did not give the booklets out.
_STATES: dict[str, _State] = {
    # Booklets for Form 140 (2023-2026), 140NR and 140PY (2023): "You may file a separate return, even if you and your spouse
    # filed a joint federal return"; "You may file a joint return, even if you and your spouse filed separate federal returns".
    "states/az": _State(apart=True, together=True),
    # Booklets for Form 540 and 540NR (2023-2025), after a joint federal return: "you may file separately for California if
    # either spouse was" a member of the armed forces or a nonresident without income from there; line 13, for registered
    # partners: "combine their individual AGIs from their federal tax returns filed with the IRS".
    "states/ca": _State(apart=True, partners=True),
    # Booklets for Form D-40 (2023-2025): "You will each report only your own income, deductions, and credits."; "If filing
    # jointly is chosen, enter the total federal adjusted gross income of both spouses/partners on Line 4, Form D-40."
    "states/dc": _State(apart=True, together=True, partners=True),
    # 30 Del. C. § 1162(a)(2): with a joint federal return "they may file either a joint return or separate returns under this
    # chapter, whichever they elect". Form PIT-RES (2023-2025): "Column A is for Spouse information, Filing status 4 only."
    "states/de": _State(apart=True, spouse="1a"),
    # Booklets for Form 500 (2023-2025), one spouse a nonresident without income from Georgia: "may be filed jointly or
    # separately with each spouse claiming the appropriate exemptions and deductions".
    "states/ga": _State(apart=True),
    # Booklets for Form IL-1040 (2023-2025), one spouse a nonresident or part-year resident: "you may file separate Illinois
    # returns"; "divide each item of income and deduction".
    "states/il": _State(apart=True),
    # Booklets for Form 740 (2023, 2024): "When using Filing Status 2, Columns A and B, line 5, must equal your federal adjusted
    # gross income."; "regardless of whether you filed jointly or separately for federal purposes". For 2025: 103 KAR 17:020,
    # sections 1 to 3, which let a couple choose "for any year" and name no federal status.
    "states/ky": _State(apart=True, together=True, spouse="5.a"),
    # Instructions for Form IT-540 (2023-2025): "Mark an “X” in the box on Line 7 if the amount from Schedule E, Line 5, is
    # used."
    "states/la": _State(elsewhere=(("schedule_e_attached", "", "Louisiana Schedule E, line 5"),)),
    # M.G.L. c. 62C, § 6(a): a couple "may make a single return jointly"; since 2024 it has to after a joint federal return,
    # but not when one of the two had no more than $8,000 of Massachusetts income.
    "states/ma": _State(apart=True),
    # Booklets for Form 502 (2023-2025): "you should report the income you would have reported had you filed a separate federal
    # return".
    "states/md": _State(apart=True),
    # 36 M.R.S. § 5221(2): "If one spouse is a resident and the other is a nonresident, they shall file separate Maine income
    # tax returns as single individuals".
    "states/me": _State(apart=True),
    # Booklets for Form MI-1040 (2023-2025): "Married couples who file separate federal returns may file a separate or joint
    # Michigan return."
    "states/mi": _State(together=True),
    # Booklets for Form D-400 (2023-2025), one spouse without income from North Carolina: "either a federal return as married
    # filing separately reporting only your income and deductions or a schedule".
    "states/nc": _State(apart=True),
    # Booklets for Form 1040N (2023-2025), one spouse a nonresident: "as if a married, filing separately federal return had been
    # filed".
    "states/ne": _State(apart=True),
    # Instructions for Forms IT-201 and IT-203 (2023-2025), one spouse a nonresident: "you must each file a separate New York
    # return"; "calculate the Federal amount column as if you had filed a separate federal return".
    "states/ny": _State(apart=True),
    # Booklets for Form 511 (2023-2025), one spouse a nonresident: "using the married filing separate rates and reporting only"
    # the income of the resident.
    "states/ok": _State(apart=True),
    # Booklets for Form OR-40 (2023-2025), on couples with two residencies and on registered partners: "Check the “Calculated
    # using ‘as if’ federal return” box".
    "states/or": _State(apart=True, partners=True, elsewhere=((
        "calculated_as_if_federal.yes", "", "a federal return worked out as if you had filed it that way"),)),
    # Instructions for Form RI-1040 (2023-2025), one spouse a nonresident: "as if a separate federal return had been filed".
    "states/ri": _State(apart=True),
    # Booklets for Form TC-40 (2023-2025), one spouse a nonresident: "Complete a federal return “as if” you were filing
    # separately."; "Box 1 Filing Status – Enter a “9.”"; line 4: the federal “as if” adjusted gross income.
    "states/ut": _State(apart=True, elsewhere=(("1", "9", "a federal return worked out as if you had filed it separately"),)),
    # Booklets for Form 760 (2023-2026), line 1: "If married filing separately (Filing Status 3), enter only the amount of income
    # attributable to you."
    "states/va": _State(apart=True),
    # Booklets for Form IN-111 (2023-2025), on spouses with one tie to Vermont and on civil unions: "Check the recomputed federal
    # return check box if a recomputed federal return was used to file Form IN-111."
    "states/vt": _State(apart=True, partners=True, elsewhere=(
        ("recomputed.yes", "", "a recomputed federal return"), ("cannabis.yes", "", "a recomputed federal return"))),
    # Booklets for Form 1 (2023-2025), line 1: "must be based on the same filing status used for Wisconsin"; Publication 109
    # (2025): "you may file a joint Wisconsin return even though you file separate federal returns".
    "states/wi": _State(apart=True, together=True),
    # Booklets for Form IT-140 (2023, 2024), after a joint federal return: "you may elect to file your state return as either"
    # joint or separate.
    "states/wv": _State(apart=True),
}

# When a couple with a joint federal return can file apart in the state, and since which year, from the booklets and statutes named
# above. The states of the table without an entry leave the choice to every couple. The tool does not know who lived where, so the
# condition is told and not checked.
_APART_ONLY_IF: dict[str, tuple[str, int]] = {
    "states/ca": ("one of you was an active member of the armed forces, or a nonresident for the whole year without income from "
                  "California", 0),
    # "If one spouse is a resident and the other is a nonresident without any Georgia-source income"
    "states/ga": ("one of you lived in Georgia, and the other did not and had no income from there", 0),
    # Line B: "one spouse is a full-year Illinois resident while the other is a part-year resident or a nonresident"; "if you
    # file a joint federal return and you are an injured spouse".
    "states/il": ("one of you lived in Illinois all year and the other did not, or if one of you is an injured spouse", 0),
    # § 6(a)(2), for years from 2024: "this requirement shall not apply if at least 1 of the spouses would not otherwise be
    # required to make a return under paragraph (1) because their Massachusetts gross income did not exceed $8,000".
    "states/ma": ("one of you had no more than $8,000 of Massachusetts income (there can be exceptions for nonresidents)", 2024),
    # Filing status chart: "domiciled in different counties, cities, towns or taxing areas on the last day of the year",
    # "domiciled in different states", "had different tax periods"; all others: "Joint return".
    "states/md": ("on the last day of the year you lived in different states, counties or towns, or if your tax years differ", 0),
    # § 5221(1)(C): after a joint federal return "they shall file a joint return under this Part"; (2) has the exceptions.
    "states/me": ("one of you lived in Maine and the other did not, or if neither did and only one had income from there", 0),
    # "your spouse is a nonresident of North Carolina who had no North Carolina taxable income"
    "states/nc": ("one of you did not live in North Carolina and had no taxable income there", 0),
    # "one spouse is a Nebraska resident and the other spouse is a nonresident or partial-year resident"
    "states/ne": ("one of you lived in Nebraska and the other did not, or only for a part of the year", 0),
    # "If one of you was a New York State resident and the other was a nonresident or part-year resident"
    "states/ny": ("one of you lived in New York all year and the other did not, or only for a part of the year", 0),
    # "one spouse is a full-year Oklahoma resident ... and the other is a full-year nonresident civilian"
    "states/ok": ("one of you lived in Oklahoma all year and the other, a civilian, did not live there at all", 0),
    # "when each person had a different residency status"
    "states/or": ("you were not both full-year residents of Oregon, both part-year residents or both nonresidents", 0),
    # "if either one of the married individuals is a resident and the other is a nonresident"
    "states/ri": ("one of you lived in Rhode Island and the other did not", 0),
    # "ONLY IF: one spouse is a full-year Utah resident, AND the other spouse is a full-year nonresident"
    "states/ut": ("one of you lived in Utah all year and the other did not live there at all", 0),
    # "Only one spouse has sufficient nexus to Vermont"
    "states/vt": ("only one of you has a sufficient tie to Vermont, or if you are in a civil union", 0),
}

# Forms that ask for a letter or a number in place of a box. Utah's 9 is for a separate return after a joint federal one.
_STATUS_CODES: dict[str, tuple[str, Mapping[str, str]]] = {
    "Form 500": ("5", {"A": "single", "B": "joint", "C": "separate", "D": "head"}),
    "UT TC-40": ("1", {"1": "single", "2": "joint", "3": "separate", "4": "head", "5": "single", "9": "separate"}),
    "Form 760": ("filing_status_code", {"1": "single", "2": "joint", "3": "separate"}),
}

# State forms whose income line takes Form 1040-NR as well as Form 1040 by the form or the booklet of every year, as in "from line
# 11a of Form 1040 or 1040-SR, or 1040-NR" (Minnesota, 2025). Illinois says "from your federal return", and that a nonresident
# alien has to file and attach Form 1040-NR. New York sends the income without a line of its own to line 16, so the two can differ
# there; no text read for the other states names the form.
_ANY_FEDERAL_RETURN = frozenset({"140NR", "140PY", "D-40", "Form IL-1040", "Form MI-1040", "Form M1", "Form IT 1040", "OR-40", "UT TC-40"})

_BESIDE: dict[str, Callable[[_Filing, _Form], Iterable[CrossFormCheck]]] = {
    "Schedule A (Form 1040-NR)": _state_tax_limit,
    "Schedule A (Form 1040)": _itemized_deductions,
}


def returns_apart(items: Sequence[FilingItem]) -> list[list[FilingItem]] | None:
    """The federal forms of a filing by the return they belong to, for checks that know one return only. A year with one Form 1040
    or 1040-NR (or both, with two residencies) is one return; among several of a year the ending of the form_key tells. None
    when it does not."""
    filing = _Filing([_Form(item, {}, {}) for item in items if item.pack.jurisdiction == "federal"])
    by_key = {item.form_key: item for item in items}
    returns: dict[tuple[int, str | None], list[FilingItem]] = {}
    for main in (f for f in filing.forms if f.usual in _OTHER_MAIN):
        returns.setdefault((main.year, main.ending if main.year in filing.several else None), []).append(by_key[main.key])
    if len(returns) < 2:
        return [list(items)]
    for form in (f for f in filing.forms if f.usual not in _OTHER_MAIN):
        key = (form.year, form.ending if form.year in filing.several else None)
        if key not in returns:
            return None
        returns[key].append(by_key[form.key])
    return list(returns.values())


def pack_rule_checks(
    items: Sequence[FilingItem],
    fields_by_key: Mapping[str, Mapping[str, str]],
    values_by_key: Mapping[str, Mapping[str, float | int | Decimal]],
) -> list[CrossFormCheck]:
    """Every cross_form rule of every form in the filing, with what the table says about it."""
    filing = _Filing([_Form(item, fields_by_key[item.form_key], values_by_key[item.form_key]) for item in items])
    checks: list[CrossFormCheck] = []
    for form in filing.forms:
        checks.extend(filing.check(form, text) for text in form.pack.cross_form)
        if form.pack.jurisdiction == "federal" and (beside := _BESIDE.get(form.pack.form)):
            checks.extend(beside(filing, form))
    return checks
