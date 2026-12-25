"""The hand-worked returns of ``data/hand_cases/``, put into a workspace the way the app does it.

They were worked from the official 2025 forms and instructions by someone who had not seen the calculator (ADR-0003);
rt01 to rt04, about residents with a treaty, and nw14 to nw18 and rc20, about box 14 of Form W-2, by the one who wrote or
reviewed that part, from the texts they quote (their ``doubts`` say what a second person has confirmed).
Their facts are in plain words. This module turns each fact into the profile, the questionnaire's answers and entered
documents, and stops on a word it does not know, so that no fact is left out unseen. What the calculator asks and the
case does not mention is answered from ``ORDINARY`` once it is asked, and only then."""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from taxfill_core.compute_return import FactsResult, facts_from_workspace
from taxfill_core.entered_documents import create_document
from taxfill_core.workspace import Workspace

CASES = Path(__file__).parent / "data" / "hand_cases"
TODAY = date(2026, 12, 22)
TOLD = {"kind": "user_stated"}
STATUS = {None: None, "single": "single", "married filing jointly": "married_filing_jointly",
          "married filing separately": "married_filing_separately", "head of household": "head_of_household",
          "qualifying surviving spouse": "qualifying_surviving_spouse"}

# Told in the case and with no place of its own: said by another fact, or true of every return here.
_SAID_ELSEWHERE = {
    "digital_assets": False, "took_steps_for_green_card": False, "other_income": "none",
    "estimated_tax_paid": 0, "wants_eic": True, "investment_income": 0, "medical_expenses": 0, "social_security_benefits": 0,
    "remarried": False, "paid_over_half_of_home_costs": True, "present_mainly_for_study": True,
    "present_solely_for_study": True, "legally_obliged_to_pay_loan": True, "us_company_shares": True,
    "royalty_from_a_trade_or_business": False, "lived_apart_with_child": False,
    "car_new_personal_use_final_assembly_us_loan_after_2024": True, "itemize": None, "rental_income": None,
    "closer_connection_to_brazil_after_leaving": True, "tax_home_abroad_after_leaving": True, "resident_in_2026": False,
    "foreign_income_jan_to_jun": 0, "income_after_arrival_from_abroad": 0, "meets_substantial_presence_test_2026": True,
    # Pay for work abroad before the residency starting date: no U.S. income (Pub. 519 (2025) ch. 6).
    "foreign_wages_jan_to_apr_for_work_abroad": 20000, "foreign_wages_jan_to_sep_for_work_abroad": 45000,
    "foreign_wages_before_arrival_for_work_abroad": None,
    "dividend_holding_period_met": True, "paid_more_than_half_of_own_support": False, "lives_in_new_york_city": False,
    "student_pay_is_in_w2_box_1": True, "student_pay_note": None,
    "date_of_arrival": None,  # the start of the visa_timeline
    "state_taxes_exempt_pay": None,  # box 16 of the Form W-2 shows it
}
# What an ordinary person answers to a question the case does not touch.
ORDINARY = {
    "eic_child_of_another": False, "eic_disallowed_before": False, "ssn_valid_for_work": True, "worked_outside_us": False,
    "community_property_state": False, "spouse_no_income_not_filing": False, "credits_disallowed_before": False,
    "interest_adjustments": False, "dividend_adjustments": False, "sales_adjustments": False, "foreign_trust": False,
    "married_at_year_end": False, "charity_not_cash": 0, "child_care": False, "claimed_as_dependent": False,
    "interest_from_bank_deposits": True, "main_home_in_us": True, "spouse_itemizes": False, "treaty_exemption": "do_not_claim",
    "first_year_choice_last_year": False, "earned_over_half_support": True, "full_time_student": False,
    "foreign_tax_credit": "claim", "foreign_tax_creditable": True, "claimed_on_another_return": True,
    "claimant_has_to_file": True, "nonresident_period_wages": 0, "nonresident_period_withholding": 0, "nonresident_period_state_tax": 0,
}
_PERSON = {"name", "born", "status", "ssn", "blind", "citizen_and_resident_of", "visa_timeline", "days_in_us", "relationship",
           "income", "full_time_student", "location", "us_income", "exempt_days_2025", "days_counted_2025",
           "days_counted_2024", "days_counted_2023"}


def load(id_: str) -> dict[str, Any]:
    return yaml.safe_load((CASES / f"{id_}.yaml").read_text(encoding="utf-8"))


def ids() -> list[str]:
    return sorted(p.stem for p in CASES.glob("*.yaml"))


def _a(value: Any) -> dict[str, Any]:
    return {"value": value, "provenance": TOLD}


def _money(value: Any) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


class _Case:
    def __init__(self, case: dict[str, Any]):
        self.facts, self.nonresident = case["facts"], case["scope"].startswith("nonresident")
        self.status = STATUS[self.facts["filing_status"]]
        self.people = self.facts["people"]
        for person in self.people:
            assert set(person) <= _PERSON, set(person) - _PERSON
        self.me = self.people[0]
        self.children = [p for p in self.people[1:] if "relationship" in p]
        self.spouse = next((p for p in self.people[1:] if "relationship" not in p), None)
        self.told = dict(self.facts["answers"])
        self.items: list[str] = []
        self.periods: dict[str, list[tuple[bool, Any]]] = {}
        self.student_payer: str | None = None
        self.payers: list[str | None] = []
        self.same_paper: str | None = None
        self.green_card: str | None = None  # since when
        self.half_time: bool | None = None
        self.dollars: dict[str, str] = {}
        self.unknown: list[str] = []
        self.answers: dict[str, Any] = {}
        self.rows: list[dict[str, Any]] = []
        self.documents: list[tuple[str, str, dict[str, Any]]] = []
        for document in self.facts["documents"]:
            self._document(dict(document))

    # ── documents ────────────────────────────────────────────────────────────
    def _owner(self, name: str | None) -> str:
        if name in (None, self.me["name"]):
            return "taxpayer"
        if name == "joint":
            return "joint"
        assert self.spouse is not None and name == self.spouse["name"], name
        return "spouse"

    def _document(self, d: dict[str, Any]) -> None:
        kind, owner = d.pop("form"), self._owner(d.pop("for", None))
        payer, period = d.pop("payer", None), d.pop("period", None)
        d.pop("account", None)
        # The part of a dual-status year the income was received in: "all credited after May 1", or its own ``period``.
        if period or re.search(r"credited (after|October)", payer or ""):
            before = "nonresident part" in (period or "")
            assert before or not period or "in the resident part" in period, period
            self.periods.setdefault(kind, []).append((before, d.get("box_1", d.get("box_1a"))))
        if kind == "1098":  # not a document of the app: its figures are answers
            assert set(d) == {"box_1", "box_2", "box_3", "property_tax_paid_box_10"} and d["box_2"] <= 750000
            self.dollars |= {"mortgage_interest": _money(d["box_1"]), "real_estate_tax": _money(d["property_tax_paid_box_10"])}
            return
        if kind == "1099-LTC":
            self.rows.append({"kind": kind, "status": "have", "file": "documents/ltc.pdf", "provenance": TOLD})
            return
        if "sales" in d:
            for sale in d.pop("sales"):
                assert sale["box_1d"] - sale["box_1e"] == sale.pop("gain")
                self._document({"form": kind, "for": self.me["name"], **d, **sale})
            return
        boxes: dict[str, Any] = {}
        if kind == "1042-S":
            d.pop("paid_on", None)
            boxes["1"], boxes["3a"] = str(d.pop("box_1_income_code")), "04" if d.pop("exemption", None) else "00"
            if "box_3b" in d:
                boxes["3b"] = d.pop("box_3b")
        if kind == "1099-B":
            term = d.pop("term", None)
            boxes |= {f"2_{term}_term": True} if term else {}
            if d.pop("basis_reported_to_irs", False):
                boxes["12"] = True
            if self.nonresident:  # Schedule NEC line 16, column (c); the case says 2025
                boxes["1c"] = "05/06/2025"
            if "box_1g" in d:  # a row of Form 8949 prints these
                boxes |= {"1a": "50 sh Example Co", "1b": "02/03/2025", "1c": "05/06/2025"}
        if kind == "1098-T" and "box_8" in d:  # at least half-time: the app has a question for it, not a box
            self.half_time = d.pop("box_8")
        if "box_14" in d:
            boxes["14a"] = d.pop("box_14")
        for name, value in d.items():
            key = re.fullmatch(r"(?:box|line)_([0-9]+[a-z]?)", name)[1]
            boxes["15_state" if key == "15" else key] = value if isinstance(value, (str, bool)) else _money(value)
        self.payers.append(payer)
        self.documents.append(("K-1" if kind.startswith("Schedule K-1") else kind, owner, boxes))

    # ── answers ──────────────────────────────────────────────────────────────
    def _answers(self) -> None:
        both = ["taxpayer", *(["spouse"] if self.status == "married_filing_jointly" else [])]
        out: dict[str, Any] = {"taxpayer.blind": self.me["blind"]}
        if self.spouse is not None and "blind" in self.spouse:
            out["spouse.blind"] = self.spouse["blind"]
        if "full_time_student" in self.me:
            out["taxpayer.full_time_student"] = self.me["full_time_student"]
        self.marker = False
        for name, value in self.told.items():
            if name in _SAID_ELSEWHERE:
                assert _SAID_ELSEWHERE[name] in (None, value), (name, value)
            elif name == "green_card":
                self.green_card = value or None
            elif name == "tuition_paid_beyond_the_scholarship":
                out["taxpayer.education_expenses"] = value
            elif name == "all_w2_wages_earned_after_residency_start":
                assert value is True
                out |= {f"taxpayer.nonresident_period_{q}": 0 for q in ("wages", "withholding", "state_tax")}
            elif name == "wants_foreign_tax_credit_without_form_1116":
                out["taxpayer.foreign_tax_credit"] = "claim" if value else "do_not_claim"
            elif name in ("obligated_to_pay_dividends_to_someone_else", "files_form_4563_or_excludes_puerto_rico_income"):
                assert value is False  # part of the two questions below
            elif name in ("foreign_tax_legally_owed_and_no_refund_or_treaty_reduction_due",
                          "countries_recognized_and_not_supporting_terrorism"):
                assert value is True
                out["taxpayer.foreign_tax_creditable"] = True
            elif name == "claimed_on_someone_elses_2025_return":
                out |= {f"{p}.claimed_on_another_return": value for p in both}
            elif name == "identical_1099_int_pair":
                self.same_paper = {"same document": "same", "these are two different documents": "different"}[value]
            elif name == "student_pay_is_all_from":
                self.student_payer = value.removesuffix(" W-2")
            elif name == "can_be_claimed_as_dependent":
                if value == "not sure":
                    self.unknown.append("taxpayer.claimed_as_dependent")
                else:
                    out |= {f"{p}.claimed_as_dependent": value for p in both}
            elif name == "main_home_in_us_more_than_half_of_2025":
                out |= {f"{p}.main_home_in_us": value for p in both}
            elif name == "foreign_accounts":
                assert value is False  # its row is written in _profile
            elif name == "qualifying_child_of_another_person":
                out["taxpayer.eic_child_of_another"] = value
            elif name == "prior_eic_disallowance":
                out["taxpayer.eic_disallowed_before"] = value
            elif name == "spouse_itemizes_separately":
                if self.status == "married_filing_separately":
                    out["taxpayer.spouse_itemizes"] = value
            elif name == "cash_gifts_to_us_charity_with_receipts":
                self.dollars["charity"] = _money(value)
                out["taxpayer.charity_not_cash"] = 0
            elif name == "mortgage_used_to_buy_home":
                out["taxpayer.mortgage_fully_deductible"] = value
            elif name == "car_loan_interest_paid":
                self.items.append("car_loan_interest")
                out["taxpayer.car_loan_interest"] = value
            elif name in ("all_foreign_income_passive_and_on_payee_statements",
                          "all_foreign_income_is_interest_and_dividends_on_payee_statements"):
                out["taxpayer.foreign_income_all_on_us_forms"] = value
            elif name == "held_shares_at_least_16_days":
                out["taxpayer.foreign_shares_held_16_days"] = value
            elif name in ("pay_earned_while_f1_2025", "student_pay_2025"):
                if value == "not sure":
                    self.unknown.append("taxpayer.wages_while_student")
                out["taxpayer.wages_while_student"] = value
            elif name == "tax_home_in_us":
                out["taxpayer.tax_home_in_us"] = value
            elif name == "dividends_all_from_us_corporations":
                out["taxpayer.dividends_from_us_companies"] = value
            elif name == "first_year_choice_wanted":
                out["taxpayer.first_year_choice"] = "make" if value else "do_not_make"
            elif name.startswith("resident_of_") or name in ("claims_china_article_20c", "claims_korea_article_21"):
                # The figures of these cases are with the treaty, so the person claims what it gives.
                out |= {f"taxpayer.{q}": "claim" for q in (
                    "treaty_exemption", "treaty_standard_deduction", "treaty_investment_rates") if q in _reach(self)}
            elif name not in ("married_on", "spouse_died"):  # in _profile
                raise AssertionError(f"no place for the answer {name}")
        if self.half_time is not None:
            out["taxpayer.half_time_toward_degree"] = self.half_time
        for kind, amounts in self.periods.items():
            if kind in ("1099-INT", "1099-DIV"):
                name = "interest" if kind == "1099-INT" else "dividends"
                out[f"taxpayer.nonresident_period_{name}"] = sum(amount for before, amount in amounts if before)
        for _, _, boxes in self.documents:
            overtime = re.fullmatch(r"FLSA overtime premium ([0-9,]+)", boxes.get("14a", ""))
            if overtime:
                self.items.append("overtime_pay")
                out["taxpayer.qualified_overtime"] = overtime[1].replace(",", "")
        for i, child in enumerate(self.children, 1):
            words = child["relationship"]
            assert "dependent" in words and "12 months" in words and "U.S. citizen" in words and "SSN valid" in words
            out |= {f"dependent_{i}.{q}": True for q in ("can_be_claimed", "lived_with_you", "lived_with_you_in_us")}
        if self.status == "married_filing_jointly":
            out["spouse.resident_all_year"] = True
        if self.dollars:
            out["taxpayer.itemized_amounts"] = self.dollars
        out["taxpayer.other_items"] = self.items
        self.answers = {k: v for k, v in out.items() if k not in self.unknown}

    # ── the two files ────────────────────────────────────────────────────────
    def _profile(self) -> tuple[dict[str, Any], dict[str, Any]]:
        self._answers()
        citizen = self.me.get("status", "").startswith("U.S. citizen")
        marital = "unmarried"
        household: dict[str, Any] = {}
        if self.status and self.status.startswith("married") or "married_on" in self.told:
            marital = "married"
        elif "spouse_died" in self.told:
            marital = "widowed"
            household |= {"spouse_death_year": _a(date.fromisoformat(self.told["spouse_died"]).year),
                          "maintained_home_for_dependent_child": _a(True)}
        household |= {"marital_status": _a(marital)}
        if marital == "unmarried":
            household["hoh_qualifying_person"] = _a(self.status == "head_of_household")
        if marital == "married" and self.status:
            household["filing_status"] = _a(self.status)
        if self.spouse is not None and "born" in self.spouse:
            household["spouse"] = {"dob": _a(self.spouse["born"])}
        if self.children:
            household["dependents"] = [
                {"name": c["name"], "relationship": "child", "dob": c["born"], "has_ssn": True,
                 "is_us_citizen_national_or_resident": True, "provenance": TOLD} for c in self.children]
        kinds = {kind for kind, _, _ in self.documents}
        rows = [{"kind": name, "status": "not_applicable", "provenance": TOLD}
                for name in ("1095-A", "foreign account statement", "dependent care statement") if name not in kinds]
        profile = {
            "identity": {"dob": _a(self.me["born"]), "us_person": _a(citizen)}, "household": household,
            "income_documents": rows + self.rows,
            "deductions_and_payments": {"2025": {
                "itemizable_items": _a("entered as amounts" if self.dollars else "none"),
                **{k: _a("none") for k in ("estimated_payments", "extension", "prior_year_overpayment_applied")}}},
        }
        interview: dict[str, Any] = {
            "us_status": {"taxpayer": "citizen" if citizen else "neither"}, "no_dependents": not self.children,
            "unknown": self.unknown, "return_answers": self.answers}
        if not citizen:
            self._stay(profile, interview)
        if self.green_card:
            profile["identity"] |= {"us_person": _a(True), "lpr_start": _a(self.green_card)}
            interview["us_status"] = {"taxpayer": "green_card"}
        return profile, interview

    def _stay(self, profile: dict[str, Any], interview: dict[str, Any]) -> None:
        country = self.me.get("citizen_and_resident_of") or re.search(r"citizen of (\w+)", self.me["status"])[1]
        profile["identity"]["citizenship_country"] = _a(country)
        days = self.me["days_in_us"]
        periods, left = [], None
        for text in self.me.get("visa_timeline") or ["H-1B from 2022-01-10 on"]:
            if "unknown date" in text:  # rf02: neither the first entry nor the days are known
                interview["unknown"] = [*self.unknown, "taxpayer.first_entry", "taxpayer.visa_periods", "taxpayer.presence"]
                continue
            found = re.match(r"(\S+) from ([0-9-]{10})(?: (?:through|to) ([0-9-]{10}))?", text)
            end = None if found[3] == "2025-12-31" else found[3]
            periods.append({"status": found[1], "sub_status": "student" if found[1] == "F-1" else "employment",
                            "start": found[2], "end": end, "provenance": TOLD})
            left = found[3] if "left the U.S." in text else None
        profile["immigration"] = {"visa_timeline": periods}
        if days["2025"] == "unknown":
            return
        first = periods[0]["start"]
        profile["immigration"]["first_us_entry"] = _a(first)
        here = (date(2025, 12, 31) - max(date.fromisoformat(first), date(2025, 1, 1))).days + 1
        trips = [{"left": left, "returned": None}] if left else []
        if not left and days["2025"] < here:  # one trip abroad of the days that are missing
            out = date(2025, 6, 1)
            trips = [{"left": out.isoformat(), "returned": (out + timedelta(days=here - days["2025"] + 1)).isoformat()}]
        interview["presence"] = {"taxpayer": {"trips": trips, "no_trips": not trips, "day_counts": {}}}


def _reach(case: _Case) -> set[str]:
    """The benefits the treaty has for these documents: a claim of another one is refused."""
    country, kinds = case.me["citizen_and_resident_of"], {(k, b.get("1")) for k, _, b in case.documents}
    wages = any(k == "W-2" for k, _ in kinds)
    out = {"treaty_standard_deduction"} if country == "India" and wages else set()
    if country == "South Korea":
        out |= {"treaty_exemption"}
    if country == "China":
        out |= {"treaty_exemption"} if wages else {"treaty_investment_rates"}
    return out


def _about_documents(read: _Case, ids: list[str]) -> dict[str, Any]:
    """Answers about a document, which has its id only once it is entered."""
    out: dict[str, Any] = {}
    if read.same_paper:
        pair = sorted(id_ for id_, payer in zip(ids, read.payers) if (payer or "").startswith("same "))
        assert len(pair) == 2
        out["+".join(pair) + ".same_document"] = read.same_paper
    if read.student_payer:
        assert read.student_payer in read.payers
        out |= {f"{id_}.student_wages_on_w2": read.told["student_pay_2025"] if payer == read.student_payer else 0
                for id_, payer in zip(ids, read.payers)}
    return out


def settle(case: dict[str, Any], root: Path) -> tuple[FactsResult, set[str], Workspace]:
    """The case as the calculator sees it, the questions answered from ORDINARY, and the workspace."""
    read = _Case(case)
    profile, interview = read._profile()
    ws = Workspace.open(root, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    entered = []
    for i, ((kind, owner, boxes), payer) in enumerate(zip(read.documents, read.payers), 1):
        name = "Example Bank" if (payer or "").startswith("same ") else f"Example Payer {i}"
        entered.append(create_document(ws, kind=kind, owner=owner, payer=name, boxes=boxes).id)
    about = _about_documents(read, entered)
    if about:
        interview = ws.load_interview()
        interview["return_answers"] |= about
        ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
    added: set[str] = set()
    while True:
        result = facts_from_workspace(ws, today=TODAY)
        asked = {(p.params["person"], p.params["question"]) for p in result.problems if p.code == "question_open"}
        new = {f"{p}.{q}": ORDINARY[q] for p, q in asked if q in ORDINARY and f"{p}.{q}" not in added}
        if not new:
            return result, added, ws
        added |= set(new)
        saved = ws.load_interview()
        saved["return_answers"] |= new
        ws.save_answers(profile=ws.load_profile(), interview=saved, expected_revision=None)
