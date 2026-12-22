"""Authoritative-source registry access — dev plan section 7 (freshness protocol).

``get_sources(topic, year, jurisdiction)`` reads ``knowledge/sources.yaml`` and
returns the ranked official URLs that resolve a topic, plus the change-channels
the agent must watch for anything newer than the shipped knowledge packs. It is
the server half of the freshness protocol: for any year newer than the newest
pack, or any benefit a pack does not cover, the agent resolves the number from
these .gov URLs and cites it — and refuses to fill a line it cannot cite.

The federal registry is intentionally NOT year-specific (one URL family per topic across
years); ``year`` shapes the retrieval hint (prior-year revisions live under
``irs.gov/pub/irs-prior/<form>--<year>.pdf``) and is echoed back for the caller. A state's
block IS per year: the generated registry holds each state's newest pack, and an older year
that ships a pack gets that year's own citations (taxfill_core.state_sources; Phase K JK27).
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from taxfill_core.datadir import DATA_DIR_ENV, display_path, knowledge_dir
from taxfill_core.knowledge import validate_gov_url
from taxfill_core.state_sources import ANSWERS_SEPARATOR, registry_year, state_block

__all__ = ["Source", "SourcesResult", "get_sources"]

_JURISDICTION_RE = re.compile(r"^(federal|states/[a-z]{2})$")
# Words too generic to be useful for keyword matching against topic text.
_STOPWORDS = frozenset({"the", "and", "for", "a", "an", "of", "to", "tax", "in", "on", "or"})
# Tokens that name a whole family of topics rather than a specific one, so an
# incidental overlap on them must NOT promote an unrelated topic to matched
# (e.g. "credit" appears in EITC, CTC, energy, dependent-care answers alike —
# without this, get_sources("energy credit") would false-match the EITC entry).
# They are ignored when scoring answers text; the distinctive token ("energy",
# "child") is what disambiguates. They still count for topic-KEY matching.
_GENERIC_TOKENS = frozenset({"credit", "credits", "deduction", "deductions", "income", "form", "forms"})
# A topic must clear this score to be returned as a match — AND (see
# _score_topic) cover at least half of the query's DISTINCTIVE tokens with its
# key/answers text. The coverage gate is what keeps an incidental overlap (a
# shared word or a generic bigram like "earned income") from promoting an
# unrelated topic to matched=True: "foreign earned income exclusion" shares
# only "earned" with the EITC/dependent-care entries (1 of 3 distinctive
# tokens), so those are a clean miss and the cite-or-refuse fallback fires.
_MATCH_THRESHOLD = 2
# A tax year is the ``year`` argument, not a subject: a year token in a query or a topic key
# (itemized_limitation_2026) is never a routing signal (Phase J JT0c). Without this every
# "2026 ..." query went to whichever topic names or quotes 2026 most ("2026 tax brackets" routed to
# the charitable non-itemizer entry, whose answers quote the 2026 effective date).
_YEAR_TOKEN = re.compile(r"(19|20)\d\d")
# The registry key that records which states' blocks are hand-authored in sources.yaml (they win, for every year).
_HAND_AUTHORED = "_hand_authored_states"


def _repo_knowledge_dir() -> Path:
    return knowledge_dir()


class Source(BaseModel):
    """One registry entry: where truth lives, what it answers, how often it changes."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(description="Official source URL (.gov / treasury.gov only).")
    answers: str = Field(description="What questions this source resolves.")
    cadence: str = Field(description="When/how often it updates.")
    topic: str | None = Field(default=None, description="The by_topic key this came from (None for change_channels).")

    @field_validator("url")
    @classmethod
    def _url_is_gov(cls, value: str) -> str:
        return validate_gov_url(value)


class SourcesResult(BaseModel):
    """The freshness-protocol answer for one topic lookup."""

    model_config = ConfigDict(extra="forbid")

    topic: str
    jurisdiction: str
    year: int
    matched: bool = Field(description="True when the topic resolved to at least one registry source.")
    sources: list[Source] = Field(default_factory=list, description="Ranked sources for the topic (best first).")
    change_channels: list[Source] = Field(
        default_factory=list,
        description="Always returned: the official channels that signal a shipped pack may be stale.",
    )
    available_topics: list[str] = Field(
        default_factory=list, description="Every by_topic key for this jurisdiction — pick one of these."
    )
    retrieval_hint: str = Field(description="How to use these for the requested year (prior-year archive, cite-or-refuse).")
    notes: list[str] = Field(default_factory=list)


def _load_registry(base_dir: str | Path | None) -> dict:
    base = Path(base_dir) if base_dir is not None else _repo_knowledge_dir()
    path = base / "sources.yaml"
    if not path.is_file():
        raise FileNotFoundError(
            f"source registry not found: {display_path(path, base)} (set ${DATA_DIR_ENV} to a directory holding "
            f"knowledge/ and formpacks/) — pass base_dir=<repo knowledge/ dir> "
            f"(the default only works from a source checkout)"
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{display_path(path, base)}: sources.yaml must be a YAML mapping, got {type(raw).__name__}")
    # The per-state registry is GENERATED from the state packs' own verified
    # citations (scripts/assemble_state_sources.py) and lives in its own file so
    # the hand-authored registry stays reviewable. Hand-authored entries in
    # sources.yaml's `states:` mapping win over the generated block per state.
    generated = base / "sources_states.yaml"
    hand = dict(raw.get("states") or {})
    if generated.is_file():
        gen_raw = yaml.safe_load(generated.read_text(encoding="utf-8")) or {}
        merged = dict(gen_raw.get("states") or {})
        merged.update(hand)
        raw["states"] = merged
    raw[_HAND_AUTHORED] = frozenset(hand)
    return raw


@lru_cache(maxsize=256)
def _state_pack_raw(path: str, mtime_ns: int, size: int) -> dict:
    """One state pack's raw mapping (cached per file version; only read, never mutated)."""
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def _jurisdiction_block(registry: dict, jurisdiction: str, year: int, base: Path) -> tuple[dict, str | None]:
    """The registry block for ``jurisdiction`` and ``year``, plus a note when it is another year's.

    Federal: sources.yaml's one block. A state: a hand-authored sources.yaml entry wins; otherwise the requested
    year's own pack when one ships, built the way the generator builds the newest one (the generated registry holds
    only each state's newest pack, so before Phase K JK27 a TY2024 query got the TY2025 booklet); for a year with no
    pack, the newest pack's block and a note that says so. A pack of a still-partial year (JS7a:
    state_sources.PARTIAL_STATE_YEARS) is not in the generated registry, so its block is built from the pack too.
    """
    if jurisdiction == "federal":
        return registry.get("federal") or {}, None
    st = jurisdiction.split("/", 1)[1]
    block = (registry.get("states") or {}).get(st) or {}
    if st in registry.get(_HAND_AUTHORED, frozenset()):
        return block, None
    state_dir = base / "states" / st
    years = sorted(int(p.stem) for p in state_dir.glob("*.yaml") if p.stem.isdigit()) if state_dir.is_dir() else []
    held = registry_year(st, years)
    if not years or year == held:
        return block, None

    def own_block(y: int) -> dict | None:
        path = state_dir / f"{y}.yaml"
        stat = path.stat()
        return state_block(st, y, _state_pack_raw(str(path), stat.st_mtime_ns, stat.st_size), newest=y == years[-1])

    if year in years:
        built = own_block(year)
        if built is not None:
            return built, None
        return {}, (
            f"The {st.upper()} {year} pack cites no government source, so no {year} sources are listed; resolve the "
            f"{year} documents at the state's site and cite them."
        )
    if held != years[-1]:
        block = own_block(years[-1]) or {}
    if not block:
        return block, None
    return block, (
        f"No {st.upper()} knowledge pack ships for {year}, so these are the sources of the {st.upper()} "
        f"{years[-1]} pack (the newest shipped). Find the {year} revision of each document at the state's site "
        f"and cite that, never the {years[-1]} figure."
    )


def _tokens(text: str) -> list[str]:
    """Order-preserving content tokens (stopwords dropped); used for matching."""
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w and w not in _STOPWORDS]


def _longest_contiguous_phrase(query_seq: list[str], answers_seq: list[str]) -> int:
    """Length of the longest run of >=2 contiguous query tokens that also appears
    contiguously in the answers token sequence.

    A topic whose answers literally contain a multi-word query phrase is the
    better fit than one that merely shares the words scattered: "earned income
    credit" appears contiguously in the EITC answers but not in the dependent-care
    answers ("earned income rule"), so this breaks ties the per-token count cannot.
    """
    best = 0
    n = len(query_seq)
    for i in range(n):
        for j in range(i + 2, n + 1):  # phrases of length >= 2
            phrase = query_seq[i:j]
            if len(phrase) <= best:
                continue
            if any(answers_seq[k : k + len(phrase)] == phrase for k in range(len(answers_seq) - len(phrase) + 1)):
                best = len(phrase)
    return best


def _words(text: str) -> list[str]:
    """Every word of ``text``, lowercased, stopwords KEPT (the "names the whole query" test reads the literal phrase)."""
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w]


def _names_whole_query(query: str, answers: str) -> bool:
    """True when ONE description carries the query's words as one literal run ("where to file", "tax table").

    ``answers`` holds descriptions separated by ANSWERS_SEPARATOR; each is tested on its own, so a match can never
    straddle the end of one description and the start of the next ("... due" | "Date ...") (JK20 review, 2026-10-24).
    """
    want = _words(query)
    if not want:
        return False
    for piece in answers.split(ANSWERS_SEPARATOR):
        have = _words(piece)
        if any(have[i : i + len(want)] == want for i in range(len(have) - len(want) + 1)):
            return True
    return False


def _score_topic(key: str, entries: list, query: str, query_tokens: set[str]) -> int:
    """Relevance of one by_topic key to the query.

    The topic NAME dominates (exact key, substring, then shared key-tokens) so a
    keyworded phrase resolves to its own block; the ``answers`` text only breaks
    ties between specific topics via DISTINCTIVE tokens. Generic family words
    (``credit``, ``deduction``, ...) are ignored in answers scoring so a single
    shared word can never promote an unrelated topic above the match threshold.
    """
    key_norm = key.lower()
    if key_norm == query:
        return 1000
    distinctive = {t for t in query_tokens if t not in _GENERIC_TOKENS and not _YEAR_TOKEN.fullmatch(t)}
    # A purely generic query ("deduction", "credit") carries no specific signal:
    # it must be a clean miss, never a substring/answers match on a family word.
    if not distinctive:
        return 0
    # Phase K JK20 (2026-10-24): a state URL cited with several descriptions is one entry whose answers joins them
    # with ' || ' (taxfill_core.state_sources.merge_descriptions). The text before the first ' || ' is the entry's
    # PRIMARY description, exactly what the registry carried before JK20. The joined descriptions count only when the
    # topic's text names the WHOLE query as one literal run of words ("where to file", "tax table", "child tax
    # credit"); otherwise the topic is scored on its primary descriptions alone, as before. Without this, one stray
    # word of a joined description ("Who must FILE", "income EARNED while a resident") pulled a two-word query to the
    # catch-all booklet topic or turned a clean miss into a false match (the JK20 route probe,
    # test_state_source_routes.py). An answers text without ' || ' (every federal entry) scores exactly as before.
    joined = " ".join(str(e.get("answers", "")) for e in (entries or []))
    primary_seq = _tokens(" ".join(str(e.get("answers", "")).split(ANSWERS_SEPARATOR, 1)[0] for e in (entries or [])))
    descriptions = ANSWERS_SEPARATOR.join(str(e.get("answers", "")) for e in (entries or []))
    answers_seq = _tokens(joined) if _names_whole_query(query, descriptions) else primary_seq
    answers_tokens = set(answers_seq)
    # Coverage gate: the topic's key + answers must cover at least HALF of the
    # query's distinctive tokens, or it is a clean miss. Without this, a
    # contiguous common phrase ("earned income" — every token individually
    # weak, together a 40/token boost) promotes an unrelated topic: the EITC
    # and dependent-care entries used to win "foreign earned income exclusion"
    # on nothing but that bigram, hitting 1 of its 3 distinctive tokens.
    covered = distinctive & (set(_tokens(key_norm)) | answers_tokens)
    if 2 * len(covered) < len(distinctive):
        return 0
    score = 0
    if query and (query in key_norm or key_norm in query):
        score += 100
    # Key-token matches count only on DISTINCTIVE tokens, so a generic word in a
    # key name (e.g. the "income" in `investment_income`) cannot incidentally
    # win an unrelated query ("earned income credit").
    score += 30 * len(distinctive & set(_tokens(key_norm)))
    # 10 per distinctive token present (the real signal) + 1 per extra
    # occurrence (a fine tiebreaker: the topic that talks about the distinctive
    # word most is the better fit, e.g. "child" for CTC vs EITC).
    hits = distinctive & answers_tokens
    score += 10 * len(hits)
    # The occurrence tiebreak reads the PRIMARY descriptions only (JK20, above): a joined description that names the
    # query adds its hits and phrase, never volume, or the catch-all booklet topic, cited from many blocks, out-counts
    # the specific topic on repetition alone ("due date", "where to file" and "mailing address" left
    # filing_logistics that way in the JK20 route probe).
    score += sum(max(primary_seq.count(t) - 1, 0) for t in hits)
    # Phrase boost: a topic whose answers literally contain a multi-word run of
    # the query (e.g. "earned income credit") is the better fit than one that
    # only shares the words scattered ("earned income rule") — this is what
    # separates the EITC entry from the dependent-care entry for an EITC query.
    score += 40 * _longest_contiguous_phrase(_tokens(query), answers_seq)
    return score


def _rank_topics(by_topic: dict, topic: str) -> list[str]:
    """Topic keys that match the query, best first — only the best-scoring tier.

    Returns only the topic(s) tied at the top score and clearing the match
    threshold, so an incidental single-word overlap (which never clears the
    threshold) is a clean miss rather than a wrong, fallback-suppressing match.
    """
    query = topic.strip().lower()
    query_tokens = set(_tokens(topic))
    scored = [(_score_topic(key, entries, query, query_tokens), key) for key, entries in by_topic.items()]
    best = max((s for s, _ in scored), default=0)
    if best < _MATCH_THRESHOLD:
        return []
    winners = sorted(key for score, key in scored if score == best)
    return winners


def get_sources(
    topic: str,
    year: int,
    jurisdiction: str = "federal",
    *,
    base_dir: str | Path | None = None,
) -> SourcesResult:
    """Return ranked official sources for ``topic`` plus the freshness change-channels.

    Args:
        topic: the area of law to resolve, e.g. ``"education"``, ``"mortgage
            interest"``, ``"nonresident_and_treaties"``. Matched against the
            registry's by_topic keys and their ``answers`` text, so a natural
            phrase resolves to the right block.
        year: the tax year being worked; shapes the retrieval hint (prior-year
            revisions live under ``irs.gov/pub/irs-prior/``). For a state it also
            picks the block: that year's own pack's citations when one ships, else
            the newest pack's, with a note naming the year they belong to.
        jurisdiction: ``"federal"`` (default) or ``"states/<xx>"``.

    Returns:
        A :class:`SourcesResult`. ``matched`` is False when the topic is not in
        the registry — then ``sources`` is empty, ``available_topics`` lists what
        IS covered, and the notes point to the change-channels and the cite-or-
        refuse rule (the coverage rule: never fill a line whose authority is not
        in this registry).

    Raises:
        ValueError: malformed ``jurisdiction``.
        FileNotFoundError: the registry file is missing.
    """
    if not _JURISDICTION_RE.fullmatch(jurisdiction):
        raise ValueError(
            f"jurisdiction must be 'federal' or 'states/<two-letter lowercase code>', got {jurisdiction!r}"
        )
    registry = _load_registry(base_dir)
    base = Path(base_dir) if base_dir is not None else _repo_knowledge_dir()
    block, year_note = _jurisdiction_block(registry, jurisdiction, year, base)
    by_topic: dict = block.get("by_topic") or {}
    change_channels = [Source(**c) for c in (block.get("change_channels") or [])]

    ranked = _rank_topics(by_topic, topic)
    sources: list[Source] = []
    for key in ranked:
        for entry in by_topic.get(key) or []:
            sources.append(Source(topic=key, **entry))

    notes: list[str] = [year_note] if year_note else []
    if not sources:
        if not by_topic:
            notes.append(
                f"No source registry yet for jurisdiction '{jurisdiction}'. Resolve the figure on the "
                f"official DOR/.gov site and cite it; state blocks ship with each state's knowledge pack."
            )
        else:
            notes.append(
                f"Topic '{topic}' is not in the registry. Pick one of available_topics, or use the "
                f"change_channels + a .gov search and cite the result — never fill a line whose authority "
                f"is not in the registry (the coverage rule)."
            )

    if jurisdiction == "federal":
        hint = (
            f"For tax year {year}: shipped knowledge packs cover the math; for anything they do not cover, "
            f"open these URLs (irs.gov/.gov only), confirm the figure for {year}, and record the citation in "
            f"RECONCILIATION.md. Prior-year forms and instructions are at "
            f"https://www.irs.gov/pub/irs-prior/<form>--{year}.pdf. Refuse to fill any line you cannot cite."
        )
    else:
        hint = (
            f"For tax year {year}: shipped knowledge packs cover the math; for anything they do not cover, "
            f"open these URLs (state .gov/.us only), find the {year} revision of the same document family "
            f"(state DORs have no uniform prior-year archive — many URLs carry the year, otherwise start "
            f"from the DOR's forms index), confirm the figure, and record the citation in RECONCILIATION.md. "
            f"Refuse to fill any line you cannot cite."
        )

    return SourcesResult(
        topic=topic,
        jurisdiction=jurisdiction,
        year=year,
        matched=bool(sources),
        sources=sources,
        change_channels=change_channels,
        available_topics=sorted(by_topic),
        retrieval_hint=hint,
        notes=notes,
    )
