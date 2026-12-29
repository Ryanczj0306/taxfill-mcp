"""Every code the server can send has words on the page.

The page's tests read ``frontend/tests/backend.fixture.json``, a list of those codes, and fail on one without a text in
both languages. Here the list is compared with the code itself. After a change, write it again and run ``npm test``:

    python packages/web/tests/test_web_text_codes.py --write
"""
from __future__ import annotations

import inspect
import json
import re
import sys
from pathlib import Path

import pytest

import taxfill_web
from taxfill_core import entered_documents, intake, presence
from taxfill_core.compute.codes import STATE_NOTE_CODES, STATE_PROBLEM_CODES
from taxfill_core.compute.states import QUESTIONS as STATE_QUESTIONS
from taxfill_core.compute.states import base, ca, ny
from taxfill_web import conclusion, errors, questions
from taxfill_web.countries import COUNTRIES

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "tests" / "backend.fixture.json"


def codes() -> dict:
    source = "\n".join(p.read_text(encoding="utf-8") for p in sorted(Path(taxfill_web.__file__).parent.rglob("*.py")))
    return {
        "steps": list(questions.STEPS),
        "questions": [
            {"id": q.id, "person": q.person, "step": q.step, "control": q.control, "options": list(q.options)}
            for q in questions.QUESTIONS],
        "activities": questions.ACTIVITIES,
        "countries": sorted(COUNTRIES),
        "reasons": list(conclusion.REASON_CODES),
        # The codes a split year can be outside of the engine's bounds for are the keys of its probes.
        "limits": sorted({*re.findall(r'"(\w+)": dual_status\.scope_check', inspect.getsource(conclusion._dual_limits)),
                          *re.findall(r'"outside": \["(\w+)"\]', inspect.getsource(conclusion.conclude)), "other"}),
        "handled_later": sorted({code for code, _ in questions.LATER.values()}),
        "presence_exceptions": list(presence.PRESENCE_EXCEPTIONS),
        "notes": sorted({*presence.NOTE_CODES, *presence.PROBLEM_CODES, *entered_documents.PROBLEM_CODES,
                         "recorded_elsewhere",
                         *re.findall(r'"code": "(\w+)"', inspect.getsource(questions.period_notes)
                                      + inspect.getsource(questions.dependent_notes))}),
        "errors": sorted({*re.findall(r'ApiError\(\s*\d+,\s*"(\w+)"', source), *errors._HTTP_CODES.values(),
                          *re.findall(r'error_response\(\s*\d+,\s*"(\w+)"', source)}),
        "checks": list(entered_documents.CHECK_CODES),
        "required": sorted({*re.findall(r'RequiredDocument\(\s*kind="([^"]+)"', inspect.getsource(intake)),
                            *(kind for kind, _ in questions.MARKERS.values())}),
        "states": {
            "questions": {state: [{"id": q.id, "options": list(q.options)} for q in asked.values()] for state, asked in STATE_QUESTIONS.items()},
            "problems": sorted(STATE_PROBLEM_CODES), "notes": sorted(STATE_NOTE_CODES), "ops": list(base.STATE_OPS),
            "credits": {"CA": sorted({"earned_income", *re.findall(r'left\.append\("(\w+)"\)', inspect.getsource(ca))}),
                        "NY": sorted({name for names in re.findall(r'out(?:\.append\(| \+= )(.+)', inspect.getsource(ny._left_out))
                                      for name in re.findall(r'"(\w+)"', names)})}},
        "document_kinds": entered_documents.document_kinds(),
    }


def test_the_frontend_fixture_lists_every_code():
    if not FIXTURE.is_file():
        pytest.skip("the frontend is not in the sdist")
    saved = json.loads(FIXTURE.read_text(encoding="utf-8"))
    now = json.loads(json.dumps(codes()))
    changed = [name for name in now if saved.get(name) != now[name]]
    assert not changed and saved.keys() == now.keys(), f"write the fixture again (see the top of this file): {changed}"


def test_the_searches_above_still_find_something():
    found = codes()
    assert {"changed_elsewhere", "not_found", "workspace_busy", "answered_elsewhere"} <= set(found["errors"])
    assert {"tax_year", "documents", "spouse"} <= set(found["limits"])
    assert {"gap_between_periods", "trips_overlap", "looks_like_tax_id"} <= set(found["notes"])
    assert {"W-2", "I-94", "1095-A"} <= set(found["required"])


if __name__ == "__main__" and "--write" in sys.argv:
    FIXTURE.write_text(json.dumps(codes(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
