"""The front-end helpers live in core, once, and need no MCP."""
import subprocess
import sys

import pytest
from pydantic import BaseModel, ValidationError

from taxfill_core import service


def test_service_imports_without_mcp_or_a_web_framework():
    code = ("import sys, taxfill_core.service\n"
            "bad=[m for m in ('mcp','fastapi','starlette','taxfill_mcp') if m in sys.modules]\n"
            "sys.exit(repr(bad) if bad else 0)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_the_server_uses_these_helpers_and_keeps_no_copy():
    from taxfill_mcp import server

    for name in service.__all__:
        assert getattr(server, f"_{name}") is getattr(service, name)


def test_validation_problems_never_echo_the_input():
    class M(BaseModel):
        n: int

    with pytest.raises(ValidationError) as err:
        M(n="999-88-1234")
    text = service.validation_problems(err.value)
    assert text.startswith("n: ") and "999-88" not in text


def test_a_planning_year_figure_is_marked_and_a_filing_year_figure_is_not():
    assert "provisional" in service.stamp_provisional({"a": 1}, {"year": 2026})
    assert service.stamp_provisional({"a": 1}, {"year": 2025}) == {"a": 1}


def test_an_efile_only_pack_is_refused():
    pack = service.load_any_pack("fincen114", 2025, "federal")
    with pytest.raises(ValueError):
        service.refuse_unfillable_pack(pack, "fincen114", 2025, "federal")
