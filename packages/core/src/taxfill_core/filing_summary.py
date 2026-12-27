"""Bottom-line approval gate — dev plan section 2 (step 8) and section 12 (UX 1).

``filing_summary(manifest)`` produces the plain-language per-jurisdiction bottom
line — refund or owed, by when, with deadline + 3-year refund statute-of-
limitations status — that the user APPROVES before anything is printed (step 8).
It is deliberately concise and decision-focused; the how-to-pay / assemble /
mail detail is ``file_and_pay`` (step 9, after approval). Both take the same
:class:`FilingManifestItem` list so the agent passes one structure to both.

This is a review-draft summary: the human approves the bottom line, then signs
and files. Deadline status is computed against ``today`` (override for tests).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.file_and_pay import (
    _F1040X_CITATION,
    _FYC_WAIT,
    _PUB_519_2025_P48,
    FilingManifestItem,
    _as_list,
    _deadline_citation,
    _edition_note,
    _form_1040es_checklist,
    _form_4868_checklist,
    _return_year_conflict,
    _is_1040x,
    _is_amended,
    _is_individual_return,
    _is_nr_form,
    _is_standalone_8843,
    _pack_address_entry,
    _amended_pointer_citations,
    _amended_window,
    _june_window_expiry,
    _refund_window_expiry,
    _STATE_REVENUE_SITES,
)
from taxfill_core.form_names import federal_form, state_form
from taxfill_core.knowledge import Citation, load_knowledge, load_state_knowledge, state_planning_note

__all__ = ["FilingSummaryItem", "FilingSummary", "filing_summary"]


class FilingSummaryItem(BaseModel):
    """The bottom line for one return."""

    model_config = ConfigDict(extra="forbid")

    form: str
    jurisdiction: str
    tax_year: int
    headline: str = Field(description="Plain-language bottom line, e.g. 'Federal 2023: refund $1,600'.")
    refund: int = Field(default=0, ge=0)
    owed: int = Field(default=0, ge=0)
    plain_explanation: str = Field(description="One-sentence why, for a non-expert.")
    deadline_status: str = Field(description="Due date / refund statute-of-limitations status vs today.")
    citations: list[Citation] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class FilingSummary(BaseModel):
    """The whole filing's bottom line, for user approval before printing."""

    model_config = ConfigDict(extra="forbid")

    label: str = "REVIEW DRAFT, not tax advice, for paper filing only — approve the bottom line before printing"
    items: list[FilingSummaryItem] = Field(default_factory=list)
    household_rollup: list[str] = Field(
        default_factory=list,
        description=(
            "H2/N-2: when the manifest labels returns for 2+ taxpayers (an unmarried household is "
            "two taxpayers, one budget), per-person subtotals + the household net + the "
            "two-returns framing. Empty for a single-taxpayer filing."
        ),
    )
    approval_prompt: str = Field(
        default=(
            "Review each bottom line above. This is a draft you approve, sign, and file yourself — "
            "nothing is printed or sent until you say so."
        )
    )


def _money(n: int) -> str:
    return f"${abs(n):,}"


def _payment_form_item(item: FilingManifestItem, known: str | None, today: date, knowledge_dir) -> FilingSummaryItem:
    """Form 4868, a Form 1040-ES voucher, or a federal form name on no list: no return, so no refund, no "withholding
    did not cover your tax" and no late-filing line. Dates and citations are those of the ``file_and_pay`` checklist."""
    owed = -item.bottom_line if item.bottom_line < 0 else 0
    if known is None:
        return FilingSummaryItem(
            form=item.form, jurisdiction="federal", tax_year=item.tax_year,
            headline=f"Federal {item.tax_year}: '{item.form}' is not a form this summary knows",
            plain_explanation="This summary covers returns; it cannot say what this form pays, claims or changes.",
            deadline_status="Not known: read the due date in the form's own instructions "
                            "(https://www.irs.gov/forms-instructions).",
            notes=[f"The manifest gives it a bottom line of {_signed(item.bottom_line)}."] if item.bottom_line else [],
        )
    if known == "4868":
        checklist = _form_4868_checklist(item, knowledge_dir)
        headline = f"Federal {item.tax_year}: Form 4868, more time to file" + (
            f", with a payment of {_money(owed)}" if owed else ", no payment")
        when = [*checklist.deadlines[:1], *checklist.deadlines[1:][-1:]]
        plain = "It moves the date to file the return, not the date to pay the tax."
    else:
        checklist = _form_1040es_checklist(item, known, today)
        headline = f"Federal {item.tax_year}: Form {known}, estimated tax payment" + (
            f" of {_money(owed)}" if owed else "")
        when = [d for d in checklist.deadlines if d.startswith(("With", "All ", "The next"))]
        plain = f"A payment toward your {item.tax_year} tax before the return is due; the return counts it as paid."
    conflicts = [n for n in checklist.notes if n.startswith(("The form name", "taxfill has not read"))]
    paid = ["Already paid online — keep the confirmation number."] if owed and item.paid_online else []
    return FilingSummaryItem(
        form=item.form, jurisdiction="federal", tax_year=item.tax_year, headline=headline, owed=owed,
        plain_explanation=plain,
        deadline_status=" ".join(when) or "Not known: read the due dates on the form of that year.",
        citations=checklist.citations, notes=[*conflicts, *paid],
    )


def _federal_item(item: FilingManifestItem, today: date, knowledge_dir) -> FilingSummaryItem:
    known = federal_form(item.form)
    if known in (None, "4868", "1040-ES", "1040-ES (NR)"):
        return _payment_form_item(item, known, today, knowledge_dir)
    try:
        pack = load_knowledge("federal", item.tax_year, knowledge_dir)
    except FileNotFoundError:
        pack = None
    if _is_standalone_8843(item):
        return _standalone_8843_item(item, today, pack)
    if _is_amended(item) and (_is_1040x(item.form) or _is_individual_return(item.form)):
        return _amended_federal_item(item, today, pack)
    citations: list[Citation] = []
    notes: list[str] = []
    refund = item.bottom_line if item.bottom_line > 0 else 0
    owed = -item.bottom_line if item.bottom_line < 0 else 0

    if refund:
        # No paper-check promise: the IRS is phasing paper refund checks out
        # (irs.gov/ModernPayments; file_and_pay carries the full note and citation).
        how = (
            " (direct deposit)"
            if item.direct_deposit
            else " (no direct deposit requested — paper refund checks are being phased out; see file_and_pay)"
        )
        headline = f"Federal {item.tax_year}: refund {_money(refund)}{how}"
        plain = "You get money back because more tax was withheld/paid during the year than you actually owe."
    elif owed:
        headline = f"Federal {item.tax_year}: you owe {_money(owed)}"
        plain = "You owe because the tax withheld/paid during the year did not cover your total tax."
        if item.paid_online:
            notes.append("Already paid online — keep the confirmation number.")
    else:
        headline = f"Federal {item.tax_year}: balanced — no refund, nothing owed"
        plain = "Your withholding/payments matched your tax almost exactly."

    deadline_status = ""
    if pack is not None and pack.deadlines is not None:
        d = pack.deadlines
        citations.append(_deadline_citation(d, _is_nr_form(item.form)))
        due = d.filing_due_date
        if refund:
            sol = d.refund_statute_of_limitations
            # TY2025 audit F1: April 15, or the day a postponement moved the due date to; a weekend moves nothing.
            expiry = _refund_window_expiry(item.tax_year, due, sol.years_from_filing)
            june = _june_window_expiry(item.tax_year, d, sol.years_from_filing) if _is_nr_form(item.form) else None
            if today.isoformat() <= expiry:
                deadline_status = (
                    f"Original due date {due}. Refund claim window is open until ~{expiry} "
                    f"({sol.years_from_filing}-year statute of limitations); file before then or the refund is forfeited."
                )
            elif june and today.isoformat() <= june:
                deadline_status = (
                    f"⚠ Refund claim window ended ~{expiry} if you had wages subject to U.S. withholding; without them the "
                    f"return was due on June 15 and the window is open until ~{june} ({sol.authority})."
                )
                june = None
            else:
                expiry, june = june or expiry, None
                deadline_status = (
                    f"⚠ Refund statute of limitations CLOSED ~{expiry} ({sol.authority}); a refund for "
                    f"{item.tax_year} is likely forfeited — confirm before relying on it."
                )
            if june:
                deadline_status += f" With no wages subject to U.S. withholding (due June 15) it is open until ~{june}."
        else:
            if today.isoformat() <= due:
                deadline_status = f"Due {due}."
            else:
                deadline_status = (
                    f"Past the {due} due date — late-filing/late-payment penalties and interest accrue "
                    f"from then and the IRS will bill them separately (expect that letter)."
                )
    else:
        notes.append(
            f"Deadline/statute-of-limitations data for {item.tax_year} is not in the knowledge pack — "
            f"confirm dates on irs.gov."
        )

    if item.dual_status:
        # P-045 audit: the bounded truth at the approval gate — who figured this dual-status bottom line, and that it
        # goes on paper; an elected First-Year Choice waits for the 2026 substantial presence test.
        notes.insert(0, _dual_status_summary_note(item))
        citations.append(_PUB_519_2025_P48)
        if item.first_year_choice:
            deadline_status = (f"{_FYC_WAIT} Then: {deadline_status}" if deadline_status else _FYC_WAIT)
    return FilingSummaryItem(
        form=item.form, jurisdiction="federal", tax_year=item.tax_year, headline=headline,
        refund=refund, owed=owed, plain_explanation=plain, deadline_status=deadline_status,
        citations=citations, notes=notes,
    )


_E_FILE_2025 = ("Pub 519 (2025) p. 48: \"Dual-status taxpayers cannot e-file their U.S. income tax return for tax year "
                "2025.\"")


def _dual_status_summary_note(item: FilingManifestItem) -> str:
    """A dual-status bottom line: prepared by calc op dual_status_return (TY2025 wage-only) or not by taxfill."""
    if item.dual_status_prepared_by:
        return (f"Dual-status {item.tax_year} return PREPARED by calc op dual_status_return inside its TY2025 wage-only "
                f"scope (U.S.-source W-2 wages, single or married filing separately, itemized deductions only, no "
                f"credits): a paper Form {item.form} \"Dual Status Return\" with its unsigned statement. "
                f"{_E_FILE_2025}")
    return (f"Dual-status {item.tax_year} return NOT prepared by taxfill (only calc op dual_status_return's TY2025 "
            f"wage-only return is): this bottom line is yours or your preparer's, not a figure taxfill checked. "
            f"{_E_FILE_2025}")


def _amended_federal_item(item: FilingManifestItem, today: date, pack) -> FilingSummaryItem:
    """Form 1040-X (Phase K JK27): the change in the bottom line, and the amended-return time limits.

    Before JK27 an amended item read as an original return: "you owe because the tax withheld did not cover your
    total tax", and "Past the <original> due date — late-filing/late-payment penalties" for a timely original.
    """
    y = item.tax_year
    refund = item.bottom_line if item.bottom_line > 0 else 0
    owed = -item.bottom_line if item.bottom_line < 0 else 0
    citations: list[Citation] = [_F1040X_CITATION]
    notes: list[str] = []
    due = pack.deadlines.filing_due_date if pack is not None and pack.deadlines is not None else None
    applied = item.applied_to_estimated_tax
    # JX1: Form 1040-X line 23 (Instructions for Form 1040-X, Line 23: "No interest will be paid on this amount." and
    # "You can't change your election to apply part or all of the overpayment on line 21 to next year's estimated tax.")
    applied_text = (f"; {_money(applied)} applied to next year's estimated tax (no interest; the election can't be "
                    f"changed)" if applied else "")
    if refund:
        headline = (f"Federal {y}, amended (Form 1040-X): a further refund of {_money(refund)} (by check if filed on "
                    f"paper){applied_text}")
        plain = f"The corrected {y} return comes out more in your favor, so the IRS refunds the difference, with any interest it figures."
        deadline_status = (
            "Refund claim window: file Form 1040-X within 3 years after the original return was filed or 2 years "
            "after the tax was paid, whichever is later (Form 1040-X instructions, When To File)."
        )
        # An original filed early or on time "is considered filed on the due date (generally April 15)" (Form
        # 1040-X instructions, When To File).
        corrected = next((a for a in item.attached_forms if _is_individual_return(a)), None)
        if corrected is None and _is_individual_return(item.form):
            corrected = item.form
        expiry, last, more = _amended_window(y, pack.deadlines if pack is not None else None, corrected)
        if today.isoformat() <= last:
            deadline_status += f" For an original filed by April 15 that is ~{expiry}.{more}"
            if today.isoformat() > expiry:
                deadline_status = (f"⚠ The 3-year window closed ~{expiry} for an original filed by April 15, outside "
                                   f"what is named below. {deadline_status}")
        else:
            deadline_status = (
                f"⚠ For an original filed by April 15 the 3-year window closed ~{expiry}; the refund survives only "
                f"if the original was filed later or the tax was paid within the last 2 years — confirm before "
                f"relying on it.{more} " + deadline_status
            )
    elif owed:
        headline = f"Federal {y}, amended (Form 1040-X): you owe {_money(owed)} more"
        plain = f"The corrected {y} return leaves you owing more; you owe the difference."
        since = f" from the original {due} due date" if due else ""
        if due:
            citations.append(pack.deadlines.citation)
        until = "until it was paid (you paid online)." if item.paid_online else (
            "until it is paid (Form 1040-X instructions, Interest and Penalties); pay with the amended return or sooner.")
        deadline_status = f"Interest on the additional tax runs{since} {until}"
        if item.paid_online:
            notes.append("Already paid online — keep the confirmation number.")
    elif applied:
        headline = f"Federal {y}, amended (Form 1040-X): no further refund{applied_text}"
        plain = (f"The corrected {y} return comes out more in your favor, and the whole difference goes to next "
                 f"year's estimated tax.")
        deadline_status = (
            "Refund claim window: file Form 1040-X within 3 years after the original return was filed or 2 years "
            "after the tax was paid, whichever is later (Form 1040-X instructions, When To File)."
        )
    else:
        headline = f"Federal {y}, amended (Form 1040-X): no change in the amount owed or refunded"
        plain = "The correction does not change the amount you owe or are refunded."
        deadline_status = "No refund or balance due changes; file Form 1040-X to put the corrected return on record."
    if item.dual_status:
        notes.insert(0, "Amending a dual-status return is NOT prepared by taxfill (calc ops form_1040x and amend_1040nr "
                        "refuse it): this bottom line is yours or your preparer's, not a figure taxfill checked.")
    elif item.original_form is not None and (
            _is_nr_form(item.original_form) or any(_is_nr_form(a) for a in item.attached_forms)):
        notes.append("Paper Form 1040-X for a Form 1040-NR (or a switch between Form 1040 and Form 1040-NR): the "
                     "1040-X carries only your identity and Part II; the corrected return behind it carries the "
                     "figures (Instructions for Form 1040-X (Rev. December 2025) p. 2). This bottom line is the "
                     "review-only reconciliation, never written on page 1.")
    return FilingSummaryItem(
        form=item.form, jurisdiction="federal", tax_year=y, headline=headline, refund=refund, owed=owed,
        plain_explanation=plain, deadline_status=deadline_status, citations=citations, notes=notes,
    )


def _standalone_8843_item(item: FilingManifestItem, today: date, pack) -> FilingSummaryItem:
    """Form 8843 filed by itself: an information return — no tax due, no refund,
    and NO monetary late penalties. The stake of filing late is losing the
    exempt-individual day exclusion the form documents (Form 8843 instructions),
    so the summary must not threaten late-payment penalties or interest."""
    citations: list[Citation] = []
    notes: list[str] = []
    headline = f"Federal {item.tax_year}: Form 8843 — information return, no tax due"
    plain = (
        "Form 8843 documents your exempt-individual days (it reports information only) — there is no tax to pay "
        "and no refund to claim."
    )
    # The pack's standalone-8843 entry carries the Form 8843 instructions citation.
    _, addr_citation = _pack_address_entry(pack, "f8843_standalone")
    if addr_citation:
        citations.append(addr_citation)
    deadline_status = ""
    if pack is not None and pack.deadlines is not None:
        d = pack.deadlines
        citations.append(_deadline_citation(d, is_nr=True))
        due = getattr(d, "nonwage_1040nr_due_date", None) or d.filing_due_date
        if today.isoformat() <= due:
            deadline_status = f"File by {due} — a standalone Form 8843 follows the Form 1040-NR due date."
        else:
            deadline_status = (
                f"Past the {due} due date — no tax is due on this information return, so there are no late-filing/"
                f"late-payment penalties or interest; file it as soon as possible, because filing late can cost "
                f"you the exempt-individual day exclusion it claims (Form 8843 instructions)."
            )
    else:
        notes.append(
            f"Deadline data for {item.tax_year} is not in the knowledge pack — a standalone Form 8843 follows "
            f"the Form 1040-NR due date; confirm it on irs.gov."
        )
    return FilingSummaryItem(
        form=item.form, jurisdiction="federal", tax_year=item.tax_year, headline=headline,
        refund=0, owed=0, plain_explanation=plain, deadline_status=deadline_status,
        citations=citations, notes=notes,
    )


def filing_summary(
    manifest: list[FilingManifestItem],
    *,
    today: date | None = None,
    knowledge_dir: str | Path | None = None,
) -> FilingSummary:
    """Produce the per-jurisdiction bottom line for user approval before printing.

    Args:
        manifest: one :class:`FilingManifestItem` per finished return (same input
            as ``file_and_pay``).
        today: date used for deadline/statute-of-limitations status; defaults to
            the current date. Pass explicitly for deterministic output/tests.
        knowledge_dir: override the knowledge directory.

    Returns:
        A :class:`FilingSummary`: one concise bottom line per return + an
        approval prompt. Federal items resolve deadlines from the cited pack;
        a state item gets its bottom line plus the deadline and notes from its
        state knowledge pack (a confirm-at-the-DOR note where the pack has none).

    Raises:
        ValueError: an empty manifest.
    """
    if not manifest:
        raise ValueError("filing_summary needs at least one return in the manifest")
    today = today or date.today()
    items: list[FilingSummaryItem] = []
    for item in manifest:
        conflict = _return_year_conflict(item)
        if conflict:
            items.append(FilingSummaryItem(
                form=item.form, jurisdiction=item.jurisdiction, tax_year=item.tax_year,
                headline=f"'{item.form}' and tax_year {item.tax_year} are two years: {_signed(item.bottom_line)}",
                refund=max(item.bottom_line, 0), owed=max(-item.bottom_line, 0),
                plain_explanation="The amount belongs to one of the two years; this summary cannot tell to which.",
                deadline_status="Not known: the due date depends on the year of the return.", notes=[conflict],
            ))
        elif item.jurisdiction == "federal":
            made = _federal_item(item, today, knowledge_dir)
            items.append(made.model_copy(update={"notes": [*_edition_note(item), *made.notes]}))
        else:
            items.append(_state_item(item, knowledge_dir))
    return FilingSummary(items=items, household_rollup=_household_rollup(manifest))


def _household_rollup(manifest: list[FilingManifestItem]) -> list[str]:
    """H2/N-2: per-person subtotals + the household net, when returns are labeled.

    The modal international-student household is an unmarried couple: TWO
    taxpayers, two returns, one budget. The roll-up is the household budget
    view, with the framing that stops the wrong conclusions: each person signs
    and files only their own return, and one person's refund never nets against
    the other's balance due at the IRS."""
    labeled = [m for m in manifest if m.taxpayer]
    people = sorted({m.taxpayer for m in labeled})
    if len(people) < 2:
        return []
    lines: list[str] = []
    for person in people:
        theirs = [m for m in labeled if m.taxpayer == person]
        subtotal = sum(m.bottom_line for m in theirs)
        parts = ", ".join(f"{m.form} {m.tax_year} ({m.jurisdiction}) {_signed(m.bottom_line)}" for m in theirs)
        lines.append(f"{person}: {parts} -> subtotal {_signed(subtotal)}")
    unlabeled = [m for m in manifest if not m.taxpayer]
    if unlabeled:
        lines.append(
            f"{len(unlabeled)} return(s) carry no taxpayer label and are EXCLUDED from the roll-up — "
            f"label every return when you want the household view."
        )
    household = sum(m.bottom_line for m in labeled)
    lines.append(f"HOUSEHOLD net (labeled returns): {_signed(household)}")
    lines.append(
        "One budget, TWO taxpayers: each person signs and files only their own return(s), and a "
        "refund on one return never offsets a balance due on the other person's — pay each balance "
        "due in full; the household net is a budgeting number, not an IRS position."
    )
    return lines


def _signed(n: int) -> str:
    return f"+{_money(n)} refund" if n > 0 else (f"-{_money(n)} owed" if n < 0 else "$0 balanced")


def _state_item(item: FilingManifestItem, knowledge_dir) -> FilingSummaryItem:
    refund = item.bottom_line if item.bottom_line > 0 else 0
    owed = -item.bottom_line if item.bottom_line < 0 else 0
    state = item.jurisdiction.split("/", 1)[1].upper() if "/" in item.jurisdiction else item.jurisdiction
    head = (f"{state} {item.tax_year}: refund {_money(refund)}" if refund
            else (f"{state} {item.tax_year}: you owe {_money(owed)}" if owed else f"{state} {item.tax_year}: balanced"))
    code = item.jurisdiction.split("/", 1)[1] if "/" in item.jurisdiction else ""
    citations, notes, deadline_status = [], [], "Confirm the state deadline at the state DOR."
    amended = _is_amended(item)
    if amended:
        head = head.replace(f"{state} {item.tax_year}:", f"{state} {item.tax_year}, amended ({item.form}):", 1)
        site = _STATE_REVENUE_SITES.get(state)
        where = f" on the {state} revenue department's site ({site})" if site else ""
        deadline_status = (
            f"An amended return's time limit is not the original due date: confirm it in the {state} instructions "
            f"for amended returns{where}."
        )
    try:
        sk = load_state_knowledge(code, item.tax_year, knowledge_dir)
        planning = state_planning_note(item.tax_year, knowledge_dir)
        if planning:
            notes.append(planning)
        am = getattr(sk, "amended_return", None) or {}
        dl = {} if amended else (getattr(sk, "deadlines", None) or {})
        if amended and not am:
            citations.extend(_amended_pointer_citations(state))
        if amended and am:
            timing = _as_list(am.get("timing"))
            if timing:
                deadline_status = " ".join(timing)
            for raw in [am.get("citation"), *(am.get("citations") or [])]:
                if isinstance(raw, dict):
                    citations.append(Citation(**raw))
        kind, other = ("resident", None) if amended else state_form(state, item.form, getattr(sk, "forms", None))
        if kind == "unknown":
            head = f"{state} {item.tax_year}, {item.form}: " + (
                f"a payment of {_money(owed)}" if owed else f"{_signed(item.bottom_line)} in the manifest")
            notes.append(f"'{item.form}' is not a {state} income tax return this summary knows; see file_and_pay.")
        if other is not None and other.refund_only:
            dl = {}
            deadline_status = f"{state} {other.label} prints no due date: confirm the refund-claim limit at the state DOR."
        if dl.get("filing_due_date"):
            deadline_status = (f"Due {dl['filing_due_date']}." if kind != "unknown" else
                               f"The {state} income tax return is due {dl['filing_due_date']}; this form prints its own "
                               f"date.")
            if dl.get("verification"):
                notes.append(f"Deadline: {dl['verification']}")
            if dl.get("citation"):
                citations.append(Citation(**dl["citation"]))
        if kind != "unknown" and not sk.conforms_to_federal_treaties:
            notes.append(f"If any income was exempt from federal tax under a treaty: {state} does not conform to "
                         f"federal tax treaties — that income is still taxable to {state}.")
    except FileNotFoundError:
        from taxfill_core.statescope import _load_no_income_tax

        no_tax, _ = _load_no_income_tax(knowledge_dir)
        if code.upper() in no_tax:
            deadline_status = f"{state} levies no personal income tax — no state return to file."
            notes.append(deadline_status)
        else:
            notes.append(f"No '{item.jurisdiction}' knowledge pack for {item.tax_year} yet — confirm the bottom line and deadline at the state DOR.")
    return FilingSummaryItem(
        form=item.form, jurisdiction=item.jurisdiction, tax_year=item.tax_year, headline=head,
        refund=refund, owed=owed, plain_explanation="State bottom line — review against your state return.",
        deadline_status=deadline_status, citations=citations, notes=notes,
    )
