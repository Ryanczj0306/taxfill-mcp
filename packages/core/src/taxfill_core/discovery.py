"""Form-pack discovery — dev plan section 8 (`list_forms`, `get_form_map`).

Thin, read-only views over ``formpacks/<jurisdiction>/<year>/<form_key>/pack.yaml``
so an MCP client can discover which packs exist and fetch one pack's line→field
map + relations without knowing the on-disk layout. No PDF work happens here;
filling/verifying/rendering are separate tools.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core.datadir import DATA_DIR_ENV, display_path, formpacks_dir
from taxfill_core.schemas.formpack import FormPack, load_pack

__all__ = ["FormSummary", "LineMap", "FormMap", "list_forms", "get_form_map", "is_form_key", "load_form_pack"]


def _repo_formpacks_dir() -> Path:
    return formpacks_dir()


def is_form_key(form: str) -> bool:
    """One folder name, never a path: '../2024/f1040' would load the pack of another year than the one asked for."""
    return form not in ("", ".", "..") and not set(form) & {"/", "\\"}


def _pack_path(form: str, year: int, jurisdiction: str, base_dir: str | Path | None) -> Path:
    base = Path(base_dir) if base_dir is not None else _repo_formpacks_dir()
    return base / jurisdiction / str(year) / form / "pack.yaml"


def load_form_pack(
    form: str,
    year: int,
    jurisdiction: str = "federal",
    *,
    base_dir: str | Path | None = None,
) -> FormPack:
    """Load the :class:`FormPack` for a (form_key, year, jurisdiction).

    The agent-facing counterpart to :func:`get_form_map`: tools that fetch/fill/
    verify need the pack object (source_url, sha, fields), not just its map.

    Raises:
        FileNotFoundError: no pack at the resolved path; lists available keys.
    """
    path = _pack_path(form, year, jurisdiction, base_dir)
    if not is_form_key(form) or not path.is_file():
        available = sorted(s.form_key for s in list_forms(jurisdiction, year, base_dir=base_dir))
        raise FileNotFoundError(
            f"no form pack for form '{form}', {jurisdiction} {year} — looked for {display_path(path, base_dir or formpacks_dir())}. "
            f"Available form keys for {jurisdiction} {year}: {available or 'none'}. Use list_forms()."
            + _handfill_hint(path, form, year, jurisdiction)
        )
    return load_pack(path)


def _handfill_hint(path: Path, form: str, year: int, jurisdiction: str) -> str:
    """Extra sentence when the missing pack.yaml has a handfill.yaml beside it.

    Hand-fill packs are invisible to ``list_forms`` (it globs ``pack.yaml``), so
    without this the error tells an agent the form does not exist when in fact it
    ships — it just cannot be filled. That was survivable while every hand-fill
    pack was a print-only STATE return; it stopped being survivable when
    ``formpacks/federal/<year>/fincen114`` landed, because the FBAR has no
    fillable PDF anywhere and there is nothing else for the agent to find.
    """
    if not (path.parent / "handfill.yaml").is_file():
        return ""
    return (
        f" NOTE: '{form}' DOES ship for {jurisdiction} {year} — as a HAND-FILL pack "
        f"({path.parent / 'handfill.yaml'}), which has no AcroForm to map, so it is absent from "
        f"list_forms by design. Call hand_fill_worksheet('{form}', {year}, '{jurisdiction}') "
        f"instead of fill_form."
    )


class FormSummary(BaseModel):
    """One discoverable pack (what ``list_forms`` returns per entry)."""

    model_config = ConfigDict(extra="forbid")

    jurisdiction: str
    tax_year: int
    form_key: str = Field(description="Directory/key name, e.g. 'f1040nr' — the id get_form_map and fill_form take.")
    form: str = Field(description="The pack's printed form name, e.g. '1040-NR'.")
    source_url: str
    num_fields: int
    has_relations: bool
    has_cross_form: bool
    source_status: Literal["final", "draft"] = Field(
        default="final",
        description="'draft' for a pack mapped from an IRS early-release draft (irs.gov/pub/irs-dft/, JT0a): it "
                    "fills only in core rehearsal mode until the final posts and the pack is re-pinned.",
    )
    draft_created: str | None = Field(default=None, description="A draft's footer stamp, e.g. '8/19/26'.")


class LineMap(BaseModel):
    """One line→field mapping entry."""

    model_config = ConfigDict(extra="forbid")

    line: str
    field: str
    type: str
    required: bool
    group: str | None = None


class FormMap(BaseModel):
    """One pack's full line→field map + math, for an agent to fill against."""

    model_config = ConfigDict(extra="forbid")

    form: str
    form_key: str
    jurisdiction: str
    tax_year: int
    source_url: str
    acroform_root: str
    lines: list[LineMap]
    relations: list[str] = Field(
        description="The pack's relations verbatim. One ending in ' unless <line>' names a checkbox line: verify "
                    "reports it SKIPPED while that box is checked (Phase K JK28).",
    )
    cross_form: list[str]
    identity_fields: list[str]
    mirrors: dict[str, str] = Field(
        default_factory=dict,
        description="Phase K JK28 page-header mirrors: mirror line -> the template fill_form builds it from when the "
                    "caller leaves it out, measured against its box (verify checks it on disk). Empty for most packs.",
    )
    mirror_abbreviations: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Phase K JK28: mirror line -> the placeholders its header may shorten to an initial or leave out "
                    "when the full name is too wide for the box (every other placeholder stays whole): fill_form "
                    "abbreviates a built name its box cannot hold, and verify accepts an abbreviation only then. "
                    "Empty for most packs.",
    )
    source_status: Literal["final", "draft"] = Field(
        default="final",
        description="'draft' for a pack mapped from an IRS early-release draft (irs.gov/pub/irs-dft/, JT0a): it "
                    "fills only in core rehearsal mode until the final posts and the pack is re-pinned.",
    )
    draft_created: str | None = Field(default=None, description="A draft's footer stamp, e.g. '8/19/26'.")
    unfillable_lines: dict[str, str] = Field(
        default_factory=dict,
        description="Lines the pack knows but cannot write (line -> why), left unmapped on purpose (P-036: a "
                    "re-issued blank that binds two printed rows to one field): fill_form refuses a value on them, "
                    "and the filer hand-writes the row on the printed return. Tell the user before filling. A total "
                    "that adds such a line must still include the hand-written amount: leave the line out of "
                    "fill_form's values and give its amount in verify_form's expected, which counts it in the "
                    "relations. Empty for most packs.",
    )


def list_forms(
    jurisdiction: str | None = None,
    year: int | None = None,
    *,
    base_dir: str | Path | None = None,
) -> list[FormSummary]:
    """List the available form packs, optionally filtered by jurisdiction/year.

    Args:
        jurisdiction: ``'federal'`` or ``'states/<xx>'``; None lists all.
        year: a tax year; None lists all years.
        base_dir: override the ``formpacks/`` directory (installed-wheel use).

    Returns:
        Ordered list of :class:`FormSummary` (jurisdiction, year, form_key, ...).
    """
    base = Path(base_dir) if base_dir is not None else _repo_formpacks_dir()
    if not base.is_dir():
        raise FileNotFoundError(
            f"formpacks directory not found: {display_path(base)} (set ${DATA_DIR_ENV} to a directory holding "
            f"knowledge/ and formpacks/) — pass base_dir=<repo formpacks/ dir> "
            f"(the default only works from a source checkout)"
        )
    out: list[FormSummary] = []
    # The layout is <jurisdiction>/<year>/<form_key>/pack.yaml (a test holds every pack to it), so a filter narrows
    # the glob instead of parsing all 212 packs to keep a few (Phase J JD2); the pack's own fields still decide.
    scope = base / jurisdiction if jurisdiction is not None else base
    pattern = f"{year}/*/pack.yaml" if jurisdiction is not None and year is not None else "**/pack.yaml"
    for path in sorted(scope.glob(pattern)):
        if jurisdiction is None and year is not None and path.parent.parent.name != str(year):
            continue
        pack = load_pack(path)
        if jurisdiction is not None and pack.jurisdiction != jurisdiction:
            continue
        if year is not None and pack.tax_year != year:
            continue
        out.append(
            FormSummary(
                jurisdiction=pack.jurisdiction,
                tax_year=pack.tax_year,
                form_key=path.parent.name,
                form=pack.form,
                source_url=pack.source_url,
                num_fields=len(pack.fields),
                has_relations=bool(pack.relations),
                has_cross_form=bool(pack.cross_form),
                source_status=pack.source_status,
                draft_created=pack.draft_created,
            )
        )
    return out


def get_form_map(
    form: str,
    year: int,
    jurisdiction: str = "federal",
    *,
    base_dir: str | Path | None = None,
) -> FormMap:
    """Return one pack's line→field map, relations, and cross-form refs.

    Args:
        form: the form KEY (directory name, e.g. ``'f1040'``, ``'sched_c'``).
        year: tax year.
        jurisdiction: ``'federal'`` (default) or ``'states/<xx>'``.
        base_dir: override the ``formpacks/`` directory.

    Returns:
        A :class:`FormMap`.

    Raises:
        FileNotFoundError: no pack at ``<base>/<jurisdiction>/<year>/<form>/pack.yaml``;
            the message lists the available form keys for that jurisdiction/year.
    """
    base = Path(base_dir) if base_dir is not None else _repo_formpacks_dir()
    path = base / jurisdiction / str(year) / form / "pack.yaml"
    if not is_form_key(form) or not path.is_file():
        available = sorted(s.form_key for s in list_forms(jurisdiction, year, base_dir=base_dir))
        raise FileNotFoundError(
            f"no form pack for form '{form}', {jurisdiction} {year} — looked for {display_path(path, base)}. "
            f"Available form keys for {jurisdiction} {year}: {available or 'none'}. "
            f"Use list_forms() to discover packs."
            + _handfill_hint(path, form, year, jurisdiction)
        )
    pack = load_pack(path)
    return FormMap(
        form=pack.form,
        form_key=path.parent.name,
        jurisdiction=pack.jurisdiction,
        tax_year=pack.tax_year,
        source_url=pack.source_url,
        acroform_root=pack.acroform_root,
        lines=[
            LineMap(line=f.line, field=f.field, type=f.type, required=bool(f.required), group=f.group)
            for f in pack.fields
        ],
        relations=list(pack.relations),
        cross_form=list(pack.cross_form),
        identity_fields=list(pack.identity_fields),
        mirrors=dict(pack.mirrors),
        mirror_abbreviations={mirror: list(lines) for mirror, lines in pack.mirror_abbreviations.items()},
        source_status=pack.source_status,
        draft_created=pack.draft_created,
        unfillable_lines={line: entry.why for line, entry in pack.unfillable_lines.items()},
    )
