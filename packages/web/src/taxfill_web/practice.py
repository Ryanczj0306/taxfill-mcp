"""The practice run: one fictional person's 2025 return, computed by taxfill_core each time it is asked for.

The story (Alex's answers, the W-2 and the withholding on the filed copy) is typed in below. Everything else comes from
the engine: residency from ``classify_person``, the standard deduction and the tax from ``calc``, and the arithmetic
from the relations printed on the Form 1040, as the form pack records them. Nothing is written.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core.calc import standard_deduction, tax_from_taxable_income
from taxfill_core.discovery import load_form_pack
from taxfill_core.knowledge import Citation
from taxfill_core.residency_profile import classify_person
from taxfill_core.schemas.formpack import FormPack
from taxfill_core.schemas.profile import Answer, Immigration, Provenance, ResidencyFacts, VisaPeriod
from taxfill_core.verify import evaluate_expression

__all__ = ["practice_run"]

YEAR = 2025
FILING_STATUS = "single"
ANSWERS: dict[str, str | int] = {
    "status_2025": "h1b",
    "status_2024": "h1b",
    "status_2023": "h1b",
    "first_entry_year": 2017,
    "days_2025": 350,
    "days_2024": 345,
    "days_2023": 340,
}
VISA_NAMES = {"h1b": "H-1B"}
W2_ID = "w2-1"
W2_BOXES = {"1": Decimal("68000.00"), "2": Decimal("6800.00")}
# What the filed copy carried: the right wages, the wrong withholding.
FILED = {"1a": Decimal("68000.00"), "25a": Decimal("6200.00")}
W2_LINES = {"1a": "1", "25a": "2"}

# The lines this story uses, in the order of the 2025 face: (line, text key, op, lines it reads). Every line in between
# is blank. ``subtract`` takes its second line from its first and stops at zero, as the form says. ``copy`` is a printed
# sum or subtraction whose other lines are blank here.
STEPS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("1a", "wages", "document", ()),
    ("1z", "total_wages", "copy", ("1a",)),
    ("9", "total_income", "copy", ("1z",)),
    ("11a", "agi", "copy", ("9",)),
    ("11b", "agi_carried", "copy", ("11a",)),
    ("12e", "standard_deduction", "law", ()),
    ("14", "total_deductions", "copy", ("12e",)),
    ("15", "taxable_income", "subtract", ("11b", "14")),
    ("16", "tax", "tax_table", ("15",)),
    ("18", "tax_before_credits", "copy", ("16",)),
    ("22", "tax_after_credits", "copy", ("18",)),
    ("24", "total_tax", "copy", ("22",)),
    ("25a", "w2_withholding", "document", ()),
    ("25d", "total_withholding", "copy", ("25a",)),
    ("33", "total_payments", "copy", ("25d",)),
    ("34", "overpaid", "subtract", ("33", "24")),
    ("35a", "refund", "copy", ("34",)),
    ("37", "amount_owed", "subtract", ("24", "33")),
)


def _amount(value: Decimal) -> str:
    return f"{value:.2f}"


def _citation(citation: Citation) -> dict[str, str]:
    return {"title": citation.source, "url": citation.url}


def _identity() -> dict[str, Any]:
    stated = Provenance.user_stated()
    days = {y: Answer[int](value=int(ANSWERS[f"days_{y}"]), provenance=stated) for y in (YEAR, YEAR - 1, YEAR - 2)}
    # Only the year of first entry is told, so January 1 stands in for the day.
    immigration = Immigration(
        visa_timeline=[
            VisaPeriod(status=VISA_NAMES[ANSWERS[f"status_{y}"]], start=date(y, 1, 1), end=date(y, 12, 31),
                       provenance=stated)
            for y in (YEAR - 2, YEAR - 1, YEAR)
        ],
        first_us_entry=Answer[date](value=date(int(ANSWERS["first_entry_year"]), 1, 1), provenance=stated),
    )
    result = classify_person(immigration, ResidencyFacts(days_in_us=days), YEAR)
    if result is None or not result.definitive or result.return_form != "1040":
        # The figures below are a resident's, so they are never shown beside any other answer.
        raise RuntimeError("the practice person no longer classifies as a definitive Form 1040 filer")
    return {
        "answers": [{"id": key, "value": value} for key, value in ANSWERS.items()],
        "result": {
            "status": result.classification,
            "return_form": result.return_form,
            "definitive": result.definitive,
            "reason_codes": ["substantial_presence_met" if result.spt.meets_spt else "substantial_presence_not_met"],
            "citations": [_citation(c) for c in result.citations],
        },
    }


def _column(pack: FormPack, entered: dict[str, Decimal]) -> tuple[dict[str, Decimal], dict[str, Citation]]:
    """Every line of ``STEPS`` from the two entered amounts, and the citations of the lines set by law."""
    names = frozenset(field.line for field in pack.fields)
    # "35a + 36 == ...": nothing is applied to next year's tax, so line 35a takes the whole amount.
    printed = {}
    for relation in pack.relations:
        left, right = relation.split(" == ")
        printed[left.split(" + ")[0]] = right
    values: dict[str, Decimal] = {}
    cited: dict[str, Citation] = {}
    for line, _key, op, reads in STEPS:
        if op == "document":
            values[line] = entered[line]
        elif op == "law":
            deduction = standard_deduction(FILING_STATUS, YEAR)
            values[line], cited[line] = Decimal(deduction.amount), deduction.citation
        elif op == "tax_table":
            tax = tax_from_taxable_income(values[reads[0]], FILING_STATUS, YEAR)
            values[line], cited[line] = Decimal(tax.tax), tax.citation
        else:
            values[line] = evaluate_expression(printed[line], values, names)
    return values, cited


def _source(line: str, op: str, reads: tuple[str, ...], citation: Citation) -> dict[str, Any]:
    source: dict[str, Any]
    if op == "document":
        source = {"kind": "document", "document_id": W2_ID, "box": W2_LINES[line]}
    elif op == "law":
        source = {"kind": "law"}
    else:
        source = {"kind": "calculation", "formula": [{"op": op, "line": read} for read in reads]}
    return {**source, "citations": [_citation(citation)]}


def _outcome(values: dict[str, Decimal]) -> dict[str, str]:
    kind, line = ("refund", "35a") if values["35a"] > 0 else ("owed", "37")
    return {"kind": kind, "amount": _amount(values[line])}


def practice_run() -> dict[str, Any]:
    """The whole practice run, in the shape docs/dev/WEB_CONTRACT.md gives."""
    pack = load_form_pack("f1040", YEAR, "federal")
    form = Citation(source=f"Form {pack.form} ({pack.tax_year})", url=pack.source_url)
    filed, _ = _column(pack, FILED)
    recomputed, cited = _column(pack, {line: W2_BOXES[box] for line, box in W2_LINES.items()})
    change = (recomputed["35a"] - recomputed["37"]) - (filed["35a"] - filed["37"])
    return {
        "synthetic": True,
        "year": YEAR,
        "person": {"name": "Alex Sample"},
        "identity": _identity(),
        "documents": [
            {
                "id": W2_ID,
                "type": "W-2",
                "issuer": "Example Employer LLC",
                "boxes": [{"box": box, "amount": _amount(amount)} for box, amount in W2_BOXES.items()],
            }
        ],
        "lines": [
            {
                "line": line,
                "key": key,
                "as_filed": _amount(filed[line]),
                "recomputed": _amount(recomputed[line]),
                "difference": _amount(recomputed[line] - filed[line]),
                "source": _source(line, op, reads, cited.get(line, form)),
            }
            for line, key, op, reads in STEPS
        ],
        "totals": {
            "federal_only": True,
            "as_filed": _outcome(filed),
            "recomputed": _outcome(recomputed),
            "difference": _amount(change),
        },
        "findings": [
            {"code": "withholding_mismatch", "line": "25a", "document_id": W2_ID, "box": W2_LINES["25a"]}
        ] if filed["25a"] != recomputed["25a"] else [],
    }
