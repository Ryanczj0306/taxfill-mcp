"""What the calculator still asks about one return, and the answers to it.

The questions are ``compute_return``'s own (:func:`~taxfill_core.compute_return.all_questions`): each round is what the
facts recorded so far leave open, so an answer can bring new ones. Answers go into ``interview.json`` as
``return_answers``, "I don't know" into its ``unknown`` list, both through the workspace's own lock and atomic write.
The filing status is the one answer with a field in the profile, and is written there.

Three things are offered without being needed, and none is ever chosen here: what a person already answered (to be
changed), what the return is worked without (a treaty claim, for one), and the First-Year Choice where the residency rules
leave it open. In a checkup that choice is behind the person, so the question is whether the return that was sent made it. A
treaty that this return uses is no offer any more either: without the answer it would look wrong.
"""
from __future__ import annotations

import contextlib
import hashlib
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.checkup import CheckupFacts, claims_on, known_facts, return_sent
from taxfill_core.compute import joint_choice, people, residence
from taxfill_core.compute.employer_stock import asked_about
from taxfill_core.compute.facts import people_on_list
from taxfill_core.compute.foreign_interest import beside, day_limit, yield_percent
from taxfill_core.compute.joint_choice import CHOOSE, PEOPLE, both_choose
from taxfill_core.compute.models import FilingStatus, Problem
from taxfill_core.compute.questions import ABOUT_DOCUMENTS, ABOUT_PAIRS, SHARE_ANSWERS, Question, read_answer
from taxfill_core.compute.years import RETURN_YEARS
from taxfill_core.compute_return import all_questions, compare_choice
from taxfill_core.filed_return import FiledReturnError, as_filed, load_filed_return
from taxfill_core.knowledge import Citation, list_treaty_countries, load_treaty, normalize_treaty_country
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace, WorkspaceConflictError, WorkspaceVersionError

__all__ = [
    "ANSWER_CODES", "FILING_STATUS", "ReturnAnswerError", "ReturnQuestion", "ReturnQuestions", "TreatyOffer",
    "follow_dependents", "questions_revision", "return_questions", "save_return_answer",
]

ANSWER_CODES = frozenset({
    "question_not_available",  # the calculator does not ask it now
    "answer_not_readable",     # not an answer this question takes
})
FILING_STATUS = Question("filing_status", "choice", get_args(FilingStatus), get_args(FilingStatus), stored=False)
CHOICE = "first_year_choice"
_CHOICE_SENT = Question(CHOICE, "yes_no")  # for a return that was sent; stored as the calculator reads it:
_AS_CHOICE = {True: "make", False: "do_not_make"}
_ARRIVAL = "student_arrival_in_time"
_WITH_DEDUCTION = ("blind", "claimed_as_dependent")  # the claim takes these too: asked beside it, not a round later
# Asked once and for both: "A married couple filing jointly report their combined income and deduct their combined allowable
# expenses on one return" (Instructions for Form 1040 (2025), p. 13).
OF_BOTH = frozenset({
    "other_items", "itemized_amounts", "estimated_tax_paid", "overpayment_applied", "extension_paid", "foreign_account_income",
    "foreign_account_products", "foreign_accounts_all_entered", "foreign_interest_left_out", "foreign_accounts_over_day_limit",
    "foreign_accounts_over_10000", "foreign_trust", "capital_loss_carryover_short", "capital_loss_carryover_long",
    "loan_in_own_name", "sold_employer_stock", "incentive_shares_kept"})
# Asked of each spouse, in words that fit a couple: who files a joint return can be claimed only where it is for a refund.
OF_A_COUPLE = frozenset({"claimed_as_dependent"})
_TREATY = frozenset({"treaty_exemption", "treaty_standard_deduction", "treaty_investment_rates", _ARRIVAL})


class ReturnAnswerError(ValueError):
    """An answer that is not stored. ``code`` is one of :data:`ANSWER_CODES`; the value is in no message."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TreatyOffer(_Model):
    country: str = Field(description="As the profile has it.")
    citation: Citation


class ReturnQuestion(_Model):
    """``person`` is copied into the answer as it is: a person, a document's id, or two ids joined by "+"."""

    id: str
    person: str
    control: Literal["yes_no", "money", "number", "lots", "credits", "choice", "items", "amounts", "date", "words"]
    options: list[str] = Field(default_factory=list)
    state: Literal["open", "unknown", "answered"]
    value: Any = Field(default=None, description="JSON: money as '6800.00', a number as '12.5', a date as '2026-12-31', "
                                                 "shares by day as [{'day': '2026-05-15', 'shares': '40'}], interest by day "
                                                 "as [{'day': '2026-06-18', 'amount': '12450.00'}] in the currency of the account.")
    needed: bool = Field(description="The return cannot be computed before it is answered.")
    optional: bool = Field(default=False, description="The return is worked without an answer: a choice or claim the law "
                                                      "offers, or something that changes no tax.")
    problem: Literal["facts_contradict", "answer_not_readable"] | None = Field(
        default=None, description="Why an answer that is there has to be looked at again.")
    note: Literal["joint_return_needs_choice", "joint_return_not_open", "joint_return_too_late", "joint_return_safe_day_over", "head_of_household_not_open", "used_on_return",
                  "for_the_comparison"] | None = Field(
        default=None, description="The first two: what the couple's residency means for the options of the filing status. The "
                                  "third: it was the status, and the answers about the home no longer fit. used_on_return: the "
                                  "return that was sent uses this treaty claim. The last: only ``compare_choice`` needs it.")
    variant: Literal["until_death", "joint", "joint_choice", "only_taxpayer", "only_spouse", "with_form_w7", "own_child", "other_child", "elsewhere", "no_parent_elsewhere", "relative", "own_child_unlisted",
                     "other_child_unlisted", "not_a_parent", "with_amount", "paystub", "paystub_with_amount", "deposit", "ended", "both"] | None = Field(
        default=None, description="Other words: the spouse died in the year, or a joint return counts what both spouses have. "
                                  "The next five, of a dependent: which rule says who can list the person (people.CLAIMS); "
                                  "own_child also where the home of a child decides about a surviving spouse. "
                                  "The two unlisted: a child who is nobody's dependent and still counts for one person. "
                                  "not_a_parent: a stepchild, on the return of the stepparent alone. "
                                  "joint_choice: a First-Year Choice that comes before a joint return by choice. only_: of whom "
                                  "alone the accounts abroad count, because the other one is a resident by the couple's choice "
                                  "alone. with_form_w7: the first joint return can bring the application for a number. "
                                  "with_amount: ``amount`` is the pay in the shares, to look for on the Form W-2. paystub: on the "
                                  "pay stub that stands in for it. deposit: the entry is a deposit for more than one year. "
                                  "ended: the deposits at that bank ended on December 31.")
    amount: str | None = Field(default=None, description="The dollars the question names, as '5200.00': the year's income limit, "
                                                         "the limit of Form 8938 for one day, or the pay in shares while "
                                                         "``taxed_as_pay`` is open.")
    percent: str | None = Field(default=None, description="What a deposit pays a year by its entry, as '2.54'.")
    documents: list[str] = Field(default_factory=list, description="The documents it is about.")
    year: int | None = None
    first: str | None = Field(default=None, description="ISO day. Of a question about the days around a sale: the first of them.")
    last: str | None = Field(default=None, description="ISO day: the last of them.")
    on_papers: list[dict[str, str]] = Field(default_factory=list, description="``day`` and ``shares`` of what the papers show of these "
                                                                              "days. It is counted, and not to be entered again.")
    companies: list[str] = Field(default_factory=list, description="Of ``same_company``: the name on this sale, then those that begin "
                                                                   "alike, as printed.")
    currency: str | None = Field(default=None, description="Of a question about interest day by day: that of the account.")
    total: str | None = Field(default=None, description="The interest of the entry, which the days have to add up to, as '12450.00'.")
    treaty: TreatyOffer | None = None

    @property
    def key(self) -> str:
        return f"{self.person}.{self.id}"


class ReturnQuestions(_Model):
    revision: str
    questions: list[ReturnQuestion] = Field(description="Open ones first, in the calculator's order, then the answered.")
    problems: list[Problem] = Field(description="Every reason there is no figure, the questions above included.")


def questions_revision(ws: Workspace) -> str:
    """An opaque id of all that decides the questions: the answers, the return that was sent (its form and day), and every
    entered document, because an answer can be about the figures of two of them. Take it under the lock."""
    parts = [ws.answers_revision(), ws.filed_revision(), *(f"{i}:{ws.entered_revision(i)}" for i in ws.entered_ids())]
    return hashlib.sha256("|".join(parts).encode()).hexdigest() if any(parts) else ""


def _alike(a: str, b: str) -> bool:
    """One name typed two ways: a letter put right, or a part added or left out. Not "Ana Reed" and "Leo Reed"."""
    def near(x: str, y: str) -> bool:
        return SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.6

    first, second = a.casefold().split(), b.casefold().split()
    only_a, only_b = [w for w in first if w not in second], [w for w in second if w not in first]
    if not only_a or not only_b:
        return bool(set(first) & set(second)) or first == second
    return near("".join(only_a), "".join(only_b))


def _new_places(before: Sequence[tuple[str | None, Any]], after: Sequence[tuple[str | None, Any]]) -> dict[int, int]:
    """Where each person of the old list, given by name and date of birth, stands in the new one. Whoever is not in it is
    left out."""
    same: tuple[Callable[[Any, Any], bool], ...] = (
        lambda old, new: old == new,
        lambda old, new: bool(old[0]) and old[0] == new[0],
        lambda old, new: old[1] == new[1] and _alike(old[0] or "", new[0] or ""),
    )
    found: dict[int, int] = {}
    for test in same:  # whoever did not change is found first, so that nobody else takes the place
        for i, old in enumerate(before):
            free = [j for j, new in enumerate(after) if j not in found.values() and test(old, new)]
            if i not in found and free:
                found[i] = min(free, key=lambda j: abs(j - i))
    return found


def follow_dependents(interview: Mapping[str, Any], before: Sequence[tuple[str | None, Any]],
                      after: Sequence[tuple[str | None, Any]]) -> dict[str, Any]:
    """The questionnaire file after a change of the list of dependents, given by name and date of birth. The answers name
    a person by the place in the list ("dependent_1"). They move with the person, stay when a name or a date is put right,
    and go with whoever is no longer on the list. So do those that only the paper asks (:mod:`taxfill_core.paper_questions`).
    Whether the list is that of the filed return is open again once somebody joined or left it."""
    places = _new_places(before, after)
    same_people = len(places) == len(before) == len(after)

    def moved(key: str) -> str | None:
        person, _, question = key.partition(".")
        if key == "taxpayer.dependents_changed" and not same_people:
            return None
        if not person.startswith("dependent_"):
            return key
        place = places.get(int(person.removeprefix("dependent_")) - 1)
        return None if place is None else f"dependent_{place + 1}.{question}"

    out = dict(interview)
    for name in ("return_answers", "paper_answers"):
        if out.get(name):
            out[name] = {new: v for k, v in out[name].items() if (new := moved(k)) is not None}
    for name in ("unknown", "paper_by_hand"):
        if out.get(name):
            out[name] = [new for k in out[name] if (new := moved(k)) is not None]
    return out


# ── reading ──────────────────────────────────────────────────────────────────
def _claims_sent(ws: Workspace) -> frozenset[str]:
    """What the stored return claims by a treaty. A file that cannot be read says nothing here."""
    try:
        return claims_on(as_filed(load_filed_return(ws).filed, ws.year, unconfirmed=True))
    except (FiledReturnError, WorkspaceVersionError):
        return frozenset()


def _json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, date):
        return value.isoformat()
    return {k: _json(v) for k, v in value.items()} if isinstance(value, dict) else value


class _Asked:
    """One look at the questions. ``interview`` and ``profile`` are the files, ``given`` the facts read from them."""

    def __init__(self, ws: Workspace, today: date, sent: bool, compare: bool):
        self.year = ws.year
        sent = sent and ws.year in RETURN_YEARS
        self.known = {**{i: q for i, q in all_questions().items() if q.stored}, FILING_STATUS.id: FILING_STATUS,
                      **({CHOICE: _CHOICE_SENT} if sent else {})}
        self.interview: dict[str, Any] = ws.load_interview() or {}
        self.profile = Profile.model_validate(ws.load_profile() or {})
        self.given: CheckupFacts = known_facts(ws, today=today)
        self.stored: dict[str, Any] = dict(self.interview.get("return_answers") or {})
        joint = residence.joint_return(self.given.residency, self.given.spouse, self.given.first_year_choice)
        if self.given.joint is not None and self.given.joint.state != "not_settled":
            joint = joint_choice.terms(self.given.joint)
        filed = return_sent(ws)
        self.compared = compare_choice(ws, today=today, sent=filed) if compare else None
        # The couple can say it before anybody picks a filing status: two nonresidents of whom one can make the First-Year Choice
        # are offered no joint return without it. A statement that went with the return has said it.
        self.couple = PEOPLE if self.given.joint is not None and self.given.joint.state == "open" and not (
            filed is not None and (filed.statement or filed.statement_open)) else ()
        self.statuses = list(self.given.open_statuses)  # what is offered as the filing status
        self.claimed = _claims_sent(ws) if sent else frozenset()
        self.joint: Any = {"needs_choice": "joint_return_needs_choice", "not_open": "joint_return_not_open"}.get(joint or "")
        if self.given.joint is not None and "spouse_died" in self.given.joint.reasons:
            self.joint = None  # nobody is asked for the choice: a joint return is refused then
        if filed is not None and filed.too_late(self.year, today, self.given.residency):
            self.joint = "joint_return_too_late"
        elif filed is not None and self.joint is None and filed.past_the_safe_day(self.year, today) and (
                "married_filing_jointly" in self.statuses):
            self.joint = "joint_return_safe_day_over"
        household = self.profile.household
        status = household.filing_status if household is not None else None
        if self.statuses and "head_of_household" not in self.statuses and status is not None and status.value == "head_of_household" and (
                residence.married_for_year(self.profile, self.year)):
            self.joint = "head_of_household_not_open"
        self.widowed_now = bool(
            household is not None and household.marital_status is not None and household.marital_status.value == "widowed"
            and household.spouse_death_year is not None and household.spouse_death_year.value == self.year)
        self.together = household is not None and household.filing_status is not None and (
            household.filing_status.value == "married_filing_jointly")
        self.unknown: list[str] = list(self.interview.get("unknown") or [])
        self.documents = set(ws.entered_ids())
        self.listed = people_on_list(self.profile, self.interview, self.year)
        self.found: dict[str, ReturnQuestion] = {}
        self._collect()

    def about(self, person: str, id_: str) -> bool:
        """Whether a key still has its subject: a person of this return, or documents that are there."""
        if id_ in ABOUT_DOCUMENTS:
            named = person.split("+")
            return len(named) == (2 if id_ in ABOUT_PAIRS else 1) and set(named) <= self.documents
        household = self.profile.household
        people = {"taxpayer"} | ({"spouse"} if residence.married_for_year(self.profile, self.year) else set()) | {
            f"dependent_{i + 1}" for i in range(len(household.dependents) if household is not None else 0)}
        return person in people

    def value(self, key: str, question: Question) -> tuple[Any, bool]:
        """(the stored answer, whether it can be read)."""
        if question is FILING_STATUS:
            said = self.profile.household.filing_status if self.profile.household is not None else None
            return (said.value if said is not None and said.value in self.statuses else None), True
        raw = self.stored.get(key)
        if raw is None:
            return None, True
        if question is _CHOICE_SENT:  # the answer to the question of a return still to be made means the same
            raw = next((said for said, stored in _AS_CHOICE.items() if stored == raw), raw)
        try:
            read = read_answer(question, raw)
            return f"{read.normalize():f}" if question.control == "number" else _json(read), True
        except ValueError:
            return None, False

    def add(self, question: Question, person: str, *, needed: bool, **more: Any) -> None:
        key = f"{person}.{question.id}"
        if key in self.found or not self.about(person, question.id) or (question is FILING_STATUS and not self.statuses):
            return
        value, readable = self.value(key, question)
        pay = more.pop("amount", None)
        sale = self.of_sale(person, question.id) if question.id in SHARE_ANSWERS else {}
        if question.id == "interest_credits":
            entry = next(d for d in self.given.documents if d.id == person)
            more |= {"currency": entry.boxes.get("currency"), "total": entry.boxes.get("interest")}
            sale = {"first": f"{self.year}-01-01", "last": f"{self.year}-12-31"}
        variant = self.variant(question.id, person) if pay is None else "with_amount"
        if question.id == "foreign_interest_checked":
            entry = next(d for d in self.given.documents if d.id == person)
            if (percent := yield_percent(entry)) is not None:  # of a deposit: what it pays a year, and its days
                more, variant = {**more, "percent": percent}, "deposit"
                sale = {"first": entry.boxes["first_day"], "last": entry.boxes["last_day"]}
        if sale.get("paystub"):
            variant = "paystub" if pay is None else "paystub_with_amount"
        state = "answered" if value is not None else "unknown" if key in self.unknown else "open"
        self.found[key] = ReturnQuestion(
            id=question.id, person=person, control=question.control, state=state,
            options=self.statuses if question is FILING_STATUS else list(question.options),
            value=value, needed=needed and state != "unknown", treaty=self.treaty() if question.id in _TREATY else None,
            documents=person.split("+") if question.id in ABOUT_DOCUMENTS else [],
            note=more.pop("note", None) or (
                self.joint if question is FILING_STATUS and residence.married_for_year(self.profile, self.year) else None),
            variant=variant,
            amount=f"{people.income_limit(self.year)}.00" if question.id == "income_under_limit" else (
                f"{day_limit(self.together)}.00") if question.id == "foreign_accounts_over_day_limit" else None if pay is None else f"{pay}.00",
            first=sale.get("first"), last=sale.get("last"), on_papers=sale.get("on_papers", []),
            companies=sale.get("companies", []),
            year=more.pop("year", None) or sale.get("year") or (self.arrival_year() if question.id == _ARRIVAL else None),
            **{**({} if readable else {"problem": "answer_not_readable"}), **more})

    def of_sale(self, document_id: str, question: str) -> dict[str, Any]:
        """:func:`~taxfill_core.compute.employer_stock.asked_about` with the stored answers, as far as they can be read."""
        said: dict[str, Any] = {}
        for key, raw in self.stored.items():
            if (known := self.known.get(key.partition(".")[2])) is not None and known.id in SHARE_ANSWERS:
                with contextlib.suppress(ValueError):
                    said[key] = read_answer(known, raw)
        return asked_about(self.given.documents, said, document_id, question)

    def only_us_person(self) -> str | None:
        """Whose accounts abroad alone count for the FBAR on a joint return by choice: see joint_choice.only_by_choice."""
        joint = self.given.joint
        if joint is None or joint.state not in ("open", "in_force") or joint_choice.turned_down(self.stored):
            return None
        own = [s.person for s in joint.sides if s.residency.status != "nonresident" or self.stored.get(f"{s.person}.{CHOICE}") == "make"]
        return own[0] if len(own) == 1 else None

    def variant(self, id_: str, person: str) -> Any:
        if id_ == "deposit_in_balance":
            entry = next(d for d in self.given.documents if d.id == person)
            return None if (which := beside(entry, self.given.documents, self.year)) == "running" else which
        if id_ == "foreign_accounts_over_10000" and (one := self.only_us_person()) is not None:
            return f"only_{one}"
        if id_ == "has_itin_or_atin" and person == "spouse" and self.couple:
            return "with_form_w7"
        if self.widowed_now and (id_ == "resident_all_year" or (person, id_) == ("spouse", "blind")):
            return "until_death"
        if id_ in OF_BOTH | OF_A_COUPLE and self.together:
            return "joint"
        if id_ == CHOICE and self.known[id_] is not _CHOICE_SENT and both_choose(self.stored):
            return "joint_choice"  # it only comes first: both are then residents all year, and no year is divided
        found = next((p for p in self.listed if p.key == person), None)
        if found is not None and id_ == "can_be_claimed":
            return found.claim or None
        if found is not None and id_ in ("who_comes_first", "released_to_other_parent") and found.claim == "other_child":
            return "not_a_parent"
        if found is not None and id_ == "who_comes_first":
            return found.claim if found.claim in people.UNLISTED.values() else None
        if found is not None and id_ == "lived_all_year" and found.relation in ("child", "stepchild"):
            return "own_child"  # asked for the status of a surviving spouse
        return None

    def _collect(self) -> None:
        known, offered = self.known, set(self.given.offered)
        for p in self.given.problems:
            asked = p.params.get("question")
            if asked in known and p.code in (
                    "question_open", "question_unknown", "possible_duplicate_document", "answer_not_readable"):
                self.add(known[asked], p.params.get("person", "taxpayer"), needed=True, year=p.params.get("year"), amount=p.params.get("amount"))
        for person in self.couple:
            self.add(known[CHOOSE], person, needed=False, optional=True)
        for p in [p for way in self.compared.ways for p in way.problems] if self.compared is not None else ():
            if p.params.get("question") in known and p.code in ("question_open", "question_unknown", "answer_not_readable"):
                self.add(known[p.params["question"]], p.params.get("person", "taxpayer"), needed=False, note="for_the_comparison")
        for p in self.given.problems:
            if p.code == "facts_contradict":
                for id_ in p.params.get("questions", ()):
                    if id_ in known:
                        keys = [k for k in (*self.stored, "taxpayer.filing_status")
                                if k.partition(".")[2] == id_ and k.partition(".")[0] == p.params.get("person", k.partition(".")[0])]
                        for key in keys:
                            self.add(known[id_], key.partition(".")[0], needed=True, problem="facts_contradict")
        residency = self.given.residency
        choice = ((residency.result or {}).get("first_year_choice") or {}) if residency is not None else {}
        if residency is not None and residency.status == "nonresident" and choice.get("available"):
            offered.add(f"taxpayer.{CHOICE}")
        # Form 1040-NR cannot make the choice, so there is nothing to ask, and an older answer has no effect.
        closed = {f"taxpayer.{CHOICE}"} if self.given.choice_sent == "closed" else set()
        if self.given.joint is not None and joint_choice.TOO_LATE in self.given.joint.reasons:
            closed |= {f"{p}.{CHOOSE}" for p in PEOPLE}
        # The spouse's visa rows settle it: an answer from before they were there has no effect either.
        if residence.spouse_residency(self.profile, {**self.interview, "return_answers": {}}, self.year) is not None:
            closed.add("spouse.resident_all_year")
        for key in (*self.given.offered, f"taxpayer.{CHOICE}", *self.stored, *self.unknown):
            person, _, id_ = key.partition(".")
            if id_ in known and key not in closed and (key in offered or key in self.stored or key in self.unknown):
                if key in self.claimed and key in offered:
                    self.add(known[id_], person, needed=False, note="used_on_return")
                    if id_ == "treaty_standard_deduction" and self.value(key, known[id_])[0] != "do_not_claim":
                        for more in _WITH_DEDUCTION:
                            self.add(known[more], person, needed=False)
                self.add(known[id_], person, needed=False, optional=key in offered or id_ == CHOICE)
        if residence.married_for_year(self.profile, self.year) and self.value("taxpayer.filing_status", FILING_STATUS)[0]:
            self.add(FILING_STATUS, "taxpayer", needed=False)

    def _treaty_file(self) -> Any:
        country = self.given.residency.country if self.given.residency is not None else None
        key = normalize_treaty_country(country) if country else None
        return load_treaty(key) if key in list_treaty_countries() else None

    def treaty(self) -> TreatyOffer | None:
        found = self._treaty_file()
        return TreatyOffer(country=self.given.residency.country, citation=found.citation) if found is not None else None

    def arrival_year(self) -> int | None:
        """The first year of arrival the treaty still counts, as the calculator names it when it asks."""
        found = self._treaty_file()
        limit = found.student.time_limit_taxable_years if found is not None and found.student is not None else None
        return self.year - limit + 1 if limit else None

    def show(self, revision: str) -> ReturnQuestions:
        order = {"open": 0, "unknown": 1, "answered": 2}
        rows = sorted(self.found.values(), key=lambda q: (not q.needed, order[q.state]))  # stable: the engine's order
        return ReturnQuestions(revision=revision, questions=rows, problems=self.given.problems)


def return_questions(ws: Workspace, *, today: date | None = None, sent: bool = True, compare: bool = False) -> ReturnQuestions:
    """What is open now, and what was answered. Reads only. ``sent``: the return is behind the person, as in a checkup;
    False for one that is still to be made. ``compare``: also what ``compare_choice`` still needs."""
    with ws.locked():
        return _Asked(ws, today or date.today(), sent, compare).show(questions_revision(ws))


# ── writing ──────────────────────────────────────────────────────────────────
def save_return_answer(
    ws: Workspace, *, question: str, person: str, state: Literal["answered", "unknown", "clear"], value: Any = None,
    revision: str, today: date | None = None, now: str = "", sent: bool = True, compare: bool = False,
) -> ReturnQuestions:
    """Store one answer and return the round after it. Raises :class:`ReturnAnswerError`, or
    :class:`~taxfill_core.workspace.WorkspaceConflictError` when ``revision`` is not that of the last read."""
    today = today or date.today()
    with ws.locked():
        if questions_revision(ws) != revision:
            raise WorkspaceConflictError("the answers or documents changed since they were read; reload and answer again")
        asked = _Asked(ws, today, sent, compare)
        key = f"{person}.{question}"
        if key not in asked.found:
            raise ReturnAnswerError("question_not_available")
        known, read = asked.known[question], None
        if state == "answered":
            try:
                read = read_answer(known, value)
                read = f"{read.normalize():f}" if known.control == "number" else _json(read)
            except ValueError:
                raise ReturnAnswerError("answer_not_readable") from None
            if known is FILING_STATUS and read not in asked.statuses:
                raise ReturnAnswerError("answer_not_readable")
            if known is _CHOICE_SENT:
                read = _AS_CHOICE[read]
        interview = {**asked.interview, "unknown": [k for k in asked.unknown if k != key]}
        if state == "unknown":
            interview["unknown"].append(key)
        profile = None
        if known is FILING_STATUS:
            profile = _with_filing_status(ws.load_profile() or {}, read)
        else:
            kept = {k: v for k, v in asked.stored.items() if k != key}
            interview["return_answers"] = {**kept, key: read} if read is not None else kept
        ws.save_answers(profile=profile, interview=interview, now=now)
        return _Asked(ws, today, sent, compare).show(questions_revision(ws))


def _with_filing_status(profile: dict[str, Any], value: str | None) -> dict[str, Any] | None:
    """The profile with this status, or None when it says so already: then its provenance stays."""
    household = dict(profile.get("household") or {})
    if (household.get("filing_status") or {}).get("value") == value:
        return None
    household.pop("filing_status", None)
    if value is not None:
        household["filing_status"] = {"value": value, "provenance": {"kind": "user_stated"}}
    return {**profile, "household": household}
