"""The 2025 checkup over HTTP, the way the page does it. All people and numbers are invented."""
from __future__ import annotations

import io
from datetime import date
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from web_client import WRITE, Answers, client_for

from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.line_boxes import federal_pack, line_boxes

TODAY = date(2026, 12, 22)
NAME, SSN = "Quillon Zyzzyva", "999-88-4586"
W2 = {"1": "68000", "2": "6800"}
# What an ordinary person answers to the calculator's questions, once each is asked.
ORDINARY = {
    "any_w2": True, "blind": False, "claimed_as_dependent": False, "other_items": [], "worked_outside_us": False,
    "interest_adjustments": False, "dividend_adjustments": False, "sales_adjustments": False, "sold_employer_stock": False, "foreign_trust": False,
    "loan_in_own_name": True, "split_in_the_year": False, "taken_last_year": [],
    "interest_from_bank_deposits": True, "main_home_in_us": True, "ssn_valid_for_work": True,
    "charity_not_cash": "0", "foreign_tax_credit": "claim", "foreign_tax_creditable": True,
    "foreign_income_all_on_us_forms": True, "foreign_shares_held_16_days": True, "treaty_exemption": "do_not_claim", "community_property_state": False,
    "first_year_choice_last_year": False, "nonresident_period_wages": "0", "nonresident_period_withholding": "0",
    "nonresident_period_state_tax": "0", "married_at_year_end": False, "eic_child_of_another": False, "eic_disallowed_before": False,
}
# The return of the gate story: single, 68,000 of wages, 6,200 on line 25a. Taxable 52,250, tax 6,415, 215 owed.
GATE = {"1a": "68,000", "1z": "68,000", "9": "68,000", "11a": "68,000", "11b": "68,000", "12e": "15,750", "14": "15,750",
        "15": "52,250", "16": "6,415", "18": "6,415", "22": "6,415", "24": "6,415", "25a": "6,200", "25d": "6,200",
        "33": "6,200", "37": "215"}


def money_lines(form: str) -> list[str]:
    return [f.line for f in federal_pack(form, 2025).fields if f.type == "money"]


def typed(lines: dict[str, str], form: str = "f1040") -> dict[str, dict[str, Any]]:
    """Every line of the form: those named with their amount, the others blank on the return."""
    return {form: {name: {"state": "amount", "amount": lines[name], "how": "typed"} if name in lines else
                   {"state": "blank", "how": "typed"} for name in money_lines(form)}}


class Checkup(Answers):
    def __init__(self, root: Path, client=None, kind: str = "checkup", year: int = 2025) -> None:
        self.root = root
        client = client or client_for(root, today=lambda: TODAY)
        made = client.post("/api/returns", json={"year": year, "kind": kind}, headers=WRITE)
        assert made.status_code == 201, made.text
        super().__init__(client, row_id=made.json()["id"])

    def put(self, question: str, value=None, **kwargs):
        if kwargs.get("revision") is None:  # an answer to the calculator's questions is a change here too
            self.read()
        return super().put(question, value, **kwargs)

    # ── plain calls ──────────────────────────────────────────────────────────
    def get(self, path: str) -> dict:
        response = self.client.get(f"{self.url}/{path}")
        assert response.status_code == 200, response.text
        return response.json()

    def send(self, method: str, path: str, body: dict | None = None):
        return self.client.request(method, f"{self.url}/{path}", json=body, headers=WRITE)

    def ok(self, method: str, path: str, body: dict | None = None) -> dict:
        response = self.send(method, path, body)
        assert response.status_code in (200, 201), response.text
        return response.json()

    # ── the parts ────────────────────────────────────────────────────────────
    def household(self, **more: Any) -> None:
        for question, value in {"name": NAME, "birth_date": "1995-03-01", "marital_status": "unmarried", "dependents": [],
                                "marketplace_insurance": False, "foreign_accounts": False, "itemizable_items": "none",
                                "estimated_payments": "none", "extension": "none",
                                "prior_year_overpayment_applied": "none", **more}.items():
            if value is not None:  # not asked
                self.say(question, value)

    def stay(self, status: str, start: str, activity: str | None = None, *, country: str | None = None, trips=(), **counts: int) -> None:
        self.say("us_status", "neither")
        self.say("visa_periods", [{"status": status, "activity": activity, "start": start, "end": None}])
        self.say("first_entry", start)
        self.say("presence", {"trips": list(trips), "no_trips": not trips,
                              "day_counts": {k.strip("y"): v for k, v in counts.items()}})
        if country:
            self.say("citizenship", country)

    def document(self, boxes: dict[str, Any], kind: str = "W-2", payer: str = "Example Systems", owner: str = "taxpayer") -> dict:
        return self.ok("POST", "documents", {"kind": kind, "owner": owner, "payer": payer, "boxes": boxes})

    def file(self, lines: dict[str, str], form: str = "1040", status: str = "single", **more: Any):
        key = {"1040": "f1040", "1040-NR": "f1040nr"}[form]
        return self.ok("PUT", "filed", {"form": form, "filing_status": status, "lines": typed(lines, key), "boxes": {},
                                        "confirmed": {}, "revision": self.get("filed")["revision"], **more})

    def history(self, **said: Any) -> dict:
        return self.ok("PUT", "filed/history", {"history": said, "revision": self.get("filed")["revision"]})

    def answer(self, question: str, value: Any = None, *, person: str = "taxpayer", state: str = "answered", revision=None):
        body = {"question": question, "person": person, "state": state,
                "revision": self.get("return-questions")["revision"] if revision is None else revision}
        return self.send("PUT", "return-answers", {**body, **({"value": value} if state == "answered" else {})})

    def settle(self, **said: Any) -> dict:
        """Answer round after round. Stops when nothing that is needed is left, or on a question ``said`` leaves open. One that
        may stay open, as a treaty claim, is answered only when ``said`` names it."""
        while True:
            page = self.get("return-questions")
            left = [q for q in page["questions"] if q["state"] == "open" and (q["needed"] or q["id"] in said)
                    and said.get(q["id"], 0) is not None]
            if not left:
                return page
            q = left[0]
            response = self.answer(q["id"], {**ORDINARY, **said}[q["id"]], person=q["person"])
            assert response.status_code == 200, (q, response.text)

    def finish(self, **said: Any) -> None:
        """Answer the calculator's questions, and in the questionnaire whatever they lead to."""
        while links := [e for e in self.settle(**said)["elsewhere"] if e["place"] == "questionnaire"]:
            self.read()
            for link in links:
                self.say(link["question"], FITTING[link["question"]], person=link["person"])

    def upload(self, data: bytes, name: str = "return.pdf", field: str = "file"):
        return self.client.post(f"{self.url}/filed/import", files={field: (name, data, "application/pdf")}, headers=WRITE)


def gate(root: Path) -> Checkup:
    """The gate story of the plan: the return says 6,200 were withheld, the W-2 says 6,800."""
    story = Checkup(root)
    story.say("us_status", "citizen")
    story.household()
    story.document(W2)
    story.file(GATE)
    story.settle()
    return story


# ── people more than one test asks about ─────────────────────────────────────
H1B = [{"status": "H-1B", "activity": None, "start": "2021-10-01", "end": None}]
HERE = {"trips": [], "no_trips": True, "day_counts": {}}
# On H-1B, married to somebody who was never in the United States.
ABROAD = {"us_status": "neither", "visa_periods": H1B, "first_entry": "2021-10-01", "presence": HERE, "marital_status": "married",
          "spouse.us_status": "neither", "spouse.ever_in_us": False}
_SINCE_2023 = {"us_status": "neither", "first_entry": "2023-08-15", "presence": HERE}
# A student on F-1 and a spouse on F-2, both since 2023: neither is a resident for tax.
TWO_NONRESIDENTS = {
    **_SINCE_2023, "citizenship": "CN", "marital_status": "married",
    "visa_periods": [{"status": "F-1", "activity": "student", "start": "2023-08-15", "end": None}],
    **{f"spouse.{k}": v for k, v in _SINCE_2023.items()},
    "spouse.visa_periods": [{"status": "F-2", "activity": None, "start": "2023-08-15", "end": None}]}
# F-1 and F-2 until September 30, 2025, H-1B and H-4 from then on: neither is a resident for 2025 unless they choose it.
_SINCE_2021 = {"us_status": "neither", "first_entry": "2021-08-20", "presence": HERE}
_OCTOBER = [("F-1", "student", "H-1B"), ("F-2", None, "H-4")]
FROM_OCTOBER = {
    "marital_status": "married", **{f"{who}{k}": v for who in ("", "spouse.") for k, v in _SINCE_2021.items()},
    **{f"{who}visa_periods": [{"status": student, "activity": activity, "start": "2021-08-20", "end": "2025-09-30"},
                              {"status": worker, "activity": None, "start": "2025-10-01", "end": None}]
       for who, (student, activity, worker) in zip(("", "spouse."), _OCTOBER, strict=True)}}
# What a couple with one job in the United States and nothing abroad answers, but for the choice itself.
OF_THE_COUPLE = {"earlier_joint_choice": "none", "foreign_pay": "0", "foreign_pay_taxed": False, "other_foreign_income": False,
                 "treaty_residence_abroad": False, "spouse_no_income_not_filing": True, "spouse_itemizes": False}
# An answer to every question of the questionnaire that a page can link to.
FITTING = {
    "us_status": "citizen", "green_card_since": "2015-01-01", "citizenship": "CN", "visa_periods": H1B, "first_entry": "2023-08-15",
    "presence": HERE, "marital_status": "unmarried", "spouse_death_year": 2024,
    "dependents": [], "child_care": False, "birth_date": "1990-05-05", "marketplace_insurance": False, "foreign_accounts": False,
    "itemizable_items": "none", "estimated_payments": "none", "extension": "none", "prior_year_overpayment_applied": "none",
    "filed_forms": {"2022": "not_filed", "2023": "not_filed", "2024": "not_filed"}}
# Of a return sent in April 2026, everything but the money that moved after it.
SENT = {"filed_on": "2026-04-10", "extended": False, "amended_before": False, "irs_changed": False, "payments": []}


def a_couple(root: Path, first: dict[str, Any], *, kind: str = "new", today: date = date(2026, 3, 1),
             of: type[Checkup] = Checkup, **said: Any) -> Any:
    """The questionnaire and every question but those the couple decides with. 68,000 of wages, 6,800 withheld."""
    story = begin(root, first, of, client=client_for(root, today=lambda: today), kind=kind)
    story.household(marital_status=None, citizenship=said.pop("citizenship", "BR"), **said)
    if story.read()["conclusion"]["joint"]["state"] == "open":
        story.say("birth_date", "1994-02-03", person="spouse")
    return answer_rest(story)


def answer_rest(story: Checkup) -> Checkup:
    decided = ("joint_choice", "first_year_choice", "filing_status")
    while open_ := [q for q in story.get("return-questions")["questions"] if q["state"] == "open" and q["id"] not in decided]:
        q = open_[0]
        assert story.answer(q["id"], {**ORDINARY, **OF_THE_COUPLE}[q["id"]], person=q["person"]).status_code == 200, q
    return story


def begin(root: Path, first: dict[str, Any], of: type[Checkup] = Checkup, **of_the_app: Any) -> Any:
    """Somebody who has answered only ``first`` ("spouse.us_status" is about the spouse), with one Form W-2."""
    story = of(root, **of_the_app)
    for key, value in first.items():
        person, _, question = key.rpartition(".")
        story.say(question, value, person=person or "taxpayer")
    story.document(W2)
    return story


def with_a_w2_left_out(root: Path, client=None) -> Checkup:
    """As filed: 61,000 - 15,750 = 45,250, tax 5,195, 7,300 withheld, 2,105 back. With the forgotten Form W-2: 99,500 -
    15,750 = 83,750, tax 13,345, 11,400 withheld. That is 1,945 too little, and with the 2,105 that came by mistake a bill
    of 4,050."""
    story = Checkup(root, client)
    story.say("us_status", "citizen")
    story.household()
    story.document({"1": "61000", "2": "7300"})
    story.document({"1": "38500", "2": "4100"}, payer="Second Example")
    story.file({**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), "61,000"), **dict.fromkeys(("12e", "14"), "15,750"), "15": "45,250",
                **dict.fromkeys(("16", "18", "22", "24"), "5,195"), **dict.fromkeys(("25a", "25d", "33"), "7,300"),
                **dict.fromkeys(("34", "35a"), "2,105")})
    story.settle()
    return story


# What the letter of the IRS says about it, or the person's own Form 1040-X: line 20 has the refund in it.
BILL = {"irs_adjusted": {"total_tax": "13345", "total_payments": "11400", "owed": "4050"}, "refund_received": "2105"}
BILL_PAID = {"kind": "after_filing", "amount": "4050", "paid_on": "2026-11-20"}


# ── files ────────────────────────────────────────────────────────────────────
def _blank(form: str) -> Path:
    pack = federal_pack(form, 2025)
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the 2025 {form} blank is not cached")
    return path


def filled_pdf(folder: Path, lines: dict[str, Any], form: str = "f1040") -> bytes:
    """An official form with these lines filled, a name and a (made-up) SSN on it."""
    first, last = NAME.split()
    known = {f.line for f in federal_pack(form, 2025).fields}
    who = {k: v for k, v in {"name.first": first, "name.last": last, "identifying_number": SSN}.items() if k in known}
    amounts = {k: int(v.replace(",", "")) if isinstance(v, str) else v for k, v in lines.items()}
    out = folder / f"{form}.pdf"
    fill_form(federal_pack(form, 2025), {**who, **amounts}, _blank(form), out)
    return out.read_bytes()


def printed_pdf(data: bytes) -> bytes:
    """The file as "print to PDF" gives it: every field drawn into the page."""
    document = pdfium.PdfDocument(data)
    document.init_forms()
    for page in document:
        assert pdfium_c.FPDFPage_Flatten(page.raw, pdfium_c.FLAT_PRINT) != pdfium_c.FLATTEN_FAIL
    out = io.BytesIO()
    document.save(out)
    document.close()
    return out.getvalue()


def typed_over(data: bytes, line: str, text: str, form: str = "f1040") -> bytes:
    """A text box laid over one line, which makes the line unreadable."""
    box = line_boxes(form, 2025, download=False)[line]
    reader = PdfReader(io.BytesIO(data))
    sheet = io.BytesIO()
    pen = canvas.Canvas(sheet, pagesize=(612, 792))
    pen.setFont("Courier", 9)
    x0, y0, *_ = box.rects[0].pdf
    pen.drawString(x0 + 2, y0 + 2, text)
    pen.save()
    writer = PdfWriter(clone_from=reader)
    writer.pages[box.page - 1].merge_page(PdfReader(io.BytesIO(sheet.getvalue())).pages[0])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
