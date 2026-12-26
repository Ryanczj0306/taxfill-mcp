"""The joint return by choice (IRC 6013(g), (h)) for the page: which one is open and why none is, what each spouse answered, and
the returns with the choice and without it beside each other. Nothing is chosen here, and no way is called better."""
from __future__ import annotations

from datetime import date
from typing import Any, get_args

from taxfill_core.compute.joint_choice import CHOOSE, Sent
from taxfill_core.compute.joint_compare import ChoiceComparison, Way
from taxfill_core.compute.lines import printed
from taxfill_core.compute.models import ComputedReturn, JointChoice, Person
from taxfill_core.return_answers import ReturnQuestions
from taxfill_web.checkup_view import _computed, _said, money, problem
from taxfill_web.conclusion import joint_view

# What the page sets beside each other, by the line that Forms 1040 and 1040-NR both have for it.
AMOUNTS = {"income": "9", "adjusted": "11a", "deductions": "14", "taxable": "15", "total_tax": "total_tax", "payments": "33"}


def _amounts(done: ComputedReturn) -> dict[str, int]:
    form = "f1040" if done.form == "1040" else "f1040nr"
    lines = done.forms[form]
    return {name: lines[n].amount if (n := printed(form, line, done.year)) in lines else 0 for name, line in AMOUNTS.items()}


def _way(way: Way, still: int | None) -> dict[str, Any]:
    """The amounts of its returns together; None while one of them cannot be worked out. ``still``: what is left of its result after
    what came back for the return that was sent, and what was paid on it."""
    done = [_amounts(r.computed) for r in way.returns if r.computed is not None]
    return {
        "way": way.way, "back": money(way.back), "still": None if still is None else money(still),
        "amounts": None if way.tax is None else {name: money(sum(amounts[name] for amounts in done)) for name in AMOUNTS},
        "returns": [{"person": r.person, "why": r.why, "computed": _computed(r.computed)} for r in way.returns],
        "problems": [problem(p) for p in way.problems], "notes": [_said(n) for n in way.notes]}


def joint_choice(joint: JointChoice | None, found: ChoiceComparison | None, asked: ReturnQuestions, year: int, today: date, *,
                 sent: Sent | None = None, still: list[int | None] | None = None) -> dict[str, Any]:
    """``JointChoiceView``. ``question``: where the couple decides now. The filing status comes first: without the wish for a
    joint return nobody is asked for the choice. ``sent``: the return that was sent, if one was."""
    questions = {q.key: q for q in asked.questions}
    said = {p: questions.get(f"{p}.{CHOOSE}") for p in get_args(Person)}
    keys = [f"{p}.{CHOOSE}" for p, q in said.items() if q is not None and q.state != "answered"] + [
        key for key in (f"taxpayer.{CHOOSE}", f"spouse.{CHOOSE}", "taxpayer.filing_status") if key in questions]
    return {
        "revision": asked.revision, "year": year, "joint": joint_view(joint, sent, year, today),
        "answers": {p: None if q is None else q.value or ("unknown" if q.state == "unknown" else None) for p, q in said.items()},
        "question": keys[0] if keys else None,
        "option": None if found is None or found.option is None else found.option.model_dump(mode="json"),
        "ways": [] if found is None else [_way(w, left) for w, left in zip(found.ways, still or [None] * len(found.ways), strict=True)],
        "extension": None if found is None or found.extension is None else {
            name: money(amount) for name, amount in found.extension.model_dump().items()}}
