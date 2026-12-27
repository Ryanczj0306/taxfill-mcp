"""The hand-worked returns with interest from banks abroad, ``data/hand_cases_foreign_interest/``, put into a workspace as a
person would: each bank as an entry in the currency of its account, and every question answered only once it is asked.

fb01 to fb12 were worked from the official texts by someone who had not seen the calculator (ADR-0003), and a second time by
another. ``rules.yaml`` has the rules with their sources. fb13 to fb17 are about what a person can leave out or mistype; they
were worked from the rules R74 to R77 by the one who wrote that part, and again from the texts by another. fb18 to fb22 are from an independent check, worked before
it looked at the calculator; fb23 began there and was worked again from Pub. 550, twice. fb24 and fb25 are about the day a deposit
ends; they were worked from the texts before the calculator was changed for them, and a second time by another."""
from __future__ import annotations

import copy
import re
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

import hand_cases
from hand_cases import _Case, _money
from taxfill_core.compute_return import FactsResult, facts_from_workspace
from taxfill_core.entered_documents import create_document
from taxfill_core.foreign_papers import DEPOSIT, INTEREST
from taxfill_core.workspace import Workspace

DATA = Path(__file__).parent / "data" / "hand_cases_foreign_interest"
ABROAD = "interest from a bank abroad (no U.S. form)"
_PLAIN = {"itemize": None, "what_is_in_them": "only deposits with banks", "all_the_money_is_theirs": True, "all_the_money_is_his": True,
          "foreign_trust": False, "gifts_from_abroad_over_100000": False, "all_accounts_are_in_one_name_only": True,
          "return_already_sent": None, "insists_on_the_credit": False, "resident_of_china_just_before_coming": True,
          "tuition_paid_by_himself": 0, "claims_to_stay_exempt_after_five_years": False, "resident_when_the_deposit_began": True,
          "resident_in_2024": False, "changed_by_the_irs_since": False, "letter_from_the_irs": False, "fbar_for_2025_sent": False,
          "resident_with_accounts_in_an_earlier_year": False, "day_of_the_amended_return": None, "first_year_choice_wanted": None}
# What an ordinary person answers to the questions about accounts abroad; a case or a test may say something else.
ORDINARY = {"foreign_account_income": False, "foreign_account_products": "bank_interest", "foreign_accounts_all_entered": True,
            "foreign_interest_left_out": False, "foreign_interest_checked": True, "deposit_ended_early": False,
            "deposit_earlier_years": "declared", "deposit_money_after": "left", "any_job": False, "resident_all_year": True, "foreign_pay_for_us_work": False}
# fb05: the university's Form 1042-S has the part of the pay that the treaty exempts. fb16: the second question stays open.
_OF_THE_CASE = {"fb05": {"treaty_exemption": "claim"}, "fb16": {"foreign_interest_left_out": None},
                "fb23": {"deposit_money_after": "long_deposit"}, "fb24": {"deposit_money_after": "account"}}
ABOUT_ACCOUNTS = frozenset({*ORDINARY, "interest_credits", "foreign_accounts_over_10000", "foreign_trust"}) - {
    "any_job", "resident_all_year", "foreign_pay_for_us_work"}


def ids() -> list[str]:
    return sorted(p.stem for p in DATA.glob("fb*.yaml"))


def load(id_: str) -> dict[str, Any]:
    return yaml.safe_load((DATA / f"{id_}.yaml").read_text(encoding="utf-8"))


class _Abroad(_Case):
    def __init__(self, case: dict[str, Any]):
        case = copy.deepcopy(case)
        facts = case["facts"]
        assert all(facts["answers"].pop(k) in (v, facts["answers"].get(k)) or v is None for k, v in _PLAIN.items() if k in facts["answers"])
        self.credits: dict[int, list[dict[str, str]]] = {}  # by the place of the entry
        self.has_accounts = facts["answers"].pop("foreign_accounts", None) is not False
        for person in facts["people"]:
            person["status"] = _status(person)
            person.pop("in_the_us_on_2025_01_01", None)  # the stays that hand_cases makes begin before it
            person["citizen_and_resident_of"] = re.match(r"[A-Za-z ]+[a-z]", person.pop("citizen_of", person.get("citizen_and_resident_of", "China")))[0]
        super().__init__(case)

    def _document(self, d: dict[str, Any]) -> None:
        if d["form"].startswith("pay of the year"):  # a pay stub after the last pay day stands in for a Form W-2
            self.documents.append(("W-2", "taxpayer", {b: _money(d[k]) for b, k in (
                ("1", "wages"), ("2", "federal_tax_withheld"), ("3", "wages"), ("5", "wages"))} | {
                "4": _money(d["wages"] * 0.062), "6": _money(d["wages"] * 0.0145)}))
            self.payers.append("Example Employer")
            return
        if d["form"] != ABROAD:
            return super()._document(d)
        boxes = {"country": d["country"], "currency": d["currency"]}
        self.payers.append(d["payer"])
        if deposit := d.get("time_deposit"):
            assert not d["interest_credited"]
            self.documents.append((DEPOSIT, self._owner(d["for"]), {
                **boxes, "deposit_amount": _money(deposit["amount"]), "first_day": deposit["first_day"], "last_day": deposit["last_day"],
                "interest_at_end": deposit["interest_paid"].partition(" ")[0]}))
            return
        credits = [{"day": str(c["on"]), "amount": _money(c["amount"])} for c in d["interest_credited"]]
        self.credits[len(self.documents)] = credits
        boxes |= {"interest": _money(sum(Decimal(c["amount"]) for c in credits)), "highest_balance": _grouped(d["highest_balance_in_the_year"])}
        if d.get("tax_withheld_abroad"):
            boxes["tax_withheld"] = _money(d["tax_withheld_abroad"])
        if "balance_on_december_31" in d:
            boxes["balance_december_31"] = _grouped(d["balance_on_december_31"])
        self.documents.append((INTEREST, self._owner(d["for"]), boxes))

    def _profile(self) -> tuple[dict[str, Any], dict[str, Any]]:
        profile, interview = super()._profile()
        if self.documents and any(kind in (INTEREST, DEPOSIT) for kind, *_ in self.documents) or self.has_accounts:
            profile["income_documents"] = [r for r in profile["income_documents"] if r["kind"] != "foreign account statement"]
            if not any(kind in (INTEREST, DEPOSIT) for kind, *_ in self.documents):
                profile["income_documents"].append({"kind": "foreign account statement", "status": "missing", "provenance": hand_cases.TOLD})
        return profile, interview


def _grouped(amount: Any) -> str:
    return f"{amount:,}"


def _status(person: dict[str, Any]) -> str:
    words = person.get("status", "")
    if found := re.match(r"(H-1B|L-1|F-1) since ([0-9]{4})(-[0-9-]+)?", words):
        return f"{found[1]} since {found[2]}{found[3] or '-01-10'}"
    return re.sub(r",.*", "", words)


def settle(
    case: dict[str, Any], root: Path, *, instead: dict[str, Any] | None = None, change: Callable[[Any], None] | None = None,
) -> tuple[FactsResult, set[str], Workspace]:
    """(what came of it, the questions about accounts abroad that were asked or offered, the workspace). ``instead``: other
    answers, by question; None leaves the question open. ``change``: something done to the papers before."""
    read = _Abroad(case)
    if change is not None:
        change(read)
    ws = Workspace.open(root, read.year)
    profile, interview = read._profile()
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    entered = [create_document(ws, kind=kind, owner=owner, payer=payer if payer is not None else f"Example Payer {i}", boxes=boxes).id
               for i, ((kind, owner, boxes), payer) in enumerate(zip(read.documents, read.payers), 1)]
    about_all = {**hand_cases.ORDINARY, **ORDINARY, **_OF_THE_CASE.get(case["id"][:4], {}), **(instead or {})}
    about = {f"{entered[i]}.interest_credits": credits for i, credits in read.credits.items()}
    seen: set[str] = set()
    done: set[str] = set()
    while True:
        result = facts_from_workspace(ws, today=hand_cases.DAY[read.year])
        asked = {f"{p.params['person']}.{p.params['question']}" for p in result.problems if p.code == "question_open"}
        new: dict[str, Any] = {}
        for key in sorted(asked | set(result.offered)):
            person, _, question = key.partition(".")
            if question in ABOUT_ACCOUNTS:
                seen.add(question)
            elif key not in asked:
                continue  # offered, and it is about something else
            value = (instead or {}).get(question, about.get(key, about_all.get(question)))
            if key not in done and value is not None:
                new[key] = value
        done |= set(new)
        if not new:
            return result, seen, ws
        saved = ws.load_interview()
        saved["return_answers"] |= new
        ws.save_answers(profile=ws.load_profile(), interview=saved, expected_revision=None)


def day(text: str) -> date:
    return date.fromisoformat(text)
