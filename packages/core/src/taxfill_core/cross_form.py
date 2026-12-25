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
    _other_entry,
    irs_round,
)

__all__ = ["of_two_returns", "pack_rule_checks", "usual_key"]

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
    """What a box for the filing status says about the incomes on the return; None for a box beside them."""
    if re.search("election|different|differs|not_same", line):
        return None
    if re.search("same_return|combined|joint|mfj", line):
        return "joint"  # both incomes are on this return, in one column or in two
    return "separate" if re.search("separat|mfs", line) else "single"


class _Form:
    """A form of the filing with its amounts. Blank and 0 are alike, as on paper."""

    def __init__(
        self, item: FilingItem, fields: Mapping[str, str], values: Mapping[str, float | int | Decimal],
    ) -> None:
        self.key, self.pack, self.year = item.form_key, item.pack, item.pack.tax_year
        self.usual = usual_key(item.pack)
        self.fields, self.values = fields, values

    def amount(self, line: str) -> Decimal:
        return _amount(self.values, line) or Decimal(0)

    def blank(self, *lines: str) -> bool:
        return not any(self.amount(line) for line in lines)

    def has(self, line: str) -> bool:
        return any(f.line == line and f.type == "money" for f in self.pack.fields)

    def number(self, *numbers: str) -> str:
        """The number that this year's form gives to a line that has moved, the newest one first."""
        return next((n for n in numbers if self.has(n)), numbers[-1])

    @cached_property
    def statuses(self) -> dict[str, bool]:
        """What the pack's boxes for the filing status mean, and whether one of that meaning is ticked."""
        found: dict[str, bool] = {}
        for f in self.pack.fields:
            if f.type == "checkbox" and "filing_status" in f.line and (status := _status_of(f.line)):
                found[status] = found.get(status, False) or _checkbox_member_selected(self.pack, f, self.fields)
        return found

    @cached_property
    def status(self) -> str | None:
        """'joint', 'separate' or 'single'; None when no box is ticked, or boxes that say different things."""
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


class _Filing:
    """All forms of the filing, and the rules of their packs."""

    def __init__(self, forms: Sequence[_Form]) -> None:
        self.forms = forms
        self.roles = self._roles()

    def named(self, key: str, form: _Form) -> list[_Form]:
        """The forms that a rule of ``form`` can mean by ``key``. A return goes with the schedules of its own year. The key
        the caller gave comes first, then the usual one: a filing of two years has to call one Schedule 2 something else."""
        same_year = [f for f in self.forms if f.year == form.year]
        return [f for f in same_year if f.key == key] or [f for f in same_year if f.usual == key]

    def only(self, key: str, form: _Form) -> _Form | None:
        named = self.named(key, form)
        return named[0] if len(named) == 1 else None

    def copies(self, form: _Form) -> list[_Form]:
        """The form and its further copies: a second business, the other spouse's schedule."""
        return [f for f in self.forms
                if (f.usual, f.pack.jurisdiction, f.year) == (form.usual, form.pack.jurisdiction, form.year)]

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

    def check(self, form: _Form, text: str) -> CrossFormCheck:
        """One rule of a pack."""
        sides = _sides(text, form.key)
        owners = [form if key is None else self.only(key, form) for key, _ in sides]
        if None in owners:
            return self._absent(form, text, sides, owners)
        if sides[0][0] is not None or sides[1][0] is None:
            return _plain(form, text, sides, owners)
        return self._of_one_part(form, _Rule(text, sides[0][1], *sides[1]), owners[1])

    def _of_one_part(self, form: _Form, rule: _Rule, other: _Form) -> CrossFormCheck:
        """In a year with two residencies, the rule holds for the return and not for its statement."""
        main = next((f for f in (form, other) if f.key in self.roles), None)
        if main is None or self.roles[main.key] == "return" or not of_two_returns(rule.text, form.usual, {main.usual}):
            return self._held(form, rule, other)
        beside = self.beside(main)
        assert beside is not None  # a role is given to a pair
        if self.roles[main.key] == "statement":
            return _skip(form, rule.text, f"'{main.key}' is only the statement for a part of the year. The other forms go with "
                                          f"the return, '{beside.key}'{_look(form, rule, beside)}")
        check = self._held(form, rule, other)
        if check.status == FAIL and self._holds_with(form, rule, main, beside):
            return _skip(form, rule.text, f"it holds with '{beside.key}', so '{main.key}' looks like the statement for a part of "
                                          f"the year. The other forms go with the return")
        return check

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
        entry = _FEDERAL.get((form.pack.form, rule.line)) if form.pack.jurisdiction == "federal" else None
        special = entry(self, form, rule, other) if entry else None
        return special or _plain(form, rule.text, [(None, rule.line), (rule.other, rule.theirs)], [form, other])

    def _absent(
        self, form: _Form, text: str, sides: Sequence[_Side], owners: Sequence[_Form | None],
    ) -> CrossFormCheck:
        """A form of the rule is not in the filing. A return leaves out the schedules it does not need, so this is no FAIL; an
        amount that usually comes from the missing form is named."""
        key = next(key for (key, _), owner in zip(sides, owners, strict=True) if owner is None and key)
        if several := self.named(key, form):
            return _skip(form, text, f"{' and '.join(repr(f.key) for f in several)} can both be '{key}'; give the one that "
                                     f"belongs to '{form.key}' the form_key '{key}' and re-verify")
        main = self.only(_OTHER_MAIN[key], form) if key in _OTHER_MAIN else None
        if main is not None and sides[0][0] is None:
            # Somebody with a Form 1040-NR is not missing a Form 1040, and the other way round.
            return _skip(form, text, f"form_key '{key}' is not part of this filing, which has {_NAME[main.usual]} "
                                     f"('{main.key}'){_look(form, _Rule(text, sides[0][1], *sides[1]), main)}")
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
    amount = f"line {theirs} of" if theirs else "the same amount on"
    return f"; compare line {rule.line} with {amount} {_NAME[main.usual]} yourself"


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
    kept = next((f for f in filing.copies(form) if irs_round(f.amount(rule.line)) == credit != 0), None)
    if kept and mine not in (0, credit):
        return _skip(form, rule.text, f"'{kept.key}' has the credit that is on Schedule 3. A second Form 1116 with Part IV is "
                                      f"right only for the alternative minimum tax; compare its {mine} with Form 6251, line 8, "
                                      f"yourself")
    return _total_on_one_copy(filing, form, rule, other)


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
    if main is None:
        yield _skip(form, f"{form.key}.{total} == f1040.{'12e' if form.year >= 2025 else '12'}",
                    f"form_key 'f1040' is not part of this filing. Compare line 2 with the adjusted gross income on Form 1040 and "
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
    if check.status == FAIL:
        check = _skip(form, text, f"line {total} has {irs_round(form.amount(total))} and line {deduction} of Form 1040 {check.rhs}, "
                                  f"so Schedule A is not the deduction of this return. That is right only if you took the standard "
                                  f"deduction and the schedule is there for a state return, as in California, or in a year with "
                                  f"two residencies")
    yield check


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------

_FEDERAL: dict[tuple[str, str], Callable[[_Filing, _Form, _Rule, _Form], CrossFormCheck | None]] = {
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
    # Schedule A (Form 1040-NR), last line: "Also, enter this amount on Form 1040-NR, line 12" (12a in 2026). No text lays out
    # line 12 for a year with two residencies; that the return has the deductions of both parts is how dual_status.py reads
    # chapter 6 of Pub. 519.
    ("Schedule A (Form 1040-NR)", "8"): _itemized_by_a_nonresident,
    ("Schedule A (Form 1040-NR)", "9"): _itemized_by_a_nonresident,
}

_BESIDE: dict[str, Callable[[_Filing, _Form], Iterable[CrossFormCheck]]] = {
    "Schedule A (Form 1040-NR)": _state_tax_limit,
    "Schedule A (Form 1040)": _itemized_deductions,
}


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
