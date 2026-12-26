"""Form 8959, Additional Medicare Tax, the whole form line by line (Phase K P1-09, P1-11).

``form_8959`` is the calc op for walkthrough finding P1-09: Form 8959 Part V (the withholding reconciliation) was the
agent's own arithmetic. Part V needs Part I (its first money line copies line 1), so the op works the WHOLE form, in
whole dollars, each line from the rounded lines above it, for TY2023-2026. calc op ``additional_medicare_tax`` is
unchanged: it takes Schedule C net profit and applies 92.35% itself; this op takes Schedule SE's own line, as the
form does.

Read 2026-12-17 off the faces (irs-prior/f8959--<year>.pdf) and the instructions (irs-prior/i8959--<year>.pdf; the
2026 edition at irs-pdf/i8959.pdf, dated Oct 30, 2026):

* Part I: Medicare wages (all Forms W-2, box 5; "If you are filing a joint return, also include your spouse's wages
  and tips"), Form 4137 tips and Form 8919 wages, over the filing-status threshold, times 0.9%.
* Self-employment (Part II through 2025; Part IV on the 2026 face). The face: "Self-employment income from Schedule
  SE (Form 1040), Part I, [the net earnings line]. If you had a loss, enter -0-". The instructions for that line:
  "Enter your self-employment income from Schedule SE (Form 1040), Part I, [that line]. Combine amounts from this
  line if you have multiple Schedules SE", and under Who Must File: "Your self-employment income includes amounts
  from Schedule SE (Form 1040), Part I, [that line]. But negative amounts shouldn't be considered for purposes of
  Form 8959"; and "A self-employment loss shouldn't be considered for purposes of this tax". So on a joint return
  where one spouse has a Schedule SE loss and the other a profit, the loss is not netted against the profit: each
  Schedule SE is read at zero when negative, and the amounts are then combined with their cents and rounded once, as
  box 5 is (Instructions for Form 1040, Rounding Off to Whole Dollars: "If you have to add two or more amounts to
  figure the amount to enter on a line, include cents when adding the amounts and round off only the total").
  Schedule SE itself stops below $400 ("If less than $400, stop; you don't owe self-employment tax. Exception: If
  less than $400 and you had church employee income, enter -0- and continue"), so an amount under $400 is taken but
  flagged in ``confirm``. The threshold for self-employment income is reduced by the Medicare wages ("reduced (but
  not below zero) by the total amount of Medicare wages received. There is no equivalent rule for RRTA
  compensation").
* RRTA (Part III through 2025; Part II in 2026): compensation from Form W-2 box 14 (box 14a in 2026), "separately
  compared to the threshold".
* Totals: through 2025 one line adds the three taxes; the 2026 face gives wages and RRTA a line of their own (to
  Schedule 2's wage/RRTA line) and sends self-employment to Schedule 2 on its own.
* Part V: box 6 Medicare tax withheld (with the box 12 code B and N uncollected Medicare tax, "don't include any
  amounts reported on Form W-2, box 12, codes B and N, for uncollected RRTA Medicare tax"), less 1.45% of line 1
  (``tax.additional_medicare_tax.regular_medicare_withholding_rate``), plus the RRTA Additional Medicare Tax withheld;
  the total goes with federal income tax withholding on Form 1040.

A part is filled only when it has something in it ("If you (and your spouse if filing a joint return) didn't have
self-employment income, skip Part II"); Part V only with Medicare wages or RRTA compensation ("leave Part V blank"
otherwise). Every printed line number comes from the year's ``form_lines`` (``f8959.<role>``, P-015), so the result's
``lines`` are the f8959 pack's own keys and ``independent`` (every money line filled) is verify_form's recompute.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.knowledge import Citation, FormLineError, form_line, form_line_entry, load_knowledge

FORM_KEY = "f8959"
_STATUSES = ("single", "married_filing_jointly", "married_filing_separately", "head_of_household",
             "qualifying_surviving_spouse")
_WAGES = ("medicare_wages", "unreported_tips", "form_8919_wages", "total_wages", "wage_threshold", "wage_excess",
          "wage_tax")
_SE = ("se_income", "se_threshold", "se_wages", "se_threshold_reduced", "se_excess", "se_tax")
_RRTA = ("rrta_compensation", "rrta_threshold", "rrta_excess", "rrta_tax")
_PART_V = ("medicare_withheld", "withholding_wages", "regular_medicare_withholding", "wage_withholding",
           "rrta_withholding", "withholding_total")
_W2_KEYS = {"box5", "box6", "uncollected_medicare"}
_RRTA_KEYS = {"compensation", "additional_medicare_withheld"}


class Form8959Result(BaseModel):
    """Result of :func:`form_8959`: Form 8959, every line filled."""

    model_config = ConfigDict(extra="forbid")

    additional_medicare_tax: int = Field(description="The Additional Medicare Tax: the wage, self-employment and "
                                                     "RRTA taxes added (the year's total line through 2025; the "
                                                     "2026 face sends its two parts to Schedule 2 separately).")
    additional_medicare_withholding: int = Field(
        description="Part V's total (f8959.withholding_total): include it with federal income tax withholding on "
                    "Form 1040 (form_lines f1040.additional_medicare_withholding)."
    )
    file_required: bool = Field(description="True when the instructions' Who Must File tests require Form 8959, or "
                                            "there is tax or withholding on it.")
    threshold: int = Field(description="The filing-status threshold applied (statutory, not indexed).")
    lines: dict[str, int] = Field(description="Every line to fill, keyed by the f8959 pack's own line keys. Pass to "
                                              "fill_form(form='f8959') with the name and identifying_number.")
    independent: dict[str, int] = Field(description="The money lines: verify_form's `independent` for the f8959 pack.")
    destinations: dict[str, int] = Field(
        description="Where the totals go, keyed by form_lines role: sched2.additional_medicare (and, in 2026, "
                    "sched2.additional_medicare_se) and f1040.additional_medicare_withholding."
    )
    confirm: list[str] = Field(default_factory=list, description="Facts the filer must confirm before filing.")
    inputs: dict[str, Any]
    work: str
    citation: Citation
    citations: list[Citation]


def _amount(value: Any, name: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number, not {value!r}")
    try:
        number = Decimal(str(value).replace(",", "").replace("$", "").strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"{name} must be a number, got {value!r}") from None
    if not number.is_finite():
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return number


def _nonneg(value: Any, name: str) -> Decimal:
    amount = _amount(value if value is not None else 0, name)
    if amount < 0:
        raise ValueError(f"{name} cannot be negative, got {value!r}")
    return amount


def _dollars(value: Decimal | int) -> int:
    """IRS whole-dollar rounding: 50 cents or more rounds away from zero."""
    from taxfill_core.verify import irs_round  # noqa: PLC0415

    return irs_round(value)


def _fmt(n: int) -> str:
    return f"-${-n:,}" if n < 0 else f"${n:,}"


def _k(role: str) -> str:
    return f"{FORM_KEY}.{role}"


def form_8959(
    filing_status: str = "single",
    year: int = 2025,
    w2s: list[dict[str, Any]] | None = None,
    unreported_tips: Any = 0,
    form_8919_wages: Any = 0,
    se_income: Any = None,
    rrta: list[dict[str, Any]] | None = None,
    knowledge_dir: str | Path | None = None,
) -> Form8959Result:
    """Form 8959, line by line. See the module docstring for the rules and their sources.

    Args:
        w2s: every Form W-2 on the return (a joint return: both spouses'): {box5, box6, uncollected_medicare?} —
            Medicare wages and tips, Medicare tax withheld, and the box 12 code B / N uncollected Medicare tax (not
            the RRTA part). Cents are kept until each line is rounded.
        unreported_tips: Form 4137's tips line (both spouses' on a joint return). form_8919_wages: Form 8919's wages.
        se_income: Schedule SE's Part I net earnings line: one number, or one per Schedule SE (a joint return with
            two). Each negative amount is read as zero before they are combined (the instructions).
        rrta: [{compensation, additional_medicare_withheld?}] per Form W-2 with RRTA compensation (box 14; 14a in
            2026) — the RRTA compensation and the Additional Medicare Tax withheld on it.
    """
    if isinstance(year, bool) or not isinstance(year, int):
        raise ValueError(f"year must be an int tax year, got {year!r}")
    if filing_status not in _STATUSES:
        raise ValueError(f"unknown filing_status {filing_status!r} — use one of: {', '.join(_STATUSES)}")
    try:
        pack = load_knowledge("federal", year, base_dir=knowledge_dir)
    except FileNotFoundError:
        raise ValueError(f"form_8959 REFUSED: no federal knowledge pack for {year}. No number is given here.") from None
    params = pack.tax.additional_medicare_tax
    no_rate = params is None or params.regular_medicare_withholding_rate is None or params.single_w2_filing_trigger is None
    if no_rate or _k("medicare_wages") not in (pack.form_lines or {}):
        what = ("Part V rate (tax.additional_medicare_tax.regular_medicare_withholding_rate)" if no_rate
                else f"lines (form_lines {_k('medicare_wages')} and the others)")
        raise ValueError(
            f"form_8959 REFUSED: the {year} federal knowledge pack carries no Form 8959 {what} — the op ships for "
            f"TY2023-2026. Read the {year} Form 8959 and its instructions first. No number is given here.")
    try:
        role_line = {role: form_line_entry(pack, _k(role)).line
                     for role in (*_WAGES, *_SE, *_RRTA, *_PART_V, "total_tax", "wage_rrta_tax")}
    except FormLineError as exc:
        raise ValueError(f"form_8959 REFUSED: {exc}") from None
    from taxfill_core.calc import _addmed_destination, _surtax_threshold  # noqa: PLC0415

    threshold = _surtax_threshold(params.thresholds, filing_status, "form_8959")
    rate = params.rate
    regular = params.regular_medicare_withholding_rate
    trigger = params.single_w2_filing_trigger

    w2_in = list(w2s or [])
    box5s: list[Decimal] = []
    box6_total = Decimal(0)
    for i, w in enumerate(w2_in):
        if not isinstance(w, dict) or set(w) - _W2_KEYS or "box5" not in w or w.get("box6") is None:
            raise ValueError(f"w2s[{i}] must be a mapping with box5, box6 (and uncollected_medicare), got {w!r}: "
                             f"box 6, the Medicare tax withheld, is Part V's first line; pass 0 only when the Form "
                             f"W-2's box 6 is blank")
        box5s.append(_nonneg(w.get("box5"), f"w2s[{i}].box5"))
        box6_total += _nonneg(w.get("box6"), f"w2s[{i}].box6") + _nonneg(w.get("uncollected_medicare"),
                                                                          f"w2s[{i}].uncollected_medicare")
    rrta_in = list(rrta or [])
    comp: list[Decimal] = []
    rrta_withheld = Decimal(0)
    for i, r in enumerate(rrta_in):
        if not isinstance(r, dict) or set(r) - _RRTA_KEYS or "compensation" not in r:
            raise ValueError(f"rrta[{i}] must be a mapping {{compensation, additional_medicare_withheld?}}, got {r!r}")
        comp.append(_nonneg(r["compensation"], f"rrta[{i}].compensation"))
        rrta_withheld += _nonneg(r.get("additional_medicare_withheld"), f"rrta[{i}].additional_medicare_withheld")
    if se_income is None:
        se_list: list[Decimal] = []
    elif isinstance(se_income, (list, tuple)):
        se_list = [_amount(x, f"se_income[{i}]") for i, x in enumerate(se_income)]
    else:
        se_list = [_amount(se_income, "se_income")]

    v: dict[str, int] = {}
    v["medicare_wages"] = _dollars(sum(box5s, Decimal(0)))
    v["unreported_tips"] = _dollars(_nonneg(unreported_tips, "unreported_tips"))
    v["form_8919_wages"] = _dollars(_nonneg(form_8919_wages, "form_8919_wages"))
    v["total_wages"] = v["medicare_wages"] + v["unreported_tips"] + v["form_8919_wages"]
    v["wage_threshold"] = threshold
    v["wage_excess"] = max(0, v["total_wages"] - threshold)
    v["wage_tax"] = _dollars(Decimal(v["wage_excess"]) * rate)
    # Each Schedule SE's own line, a loss read as zero, then combined with cents and rounded once (module docstring).
    v["se_income"] = _dollars(sum((max(Decimal(0), x) for x in se_list), Decimal(0)))
    v["se_threshold"] = threshold
    v["se_wages"] = v["total_wages"]
    v["se_threshold_reduced"] = max(0, threshold - v["se_wages"])
    v["se_excess"] = max(0, v["se_income"] - v["se_threshold_reduced"])
    v["se_tax"] = _dollars(Decimal(v["se_excess"]) * rate)
    v["rrta_compensation"] = _dollars(sum(comp, Decimal(0)))
    v["rrta_threshold"] = threshold
    v["rrta_excess"] = max(0, v["rrta_compensation"] - threshold)
    v["rrta_tax"] = _dollars(Decimal(v["rrta_excess"]) * rate)
    v["wage_rrta_tax"] = v["wage_tax"] + v["rrta_tax"]
    v["total_tax"] = v["wage_tax"] + v["se_tax"] + v["rrta_tax"]
    v["medicare_withheld"] = _dollars(box6_total)
    v["withholding_wages"] = v["medicare_wages"]
    v["regular_medicare_withholding"] = _dollars(Decimal(v["withholding_wages"]) * regular)
    v["wage_withholding"] = max(0, v["medicare_withheld"] - v["regular_medicare_withholding"])
    v["rrta_withholding"] = _dollars(rrta_withheld)
    v["withholding_total"] = v["wage_withholding"] + v["rrta_withholding"]

    has_wages = v["total_wages"] > 0
    has_se = any(x != 0 for x in se_list)
    has_rrta = v["rrta_compensation"] > 0
    split = role_line["total_tax"] is None          # the 2026 face: no one total line
    filled: list[str] = []
    if has_wages:
        filled += [r for r in _WAGES if r not in ("unreported_tips", "form_8919_wages") or v[r]]
    if has_se:
        filled += list(_SE)
    if has_rrta:
        filled += list(_RRTA)
    if split:
        if has_wages or has_rrta:
            filled.append("wage_rrta_tax")
    elif has_wages or has_se or has_rrta:
        filled.append("total_tax")
    part_v = v["medicare_wages"] > 0 or v["medicare_withheld"] > 0 or has_rrta
    if part_v:
        if v["medicare_wages"] or v["medicare_withheld"]:
            filled += ["medicare_withheld", "withholding_wages", "regular_medicare_withholding", "wage_withholding"]
        if has_rrta or v["rrta_withholding"]:
            filled.append("rrta_withholding")
        filled.append("withholding_total")
    order = {line: i for i, line in enumerate(f.line for f in _pack_fields(year))}
    lines = {role_line[r]: v[r] for r in sorted(set(filled), key=lambda r: order[role_line[r]])}

    tax = v["total_tax"]
    file_required = bool(
        tax or v["withholding_total"]
        or any(b > trigger for b in box5s) or any(c > trigger for c in comp)
        or v["total_wages"] + v["se_income"] > threshold or v["rrta_compensation"] > threshold
    )
    destinations: dict[str, int] = {"f1040.additional_medicare_withholding": v["withholding_total"]}
    if split:
        destinations["sched2.additional_medicare"] = v["wage_rrta_tax"]
        destinations["sched2.additional_medicare_se"] = v["se_tax"]
    else:
        destinations["sched2.additional_medicare"] = tax

    def ln(role: str) -> str:
        return form_line(pack, _k(role))

    pct = f"{rate * 100:.1f}%"
    parts = [f"Form 8959 ({year}), {filing_status}, threshold {_fmt(threshold)}."]
    if has_wages:
        parts.append(
            f"Part I: line {ln('medicare_wages')} Medicare wages {_fmt(v['medicare_wages'])} ({len(w2_in)} Form(s) "
            f"W-2, box 5) + tips {_fmt(v['unreported_tips'])} + Form 8919 wages {_fmt(v['form_8919_wages'])} = line "
            f"{ln('total_wages')} {_fmt(v['total_wages'])}; line {ln('wage_excess')} = {_fmt(v['wage_excess'])} over "
            f"the threshold; line {ln('wage_tax')} = {pct} = {_fmt(v['wage_tax'])}.")
    if has_se:
        parts.append(
            f"Self-employment: line {ln('se_income')} = {_fmt(v['se_income'])} (Schedule SE "
            + ", ".join(f"${x:,}" if x >= 0 else f"-${-x:,}" for x in se_list)
            + ("; a loss counts as zero" if any(x < 0 for x in se_list) else "")
            + f"); the threshold less the wages on line {ln('se_wages')}: line {ln('se_threshold_reduced')} = "
            f"{_fmt(v['se_threshold_reduced'])}; line {ln('se_excess')} = {_fmt(v['se_excess'])}; line "
            f"{ln('se_tax')} = {pct} = {_fmt(v['se_tax'])}.")
    if has_rrta:
        parts.append(
            f"RRTA: line {ln('rrta_compensation')} = {_fmt(v['rrta_compensation'])}, compared to the threshold on "
            f"its own; line {ln('rrta_excess')} = {_fmt(v['rrta_excess'])}; line {ln('rrta_tax')} = {pct} = "
            f"{_fmt(v['rrta_tax'])}.")
    dest = _addmed_destination(pack, has_se and v["se_tax"] > 0)
    if split:
        parts.append(f"Line {ln('wage_rrta_tax')} = {_fmt(v['wage_rrta_tax'])} (wages and RRTA); self-employment "
                     f"{_fmt(v['se_tax'])}; Additional Medicare Tax {_fmt(tax)} {dest}.")
    else:
        parts.append(f"Line {ln('total_tax')} = {_fmt(v['wage_tax'])} + {_fmt(v['se_tax'])} + {_fmt(v['rrta_tax'])} "
                     f"= {_fmt(tax)} {dest}.")
    if part_v:
        parts.append(
            f"Part {form_line(pack, 'f8959.withholding_part')}: line {ln('medicare_withheld')} box 6 "
            f"{_fmt(v['medicare_withheld'])}; line {ln('regular_medicare_withholding')} = "
            f"{regular * 100:.2f}% x line {ln('withholding_wages')} {_fmt(v['withholding_wages'])} = "
            f"{_fmt(v['regular_medicare_withholding'])}; line {ln('wage_withholding')} = "
            f"{_fmt(v['wage_withholding'])}"
            + (f"; line {ln('rrta_withholding')} RRTA {_fmt(v['rrta_withholding'])}" if "rrta_withholding" in filled
               else "")
            + f"; line {ln('withholding_total')} = {_fmt(v['withholding_total'])}, with federal income tax withholding on "
            f"Form 1040 line {form_line(pack, 'f1040.additional_medicare_withholding')}.")
    parts.append("Whole dollars, each line from the rounded lines above it.")

    confirm: list[str] = []
    if filing_status == "married_filing_jointly":
        confirm.append("A joint return's Form 8959 includes BOTH spouses' Forms W-2, Forms 4137 and 8919, Schedules "
                       "SE and RRTA compensation (the instructions for each line).")
    if filing_status == "married_filing_separately":
        confirm.append("A separate return's Form 8959 has only this spouse's wages, self-employment income and RRTA "
                       "compensation; in a community property state see Pub 555.")
    if has_se:
        confirm.append(f"Line {ln('se_income')} is Schedule SE's Part I net earnings line, never Schedule C's net "
                       "profit (calc op additional_medicare_tax takes the profit and applies 92.35% itself).")
    if any(0 < x < 400 for x in se_list):
        confirm.append(f"A Schedule SE amount under $400 on line {ln('se_income')}: Schedule SE says \"If less than "
                       "$400, stop; you don't owe self-employment tax. Exception: If less than $400 and you had church "
                       "employee income, enter -0- and continue\". Without church employee income there is no "
                       "Schedule SE net earnings line, so leave that amount out of se_income.")
    if v["medicare_withheld"] and not any(w.get("uncollected_medicare") for w in w2_in):
        confirm.append(f"Line {ln('medicare_withheld')} also takes any uncollected Medicare tax in Form W-2 box 12, "
                       "codes B and N (not the RRTA part): pass it as uncollected_medicare.")
    if not file_required:
        confirm.append("No Additional Medicare Tax and no withholding to reconcile: Form 8959 need not be filed.")

    inputs = {
        "filing_status": filing_status, "year": year,
        "w2s": [{"box5": str(b5)} for b5 in box5s], "medicare_tax_withheld": str(box6_total),
        "unreported_tips": v["unreported_tips"], "form_8919_wages": v["form_8919_wages"],
        "se_income": [str(x) for x in se_list], "rrta_compensation": [str(c) for c in comp],
        "rrta_additional_medicare_withheld": str(rrta_withheld),
    }
    face = Citation(source=f"Form 8959 ({year}), Additional Medicare Tax, Parts I-V",
                    url=f"https://www.irs.gov/pub/irs-prior/f8959--{year}.pdf")
    instructions = Citation(
        source=f"Instructions for Form 8959 ({year}): Who Must File; line {form_line(pack, _k('se_income'))} / "
               f"self-employment income ('negative amounts shouldn't be considered'); Part "
               f"{form_line(pack, 'f8959.withholding_part')}",
        url=("https://www.irs.gov/pub/irs-pdf/i8959.pdf" if year == 2026
             else f"https://www.irs.gov/pub/irs-prior/i8959--{year}.pdf"),
    )
    return Form8959Result(
        additional_medicare_tax=tax,
        additional_medicare_withholding=v["withholding_total"],
        file_required=file_required,
        threshold=threshold,
        lines=lines,
        independent=dict(lines),
        destinations=destinations,
        confirm=confirm,
        inputs=inputs,
        work=" ".join(parts),
        citation=params.citation,
        citations=[params.citation, face, instructions],
    )


def _pack_fields(year: int):
    from taxfill_core.datadir import formpacks_dir  # noqa: PLC0415
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    path = formpacks_dir() / "federal" / str(year) / FORM_KEY / "pack.yaml"
    if not path.is_file():
        raise ValueError(f"form_8959 REFUSED: no Form 8959 pack ships for {year}, so its lines have no keys. "
                         f"No number is given here.")
    return load_pack(path).fields
