"""A state's return on its official blanks, as a draft to copy from: every page is stamped, and no name, number or address is
on it. The state's own program or paper form is what gets filed."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from pypdf import PdfWriter

from taxfill_core.compute.states import StateReturn
from taxfill_core.discovery import load_form_pack
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.packet_models import PacketError
from taxfill_core.packet_pdf import DRAFT_STAMP, LOCK, _add_page, _empty, _flat, _quiet, _stamped, _written
from taxfill_core.schemas.formpack import FormPack

__all__ = ["draft_pdf", "missing_blanks", "state_packs"]


def state_packs(result: StateReturn, year: int) -> dict[str, FormPack]:
    """The packs of the forms in ``result.computed``, in the order they are filed."""
    if result.computed is None:
        return {}
    return {form: load_form_pack(form, year, f"states/{result.state.lower()}") for form in result.computed.forms}


def missing_blanks(result: StateReturn, year: int) -> list[str]:
    return [form for form, pack in state_packs(result, year).items() if cached_blank_path(pack.source_url, pack.pdf_sha256) is None]


def draft_pdf(result: StateReturn, year: int) -> bytes:
    """One flat PDF. :class:`PacketError`: ``blank_needed`` when a blank is not on this computer,
    ``fill_refused`` or ``stamp_failed``."""
    computed = result.computed
    if computed is None:
        raise ValueError("a return without figures has no draft")
    if missing := missing_blanks(result, year):
        raise PacketError("blank_needed", forms=missing)
    out = PdfWriter()
    with LOCK, _quiet(), tempfile.TemporaryDirectory(prefix="taxfill-state-") as folder:
        os.chmod(folder, 0o700)
        for form, pack in state_packs(result, year).items():
            blank = cached_blank_path(pack.source_url, pack.pdf_sha256)
            values = {**{name: line.amount for name, line in computed.forms[form].items()}, **computed.entries.get(form, {}),
                      **{name: True for name in computed.boxes.get(form, ())}}
            path = Path(folder) / f"{form}.pdf"
            try:
                fill_form(pack, values, blank, path)
            except ValueError:
                raise PacketError("fill_refused", form=form, lines=[]) from None
            pages = _stamped(_flat(path.read_bytes()), blank, DRAFT_STAMP, _empty(blank, pack.pdf_sha256).fields, form).pages
            for page in pages:
                _add_page(out, page)
        out.metadata = None
        return _written(out)
