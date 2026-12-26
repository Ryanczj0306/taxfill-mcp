"""The hand-worked couples of ``data/hand_cases_joint_choice/`` (jc01 to jc10 for 2025, jc21 and jc22 for 2026) in a workspace, as the
app puts them there. They were worked from the official texts before the calculator knew the choice of IRC 6013(g) and (h).

Every fact of a case becomes a part of the profile, an answer or an entered document. A fact this module does not know stops it.
A question that comes up and that the case does not mention is answered from ``QUIET``, once it is asked and only then."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from hand_cases import DATA, DAY, ORDINARY, TOLD, _a, _money

from taxfill_core.compute_return import FactsResult, facts_from_workspace
from taxfill_core.entered_documents import create_document
from taxfill_core.workspace import Workspace

FOLDER = DATA / "hand_cases_joint_choice"
_SUB = {"F-1": "student", "F-2": "dependent", "H-1B": "employment", "H-4": "dependent"}
QUIET = {**ORDINARY, "blind": False, "foreign_pay": 0, "foreign_pay_taxed": False, "other_foreign_income": False,
         "treaty_residence_abroad": False, "foreign_account_income": False, "foreign_accounts_over_10000": False,
         "has_itin_or_atin": True, "lived_with_you": True, "can_be_claimed": True, "lived_with_you_in_us": True, "unlisted_child": False,
         "first_year_choice": "do_not_make", "separated_from_spouse": False, "apart_last_six_months": False, "investment_tax_together": False,
         "investment_tax_together_before": False, "investment_tax_owed_before": False}
# Said in another place of the case, or already by the documents and the visas. None: whatever it says.
_ELSEWHERE = {
    "digital_assets": False, "green_card": False, "itemize": None, "spouse_itemizes_separately": False,
    "meets_substantial_presence_test_NEXT": None, "will_meet_substantial_presence_test_NEXT": None, "was_a_resident_in_BEFORE": None,
    "days_abroad_in_NEXT_before_the_test_is_met": 0, "investment_income": 0, "wants_eic": None, "foreign_tax_wanted_as": None,
    "pays_more_than_half_of_the_home": None, "medical_expenses": 0, "gifts_to_charity": 0, "cash_gifts_to_us_charity": 0,
    "lived_in_india_without_interruption_until": None, "letter_from_the_irs": False, "took_steps_for_green_card": False,
    "legally_separated_or_divorced": False, "revoked": False, "joint_return_wanted_for_YEAR": None, "other_income": "none",
    "income_from_abroad_of_either_spouse_in_YEAR": 0,
}


def ids() -> list[str]:
    return sorted(p.stem for p in FOLDER.glob("jc*.yaml"))


def load(id_: str) -> dict[str, Any]:
    return yaml.safe_load(next(FOLDER.glob(f"{id_}*.yaml")).read_text(encoding="utf-8"))


def rules() -> dict[str, Any]:
    return yaml.safe_load((FOLDER / "rules.yaml").read_text(encoding="utf-8"))


class Couple:
    def __init__(self, case: dict[str, Any]):
        facts = case["facts"]
        self.year = facts["tax_year"]
        self.me, self.wife, *self.children = facts["people"]
        self.who = {self.me["name"]: "taxpayer", self.wife["name"]: "spouse"}
        self.answers: dict[str, Any] = {"taxpayer.other_items": [], "taxpayer.earlier_joint_choice": "none"}
        self.amounts: dict[str, str] = {}
        self.paid: dict[str, str] = {}
        self.documents: list[tuple[str, str, str, dict[str, str]]] = []
        self.accounts = False
        for document in facts["documents"]:
            self._document(dict(document))
        for name, value in facts["answers"].items():
            for year, word in ((self.year, "YEAR"), (self.year + 1, "NEXT"), (self.year - 1, "BEFORE")):
                name = name.replace(str(year), word)
            self._answer(name, value)
        if self.amounts:
            self.answers["taxpayer.itemized_amounts"] = self.amounts

    def _document(self, d: dict[str, Any]) -> None:
        kind, name = d.pop("form"), d.pop("for")
        who = "joint" if name == "joint account" else self.who[name.split(" (")[0]]
        note, payer = d.pop("note", ""), d.pop("payer", f"Example Payer {len(self.documents) + 1}")
        if kind.startswith("pay slip"):
            self.answers[f"{who}.foreign_pay"] = d["wages_in_us_dollars"]
            self.answers[f"{who}.foreign_pay_taxed"] = bool(d["indian_tax_withheld_in_us_dollars"])
        elif kind == "1098":
            self.amounts |= {"mortgage_interest": _money(d["box_1"]), "real_estate_tax": _money(d["property_tax_paid_box_10"])}
        elif kind.startswith("statement of a bank"):  # entered like a Form 1099-INT, with the bank's name
            self.documents.append(("1099-INT", who, "Example Bank Abroad", {"1": _money(d["interest_in_us_dollars"])}))
            if before := re.search(r"(\d+) credited before", note):
                self.answers["taxpayer.nonresident_period_interest"] = int(before[1])
        else:
            assert kind in ("W-2", "1099-INT"), kind
            boxes = {key.removeprefix("box_"): _money(value) for key, value in d.items()}
            if "boxes 3 to 6 empty" in note:
                boxes |= dict.fromkeys("3456", "0.00")
            self.documents.append((kind, who, payer, boxes))

    def _answer(self, name: str, value: Any) -> None:
        if name in _ELSEWHERE:
            assert _ELSEWHERE[name] in (None, value), (name, value)
        elif name == "joint_return_choice_wanted":
            self.answers |= {f"{p}.joint_choice": "choose" if value else "do_not_choose" for p in self.who.values()}
        elif name == "earlier_choice_6013g_or_6013h_by_either_spouse":
            self.answers["taxpayer.earlier_joint_choice"] = "g_in_force" if value else "none"
        elif name == "first_year_choice_wanted":
            self.answers |= {f"{self.who[p]}.first_year_choice": "make" if said else "do_not_make" for p, said in value.items()}
        elif name == "can_be_claimed_as_dependent":
            self.answers |= {f"{p}.claimed_as_dependent": value for p in self.who.values()}
        elif name == "main_home_in_us_more_than_half_of_YEAR":  # of both
            self.answers |= {"taxpayer.main_home_in_us": True, "spouse.main_home_in_us": value}
        elif name == "citizen_or_work_authorized_when_filing":
            self.answers |= {f"{self.who[p]}.citizen_or_work_authorized": said for p, said in value.items()}
        elif name == "foreign_accounts":
            self.accounts = bool(value)
            self.answers["taxpayer.foreign_accounts_over_10000"] = False  # 6,100 to 8,400 in the cases
        elif name == "foreign_trust":
            self.answers["taxpayer.foreign_trust"] = value
        elif name == "mortgage_used_to_buy_home":
            self.answers["taxpayer.mortgage_fully_deductible"] = value
        elif name == "joint_election_for_net_investment_income_tax_wanted":
            self.answers["taxpayer.investment_tax_together"] = value
        elif name == "claims_china_article_20c":
            self.answers["taxpayer.treaty_exemption"] = "claim" if value else "do_not_claim"
        elif name == "pay_earned_while_student_YEAR":
            self.answers["taxpayer.wages_while_student"] = value
        elif name == "estimated_tax_paid":
            if value:
                self.paid["estimated_payments"] = "paid"
                self.answers["taxpayer.estimated_tax_paid"] = value
        elif name == "paid_with_form_4868":
            self.paid["extension"] = "paid with Form 4868"
            self.answers["taxpayer.extension_paid"] = value
        else:
            raise AssertionError(f"no place for the answer {name}")

    def _visas(self, person: dict[str, Any]) -> dict[str, Any]:
        periods = []
        for text in person["visa_timeline"]:
            status, start, end = re.match(r"(\S+) from ([0-9-]{10})(?: through ([0-9-]{10}))?", text).groups()
            periods.append({"status": status, "sub_status": _SUB[status], "start": start, "end": end, "provenance": TOLD})
        return {"first_us_entry": _a(periods[0]["start"]), "visa_timeline": periods}

    def files(self) -> tuple[dict[str, Any], dict[str, Any]]:
        itins = {"taxpayer": False, "spouse": self.wife["ssn"].startswith("none")}
        profile = {
            "identity": {"name": _a(self.me["name"]), "dob": _a(self.me["born"]), "us_person": _a(False),
                         "citizenship_country": _a(self.me["citizen_and_resident_of"].split(" (")[0])},
            "immigration": self._visas(self.me),
            "household": {
                "marital_status": _a("married"), "filing_status": _a("married_filing_jointly"),
                "spouse": {"name": _a(self.wife["name"]), "dob": _a(self.wife["born"]), "us_person": _a(False),
                           "immigration": self._visas(self.wife), **({"tax_id": _a("999-88-0002")} if itins["spouse"] else {})},
                "dependents": [{"name": c["name"], "relationship": "child", "dob": c["born"], "has_ssn": True, "provenance": TOLD,
                                "is_us_citizen_national_or_resident": True, "only_resident_of_canada_or_mexico": False}
                               for c in self.children]},
            "income_documents": [
                {"kind": name, "status": "missing" if name.startswith("foreign") and self.accounts else "not_applicable", "provenance": TOLD}
                for name in ("1095-A", "foreign account statement", "dependent care statement")],
            "deductions_and_payments": {str(self.year): {
                "itemizable_items": _a("entered as amounts" if self.amounts else "none"),
                **{k: _a(self.paid.get(k, "none")) for k in ("estimated_payments", "extension", "prior_year_overpayment_applied")}}},
        }
        interview = {
            "us_status": {"taxpayer": "neither", "spouse": "neither"}, "no_dependents": not self.children, "unknown": [],
            "return_answers": self.answers,
            "presence": {p: {"trips": [], "no_trips": True, "day_counts": {}} for p in self.who.values()}}
        return profile, interview


def workspace(case: dict[str, Any], root: Path, **answers: Any) -> Workspace:
    couple = Couple(case)
    couple.answers |= {key.replace("__", "."): value for key, value in answers.items()}
    profile, interview = couple.files()
    ws = Workspace.open(root, couple.year)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    for kind, owner, payer, boxes in couple.documents:
        create_document(ws, kind=kind, owner=owner, payer=payer, boxes=boxes)
    return ws


def quietly(ws: Workspace, look: Any, said: dict[str, Any] | None = None) -> tuple[Any, set[str]]:
    """What ``look`` gives once every question it reports has an answer, and the keys that were asked. ``look`` returns the result
    and its problems."""
    said, asked = {**QUIET, **(said or {})}, set()
    while True:
        result, problems = look(ws)
        new = {(p.params["person"], p.params["question"]) for p in problems if p.code == "question_open"}
        new = {f"{p}.{q}": said.get(f"{p}.{q}", said.get(q)) for p, q in new if said.get(f"{p}.{q}", said.get(q)) is not None}
        new = {key: value for key, value in new.items() if key not in asked}
        if not new:
            return result, asked
        asked |= set(new)
        saved = ws.load_interview()
        saved["return_answers"] |= new
        ws.save_answers(profile=ws.load_profile(), interview=saved, expected_revision=None)


def settle(case: dict[str, Any], root: Path, said: dict[str, Any] | None = None, today: date | None = None, **answers: Any,
           ) -> tuple[FactsResult, set[str], Workspace]:
    ws = workspace(case, root, **answers)
    day = today or DAY[ws.year]

    def look(ws: Workspace) -> tuple[FactsResult, list[Any]]:
        result = facts_from_workspace(ws, today=day)
        return result, result.problems

    result, asked = quietly(ws, look, said)
    return result, asked, ws
