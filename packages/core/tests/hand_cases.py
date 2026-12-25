"""The hand-worked returns of ``data/hand_cases/`` (2025) and the whole returns of ``data/hand_cases_2026/`` (e01 to e32, and r01
to r25 about the refunded credits), put into a workspace the way the app does it, and the comparison with what the
calculator gives.

They were worked from the official forms and instructions of their year by someone who had not seen the calculator
(ADR-0003); rt01 to rt04, about residents with a treaty, and nw14 to nw18 and rc20, about box 14 of Form W-2, by the one
who wrote or reviewed that part, from the texts they quote (their ``doubts`` say what a second person has confirmed).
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

from taxfill_core import calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d
from taxfill_core.compute import engine
from taxfill_core.compute.lines import form_of
from taxfill_core.compute_return import FactsResult, facts_from_workspace
from taxfill_core.entered_documents import create_document
from taxfill_core.line_boxes import federal_pack
from taxfill_core.workspace import Workspace

DATA = Path(__file__).parent / "data"
FILES = {2025: ("hand_cases", "*.yaml"), 2026: ("hand_cases_2026", "e*.yaml")}
TODAY = date(2026, 12, 22)  # for a 2025 return
DAY = {2025: TODAY, 2026: date(2027, 2, 1)}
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
    "paid_more_than_half_of_the_home": True, "wants_federal_public_benefit": True, "state_income_tax": "not given",
    "status_when_filing": None, "entered_or_left_the_us_in_YEAR": None, "in_the_us_on_YEAR_01_01": None,  # in ``people``
    "earlier_f_j_m_q_visits": "none", "home_in_another_country": False, "wages_with_withholding_in_YEAR": True,
    "claims_student_exception_after_5_calendar_years": False,
    # Items of Schedule OI that the return leaves open and names in a note.
    "filed_us_tax_return_before": False, "form_8233_given_to_employer": False, "treaty_months_claimed_in_prior_years": 0,
    "taxed_by_china_on_this_pay": False,
}
# The case's question about the four years of the American opportunity credit, and the app's.
_FIRST_FOUR_YEARS = {"american_opportunity_credit_claimed_before": "aotc_claimed_four_years",
                     "finished_first_four_years_before_YEAR": "finished_four_years", "felony_drug_conviction": "drug_felony"}
# What an ordinary person answers to a question the case does not touch.
ORDINARY = {
    "eic_child_of_another": False, "eic_disallowed_before": False, "ssn_valid_for_work": True, "worked_outside_us": False,
    "community_property_state": False, "spouse_no_income_not_filing": False, "credits_disallowed_before": False,
    "interest_adjustments": False, "dividend_adjustments": False, "sales_adjustments": False, "sold_employer_stock": False, "foreign_trust": False,
    "married_at_year_end": False, "charity_not_cash": 0, "charity_not_public": 0, "mortgage_insurance_premiums": 0,
    "child_care": False, "care_paid_to_family": 0, "eic_other_has_to_file": True, "claimed_as_dependent": False, "education_books": 0, "eligible_school": True,
    "interest_from_bank_deposits": True, "main_home_in_us": True, "spouse_itemizes": False, "treaty_exemption": "do_not_claim",
    "first_year_choice_last_year": False, "earned_over_half_support": True, "full_time_student": False,
    "foreign_tax_credit": "claim", "foreign_tax_creditable": True, "claimed_on_another_return": True,
    "paid_home_cost": True, "lived_all_year": True, "joint_return_was_open": True, "supports_self": False, "joint_return": False,
    "claimant_has_to_file": True, "nonresident_period_wages": 0, "nonresident_period_withholding": 0, "nonresident_period_state_tax": 0,
}
_PERSON = re.compile(r"name|born|status|ssn|blind|citizen_and_resident_of|visa_timeline|days_in_us|relationship|income|"
                     r"full_time_student|location|us_income|exempt_days_\d{4}|days_counted_\d{4}")
# Paper that is no document of the app: its amount is an answer about itemized deductions.
_PAPER = {"real estate tax bill, main home": "real_estate_tax", "receipts for gifts of money to": "charity"}
_PAY_STUB = {"gross": "gross", "federal_income_tax": "federal_withholding", "pretax_401k": "pretax_401k",
             "section_125_premiums": "section_125"}
_HOW_OFTEN = {"semimonthly": "semimonthly", "every two weeks": "biweekly"}


def read_the_law_once(monkeypatch: Any) -> None:
    """``engine.law`` keeps the knowledge of a year; the modules below the calculator read it anew at each call."""
    def law(*args: Any, **_: Any) -> Any:
        return engine.law(next(a for a in args if isinstance(a, int)))

    for module in (calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, law)


def load(id_: str) -> dict[str, Any]:
    path = next(p for folder, _ in FILES.values() if (p := DATA / folder / f"{id_}.yaml").exists())
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def ids(year: int = 2025) -> list[str]:
    folder, names = FILES[year]
    return sorted(p.stem for p in (DATA / folder).glob(names))


def _a(value: Any) -> dict[str, Any]:
    return {"value": value, "provenance": TOLD}


def _money(value: Any) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


def _period(status: str, start: str, end: str | None = None) -> dict[str, Any]:
    return {"status": status, "sub_status": "student" if status == "F-1" else "employment", "start": start, "end": end,
            "provenance": TOLD}


class _Case:
    def __init__(self, case: dict[str, Any]):
        self.facts, self.nonresident = case["facts"], case["scope"].startswith("nonresident")
        self.year = self.facts["tax_year"]
        self.status = STATUS[self.facts["filing_status"]]
        self.people = self.facts["people"]
        for person in self.people:
            assert all(_PERSON.fullmatch(key) for key in person), set(person)
        self.me = self.people[0]
        self.children = [p for p in self.people[1:] if "relationship" in p]
        self.spouse = next((p for p in self.people[1:] if "relationship" not in p), None)
        self.told = {name.replace(str(self.year), "YEAR"): value for name, value in self.facts["answers"].items()}
        self.items: list[str] = []
        self.periods: dict[str, list[tuple[bool, Any]]] = {}
        self.student_payer: str | None = None
        self.payers: list[str | None] = []
        self.same_paper: str | None = None
        card = re.search(r"green card since (\d{4})$", self.me.get("status", ""))
        self.green_card: str | None = f"{card[1]}-07-01" if card else None  # since when
        self.half_time: bool | None = None
        self.student = "taxpayer"
        self.tuition: int | None = None
        self.dollars: dict[str, str] = {}
        self.shown: dict[str, Any] = {}  # answers that a paper gives
        self.unknown: list[str] = []
        self.answers: dict[str, Any] = {}
        self.rows: list[dict[str, Any]] = []
        self.documents: list[tuple[str, str, dict[str, Any]]] = []
        self.pay_stubs: list[dict[str, Any]] = []
        for document in self.facts.get("documents") or ():
            self._document(dict(document))

    # ── documents ────────────────────────────────────────────────────────────
    def _owner(self, name: str | None) -> str:
        if name in (None, self.me["name"]):
            return "taxpayer"
        if name in ("joint", " and ".join(p["name"] for p in (self.me, self.spouse) if p)):
            return "joint"
        assert self.spouse is not None and name == self.spouse["name"], name
        return "spouse"

    def _document(self, d: dict[str, Any]) -> None:
        kind, name = d.pop("form"), d.pop("for", None)
        child = next((f"dependent_{i}" for i, c in enumerate(self.children, 1) if c["name"] == name), None)
        owner = "taxpayer" if child else self._owner(name)  # the one who pays for the child enters the paper
        payer, period = d.pop("payer", None), d.pop("period", None)
        d.pop("account", None)
        if "used only to buy the main home" in d.pop("note", ""):
            self.shown["taxpayer.mortgage_fully_deductible"] = True
        if "(invented)" in (employer := d.pop("employer", "")):  # a name the return prints
            payer = employer.partition(" (")[0]
        if amount := next((name for words, name in _PAPER.items() if kind.startswith(words)), None):
            self.dollars[amount] = _money(d.pop("amount"))
            if amount == "charity":  # "gifts of money"
                self.shown["taxpayer.charity_not_cash"] = 0
            assert not d
            return
        # The part of a dual-status year the income was received in: "all credited after May 1", or its own ``period``.
        if period or re.search(r"credited (after|October)", payer or ""):
            before = "nonresident part" in (period or "")
            assert before or not period or "in the resident part" in period, period
            self.periods.setdefault(kind, []).append((before, d.get("box_1", d.get("box_1a"))))
        if kind == "1098":  # not a document of the app: its figures are answers
            assert set(d) <= {"box_1", "box_2", "box_3", "property_tax_paid_box_10"} and d["box_2"] <= 750000
            self.dollars["mortgage_interest"] = _money(d["box_1"])
            if "property_tax_paid_box_10" in d:
                self.dollars["real_estate_tax"] = _money(d["property_tax_paid_box_10"])
            return
        if kind == "pay stub":
            self._pay_stub(owner, d)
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
        if kind == "1098-T":
            self.student = child or owner
            if (half_time := d.pop("box_8", d.pop("box_8_at_least_half_time", None))) is not None:
                self.half_time = half_time  # the app has a question for it, not a box
            if d.pop("paid_on", None) or d.pop("paid_by", None):  # all of box 1, by the filer
                self.tuition = d["box_1"] - d["box_5"]
        if "box_14" in d:
            boxes["14a"] = d.pop("box_14")
        for key, row in zip("abcd", d.pop("box_12", ())):
            boxes[f"12{key}"] = f"{row['code']} {_money(row['amount'])}"
        for name, value in d.items():
            key = re.fullmatch(r"(?:box|line)_([0-9]+[a-z]?)", name)[1]
            boxes["15_state" if key == "15" else key] = value if isinstance(value, (str, bool)) else _money(value)
        self.payers.append(payer)
        self.documents.append(("K-1" if kind.startswith("Schedule K-1") else kind, owner, boxes))

    def _pay_stub(self, owner: str, d: dict[str, Any]) -> None:
        """What a pay stub shows. How often it comes and until when the job lasts are the answers of ``pay_stubs``."""
        boxes = {"pay_date": d.pop("pay_date"), **{
            f"{_PAY_STUB[k]}_{when}": _money(a) for name, when in (("this_period", "current"), ("year_to_date", "ytd"))
            for k, a in d.pop(name).items()}}
        self.pay_stubs.append({"pay_frequency": _HOW_OFTEN[d.pop("pay_frequency").partition(",")[0]],
                               "job_goes_on": d.pop("same_employer_all_year")})
        assert not d
        self.payers.append(None)
        self.documents.append(("paystub", owner, boxes))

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
            elif name == "claimed_on_someone_elses_YEAR_return":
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
            elif name == "main_home_in_us_more_than_half_of_YEAR":
                out |= {f"{p}.main_home_in_us": value for p in both}
            elif name == "citizen_or_work_authorized_when_filing":
                out |= {f"{p}.citizen_or_work_authorized": value for p in both}
            elif name == "foreign_accounts":
                assert value is False  # its row is written in _profile
            elif name in ("qualifying_child_of_another_person", "can_be_a_qualifying_child_of_someone_else"):
                out["taxpayer.eic_child_of_another"] = value
            elif name == "prior_eic_disallowance":
                out["taxpayer.eic_disallowed_before"] = value
            elif name in _FIRST_FOUR_YEARS:
                out[f"{self.student}.{_FIRST_FOUR_YEARS[name]}"] = value
            elif name == "lived_with_spouse_all_year":
                out["taxpayer.separated_from_spouse"] = not value
            elif name == "spouse_itemizes_separately":
                if self.status == "married_filing_separately":
                    out["taxpayer.spouse_itemizes"] = value
            elif name == "cash_gifts_to_us_charity_with_receipts":
                self.dollars["charity"] = _money(value)
                out["taxpayer.charity_not_cash"] = 0
            elif name == "mortgage_used_to_buy_home":
                out["taxpayer.mortgage_fully_deductible"] = value
            elif name == "mortgage_insurance_premiums_paid":
                out["taxpayer.mortgage_insurance_premiums"] = value
            elif name == "tips_customers_chose_to_give":  # in an occupation on the list
                out["taxpayer.qualified_tips"] = value
            elif name == "car_loan_interest_paid":
                self.items.append("car_loan_interest")
                out["taxpayer.car_loan_interest"] = value
            elif name in ("all_foreign_income_passive_and_on_payee_statements",
                          "all_foreign_income_is_interest_and_dividends_on_payee_statements"):
                out["taxpayer.foreign_income_all_on_us_forms"] = value
            elif name == "held_shares_at_least_16_days":
                out["taxpayer.foreign_shares_held_16_days"] = value
            elif name in ("pay_earned_while_f1_YEAR", "student_pay_YEAR"):
                if value == "not sure":
                    self.unknown.append("taxpayer.wages_while_student")
                out["taxpayer.wages_while_student"] = value
            elif name == "tax_home_in_us":
                out["taxpayer.tax_home_in_us"] = value
            elif name == "dividends_all_from_us_corporations":
                out["taxpayer.dividends_from_us_companies"] = value
            elif name == "first_year_choice_wanted":
                out["taxpayer.first_year_choice"] = "make" if value else "do_not_make"
            elif name.startswith(("resident_of_", "claims_china_article", "claims_india_article", "claims_korea_article")):
                # The figures of these cases are with the treaty, so the person claims what it gives.
                out |= {f"taxpayer.{q}": "claim" for q in (
                    "treaty_exemption", "treaty_standard_deduction", "treaty_investment_rates") if q in _reach(self)}
            elif name not in ("married_on", "spouse_died"):  # in _profile
                raise AssertionError(f"no place for the answer {name}")
        if self.half_time is not None:
            out[f"{self.student}.half_time_toward_degree"] = self.half_time
        if self.tuition is not None:
            out |= {f"{p}.education_expenses": 0 for p in (*both, *(f"dependent_{i + 1}" for i in range(len(self.children))))}
            out[f"{self.student}.education_expenses"] = self.tuition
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
            if "full-time college student" in words:
                out[f"dependent_{i}.full_time_student"] = True
        if self.status in ("married_filing_jointly", "married_filing_separately"):
            out["spouse.resident_all_year"] = True
        out |= self.shown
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
            if self.year == 2026:  # the forms ask it of the spouse from then on
                words = self.spouse["status"]
                household["spouse"]["us_person"] = _a(words.startswith("U.S. citizen") or "green card" in words)
                if "H-1B" in words:
                    household["spouse"]["immigration"] = {"visa_timeline": [_period("H-1B", "2022-01-10")]}
        if self.children:
            household["dependents"] = [
                {"name": c["name"], "relationship": "child", "dob": c["born"], "has_ssn": True,
                 "is_us_citizen_national_or_resident": True, "only_resident_of_canada_or_mexico": False, "provenance": TOLD} for c in self.children]
        kinds = {kind for kind, _, _ in self.documents}
        rows = [{"kind": name, "status": "not_applicable", "provenance": TOLD}
                for name in ("1095-A", "foreign account statement", "dependent care statement") if name not in kinds]
        profile = {
            "identity": {"dob": _a(self.me["born"]), "us_person": _a(citizen)}, "household": household,
            "income_documents": rows + self.rows,
            "deductions_and_payments": {str(self.year): {
                "itemizable_items": _a("entered as amounts" if self.dollars else "none"),
                **{k: _a("none") for k in ("estimated_payments", "extension", "prior_year_overpayment_applied")}}},
        }
        interview: dict[str, Any] = {
            "us_status": {"taxpayer": "citizen" if citizen else "neither"}, "no_dependents": not self.children,
            "unknown": self.unknown, "return_answers": self.answers}
        if "ITIN" in self.me.get("ssn", ""):
            profile["identity"]["tax_id"] = _a("999-88-0001")
        if not citizen:
            self._stay(profile, interview)
        if self.green_card:
            profile["identity"] |= {"us_person": _a(True), "lpr_start": _a(self.green_card)}
            interview["us_status"] = {"taxpayer": "green_card"}
        return profile, interview

    def _stay(self, profile: dict[str, Any], interview: dict[str, Any]) -> None:
        country = self.me.get("citizen_and_resident_of") or re.search(r"citizen of (\w+)", self.me["status"])[1]
        profile["identity"]["citizenship_country"] = _a(country)
        year = str(self.year)
        days = self.me.get("days_in_us") or {year: 365}  # e04c: "in the U.S. all of 2024, 2025 and 2026"
        since = re.search(r"(\S+) since ([0-9-]{10})", self.me.get("status", ""))
        periods, left = [], None
        for text in self.me.get("visa_timeline") or [" from ".join(since.groups()) if since else "H-1B from 2022-01-10 on"]:
            if "unknown date" in text:  # rf02: neither the first entry nor the days are known
                interview["unknown"] = [*self.unknown, "taxpayer.first_entry", "taxpayer.visa_periods", "taxpayer.presence"]
                continue
            found = re.match(r"(.+?) from ([0-9-]{10})(?: (?:through|to) ([0-9-]{10}))?", text)
            end = None if found[3] == f"{year}-12-31" else found[3]
            periods.append(_period(found[1], found[2], end))
            left = found[3] if "left the U.S." in text else None
        profile["immigration"] = {"visa_timeline": periods}
        if days[year] == "unknown":
            return
        first = periods[0]["start"]
        profile["immigration"]["first_us_entry"] = _a(first)
        here = (date(self.year, 12, 31) - max(date.fromisoformat(first), date(self.year, 1, 1))).days + 1
        trips = [{"left": left, "returned": None}] if left else []
        if not left and days[year] < here:  # one trip abroad of the days that are missing
            out = date(self.year, 6, 1)
            trips = [{"left": out.isoformat(), "returned": (out + timedelta(days=here - days[year] + 1)).isoformat()}]
        interview["presence"] = {"taxpayer": {"trips": trips, "no_trips": not trips, "day_counts": {}}}


def _reach(case: _Case) -> set[str]:
    """The benefits the treaty has for these documents: a claim of another one is refused."""
    country, kinds = case.me["citizen_and_resident_of"], {(k, b.get("1")) for k, _, b in case.documents}
    wages = any(k == "W-2" for k, _ in kinds)
    out = {"treaty_standard_deduction"} if country == "India" and wages else set()
    if country == "South Korea":
        out |= {"treaty_exemption"} | ({"treaty_investment_rates"} if ("1042-S", "06") in kinds else set())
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
        out |= {f"{id_}.student_wages_on_w2": read.told["student_pay_YEAR"] if payer == read.student_payer else 0
                for id_, payer in zip(ids, read.payers)}
    out |= {f"{id_}.loan_in_own_name": True for id_, (kind, *_) in zip(ids, read.documents) if kind == "1098-E"}
    stubs = [id_ for id_, (kind, *_) in zip(ids, read.documents) if kind == "paystub"]
    return out | {f"{id_}.{q}": answer for id_, said in zip(stubs, read.pay_stubs) for q, answer in said.items()}


def settle(case: dict[str, Any], root: Path) -> tuple[FactsResult, set[str], Workspace]:
    """The case as the calculator sees it, the questions answered from ORDINARY, and the workspace."""
    read = _Case(case)
    today = date.fromisoformat(case["facts"]["as_of"]) if "as_of" in case["facts"] else DAY[read.year]
    profile, interview = read._profile()
    ws = Workspace.open(root, read.year)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    entered = []
    for i, ((kind, owner, boxes), payer) in enumerate(zip(read.documents, read.payers), 1):
        name = "Example Bank" if (payer or "").startswith("same ") else payer if read.year == 2026 and payer else f"Example Payer {i}"
        entered.append(create_document(ws, kind=kind, owner=owner, payer=name, boxes=boxes).id)
    about = _about_documents(read, entered)
    if about:
        interview = ws.load_interview()
        interview["return_answers"] |= about
        ws.save_answers(profile=ws.load_profile(), interview=interview, expected_revision=None)
    added: set[str] = set()
    while True:
        result = facts_from_workspace(ws, today=today)
        asked = {(p.params["person"], p.params["question"]) for p in result.problems if p.code == "question_open"}
        new = {f"{p}.{q}": ORDINARY[q] for p, q in asked if q in ORDINARY and f"{p}.{q}" not in added}
        if not new:
            return result, added, ws
        added |= set(new)
        saved = ws.load_interview()
        saved["return_answers"] |= new
        ws.save_answers(profile=ws.load_profile(), interview=saved, expected_revision=None)


# ── the comparison ───────────────────────────────────────────────────────────
FORMS = {
    "schedule_1": "sched_1", "schedule_1a": "sched_1a", "schedule_2": "sched_2", "schedule_3": "sched_3",
    "schedule_a": "sched_a", "schedule_a_1040nr": "sched_a_nr", "schedule_b": "sched_b", "schedule_d": "sched_d",
    "schedule_8812": "sched_8812", "schedule_nec": "sched_nec", "schedule_oi": "sched_oi", "form_8949": "f8949",
    "form_8959": "f8959", "schedule_3a": "sched_3a", "form_8863": "f8863", "form_8960": "f8960",
}
MAIN = {"1040": "f1040", "1040-NR": "f1040nr"}
WORKSHEET = "qualified_dividends_and_capital_gain_tax_worksheet"
# A worksheet is no form and is not kept: its last line stands on one.
_BESIDE = re.compile(r"form|lines|refund|amount_owed|marked|separate_claim|state_tax_left_out|capital_loss_carryover_to_2026|"
                     r"cells_by_pack_key|.*worksheet.*|refund_without_rule|refunded_part|by_status|projected_w2|pay_dates_left_in_2026")
# Lines the keys give in another way: rows behind a total, a printed count, the sale prices behind a gain.
_DETAIL = re.compile(r"sched_b\.(interest|dividend)_\d+\.amount|sched_8812\.16b\.num_children|"
                     r"sched_nec\.16\.row\d\.[defg]|sched_oi\.treaty_\d\.exempt_amount")
# Printed inside ( ), so the form takes the size where a key may write the sign.
_BRACKETS = {"sched_d.21", "sched_nec.17f"}


def amounts(done, form):
    return {name: line.amount for name, line in done.forms.get(form, {}).items()}


def line_key(form, name):
    """The key's name of a line, as the form pack has it: '1a(d)' is 1a.d, '13(c)' of Schedule NEC is 13c."""
    if form == "sched_oi":
        return {"L.1(e)": "1e"}[name]
    if form == "f8949":
        row, column = re.fullmatch(r"([12])\((\w)\)", name).groups()
        return f"short_term.1.row01.{column}" if row == "1" else f"short_term.2.{column}"
    found = re.fullmatch(r"(\w+)\((\w+)\)", name)
    if not found:
        return name
    dotted = form != "sched_nec" or found[1] in ("1a",)
    return f"{found[1]}.{found[2]}" if dotted else found[1] + found[2]


def check_inputs(done):
    """What a figure was worked from is a line of the same year's form, and has a figure: the number of another year's form
    would lead nowhere or to a blank line. Only a copy takes a blank line over, as zero."""
    for form, name, source in [(form, name, line.source) for form, lines in done.forms.items() for name, line in lines.items()] + [
            (form, name, source) for form, lines in done.not_due.items() for name, source in lines.items()]:
        for ref in source.inputs:
            if ref.form is not None:
                assert any(f.line == ref.line for f in federal_pack(form_of(ref.form), done.year).fields), (form, name, ref)
                blank = ref.line not in done.forms.get(ref.form, {})
                assert not blank or source.op in ("copy", "not_due", "not_taxed"), (form, name, ref)


def compare(done, expected):
    """Every line of every form, both ways: a line only the calculator fills must be zero."""
    check_inputs(done)
    main = MAIN[done.form]
    assert expected["form"] == done.form
    parts = {k: v for k, v in expected.items() if not _BESIDE.fullmatch(k)}
    assert set(parts) <= set(FORMS)
    keys = {main: expected["lines"], **{FORMS[k]: v for k, v in parts.items()}}
    # The keys of a dual-status year name the statement (Form 1040-NR) and give no lines of it: here it is empty.
    if expected.get("marked", "").startswith("Dual-Status Return"):
        assert not any(amounts(done, "f1040nr").values())
        keys["f1040nr"] = {}
    assert set(done.forms) == set(keys)
    wrong = {}
    for form, key in keys.items():
        got, seen, ticked = amounts(done, form), set(), set(done.boxes.get(form, ()))
        for name, amount in key.items():
            if form == "sched_b" and name in ("1", "5"):
                part = "interest" if name == "1" else "dividend"
                found = sum(a for n, a in got.items() if n.startswith(part))
            elif form == "sched_nec" and name.startswith("16("):
                found = sum(a for n, a in got.items() if n.startswith("16.") and n.endswith(name[3]))
            elif amount in ("Yes", "No"):
                found = amount if f"{name}.{amount.lower()}" in ticked else "not ticked"
            elif amount == "blank":  # not even a zero
                found = got.get(line_key(form, name), "blank")
            elif name == "box":
                found = amount if f"short_term.box.{amount.lower()}" in ticked else sorted(ticked)
            elif not isinstance(amount, int):
                continue  # the code of an adjustment: text
            else:
                line = line_key(form, name)
                seen.add(line)
                found = got.get(line, 0)
                if f"{form}.{line}" in _BRACKETS:
                    found, amount = abs(found), abs(amount)
            if found != amount:
                wrong[f"{form}.{name}"] = {"key": amount, "calculator": found}
        for line, amount in got.items():
            if line not in seen and amount and not _DETAIL.fullmatch(f"{form}.{line}"):
                wrong.setdefault(f"{form}.{line}", {"key": None, "calculator": amount})
    assert wrong == {}
    refund, owed = expected.get("refund", 0), expected.get("amount_owed", 0)
    kind = "refund" if refund else "owed" if owed else "even"
    assert (done.outcome.kind, done.outcome.amount) == (kind, refund or owed)


def compare_cells(done, cells):
    """Boxes, text and amounts under the form pack's own keys. No box may be ticked that the case does not name. What stays
    open must be named in a note: items of Schedule OI, an employer's number on Schedule 1-A. Form 8843 is no part of the
    figures: a note says that it is due."""
    left_open = {cell for n in done.notes for cell in n.params.get(
        {"schedule_oi_open": "items", "employer_number_needed": "lines"}.get(n.code), ())}
    assert ("f8843" in cells) == any(n.code == "form_8843_goes_with_it" for n in done.notes)
    wrong = {}
    for form, key in cells.items():
        if form == "f8843":
            continue
        ticked, lines, texts = set(done.boxes.get(form, ())), amounts(done, form), done.entries.get(form, {})
        for name, value in key.items():
            found = name in ticked or None if value is True else lines.get(name, texts.get(name))
            if str(found) != str(value) and not left_open & {name, name.partition(".")[0]}:
                wrong[f"{form}.{name}"] = {"key": value, "calculator": found}
        for name in ticked - {name for name, value in key.items() if value is True}:
            wrong[f"{form}.{name}"] = {"key": None, "calculator": True}
    assert wrong == {}


def compare_worksheet(done, key):
    """Lines 1 to 3 are the return's own, line 25 its tax; the bands and the two tax figures are calc's."""
    if key is None:
        return
    lines = amounts(done, "f1040")
    gain = max(0, min(amounts(done, "sched_d").get("15", 0), amounts(done, "sched_d").get("16", 0)))
    assert (key["1"], key["2"], key["3"], key["25"]) == (lines["15"], lines.get("3a", 0), gain, lines["16"])
    got = calc.tax_with_preferential_rates(key["1"], key["2"], gain, 0, done.filing_status, done.year)
    assert (got.preferential_income, got.ordinary_part, got.amount_at_0pct, got.amount_at_15pct, got.amount_at_20pct,
            got.tax_on_ordinary_part, got.all_ordinary_tax) == tuple(key[n] for n in ("10", "5", "9", "17", "20", "22", "24"))
