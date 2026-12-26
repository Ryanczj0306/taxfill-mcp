"""A whole federal return from the recorded facts, or every reason why not.

    result = facts_from_workspace(ws)
    if result.facts is not None:
        computed = compute_return(result.facts)

* :func:`facts_from_workspace` reads the profile, the questionnaire's own answers and the entered documents, settles
  residency through ``residency_profile.classify_person`` and tells apart what is missing, what the person does not know
  and what this version does not compute.
* :func:`compute_return` works the forms line by line. Tax rules come from :mod:`taxfill_core.calc` and the constants
  from ``knowledge/``; each figure names the boxes, lines or answers it came from. It refuses with codes
  (:class:`OutOfScope`) and never returns part of a return.

A computed return is one computation. It may not supply the ``independent`` values that ``verify_form`` checks it with.
"""
from taxfill_core.compute.codes import NOTE_CODES, PROBLEM_CODES
from taxfill_core.compute.engine import YEARS, Scope, all_questions, compute_return, scopes
from taxfill_core.compute.facts import facts_from_workspace, likely_lines
from taxfill_core.compute.joint_compare import ChoiceComparison, Way, WayReturn, WithTheExtension, compare_choice
from taxfill_core.compute.models import (
    ByChoice,
    ComputedReturn,
    Dependent,
    FactDocument,
    FactsResult,
    FirstYear,
    JointChoice,
    JointOption,
    Line,
    Note,
    OutOfScope,
    Outcome,
    Problem,
    Ref,
    Residency,
    ReturnFacts,
    Side,
    Source,
)
from taxfill_core.compute.questions import ITEMIZED, OTHER_ITEMS, Question, is_none, read_answer
from taxfill_core.compute.sheet import OPS

__all__ = [
    "ITEMIZED", "NOTE_CODES", "OPS", "OTHER_ITEMS", "PROBLEM_CODES", "YEARS", "ByChoice", "ChoiceComparison",
    "ComputedReturn", "Dependent", "FactDocument", "FactsResult", "FirstYear", "JointChoice", "JointOption", "Line", "Note", "OutOfScope", "Outcome", "Problem", "Question", "Ref", "Residency", "ReturnFacts", "Scope", "Side",
    "Source", "Way", "WayReturn", "WithTheExtension", "all_questions", "compare_choice", "compute_return", "facts_from_workspace", "is_none", "likely_lines", "read_answer", "scopes",
]
