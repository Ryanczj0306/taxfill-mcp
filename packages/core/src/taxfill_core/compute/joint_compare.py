"""The returns with the choice of IRC 6013(g) or (h) and without it, beside each other: :func:`compare_choice`.

Every way is worked by the same calculator as the couple's own return, from the same files, with other answers about the choice.
A spouse's own return is worked from their side: the two change places, and the documents of the other stay out. What the couple
answered for both and nobody can divide is reported as missing. Nothing here says which way is better."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core import calc
from taxfill_core.compute import employer_stock, joint_choice, residence
from taxfill_core.compute.engine import compute_return, money
from taxfill_core.compute.facts import HOUSEHOLD, JOINT, entered, facts_of
from taxfill_core.compute.lines import printed
from taxfill_core.compute.models import ComputedReturn, FactDocument, FactsResult, JointChoice, JointOption, Note, Person, Problem
from taxfill_core.compute.questions import QUESTIONS, SHARE_ANSWERS
from taxfill_core.compute.shared import NO_FIGURES
from taxfill_core.entered_documents import EnteredDocumentError
from taxfill_core.foreign_papers import INTEREST
from taxfill_core.foreign_papers import KINDS as ABROAD
from taxfill_core.presence import counted_to
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace

__all__ = ["ChoiceComparison", "Way", "WayReturn", "compare_choice"]

SEPARATE = "married_filing_separately"
ME, SPOUSE = "taxpayer", "spouse"
_OTHER = {ME: SPOUSE, SPOUSE: ME}
# The limit of a separate return is half of the joint one: Instructions for Schedule A (2025), p. 8.
MORTGAGE = joint_choice.MORTGAGE
# Asked once for the couple. The rest of the taxpayer's answers are about the taxpayer.
_OF_BOTH = frozenset({"community_property_state", "interest_adjustments", "dividend_adjustments", "nondividend_over_basis",
                      "sales_adjustments", "sold_employer_stock", "incentive_shares_kept", "foreign_trust", "foreign_account_income",
                      "foreign_accounts_over_10000", "foreign_account_products", "foreign_accounts_all_entered",
                      "foreign_interest_left_out", "foreign_accounts_over_day_limit", "treaty_residence_abroad", MORTGAGE, joint_choice.EARLIER,
                      joint_choice.TOGETHER, joint_choice.TOGETHER_BEFORE, joint_choice.OWED_BEFORE})
# Asked once for the couple in dollars or as a list, and nobody has said whose they are.
_TO_DIVIDE = ("other_items", "itemized_amounts", "estimated_tax_paid", "overpayment_applied")
_OF_THE_SHARES = tuple(q.id for q in QUESTIONS if q.id in SHARE_ANSWERS and q.control in ("money", "number", "lots"))
_WORDS = {"itemizable_items": "itemized_amounts", "estimated_payments": "estimated_tax_paid",
          "prior_year_overpayment_applied": "overpayment_applied", "extension": "extension_paid"}

WayName = Literal["joint_by_choice", "separate_by_choice", "without_choice"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WayReturn(_Model):
    person: Person | Literal["both"]
    computed: ComputedReturn | None = Field(default=None, description="None with ``why``, or with the problems of the way.")
    why: Literal["no_income"] | None = Field(default=None, description="No return: nothing they had is taxed on one of their own.")


class Way(_Model):
    """One way to file. With ``problems`` a return of it cannot be worked out, and there are no totals."""

    way: WayName
    returns: list[WayReturn] = Field(default_factory=list)
    problems: list[Problem] = Field(default_factory=list)
    notes: list[Note] = Field(default_factory=list, description="How the couple's answers were divided.")
    tax: int | None = Field(default=None, description="The total tax of the returns together.")
    back: int | None = Field(default=None, description="The refunds less what is owed; below zero: to pay.")


class WithTheExtension(_Model):
    """Form 4868 of somebody who waits for the First-Year Choice: the tax "figured as if you were a nonresident alien for the
    entire year" (Pub. 519 (2025) ch. 1, p. 11)."""

    tax: int
    paid: int = Field(description="The total payments expected on those returns, line 33 without the payment made with Form 4868 "
                                  "itself: Form 4868 (2025), line 5.")
    to_pay: int


class ChoiceComparison(_Model):
    joint: JointChoice
    option: JointOption | None = Field(default=None, description="The way in joint.options that the joint figures are worked with.")
    ways: list[Way]
    extension: WithTheExtension | None = Field(default=None, description="None also once the return is due: Form 4868 is sent by then.")


class _Files:
    def __init__(self, profile: dict[str, Any], interview: dict[str, Any], documents: list[FactDocument]):
        self.profile, self.interview, self.documents = profile, interview, documents

    def said(self, **changes: Any) -> dict[str, Any]:
        """interview.json with other answers; None takes one out, and "I don't know" of the same goes with it."""
        answers = {**(self.interview.get("return_answers") or {}), **{k.replace("__", "."): v for k, v in changes.items()}}
        keys = {k.replace("__", ".") for k in changes}
        return {**self.interview, "return_answers": {k: v for k, v in answers.items() if v is not None},
                "unknown": [k for k in self.interview.get("unknown") or [] if k not in keys]}

    def with_status(self, status: str | None) -> dict[str, Any]:
        household = {**(self.profile.get("household") or {}), "filing_status": _stated(status) if status else None}
        papers = {f"documents/entered/{d.id}.json" for d in self.documents}  # each side has its own of these
        rows = [row for row in self.profile.get("income_documents") or () if row.get("file") not in papers]
        return {**self.profile, "household": household, "income_documents": rows}


def _stated(value: Any) -> dict[str, Any]:
    return {"value": value, "provenance": {"kind": "user_stated"}}


def _turned(key: str) -> str:
    person, _, rest = key.partition(".")
    return f"{_OTHER.get(person, person)}.{rest}"


def _from_the_other_side(files: _Files, year: int) -> _Files:
    """The spouse as the filer, with what is on record about them. The dependents stay with the taxpayer."""
    profile, interview = files.profile, files.interview
    me, household = profile.get("identity") or {}, profile.get("household") or {}
    they = household.get("spouse") or {}
    since = (interview.get("green_card_since") or {}).get(SPOUSE)
    said = interview.get("return_answers") or {}
    country = said.get(f"{SPOUSE}.{joint_choice.COUNTRY}")
    mine = {k: they.get(k) for k in ("name", "tax_id", "dob", "us_person")}
    answers = {_turned(k): v for k, v in said.items() if not k.endswith(f".{joint_choice.COUNTRY}")}
    for question in _OF_BOTH:
        answers.pop(f"{SPOUSE}.{question}", None)
        if (value := said.get(f"{ME}.{question}")) is not None:
            answers[f"{ME}.{question}"] = value
    answers[f"{ME}.other_items"] = []
    green = {}
    if (card := (me.get("lpr_start") or {}).get("value")) is not None:
        green[SPOUSE] = str(card)
    swapped = {
        "identity": {**mine, **({"lpr_start": _stated(since)} if since else {}), **({"citizenship_country": _stated(country)} if country else {})},
        "immigration": they.get("immigration"), "residency_facts": they.get("residency_facts"),
        "household": {**{k: v for k, v in household.items() if k in ("marital_status", "filing_status")}, "spouse": {
            **{k: me.get(k) for k in ("name", "tax_id", "dob", "us_person")},
            "immigration": profile.get("immigration"), "residency_facts": _days_alone(profile.get("residency_facts"))}},
        "income_documents": [row for row in profile.get("income_documents") or () if row.get("status") == "not_applicable"
                             or "foreign" in str(row.get("kind")).casefold()],
        "deductions_and_payments": {str(year): {word: _stated("none") for word in _WORDS}},
    }
    turned = {name: {_OTHER[p]: v for p, v in (interview.get(name) or {}).items() if p in _OTHER}
              for name in ("us_status", "ever_in_us", "presence")}
    return _Files(swapped, {
        **{k: v for k, v in interview.items() if k not in ("us_status", "ever_in_us", "presence", "green_card_since")},
        **turned, "green_card_since": green, "no_dependents": True, "return_answers": answers,
        "unknown": [_turned(k) for k in interview.get("unknown") or [] if k.partition(".")[2] not in _OF_BOTH]
        + [k for k in interview.get("unknown") or [] if k.partition(".")[2] in _OF_BOTH],
    }, files.documents)


def _days_alone(facts: dict[str, Any] | None) -> dict[str, Any] | None:
    return {k: v for k, v in facts.items() if k in ("days_in_us", "first_day_present")} if facts else None


def _told_back(problem: Problem) -> Problem:
    """A question of the spouse's own return, as the couple's questionnaire knows it."""
    params, question = dict(problem.params), problem.params.get("question")
    if question == "citizenship" and params.get("person") == ME:
        return problem.model_copy(update={"params": {**params, "question": joint_choice.COUNTRY, "person": SPOUSE}})
    if question not in _OF_BOTH and params.get("person") in _OTHER:
        params["person"] = _OTHER[params["person"]]
    return problem.model_copy(update={"params": params})


def _halves(documents: Iterable[FactDocument], person: str) -> list[FactDocument]:
    """The person's own documents, and half of each amount on those of both."""
    out = []
    for d in documents:
        if d.owner == person:
            out.append(d.model_copy(update={"owner": ME}))
        elif d.owner == "joint":
            half = {}
            for name in d.boxes:
                try:
                    amount = money(d, name)
                except ArithmeticError:
                    amount = None
                # A balance counts in full for each owner's report; of a deposit and its interest each has a half.
                if amount is not None and (name.rstrip("abcd").isdigit() or name in _HALVED_ABROAD):
                    mine = (amount / 2).quantize(Decimal("0.01"))
                    half[name] = str(mine if person == ME else amount - mine)
            out.append(d.model_copy(update={"owner": ME, "boxes": {**d.boxes, **half}}))
    # A balance that nobody asked for on the joint return changes no figure of the comparison.
    return [d.model_copy(update={"boxes": {"balance_december_31": d.boxes["highest_balance"], **d.boxes}})
            if d.kind == INTEREST and "highest_balance" in d.boxes else d for d in out]


_HALVED_ABROAD = frozenset({"interest", "tax_withheld", "deposit_amount", "interest_at_end"})


def _each_account_known(files: _Files) -> bool:
    return any(d.kind in ABROAD for d in files.documents) and bool(
        (files.interview.get("return_answers") or {}).get(f"{ME}.foreign_accounts_all_entered"))


def _accounts_of(files: _Files, own: list[FactDocument], person: str) -> _Files:
    """One side's answers about accounts abroad, where they are entered bank by bank. With all of them entered, a side
    without an entry has no account."""
    said = dict(files.interview.get("return_answers") or {})
    mine = {d.id for d in own if d.kind in ABROAD}
    # The reports are no part of a comparison: no figure waits for a balance or for where money went.
    said[f"{ME}.foreign_accounts_over_day_limit"] = False
    said |= {f"{i}.deposit_money_after": "left" for i in mine if said.get(f"{i}.deposit_money_after")}
    # On the joint return neither was open any more, or there would be nothing to compare.
    said |= {f"{i}.{question}": False for i in mine for question in ("deposit_in_balance", "deposit_interest_in_account")}
    has = bool(mine) or not said.get(f"{ME}.foreign_accounts_all_entered")
    if has and not mine:
        said[f"{ME}.foreign_account_income"] = False  # what there was is on the entries
    for d in files.documents:
        key = f"{d.id}.interest_credits"
        if d.id in mine and d.owner == "joint" and said.get(key):
            whole = sum((Decimal(str(c["amount"])) for c in said[key]), Decimal(0))
            first = [(Decimal(str(c["amount"])) / 2).quantize(Decimal("0.01")) for c in said[key]]
            first[-1] += (whole / 2).quantize(Decimal("0.01")) - sum(first)
            said[key] = [{**c, "amount": str(half if person == ME else Decimal(str(c["amount"])) - half)}
                         for c, half in zip(said[key], first, strict=True)]
    rows = [row for row in files.profile.get("income_documents") or () if "foreign" not in str(row.get("kind")).casefold()]
    rows.append({"kind": "foreign account statement", "status": "missing" if has else "not_applicable", "provenance": {"kind": "user_stated"}})
    return _Files({**files.profile, "income_documents": rows}, {**files.interview, "return_answers": said}, files.documents)


def _own_return(files: _Files, year: int, today: date, status: str, documents: list[FactDocument], **said: Any) -> FactsResult:
    return facts_of(Profile.model_validate(files.with_status(status)), files.said(**said), documents, year, today)


def _divided(files: _Files) -> list[Problem]:
    """What both told together and what their own returns would each need a part of."""
    said = files.interview.get("return_answers") or {}
    out = [question for question in _TO_DIVIDE
           if (value := said.get(f"{ME}.{question}")) and (not isinstance(value, dict) or any(Decimal(str(v)) for v in value.values()))
           and (isinstance(value, (list, dict)) or Decimal(str(value)))]
    # Half of the boxes of a sale in both names, beside the cost and the shares of the whole one, would be a loss that nobody had.
    # The answers about the shares stay when the person says later that none came from an employer.
    from_employer = said.get(f"{ME}.sold_employer_stock") is not False or employer_stock.paper_names_a_plan(files.documents)
    if from_employer and any(said.get(f"{d.id}.{question}") for d in files.documents if d.owner == "joint" for question in _OF_THE_SHARES):
        out.append("sold_employer_stock")
    return [Problem(code="cannot_be_divided", kind="out_of_scope", params={"question": question, "person": ME}) for question in out]


def _has_income(documents: list[FactDocument], status: str) -> bool:
    """Whether a return of one's own has anything on it. Bank interest of a nonresident is not taxed (IRC 871(i)(2)(A)),
    and of a bank abroad it is no income (IRC 872(a))."""
    kinds = {d.kind for d in documents} - NO_FIGURES - {"1098-E", "1098-T"}
    return bool(kinds - {"1099-INT", *ABROAD} if status == "nonresident" else kinds)


def _own_returns(way: WayName, files: _Files, joint: JointChoice, year: int, today: date, **said: Any) -> Way:
    """Two returns, one for each."""
    out = Way(way=way)
    status = {s.person: s.residency.status if way == "without_choice" else "resident" for s in joint.sides}
    documents = {p: _halves(files.documents, p) for p in _OTHER}
    needed = {ME: True, SPOUSE: _has_income(documents[SPOUSE], status[SPOUSE])}
    if any(d.owner == "joint" for d in files.documents):
        out.notes.append(Note(code="joint_accounts_halved"))
    if needed[SPOUSE]:
        out.problems += _divided(files)
        if (files.profile.get("household") or {}).get("dependents"):
            out.notes.append(Note(code="dependents_with_the_taxpayer"))
    if "resident" in (status[p] for p in _OTHER if needed[p]) and _accounts(
            files.profile, clear=False) and not _each_account_known(files):
        out.notes.append(Note(code="foreign_accounts_not_divided"))  # line 7a of Schedule B, asked once for both, is on the return of each
    answers = files.interview.get("return_answers") or {}
    for p in _OTHER:
        pay = Decimal(str(answers.get(f"{p}.{joint_choice.FOREIGN_PAY}") or 0))
        if pay and status[p] == "resident":
            needed[p] = True
            out.problems.append(Problem(code="other_foreign_income_not_covered", kind="out_of_scope", params={"person": p}))
        elif pay and status[p] == "dual_status":
            out.notes.append(Note(code="foreign_pay_taken_as_before_the_move", params={"person": p}))
    mortgage: dict[str, Any] = {}
    if status[ME] == "resident" and Decimal(str((answers.get(f"{ME}.itemized_amounts") or {}).get("mortgage_interest") or 0)):
        mortgage[f"{ME}__mortgage_fully_deductible"] = within = answers.get(f"{ME}.{MORTGAGE}")
        if within is None:
            known = f"{ME}.{MORTGAGE}" not in (files.interview.get("unknown") or [])
            out.problems.append(Problem(code="question_open" if known else "question_unknown", kind="missing" if known else "unknown",
                                        params={"question": MORTGAGE, "person": ME}))
    if Decimal(str(answers.get(f"{ME}.extension_paid") or 0)):
        out.notes.append(Note(code="extension_payment_left_out", params={"amount": str(answers[f"{ME}.extension_paid"])}))
    if out.problems:
        return out
    sides = {ME: _without_the_extension(files, year), SPOUSE: _from_the_other_side(files, year)}
    if any(d.kind in ABROAD for d in files.documents):
        sides = {p: _accounts_of(side, documents[p], p) for p, side in sides.items()}
    given = {**said, **mortgage, "taxpayer__first_year_choice": "do_not_make", "spouse__first_year_choice": "do_not_make",
             "taxpayer__extension_paid": None, "taxpayer__spouse_itemizes": False}

    def work(p: str, **more: Any) -> ComputedReturn | None:
        side = sides[p]
        entered_here = any(d.kind in ABROAD for d in documents[p])  # those are worked in a year of two parts as well
        if status[p] != "resident" and not (status[p] != "nonresident" and entered_here) and _accounts(side.profile, clear=True) and not any(
                n.code == "foreign_accounts_left_out" and n.params == {"person": p} for n in out.notes):
            out.notes.append(Note(code="foreign_accounts_left_out", params={"person": p}))  # no amount rests on that answer
        found = _own_return(side, year, today, SEPARATE, documents[p], **{**given, **more})
        if p == ME and HOUSEHOLD in found.statuses:
            as_head = _own_return(side, year, today, HOUSEHOLD, documents[p], **{**given, **more})
            if HOUSEHOLD in as_head.statuses and not any(x.params.get("question") == "filing_status" for x in as_head.problems):
                found = as_head
        if found.problems:
            told = found.problems if p == ME else [_told_back(x) for x in found.problems]
            told = [x if x.params else x.model_copy(update={"params": {"person": p}}) for x in told]  # else nothing says whose it is
            out.problems += [x for x in told if x not in out.problems]
            return None
        return compute_return(found.facts)

    done = {p: work(p) if needed[p] else None for p in _OTHER}
    # "If your spouse itemizes deductions, you must": a resident who took the standard deduction beside one who did not works again.
    listed = [p for p, d in done.items() if d is not None and "sched_a" in d.forms and status[p] == "resident"]
    if len(listed) == 1 and (other := _OTHER[listed[0]]) in done and done[other] is not None and status[other] == "resident":
        done[other] = work(other, taxpayer__spouse_itemizes=True)
    out.returns = [WayReturn(person=p, computed=d, why=None if needed[p] else "no_income") for p, d in done.items()]
    return out if out.problems else _summed(out)


def _accounts(profile: dict[str, Any], *, clear: bool) -> bool:
    """Accounts abroad on record; ``clear`` takes them out of this side's files."""
    found = [row for row in profile.get("income_documents") or () if "foreign" in str(row.get("kind")).casefold()
             and row.get("status") != "not_applicable"]
    if clear:
        profile["income_documents"] = [
            {**row, "status": "not_applicable"} if row in found else row for row in profile.get("income_documents") or ()]
    return bool(found)


def _without_the_extension(files: _Files, year: int) -> _Files:
    rows = dict(files.profile.get("deductions_and_payments") or {})
    key = next((k for k in rows if str(k) == str(year)), str(year))
    rows[key] = {**(rows.get(key) or {}), "extension": _stated("none")}
    return _Files({**files.profile, "deductions_and_payments": rows}, files.interview, files.documents)


def _amount(done: ComputedReturn, name: str) -> int:
    form = "f1040" if done.form == "1040" else "f1040nr"
    line = done.forms[form].get(printed(form, name, done.year))
    return line.amount if line is not None else 0


def _summed(way: Way) -> Way:
    done = [r.computed for r in way.returns if r.computed is not None]
    way.tax = sum(_amount(d, "total_tax") for d in done)
    way.back = sum({"refund": 1, "owed": -1, "even": 0}[d.outcome.kind] * d.outcome.amount for d in done)
    return way


def _way_taken(joint: JointChoice, answers: Mapping[str, Any]) -> JointOption:
    """The one that fits what was said about the First-Year Choices; else the first."""
    def fits(option: JointOption) -> bool:
        return all((said := answers.get(f"{p}.{joint_choice.FIRST_YEAR}")) is None or (said == "make") == (p in option.first_year_choices)
                   for p in _OTHER)
    return next(filter(fits, joint.options), joint.options[0])


def compare_choice(ws: Workspace, *, today: date | None = None, sent: joint_choice.Sent | None = None) -> ChoiceComparison | None:
    """The joint return by the choice and the returns without it. Under a choice of an earlier year, also two returns under it, and
    "without_choice" is what it would be if the choice were revoked for the year, as long as it still can be. Nor is it there once a
    joint return that was sent with the statement can no longer be changed into separate ones. None: no such choice is open or in force,
    the time for a joint return after a separate one is over, or a document cannot be read. ``sent``: about a return that was sent already."""
    today, year = today or date.today(), ws.year
    with ws.locked():
        profile, interview = ws.load_profile() or {}, ws.load_interview() or {}
        try:
            documents = entered(ws)
        except EnteredDocumentError:
            return None
    model, answers = Profile.model_validate(profile), interview.get("return_answers") or {}
    own, open_, _ = residence.settle(model, interview, year, counted_to(year, today))
    joint = joint_choice.settle(model, interview, year, counted_to(year, today), own, open_, answers, sent)
    if joint is None or joint.state not in ("open", "in_force") or joint_choice.TOO_LATE in joint.reasons:
        return None
    if joint.state == "open" and sent is not None and sent.statement_open:
        return ChoiceComparison(joint=joint, ways=[])  # they may have made the choice: that is said first
    files, option = _Files(profile, interview, documents), _way_taken(joint, answers)
    choose: dict[str, Any] = {f"{p}__{joint_choice.CHOOSE}": "choose" for p in _OTHER}
    refuse: dict[str, Any] = {f"{p}__{joint_choice.CHOOSE}": "do_not_choose" for p in _OTHER}
    makes: dict[str, Any] = {}
    if joint.state == "open":
        choose[f"{ME}__{joint_choice.EARLIER}"] = answers.get(f"{ME}.{joint_choice.EARLIER}") or "none"
        for p in _OTHER:
            makes[f"{p}__{joint_choice.FIRST_YEAR}"] = "make" if p in option.first_year_choices else "do_not_make"
            if p in option.first_year_choices:
                makes[f"{p}__{joint_choice.LAST_YEAR}"] = False
    found = _own_return(files, year, today, JOINT, documents, **choose, **makes)
    together = Way(way="joint_by_choice", problems=found.problems)
    if not found.problems:
        together.returns = [WayReturn(person="both", computed=compute_return(found.facts))]
        _summed(together)
    if joint.state == "open" and answers.get(f"{ME}.{joint_choice.EARLIER}") is None:
        together.notes.append(Note(code="earlier_choice_not_answered"))
    if sent is not None and sent.past_the_safe_day(year, today):
        together.notes.append(Note(code="joint_return_safe_day_over", params={"day": joint_choice.joint_until(year).isoformat()}))
    ways, (due, extended, *_) = [together], calc._return_due_date(year)
    if joint.state == "open" and option.first_year_choices and sent is None and max(today, option.day or today) > extended:
        # Made on a return in time: 26 CFR 301.7701(b)-4(c)(3)(v) and (vi), Pub. 519 (2025) p. 11.
        together.notes.append(Note(code="first_year_choice_after_the_time", params={"date": extended.isoformat()}))
    if joint.state == "in_force":
        ways.append(_own_returns("separate_by_choice", files, joint, year, today))
        # Effective for a year "if it is filed on or before the last day prescribed by section 6072(a) and 6081(a)": 26 CFR
        # 1.6013-6(b)(1)(iii). Pub. 519 (2025) p. 14 has only "the due date".
        if today > extended:
            return ChoiceComparison(joint=joint, option=option, ways=ways)
        refuse[f"{ME}__{joint_choice.EARLIER}"] = "g_ended"
    made = joint.state == "open" and sent is not None and bool(sent.statement)
    # "Separate returns shall not be made by the spouses after the time for filing the return of either has expired": 26 CFR
    # 1.6013-1(a)(1). Pub. 501 (2025) p. 8 has "the due date of the return". Whether there was more time may not be known.
    until, longer = sent.last_days(year) if made else (due, extended)
    if made and today > (longer or until):
        return ChoiceComparison(joint=joint, option=option, ways=ways)
    ways.append(_own_returns("without_choice", files, joint, year, today, **refuse))
    if made:
        ways[-1].notes.insert(0, Note(code="joint_return_can_be_changed_until", params={
            "date": until.isoformat(), "extended": longer and longer.isoformat()}))
    if joint.state == "in_force":
        ways[-1].notes.insert(0, Note(code="choice_can_be_ended_until", params={"date": due.isoformat(), "extended": extended.isoformat()}))
    return ChoiceComparison(joint=joint, option=option, ways=ways, extension=_extension(option, ways[-1]) if today <= due else None)


def _extension(option: JointOption, without: Way) -> WithTheExtension | None:
    if not option.first_year_choices or without.tax is None:
        return None
    paid = sum(_amount(r.computed, "33") for r in without.returns if r.computed is not None)
    return WithTheExtension(tax=without.tax, paid=paid, to_pay=max(0, without.tax - paid))
