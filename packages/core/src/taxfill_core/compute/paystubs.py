"""A pay stub in place of the Form W-2 that is still to come, in a year whose figures are estimates.

The employer sends the Form W-2 after the year is over. Until it is entered, the latest pay stub of the job stands in for
it: the year up to its date, and every pay day still to come in the year like the one on it. The scopes see a Form W-2.
``FactDocument.projected`` says what each of its boxes is worked from, so that a line, a question or a refusal names what the
person can find on the pay stub.

Pay belongs to the year in which it is paid, whenever it was earned: Instructions for Forms W-2 and W-3 (2026), p. 16,
"Calendar year basis" (work from December 13 to 26, 2026, paid on January 1, 2027, is on the 2027 form). paystub.py has
the rules for the boxes."""
from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

# Private in core: the next day that is no weekend and no holiday.
from taxfill_core.calc import _roll_7503
from taxfill_core.compute import w2
from taxfill_core.compute.engine import Check, law, money
from taxfill_core.compute.models import FactDocument, Note, Problem, Ref
from taxfill_core.compute.questions import SAME_JOB
from taxfill_core.compute.shared import EXCHANGE, read_day
from taxfill_core.compute.sheet import answer, box
from taxfill_core.paystub import STUB_YTD, last_day, pay_days, year_boxes
from taxfill_core.schemas.profile import Profile

__all__ = ["on_the_paystub", "replaced", "stand_in"]

# paystub.py's name of each deduction, and the pay stub's boxes for it without their "_ytd" and "_current".
_DEDUCTIONS = {key: name.removesuffix("_ytd") for key, name in STUB_YTD.items()}
_DEFERRED = ("pretax_401k", "roth_401k", "pretax_403b", "roth_403b")
_BENEFITS = tuple(name for name in _DEDUCTIONS.values() if name not in _DEFERRED)  # in none of boxes 1, 3 and 5
_ALWAYS = ("gross", "federal_withholding")  # without these no line of the return can be right
_AMOUNTS = (*_ALWAYS, "state_withholding", *_DEDUCTIONS.values())
_TAXES = {"4": ("3", "social_security"), "6": ("5", "medicare")}  # the box of a tax: that of its wages, and its name
_CODES = {"12a": ("D", "pretax_401k"), "12b": ("AA", "roth_401k"), "12c": ("W", "hsa"), "12d": ("E", "pretax_403b"),
          "12e": ("BB", "roth_403b")}
# What each box of the Form W-2 is worked from, the first being the one to look at.
_FROM = {
    "1": ("gross", "pretax_401k", "pretax_403b", *_BENEFITS), "2": ("federal_withholding",), "10": ("dependent_care_fsa",),
    "17": ("state_withholding",), **{name: (paid,) for name, (_, paid) in _CODES.items()},
    **{name: (tax, "gross", *_BENEFITS) for withheld, (wages, tax) in _TAXES.items() for name in (wages, withheld)}}


def stand_in(
    profile: Profile, documents: list[FactDocument], answers: Mapping[str, Any], unknown: Collection[str], year: int,
    today: date,
) -> tuple[list[FactDocument], list[Problem], list[Note]]:
    """The documents with a Form W-2 for each job that has only pay stubs so far, what is open about them, and the notes."""
    check = Check(SimpleNamespace(answers=answers, unknown=unknown))  # the facts are still being put together
    latest = {d.id for d in _latest(check, documents, year)}
    out, to_come, passed = [], {}, {}
    for d in documents:
        if d.id in latest:
            d, later = _as_w2(check, d, _is_exempt(profile, d.owner, year), answers.get(f"{d.owner}.birth_date"), year)
            to_come[d.id] = [day.isoformat() for day in later]
            if gone := [day.isoformat() for day in later if day <= today]:
                passed[d.id] = gone
        if d.kind != "paystub":
            out.append(d)
    notes = [("projected_from_paystub", to_come), ("newer_paystub_exists", passed)]  # the pay days that are counted on
    return out, check.problems, [
        Note(code=code, params={"documents": [*days], "pay_days": days}) for code, days in notes if days]


def replaced(documents: list[FactDocument], answers: Mapping[str, Any]) -> list[str]:
    """The pay stubs that no longer count, because the Form W-2 of that job is there."""
    forms = [d for d in documents if d.kind == "W-2"]
    return [d.id for d in documents if d.kind == "paystub" and any(
        form.owner == d.owner and _one_job(d, form, answers) for form in forms)]


def _one_job(stub: FactDocument, other: FactDocument, answers: Mapping[str, Any]) -> bool | None:
    """None: not known yet."""
    one, two = w2.same_name(_employer(stub)), w2.same_name(_employer(other))
    return one == two or answers.get(f"{_pair(stub, other)}.{SAME_JOB}") if one and two else None


def _latest(check: Check, documents: list[FactDocument], year: int) -> list[FactDocument]:
    """The last pay stub of each job without a Form W-2. An earlier one is in its year to date, and the form has it all. A form
    often has the legal name of an employer whose pay stubs have another, so where the names differ the person says whether
    that is one job: counted twice, its pay would be taxed twice."""
    def paid(d: FactDocument) -> tuple[bool, str, Decimal]:
        day = read_day(d.boxes.get("pay_date")) or ""
        return day.startswith(str(year)), day, money(d, "gross_ytd") or Decimal(0)

    answers = check.facts.answers
    found = []
    for owner in dict.fromkeys(d.owner for d in documents if d.kind == "paystub"):
        kept = [d for d in documents if d.owner == owner and d.kind == "W-2"]
        for stub in sorted((d for d in documents if d.owner == owner and d.kind == "paystub"), key=paid, reverse=True):
            same = [other for other in kept if _one_job(stub, other, answers)]
            if same:
                if same[0].kind == "paystub" and paid(stub)[2] > paid(same[0])[2]:  # another payroll service began anew
                    check.add("missing", "facts_contradict", document_id=same[0].id, boxes=["gross_ytd"])
                continue
            open_ = [other for other in kept if _one_job(stub, other, answers) is None]
            for other in open_:
                nameless = [d for d in (stub, other) if not w2.same_name(_employer(d))]
                for d in nameless:
                    check.need_box(d, "employer_name")
                if not nameless:
                    check.need(SAME_JOB, _pair(stub, other))
            if not open_:
                kept.append(stub)
                found.append(stub)
    return found


def _pair(one: FactDocument, two: FactDocument) -> str:
    return "+".join(sorted((one.id, two.id)))


def _employer(d: FactDocument) -> str:
    return d.payer or str(d.boxes.get("employer_name") or "")


def _is_exempt(profile: Profile, owner: str, year: int) -> bool:
    """F, J, M or Q status in the year, whose pay is often without Social Security and Medicare tax: IRC 3121(b)(19)."""
    spouse = profile.household.spouse if profile.household is not None else None
    held = profile.immigration if owner == "taxpayer" else spouse.immigration if spouse is not None else None
    return held is not None and any(
        p.status.strip().upper().startswith(EXCHANGE) and p.start.year <= year and (p.end is None or p.end.year >= year)
        for p in held.visa_timeline)


def _as_w2(check: Check, d: FactDocument, exempt: bool, born: date | None, year: int) -> tuple[FactDocument, list[date]]:
    """The year's Form W-2, and the pay days in it after this pay stub's. What is open is a problem, and the form then has the
    year so far: enough for the other questions, and no figure leaves with a problem."""
    read: list[Ref] = []

    def said(question: str) -> Any:
        read.append(answer(f"{d.id}.{question}"))
        return check.need(question, d.id)

    known, later = _later_pay_days(check, d, said, year)
    left, so_far, now = len(later), {}, {}
    for name in _AMOUNTS:
        so_far[name], now[name] = _amounts(check, d, name, left, name in _ALWAYS)
    if "gross_ytd" in d.boxes and sum(so_far.values()) - so_far["gross"] > so_far["gross"]:  # more taken out than paid
        check.add("missing", "facts_contradict", document_id=d.id, boxes=[f"{n}_ytd" for n in _AMOUNTS if so_far[n]])
    each = _each_check(said, so_far, now, known) if left and {"gross_ytd", "gross_current"} <= d.boxes.keys() else now
    deferred, more = sum(so_far[n] for n in _DEFERRED), left * sum(each[n] for n in _DEFERRED)
    room = max(w2.deferral_limit(year, born) - deferred, Decimal(0))
    if more > room:  # a plan takes no more than the year's limit: IRC 401(a)(30)
        each = {**each, **{n: each[n] * room / more for n in _DEFERRED}}
    total = {n: so_far[n] + left * each[n] for n in _AMOUNTS}

    rule = law(year).tax.employee_social_security
    before, boxes = (year_boxes({"gross": of["gross"], **{key: of[n] for key, n in _DEDUCTIONS.items()}}, rule) for of in (so_far, total))
    for (tax, (wages, name)), rate in zip(_TAXES.items(), (rule.rate, rule.medicare_rate)):
        seen, _ = _amounts(check, d, name, 0, exempt)
        if f"{name}_ytd" in d.boxes:  # what was withheld comes before the rates: with none so far, none is to come
            boxes[tax] = seen + boxes[tax] - before[tax] if seen else seen
            boxes[wages] = min(boxes[wages], boxes[tax] / rate)
    if "gross_ytd" not in d.boxes:
        boxes = {}
    if "federal_withholding_ytd" in d.boxes:
        boxes["2"] = total["federal_withholding"]
    boxes |= {name: total[_FROM[name][0]] for name in ("10", "17") if total[_FROM[name][0]]}
    typed = {name: f"{max(amount, Decimal(0)):.2f}" for name, amount in boxes.items()} | {
        name: f"{code} {total[n]:.2f}" for name, (code, n) in _CODES.items() if total[n]}

    def origin(name: str) -> list[Ref]:
        shown = [f"{n}_{when}" for n in _FROM[name] for when in ("ytd", *(("current",) if left else ()))]
        return [*(box(d.id, n) for n in shown if n in d.boxes and (money(d, n) or n == shown[0])), *read]

    return FactDocument(id=d.id, kind="W-2", owner=d.owner, payer=_employer(d), boxes={**d.boxes, **typed},
                        projected={name: origin(name) for name in dict.fromkeys(("1", "2", *typed))}), later


def _amounts(check: Check, d: FactDocument, name: str, left: int, needed: bool) -> tuple[Decimal, Decimal]:
    """(the year to date, this period) of one amount. One that the pay stub has at all is needed for the year, and for the
    period as long as there is pay to come."""
    year, period = f"{name}_ytd", f"{name}_current"
    so_far, now = money(d, year), money(d, period)
    if so_far is None and (needed or now):
        check.need_box(d, year)
    if left and now is None and (needed or so_far):
        check.need_box(d, period)
    for amount, shown in ((so_far, year), (now, period)):
        if (amount or 0) < 0:
            check.refuse("negative_amount", document_id=d.id, box=shown)
    if so_far is not None and now is not None and now > so_far:  # one of the two was misread
        check.add("missing", "facts_contradict", document_id=d.id, boxes=[period, year])
    return so_far or Decimal(0), now or Decimal(0)


def _each_check(
    said: Callable[[str], Any], so_far: Mapping[str, Decimal], now: Mapping[str, Decimal], known: int,
) -> Mapping[str, Decimal]:
    """The amounts of each pay day still to come: those of this period. When its pay is more than 5% off the average of the
    ``known`` pay days of the year so far (a bonus, overtime, leave without pay, a job that began during the year), the person
    says what the usual pay is, and the taxes and deductions are to it what they were to the rest of the year's pay."""
    gross, year_to_date = now["gross"], so_far["gross"]
    if abs(gross * known - year_to_date) * 20 <= year_to_date:
        return now
    usual = said("usual_gross_pay")
    if usual is None or usual == gross:
        return now
    rest = {name: so_far[name] - now[name] for name in now} if year_to_date > gross else now
    return {name: amount * usual / rest["gross"] for name, amount in rest.items()}


# ── the pay days ─────────────────────────────────────────────────────────────
def _paid(check: Check, d: FactDocument, year: int) -> date | None:
    raw = d.boxes.get("pay_date")
    day = read_day(raw)
    if not raw:
        check.need_box(d, "pay_date")
    elif day is None or not day[0].isdigit():
        check.add("missing", "box_not_readable", document_id=d.id, box="pay_date")
    elif int(day[:4]) != year:
        check.add("missing", "paystub_of_another_year", document_id=d.id, year=year)
    else:
        return date.fromisoformat(day)
    return None


def _later_pay_days(check: Check, d: FactDocument, said: Callable[[str], Any], year: int) -> tuple[int, list[date]]:
    """(the number of pay days in the year up to the pay stub's, those still to come). None to come: the pay stub has the whole
    year, as the last one of a job that ended does. The pay for the last days of a job is taken to be a full one, as in
    paystub.py."""
    none, last = (0, []), date(year, 12, 31)
    paid, often = _paid(check, d, year), check.facts.answers.get(f"{d.id}.pay_frequency")
    before, after = _pay_days(paid, often, year) if paid and often not in (None, "other") else ([], None)
    if paid in (None, last) or after == []:
        return none
    goes_on = said("job_goes_on")
    until = said("job_last_day") if goes_on is False else last
    if until is not None and until <= paid:
        return none
    if said("pay_frequency") == "other":
        check.refuse("pay_schedule_not_covered", document_id=d.id)
    if not after or goes_on is None or until is None:
        return none
    later = after[:1 + next((i for i, day in enumerate(after) if day >= until), len(after))]
    # A pay stub from before a weekend or a holiday may be an early one, and the days after it are then due later than here.
    early = timedelta(0) if often == "semimonthly" else _open_after(paid) - paid - timedelta(days=1)
    if later[-1] + early > last:
        final, due = said("last_pay_day"), [paid, *later]
        if final is not None and not paid <= final <= last:
            check.add("missing", "facts_contradict", questions=["last_pay_day"], person=d.id)
        elif final is not None:  # the one due nearest to it: a weekend with a holiday moves a pay day by three days at most
            nearest = min(range(len(due)), key=lambda i: abs(due[i] - final))
            later = [*due[1:nearest], final] if nearest else []
    return len(before), later


def _open_after(day: date) -> date:
    """The next day on which banks pay out."""
    return _roll_7503(day + timedelta(days=1))


def _pay_days(paid: date, often: str, year: int) -> tuple[list[date], list[date]]:
    """The year's pay days up to the one of a pay stub, and those after it. With them the one in the first days of January, when
    banks are closed: that pay often comes in December, and is then this year's.

    A pay day on a weekend or a holiday comes up to three days early, and stands for the day it was due. Two days of a month are
    the 15th and the last one, or two others half a month apart: then a pay stub of the 12th to the 15th, or of the last three
    days, is from the 1st and the 15th. For days such as the 13th and the 28th that gives as many, with the last one asked."""
    first, end, days = date(year, 1, 1), last_day(paid.year, paid.month).day, ()
    if often in ("weekly", "biweekly"):
        first += (paid - first) % timedelta(days=7 if often == "weekly" else 14)
    elif often == "monthly":
        days = (31 if paid.day >= end - 3 else paid.day,)
    elif often == "semimonthly":
        days = (15, 31)
    elif 12 <= paid.day <= 15 or paid.day >= end - 2:
        days = (1, 15)
    else:
        days = (paid.day, paid.day + 15) if paid.day < 12 else (paid.day - 15, paid.day)
    found = pay_days(first, often, first - timedelta(days=1), _open_after(date(year, 12, 31)) - timedelta(days=1), days)
    due = next((x for x in found if paid <= x <= paid + timedelta(days=3)), paid)
    return [x for x in found if x <= due], [x for x in found if x > due]


# ── what is said about such a form ───────────────────────────────────────────
def on_the_paystub(problem: Problem, documents: list[FactDocument]) -> Problem:
    """A problem with a numbered box of a Form W-2 that a pay stub stands in for, as one with the pay stub's own box. What no
    pay stub shows waits for the form."""
    name, about = str(problem.params.get("box") or ""), problem.params.get("document_id")
    if not name[:1].isdigit() or not any(d.projected and d.id == about for d in documents):
        return problem
    if name not in _FROM:
        return Problem(code="paystub_does_not_show", kind="missing", params={"document_id": about, "box": name})
    shown = f"{_FROM[name][0]}_ytd"
    if problem.code in ("box_not_covered", "w2_code_not_covered"):
        return Problem(code="box_not_covered", kind=problem.kind, params={"document_id": about, "document_kind": "paystub", "box": shown})
    return problem.model_copy(update={"params": {**problem.params, "box": shown}})
