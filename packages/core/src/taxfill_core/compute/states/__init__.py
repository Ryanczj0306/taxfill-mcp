"""A state's return for a person who lived there all year, worked out from the finished federal return.

``returns_from_workspace`` is what the web app shows. One file for each state, with the lines of its own form; what they
share is in ``base``. The rule is that of the federal scopes: what is not covered refuses with a code and there is no figure,
and every line names where it comes from. Nothing here is an op of the MCP server."""
from taxfill_core.compute.states.answers import StateAnswerError, load_state_answers, save_state_answer
from taxfill_core.compute.states.base import STATE_OPS, ComputedState, StateQuestion, StateReturn, question_key
from taxfill_core.compute.states.returns import (
    COVERED_STATES,
    COVERED_YEARS,
    QUESTIONS,
    STATE_FORMS,
    StateEntry,
    StateReturns,
    returns_from_workspace,
    state_returns,
)

__all__ = ["COVERED_STATES", "COVERED_YEARS", "QUESTIONS", "STATE_FORMS", "STATE_OPS", "ComputedState", "StateAnswerError", "StateEntry",
           "StateQuestion", "StateReturn", "StateReturns", "load_state_answers", "question_key", "returns_from_workspace",
           "save_state_answer", "state_returns"]
