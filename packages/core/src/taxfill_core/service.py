"""What every front end needs on top of the engine: the MCP server, the CLI and the local web app.

These helpers began in the MCP server. They hold rules a second front end must not restate
differently: which pack a form key loads, when a fill is refused, how a verdict reads, what a
planning-only year's figures must carry, and how a validation error is told without its input.
No MCP or web framework is imported here.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError

from taxfill_core.discovery import is_form_key, load_form_pack
from taxfill_core.handfill import hand_fill_pack_path, load_hand_fill_pack
from taxfill_core.knowledge import provisional_marker
from taxfill_core.schemas.handfill import HandFillPack
from taxfill_core.verify import VerifyReport

__all__ = [
    "load_any_pack",
    "overlay_report_summary",
    "refuse_unfillable_pack",
    "report_summary",
    "stamp_provisional",
    "validation_problems",
]


def _dump(model: BaseModel) -> Any:
    return model.model_dump(mode="json")


def load_any_pack(form: str, year: int, jurisdiction: str):
    """An AcroForm pack, or — when only a ``handfill.yaml`` ships for the key — the hand-fill pack.

    The print-only manifests (CT ct1040, HI n11, NM pit1, SC sc1040, and WV it140 for TY2025,
    whose return is a flat booklet page) and the FBAR carry no
    ``pack.yaml``; routing them here lets fetch_blank / fill_form / verify_form serve a
    hand-fill pack that carries overlay coordinates without a 24th tool.
    """
    try:
        return load_form_pack(form, year, jurisdiction)
    except FileNotFoundError:
        path = hand_fill_pack_path(form, year, jurisdiction)
        if not is_form_key(form) or not path.is_file():
            raise
        return load_hand_fill_pack(path)


def refuse_unfillable_pack(pack: Any, form: str, year: int, jurisdiction: str) -> None:
    """Raise when fill_form cannot fill this pack: an e-file-only return, or a hand-fill pack with no coordinates."""
    if isinstance(pack, HandFillPack) and pack.efile_only:
        from taxfill_core.overlay import efile_only_refusal

        raise ValueError(efile_only_refusal(pack))
    if isinstance(pack, HandFillPack) and not pack.has_overlay_coordinates:
        raise ValueError(
            f"'{form}' ({jurisdiction} {year}) is a print-only HAND-FILL pack with no overlay coordinates, so "
            f"fill_form has nothing to stamp — call hand_fill_worksheet('{form}', {year}, '{jurisdiction}', "
            f"values) for the line->value worksheet and hand-write it onto the printed blank "
            f"({pack.source_url})"
        )


def report_summary(report: VerifyReport, *, recompute_ran: bool = True) -> dict:
    """Compact, agent-actionable view of a VerifyReport (ok + per-section failures).

    ``recompute_ran=False`` (the caller supplied no ``independent`` set) stamps the
    recompute section with an explicit not-run note, so ok:true is never mistaken
    for "the numbers were independently recomputed" — checked:0 alone is ambiguous.
    """
    sections: dict[str, Any] = {}
    for name in ("assertions", "relations", "recompute", "clipping", "checkboxes", "identity", "cross_form"):
        checks = getattr(report, name) or []
        fails = [c.detail for c in checks if getattr(c, "status", None) == "FAIL"]
        sections[name] = {"checked": len(checks), "failed": len(fails), "failures": fails}
        # Phase K JK28: a SKIPPED check never flips ok (a relation whose `unless` box is checked, a cross_form rule
        # whose form is not in the filing, a per-person identity field), so the summary lists what went unchecked.
        skipped = [c.detail for c in checks if getattr(c, "status", None) == "SKIPPED"]
        if skipped:
            sections[name]["skipped"] = skipped
    if not recompute_ran:
        sections["recompute"]["note"] = (
            "not run — pass `independent` ({line: calc result}, e.g. line 16 tax from "
            "taxable_income/filing_status/year; keyed per form_key for verify_filing) to enable "
            "the independent recompute; without it this report proves internal consistency only"
        )
    return {
        "ok": report.ok,
        "form_keys": report.form_keys,
        "sections": sections,
        "pitfalls": [{"id": p.id, "status": p.status, "detail": p.detail} for p in report.pitfall_checks],
    }


def overlay_report_summary(report, *, recompute_ran: bool = True) -> dict:
    """The OVERLAY verdict (an ``overlay.OverlayVerifyReport``) in the same top-level shape as ``report_summary``.

    A stamped print-only form has no AcroForm fields to diff, so the sections differ:
    ``overlay`` reads each line's DECLARED box for exactly the stamped value, ``recompute`` is
    the same independent recompute the AcroForm path runs (over the worksheet's money lines).
    ``limits`` spells out what the verdict cannot see, so ``ok: true`` is never read as "the
    page looks right" — render_form + vision remain the gate.
    """
    fails = [c.detail for c in report.checks if c.status == "FAIL"]
    rc_fails = [c.detail for c in report.recompute if c.status == "FAIL"]
    sections: dict[str, Any] = {
        "overlay": {"checked": len(report.checks), "failed": len(fails), "failures": fails},
        "recompute": {"checked": len(report.recompute), "failed": len(rc_fails), "failures": rc_fails},
    }
    if not recompute_ran:
        sections["recompute"]["note"] = (
            "not run — pass `independent` ({line: calc result}) to compare the worksheet's computed "
            "money lines against the calc engine; without it this verdict proves only that the stamps "
            "landed where the pack says"
        )
    return {
        "ok": report.ok,
        "verdict": report.verdict,
        "form_keys": report.form_keys,
        "page_count": report.page_count,
        "sections": sections,
        "hand_written_lines": [_dump(ln) for ln in report.hand_written_lines],
        "limits": report.limits,
    }


def stamp_provisional(result: Any, args: dict[str, Any]) -> Any:
    """Attach the planning-only marker to any result computed off a provisional pack.

    Without this, `calc {op: standard_deduction, year: 2026}` returns $16,100 with a
    Rev. Proc. citation and NOTHING telling the agent it is projection-grade — the
    number is shaped exactly like a filing-grade one. fill_form/verify_form now refuse
    outright (taxfill_core.knowledge.assert_filing_grade), but calc must NOT refuse:
    projections are the whole point of a planning pack. So it answers, and says what
    it answered with.
    """
    if not isinstance(result, dict):
        return result
    year = args.get("year")
    if not isinstance(year, int):
        return result
    jurisdiction = "federal"
    if isinstance(args.get("state"), str):
        jurisdiction = f"states/{args['state'].strip().lower()}"
    marker = provisional_marker(jurisdiction, year)
    if marker is None:
        return result
    result["provisional"] = {
        "status": marker.status,
        "authored": marker.authored,
        "meaning": (
            f"PROJECTION-GRADE ONLY. The {jurisdiction} {year} pack is read off the state's own {year} documents, but "
            f"a state return is filed on the same year's federal return, and the federal {year} knowledge pack is "
            f"planning-only: a base taken from it can still move or omit real items. Never put this figure on a "
            f"filed return — fill_form and verify_form refuse it. Label it a PROJECTION to the user."
        ) if jurisdiction != "federal" else (
            f"PROJECTION-GRADE ONLY. The {jurisdiction} {year} knowledge pack was authored before "
            f"that year's forms, instructions and Tax Table published, and some blocks are "
            f"deliberately ABSENT (calc fails closed on those rather than inventing figures) — so "
            f"a bottom line built on this year can omit real items (credits, worksheets) that a "
            f"filing-grade year would include. Check the result's assumptions for 'NOT ESTIMATED' "
            f"entries before comparing it against another year. Never put this figure on a filed "
            f"return — fill_form and verify_form refuse it. Label it a PROJECTION to the user."
        ),
        "still_assumed": marker.still_assumed,
    }
    return result


def validation_problems(exc: ValidationError) -> str:
    """PII-safe one-liner for a pydantic ValidationError: field paths + messages only.

    Input values are never echoed (``include_input=False``) — a wrong-shaped call can
    still carry SSNs/wages, and tool errors travel back through the agent transcript.
    """
    problems = []
    for err in exc.errors(include_url=False, include_input=False):
        loc = ".".join(str(part) for part in err["loc"]) or "(top level)"
        problems.append(f"{loc}: {err['msg']}")
    return "; ".join(problems)
