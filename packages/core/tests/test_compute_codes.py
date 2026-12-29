"""The calculator's code lists against its source: whoever shows a code to a person needs a text for each one."""
import ast
import re
from pathlib import Path

import taxfill_core.compute as package
from taxfill_core.compute.codes import REFUSED_FOR, STATE_NOTE_CODES, STATE_PROBLEM_CODES
from taxfill_core.compute_return import NOTE_CODES, PROBLEM_CODES

SAY = {"refuse", "say", "_out", "_missing", "_problem", "Problem"}
TELL = {"note", "Note"}
SOURCES = [p for p in Path(package.__file__).parent.rglob("*.py") if p.name != "codes.py"]


def words(node):
    return {n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def said():
    """(problem codes, note codes) written out in a call, and every word of the source."""
    problems, notes, everything = set(), set(), set()
    for path in SOURCES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        everything |= words(tree)
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            name = getattr(call.func, "id", getattr(call.func, "attr", ""))
            code = next((k.value for k in call.keywords if k.arg == "code"), call.args[0] if call.args else None)
            if name == "add" and call.args and words(call.args[0]) & {"missing", "unknown", "out_of_scope"}:
                name, code = "Problem", call.args[1]  # Check.add(kind, code)
            if code is None or name not in SAY | TELL:
                continue
            code = [code.body, code.orelse] if isinstance(code, ast.IfExp) else [code]
            found = {c.value for c in code if isinstance(c, ast.Constant)}
            (problems if name in SAY else notes).update(found)
    return problems, notes, everything


def test_every_code_is_listed_and_every_listed_code_is_said():
    problems, notes, everything = said()
    assert len(problems) > 70 and len(notes) > 25  # the search still finds them
    assert problems - PROBLEM_CODES == STATE_PROBLEM_CODES and notes - NOTE_CODES == STATE_NOTE_CODES
    assert (PROBLEM_CODES | NOTE_CODES) - everything == set()
    assert not PROBLEM_CODES & NOTE_CODES
    refusals = {w for w in everything if re.fullmatch(r"[a-z0-9_]+_not_covered", w)}
    assert refusals - PROBLEM_CODES - STATE_PROBLEM_CODES == set()  # also the ones kept in a table


def test_only_refusals_that_exist_lead_back_to_an_answer():
    assert REFUSED_FOR.keys() - PROBLEM_CODES == set()


def test_the_contract_names_every_code():
    contract = Path(__file__).parents[3] / "docs/dev/WEB_CONTRACT.md"
    named = set(re.findall(r"[a-z0-9_]+", contract.read_text(encoding="utf-8")))
    assert (PROBLEM_CODES | NOTE_CODES | STATE_PROBLEM_CODES | STATE_NOTE_CODES) - named == set()
