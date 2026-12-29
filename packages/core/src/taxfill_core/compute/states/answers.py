"""The answers that only a state's return asks: states.json, ``{"answers": {"CA": {"use_tax": "0.00"}}}``."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from taxfill_core.compute.questions import read_answer
from taxfill_core.compute.states.returns import QUESTIONS, returns_from_workspace
from taxfill_core.workspace import Workspace

__all__ = ["StateAnswerError", "load_state_answers", "save_state_answer"]


class StateAnswerError(ValueError):
    """``code``: question_not_available or answer_not_readable. The value is not quoted."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def load_state_answers(ws: Workspace) -> dict[str, dict[str, Any]]:
    """What can still be read of the file. An answer that is no answer to its question counts as not given."""
    kept = (ws.load_states() or {}).get("answers")
    out: dict[str, dict[str, Any]] = {}
    for state, answers in (kept.items() if isinstance(kept, dict) else ()):
        if state in QUESTIONS and isinstance(answers, dict):
            for id_, value in answers.items():
                try:
                    out.setdefault(state, {})[id_] = _read(state, id_, value)
                except StateAnswerError:
                    continue
    return out


def _read(state: str, id_: str, value: Any) -> Any:
    question = QUESTIONS.get(state, {}).get(id_)
    if question is None:
        raise StateAnswerError("question_not_available")
    try:
        read = read_answer(question, value)
    except ValueError:
        raise StateAnswerError("answer_not_readable") from None
    if isinstance(read, Decimal):
        if read < 0:
            raise StateAnswerError("answer_not_readable")
        return f"{read:f}"
    return read


def save_state_answer(ws: Workspace, *, state: str, question: str, value: Any, revision: str, today: date | None = None, now: str = "") -> None:
    """Store one answer; None takes it away. Raises :class:`StateAnswerError`, or WorkspaceConflictError when ``revision`` is
    not :meth:`~taxfill_core.workspace.Workspace.states_revision` any more."""
    with ws.locked():
        read = None if value is None else _read(state, question, value)
        entry = next((e.result for e in returns_from_workspace(ws, today=today).states if e.state == state), None)
        if entry is None or question not in {q.id for q in entry.questions}:
            raise StateAnswerError("question_not_available")
        answers = load_state_answers(ws)
        mine = {k: v for k, v in answers.get(state, {}).items() if k != question}
        answers[state] = mine if read is None else {**mine, question: read}
        ws.save_states({"answers": answers}, expected_revision=revision, now=now)
