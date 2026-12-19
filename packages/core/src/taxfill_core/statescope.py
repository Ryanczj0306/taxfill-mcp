"""State filing scope — dev plan section 6 (the state scoping tool).

``state_scope(profile, year)`` reads where the user lived and worked that year
(the profile's state footprint) and returns, for each state touched, whether a
return is required, in what role (resident / part-year / nonresident), which
forms, candidate benefits, and any warnings. No-income-tax states resolve to
"nothing to file". Multi-state income ALLOCATION stays agent+user judgment;
this tool provides the scoping, the rules, and the warnings.

Critically: a treaty filer always gets an explicit treaty-conformity line per
income-tax state. A state that does not conform to federal tax treaties
(California) gets a loud warning — federally treaty-exempt income is still
taxable there. A CONFORMING state (e.g. Virginia) gets the positive note that
the treaty-exempt amount stays excluded, plus the pack's researched
``treaty_note`` caveat — so "evaluated: conforms" is never silent.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from taxfill_core.datadir import knowledge_dir
from taxfill_core.knowledge import Citation, StateKnowledge, load_state_knowledge
from taxfill_core.schemas.profile import Profile

__all__ = ["StateFiling", "StateScopeResult", "state_scope"]

FilingRole = Literal["resident", "part_year", "nonresident", "none"]

# Every treaty-conformity warning opens with this, so a treaty statement is never
# confused with an IRC/deduction conformity statement in the same warnings list
# (see the block comment where it is used). Consumers key on the prefix.
_TREATY_CONFORMITY_PREFIX = "Treaty conformity —"


class StateFiling(BaseModel):
    """The scope answer for one state."""

    model_config = ConfigDict(extra="forbid")

    state: str
    income_tax: bool = Field(description="Whether the state levies a broad personal income tax.")
    filing_role: FilingRole
    must_file: bool
    forms: list[str] = Field(default_factory=list)
    reason: str
    benefits_candidates: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)


class StateScopeResult(BaseModel):
    """Per-state scope for one tax year."""

    model_config = ConfigDict(extra="forbid")

    year: int
    states: list[StateFiling] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _repo_knowledge_dir() -> Path:
    return knowledge_dir()


def _load_no_income_tax(base_dir):
    base = Path(base_dir) if base_dir is not None else _repo_knowledge_dir()
    path = base / "states" / "no_income_tax.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
    out: dict[str, dict] = {}
    for entry in raw.get("none", []) or []:
        out[entry["state"].upper()] = {"kind": "none", **entry}
    for entry in raw.get("wages_only_exempt", []) or []:
        out[entry["state"].upper()] = {"kind": "wages_only", **entry}
    return out, raw.get("citation")


def _no_tax_citations(st: str, info: dict) -> list[Citation]:
    """A no-income-tax entry's own ``citation`` when it has one, plus its revenue-department page when that page is on
    a government host.

    Florida's Department of Revenue is at floridarevenue.com, which the Citation's government-host rule rejects: the
    old one-liner built the Citation anyway, so state_scope raised a ValidationError for every Florida resident in every
    year (Phase K JK27; the JK21 golden _no_income_tax.json had recorded the error). The entry now cites the Florida
    Constitution on flsenate.gov, and the revenue site is named in the reason text instead.
    """
    cites: list[Citation] = []
    raw = info.get("citation")
    # one ``citation``, or a ``citations`` list when one source cannot carry the whole note (WA, Phase K JK5)
    more = info.get("citations") or []
    for entry in ([raw] if isinstance(raw, dict) else []) + ([more] if isinstance(more, dict) else list(more)):
        if isinstance(entry, dict):
            cites.append(Citation(**entry))
    dor = info.get("dor") or ""
    if dor.startswith("http"):
        try:
            # ``dor_name`` names a revenue office that is not a "Department of Revenue" (TX: the Comptroller, JR1).
            cites.append(Citation(source=info.get("dor_name") or f"{st} Department of Revenue", url=dor))
        except ValidationError:
            pass
    return cites


def _days_lived_in_year(periods, year: int) -> int:
    """Days a set of residence periods cover within the calendar year.

    Periods are clamped to the year, then MERGED into disjoint intervals before
    counting — so overlapping or duplicated intake periods (two interviews, a
    corrected move date) don't inflate the count and mislabel a part-year
    resident as a full-year resident. Adjacent days (one period ends, the next
    starts the next day) count as continuous coverage.
    """
    jan1, dec31 = date(year, 1, 1), date(year, 12, 31)
    clamped = []
    for p in periods:
        start = max(p.start, jan1)
        end = min(p.end or dec31, dec31)  # ongoing period -> through year end
        if end >= start:
            clamped.append((start, end))
    clamped.sort()
    days, cur_start, cur_end = 0, None, None
    for s, e in clamped:
        if cur_end is None or s > cur_end + timedelta(days=1):  # gap -> new interval
            if cur_end is not None:
                days += (cur_end - cur_start).days + 1
            cur_start, cur_end = s, e
        else:  # overlapping or adjacent -> extend
            cur_end = max(cur_end, e)
    if cur_end is not None:
        days += (cur_end - cur_start).days + 1
    return days


def _is_treaty_filer(profile: Profile) -> bool:
    ident = profile.identity
    us_person_false = ident is not None and ident.us_person is not None and ident.us_person.value is False
    has_visa = profile.immigration is not None and bool(profile.immigration.visa_timeline)
    return us_person_false or has_visa


def state_scope(profile: Profile, year: int, *, base_dir: str | Path | None = None) -> StateScopeResult:
    """Scope the state returns for one tax year from the profile's state footprint.

    Args:
        profile: the intake profile; ``state_footprint[year]`` (where the user
            lived/worked, with date ranges) drives scoping.
        year: tax year.
        base_dir: override the knowledge directory.

    Returns:
        A :class:`StateScopeResult`: one :class:`StateFiling` per state touched
        (resident/part-year/nonresident/none, must_file, forms, candidate
        benefits, warnings), plus notes. No state footprint yields an empty
        result with a note to collect it.
    """
    footprint = profile.state_footprint.get(year)
    notes: list[str] = []
    if footprint is None:
        return StateScopeResult(
            year=year,
            notes=[f"No state footprint for {year} — ask where the user lived and worked that year "
                   f"(date ranges); that drives which states require a return."],
        )

    lived_by_state: dict[str, list] = {}
    for p in footprint.lived:
        lived_by_state.setdefault(p.state.upper(), []).append(p)
    worked_states = {p.state.upper() for p in footprint.worked}
    touched = (set(lived_by_state) | worked_states) - {"ABROAD"}
    if not touched:
        notes.append("Footprint is entirely abroad — no U.S. state return indicated.")

    no_tax, no_tax_cite = _load_no_income_tax(base_dir)
    year_len = 366 if calendar.isleap(year) else 365
    treaty_filer = _is_treaty_filer(profile)

    out: list[StateFiling] = []
    for st in sorted(touched):
        lived_days = _days_lived_in_year(lived_by_state.get(st, []), year)
        full_year = lived_days >= year_len  # covered every day (vs reached via the edge slack)
        if lived_days >= year_len - 3:  # whole year (a few days' slack for date-edge rounding)
            role: FilingRole = "resident"
        elif lived_days > 0:
            role = "part_year"
        elif st in worked_states:
            role = "nonresident"
        else:
            role = "none"

        # No-income-tax states: nothing to file (with the narrow caveats flagged).
        if st in no_tax:
            info = no_tax[st]
            cites = _no_tax_citations(st, info)
            if info["kind"] == "none":
                reason = f"{st} levies no personal income tax — no state return required."
                if info.get("dor") and not any(c.url == info["dor"] for c in cites):
                    reason += f" Revenue department: {info['dor']}"
                warnings = []
            else:
                reason = f"{st} does not tax wages — generally no return required."
                warnings = [info["note"]] if info.get("note") else []
            out.append(StateFiling(
                # neither kind levies a BROAD personal income tax; WA's capital-gains and NH's old interest and
                # dividends taxes ride in the warning (Phase K JK5: WA read income_tax true beside "does not tax wages")
                state=st, income_tax=False, filing_role="none",
                must_file=False, forms=[], reason=reason, warnings=warnings, citations=cites,
            ))
            continue

        # Income-tax state: try the state knowledge pack for forms/credits/treaty conformity.
        try:
            sk: StateKnowledge | None = load_state_knowledge(st.lower(), year, base_dir)
        except FileNotFoundError:
            sk = None

        forms: list[str] = []
        benefits: list[str] = []
        warnings = []
        cites = []
        if sk is not None:
            forms_block = getattr(sk, "forms", None) or {}
            if role == "resident" and forms_block.get("resident"):
                forms = [forms_block["resident"]] + ([forms_block["schedule"]] if forms_block.get("schedule") else [])
            elif role in ("part_year", "nonresident") and forms_block.get("part_year_or_nonresident"):
                forms = [forms_block["part_year_or_nonresident"]] + ([forms_block["schedule"]] if forms_block.get("schedule") else [])
            for c in getattr(sk, "credits", None) or []:
                if isinstance(c, dict) and c.get("name"):
                    benefits.append(c["name"] + (f" — {c['eligibility']}" if c.get("eligibility") else ""))
            # Surface the credits caveat alongside the benefits (some CA credit
            # dollar limits could not be independently re-verified — see the pack).
            cv = getattr(sk, "credits_verification", None)
            if benefits and cv:
                warnings.append(f"Credit amounts/limits are not independently verified: {cv}")
            # Treaty conformity: a treaty filer always gets an explicit line, so
            # "evaluated: conforms" is distinguishable from "never evaluated" —
            # silence used to leave the pack's researched treaty_note dead data.
            #
            # The line is PREFIXED because "conformity" is not one question. A state
            # can conform to federal TREATY treatment while decoupling from the
            # federal Code for deductions (North Carolina 2025 does exactly that,
            # and its law-change warning says "does not conform to the federal
            # standard deduction"). Unlabelled, the two lines sit next to each other
            # reading as a contradiction — the wrong-law hazard this whole surface
            # exists to prevent. The prefix is also what consumers/tests key on,
            # instead of grepping free text for "does not conform".
            if treaty_filer:
                treaty_note = getattr(sk, "treaty_note", None)
                if not sk.conforms_to_federal_treaties:
                    warnings.append(
                        f"{_TREATY_CONFORMITY_PREFIX} {st} does NOT conform to federal tax treaties: income "
                        f"exempt from federal tax under a treaty is STILL taxable by {st}. Do not carry a "
                        f"federal treaty exclusion onto the state return. (This is about TREATY conformity "
                        f"only — a state's Internal Revenue Code conformity date and its deduction/credit "
                        f"conformity are separate questions; see any law-change lines below.)"
                        + (f" State note: {treaty_note}" if treaty_note else "")
                    )
                else:
                    warnings.append(
                        f"{_TREATY_CONFORMITY_PREFIX} {st} conforms to federal treaty treatment — income "
                        f"exempt from federal tax under a treaty is also excluded from {st} income (it flows "
                        f"through the federal starting point; do not add it back on the {st} return). (This is "
                        f"about TREATY conformity only — a state can conform on treaties while DECOUPLING "
                        f"from the federal Code for deductions or credits; see any law-change lines below.)"
                        + (f" State note: {treaty_note}" if treaty_note else "")
                    )
            # DEV_PLAN §7.2: enacted-law deltas ship as typed data, and the scope
            # answer surfaces every UNMODELED one — the engine will not compute
            # it, so the caller must know their inputs have to carry it.
            for change in sk.effective_law_changes:
                if change.modeled:
                    continue
                lookup = f" Resolve via: {change.lookup_path}" if (change.lookup_path or "").strip() else ""
                warnings.append(
                    f"Law change NOT modeled by the engine (status {change.status}): "
                    f"{change.description.strip()}{lookup}"
                )
                cites.append(change.citation)
            if sk.citation:
                cites.append(sk.citation)
            # The role's own form, cited (JK27, 2026-10-16). A pack's top-level citation is its RESIDENT
            # booklet, so a part-year or nonresident filer named a different form got no pointer to it:
            # Virginia's entry named Form 760PY ("As a general rule, part-year residents file Form 760PY",
            # 2025 Form 760PY Instructions, p. 7) and Form 763 ("Nonresidents File Form 763", 2025 Form 763
            # Instructions, p. 7) but cited only the Form 760 instructions. ``forms.citations.<role>`` lists
            # the citations for that role's form; they are added for that role only.
            role_cites = forms_block.get("citations") or {}
            for c in role_cites.get(role) or []:
                cites.append(Citation.model_validate(c))
            # Phase K-W JW2b (walkthrough finding P1-08): the pack's cited adjustment entries (California: the HSA
            # and U.S. obligation lines of Schedule CA (540)), for the roles whose schedule was read. The walkthrough
            # agent found line 1h only by reading the booklet; a part-year or nonresident filer files another
            # schedule, which the block does not describe.
            adjustments = sk.adjustments
            if adjustments is not None and role in adjustments.roles:
                warnings.append(adjustments.scope_warning(st, year))
                cites.extend([adjustments.citation, *adjustments.citations])
        else:
            notes.append(f"No {st} knowledge pack for {year} yet — confirm the filing requirement, forms, and "
                         f"credits at the state DOR before filing.")

        must_file = role in ("resident", "part_year", "nonresident")
        resident_reason = (
            f"Lived in {st} all of {year} — file a resident return on income from all sources."
            if full_year else
            f"Lived in {st} essentially all of {year} (a few days short — confirm it was not a part-year "
            f"move) — likely a resident return on income from all sources."
        )
        reason = {
            "resident": resident_reason,
            "part_year": f"Lived in {st} part of {year} — file a part-year return on income while a resident (plus {st}-source income while not).",
            "nonresident": f"Worked in {st} in {year} without living there — file a nonresident return on {st}-source income.",
            "none": f"{st} appears in the footprint but with no residence or work days in {year}.",
        }[role]
        if not forms and must_file:
            forms = ["(see state DOR — resident vs nonresident form)"]
        out.append(StateFiling(
            state=st, income_tax=True, filing_role=role, must_file=must_file, forms=forms,
            reason=reason, benefits_candidates=benefits, warnings=warnings, citations=cites,
        ))

    # H3 (N-3): the remote-work second-state trap. A work period may carry the
    # EMPLOYER's state when it differs from where the work was performed; a
    # convenience-of-the-employer state can source those wages to the employer's
    # state — a nonresident return the physical footprint alone never reveals.
    # No pack carries convenience rules yet, so this stays a loud verify-at-DOR
    # warning, never an asserted must_file.
    employer_exposure: dict[str, set[str]] = {}
    for p in footprint.worked:
        if not p.employer_state:
            continue
        emp = p.employer_state.upper()
        if emp in (p.state.upper(), "ABROAD"):
            continue
        info = no_tax.get(emp)
        if info is not None:  # employer sits in a state that does not tax wages — nothing to source into
            continue
        employer_exposure.setdefault(emp, set()).add(p.state.upper())
    filings_by_state = {f.state: f for f in out}
    for emp, worked_from in sorted(employer_exposure.items()):
        # A pack that carries the employer state's convenience rule upgrades the
        # generic verify-at-DOR warning to the state's actual CITED rule.
        rule = None
        try:
            emp_sk = load_state_knowledge(emp.lower(), year, base_dir)
            rule = emp_sk.convenience_rule
        except FileNotFoundError:
            pass
        if rule is not None:
            warning = (
                f"Remote-work trap: work performed from {', '.join(sorted(worked_from))} for an employer "
                f"sitting in {emp}, and {emp} HAS a convenience-of-the-employer sourcing rule. "
                f"{rule.summary.strip()} Trigger: {rule.trigger.strip()}"
                + (f" Exceptions: {rule.exceptions.strip()}" if rule.exceptions.strip() else "")
                + f" [{rule.citation.source.strip()} — {rule.citation.url}] If the rule reaches these wages, "
                  f"a NONRESIDENT {emp} return is required that the physical footprint alone never shows."
            )
        else:
            warning = (
                f"Remote-work trap: work performed from {', '.join(sorted(worked_from))} for an employer "
                f"sitting in {emp}. If {emp} applies a convenience-of-the-employer sourcing rule (New York's "
                f"is the best-known), it can source those wages to {emp} and require a NONRESIDENT {emp} "
                f"return that the physical footprint alone never shows — and the W-2's Box 15 often already "
                f"names {emp}. This {emp} pack year carries no researched convenience rule: verify {emp}'s "
                f"nonresident wage-sourcing rule at its DOR before assuming no {emp} filing."
            )
        if emp in filings_by_state:
            filings_by_state[emp].warnings.append(warning)
            if rule is not None:
                filings_by_state[emp].citations.append(rule.citation)
        else:
            notes.append(warning)

    notes.append("Multi-state income allocation (which dollars belong to which state) is your and the user's "
                 "judgment; this tool scopes the returns and supplies the rules/warnings, not the allocation.")
    return StateScopeResult(year=year, states=out, notes=notes)
