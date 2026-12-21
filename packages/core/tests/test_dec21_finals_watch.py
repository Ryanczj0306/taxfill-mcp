"""The finals watch's three 2026-12-21 fixes (scripts/check_finals.py), offline, on synthetic repos.

1. A publication whose final the year's knowledge pack records (it cites irs-prior/<stem>--<year>.pdf and no longer
   cites the irs-dft draft) leaves the re-pin list: Pub 1040 (2026) was re-alerted on every run after the knowledge
   pack recorded its final on 2026-12-17.
2. The irs-dft drafts the knowledge pack cites that no draft pack mirrors (for 2026 the Form 1040-V and Pub 915
   drafts, whose finals posted in November 2026 unseen) are HEADed too and filed to their OWN issue, never to
   watch_list() (scripts/repin_final.py reads it) or the re-pin issue.
3. A HEAD 200 whose Content-Type is clearly not a PDF is blind (an ERROR), never posted. The same defect class in
   scripts/check_watches.py's drafts watch: a web page served with 200 and a newer Last-Modified is BLIND, not FIRED.

Every HEAD is injected (no network); every `gh` call goes to a recording fake.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cf = _load("check_finals")
cw = _load("check_watches")

REPIN = "ty2026-finals: re-pin now"
KNOWLEDGE_LABEL = "ty2026-finals: re-verify knowledge"
PORT = "ty2026-finals: port new packs"

# A synthetic TY2026 knowledge pack: only what it cites matters to the watch. The values carry the citations; the
# comment and the bare "irs-dft/…" remark are not citations, and another year's irs-prior final is ignored.
KNOWLEDGE_2026 = """\
# A comment naming https://www.irs.gov/pub/irs-dft/p501--dft.pdf is not a citation.
jurisdiction: federal
tax_year: 2026
provisional:
  status: planning_only
  second_passes:
    - source: "Pub 1040 (2026), Tax and Earned Income Credit Tables"
      url: "https://www.irs.gov/pub/irs-prior/p1040--2026.pdf"
    - source: "Pub 915 (2026), DRAFT"
      url: "https://www.irs.gov/pub/irs-dft/p915--dft.pdf"
      source_status: draft
    - source: "Draft Schedule A (Form 1040) 2026 — a draft pack's draft"
      url: "https://www.irs.gov/pub/irs-dft/f1040sa--dft.pdf"
payment_options:
  citation:
    source: "Draft Form 1040-V (2026) (Created 5/21/26)"
    url: "https://www.irs.gov/pub/irs-dft/f1040v--dft.pdf"
mailing_addresses:
  citation:
    source: >-
      Draft Form 1040-V (2026), "Mailing Address for Payments"
      (https://www.irs.gov/pub/irs-dft/f1040v--dft.pdf); irs-dft/i1040gi--dft.pdf still serves the 2025 draft
    url: "https://www.irs.gov/pub/irs-dft/f1040v--dft.pdf"
foreign_accounts:
  instructions_url: "https://www.irs.gov/pub/irs-prior/i8938--2021.pdf"
eic_table:
  source_url: "https://www.irs.gov/pub/irs-prior/p1040--2026.pdf"
"""


def _draft_pack(repo: Path, key: str, stem: str, created: str, year: int = 2026) -> None:
    pack = {
        "form": key, "jurisdiction": "federal", "tax_year": year,
        "source_url": f"https://www.irs.gov/pub/irs-dft/{stem}--dft.pdf", "pdf_sha256": "...",
        "acroform_root": "topmostSubform[0]", "source_status": "draft", "draft_created": created,
        "fields": [{"line": "name", "field": "Page1[0].f1_1[0]", "type": "text"}],
    }
    folder = repo / "formpacks" / "federal" / str(year) / key
    folder.mkdir(parents=True)
    (folder / "pack.yaml").write_text(yaml.safe_dump(pack))


def _final_pack(repo: Path, year: int, key: str, stem: str) -> None:
    pack = {
        "form": key, "jurisdiction": "federal", "tax_year": year,
        "source_url": f"https://www.irs.gov/pub/irs-prior/{stem}--{year}.pdf", "pdf_sha256": "...",
        "acroform_root": "topmostSubform[0]", "source_status": "final",
        "fields": [{"line": "name", "field": "Page1[0].f1_1[0]", "type": "text"}],
    }
    folder = repo / "formpacks" / "federal" / str(year) / key
    folder.mkdir(parents=True)
    (folder / "pack.yaml").write_text(yaml.safe_dump(pack))


def _knowledge(repo: Path, text: str, year: int = 2026) -> Path:
    path = repo / "knowledge" / "federal" / f"{year}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Two 2026 draft packs (Schedule 1-A, Schedule A) and the synthetic knowledge pack."""
    _draft_pack(tmp_path, "sched_1a", "f1040s1a", "6/16/26")
    _draft_pack(tmp_path, "sched_a", "f1040sa", "5/12/26")
    _knowledge(tmp_path, KNOWLEDGE_2026)
    return tmp_path


@pytest.fixture
def watch(repo, monkeypatch) -> Path:
    """main() reads every list from the synthetic repo (the watched year is still the real oldest provisional year,
    2026). A repo a test passes is the same synthetic repo."""
    def bind(f):
        return lambda year, *_repo, **kw: f(year, repo=repo, **{k: v for k, v in kw.items() if k != "repo"})

    for name in ("watch_list", "unported_list", "recorded_finals", "knowledge_draft_list"):
        monkeypatch.setattr(cf, name, bind(getattr(cf, name)))
    return repo


class _Runner:
    """A fake `gh`: records each call, answers `issue list` / `issue view` from a script."""

    def __init__(self, open_issue: str = "", body: str = "", closed: list | None = None):
        self.calls: list[list[str]] = []
        self.open_issue, self.body, self.closed = open_issue, body, closed

    def __call__(self, cmd, check, capture_output, text):
        self.calls.append(cmd[1:])
        if cmd[1:3] == ["issue", "list"]:
            out = json.dumps(self.closed) if "closed" in cmd and self.closed is not None else \
                "" if "closed" in cmd else self.open_issue
        else:
            out = self.body if cmd[1:3] == ["issue", "view"] else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=out)

    def created(self) -> dict[str, str]:
        return {c[c.index("--label") + 1]: c[c.index("--body") + 1] for c in self.calls if c[:2] == ["issue", "create"]}

    def labels(self) -> set[str]:
        return {c[2] for c in self.calls if c[:2] == ["label", "create"]}


class _Head:
    """A HEAD answering 200 for the posted stems and 404 for the rest; records every URL asked."""

    def __init__(self, posted: set[str]):
        self.posted, self.seen = posted, []

    def __call__(self, url: str) -> int:
        self.seen.append(url)
        return 200 if any(f"/{s}--" in url for s in self.posted) else 404


# ── the knowledge pack's citations ───────────────────────────────────────────


def test_citations_are_read_from_yaml_values_only(repo):
    cites = cf.knowledge_citations(2026, repo)
    assert set(cites) == {("final", "p1040"), ("draft", "p915"), ("draft", "f1040sa"), ("draft", "f1040v")}
    assert cites[("final", "p1040")] == ["provisional.second_passes[0].url", "eic_table.source_url"]
    assert cites[("draft", "f1040v")] == ["payment_options.citation.url", "mailing_addresses.citation.source",
                                          "mailing_addresses.citation.url"]
    # the comment's p501 draft, the bare i1040gi remark and the 2021 Form 8938 instructions are not citations
    assert not {stem for _, stem in cites} & {"p501", "i1040gi", "i8938"}
    assert cf.knowledge_citations(2027, repo) == {}                        # no pack for the year: nothing cited


# ── fix 1: a recorded publication leaves the re-pin list ────────────────────


def test_a_recorded_publication_is_not_re_alerted_and_an_unrecorded_one_still_fires(watch, capsys):
    assert set(cf.recorded_finals(2026, watch)) == {"p1040"}
    # watch_list() itself is unchanged: every draft pack plus the publications.
    assert [w.stem for w in cf.watch_list(2026)] == ["f1040s1a", "f1040sa", "p1040", "i1040gi", "p501"]
    # p1040's final posted and is recorded; i1040gi's posted and is not.
    head, runner = _Head({"p1040", "i1040gi"}), _Runner()
    assert cf.main([], head=head, runner=runner) == 0
    out = capsys.readouterr().out
    assert "Re-pin list (1): i1040gi" in out
    assert "Already recorded, not re-alerted (1; knowledge/federal/2026.yaml cites the final, not the draft): " \
           "p1040 at provisional.second_passes[0].url, eic_table.source_url" in out
    assert not any("/p1040--" in url for url in head.seen)                 # not even HEADed
    body = runner.created()[REPIN]
    assert "`i1040gi`" in body and "p1040" not in body and "<!-- finals-signature: i1040gi -->" in body
    # p1040 alone posted (the 2026-12-21 state of the real watch): no re-pin issue is filed at all.
    alone = _Runner()
    assert cf.main([], head=_Head({"p1040"}), runner=alone) == 0
    assert REPIN not in alone.labels() and "Re-pin list (0): none yet" in capsys.readouterr().out


def test_a_final_cited_beside_its_draft_is_not_recorded(watch, capsys):
    """The knowledge still rests on the draft somewhere: the publication stays watched and still fires."""
    _knowledge(watch, KNOWLEDGE_2026 + 'p1040_draft_note:\n  url: "https://www.irs.gov/pub/irs-dft/p1040--dft.pdf"\n')
    assert "p1040" not in cf.recorded_finals(2026, watch)
    runner = _Runner()
    assert cf.main([], head=_Head({"p1040"}), runner=runner) == 0
    assert "Re-pin list (1): p1040" in capsys.readouterr().out
    assert "<!-- finals-signature: p1040 -->" in runner.created()[REPIN]


def test_a_recorded_final_never_drops_a_draft_pack(watch):
    """A draft pack still needs its re-pin, whatever the knowledge pack cites."""
    final = "https://www.irs.gov/pub/irs-prior/f1040s1a--2026.pdf"
    _knowledge(watch, KNOWLEDGE_2026 + f'sched_1a_final:\n  url: "{final}"\n')
    recorded = cf.recorded_finals(2026, watch)
    assert "f1040s1a" in recorded
    keep, already = cf.split_recorded(cf.watch_list(2026), recorded)
    assert "f1040s1a" in [w.stem for w in keep] and [w.stem for w in already] == ["p1040"]


def test_recorded_rolls_over_with_the_year(repo):
    """TY2027 reads knowledge/federal/2027.yaml: Pub 1040 (2026)'s recorded final records nothing for 2027."""
    _knowledge(repo, KNOWLEDGE_2026.replace("tax_year: 2026", "tax_year: 2027"), year=2027)
    assert cf.recorded_finals(2027, repo) == {}
    assert {w.stem for w in cf.knowledge_draft_list(2027, repo)} == {"p915", "f1040sa", "f1040v"}  # no 2027 packs
    _knowledge(repo, KNOWLEDGE_2026.replace("p1040--2026", "p1040--2027"), year=2027)
    assert set(cf.recorded_finals(2027, repo)) == {"p1040"}
    [p915] = [w for w in cf.knowledge_draft_list(2027, repo) if w.stem == "p915"]
    assert p915.final_url(2027) == "https://www.irs.gov/pub/irs-prior/p915--2027.pdf"


# ── fix 2: the irs-dft drafts the knowledge pack cites ──────────────────────


def test_the_knowledge_draft_list_is_derived_and_never_reaches_watch_list(watch):
    drafts = cf.knowledge_draft_list(2026, watch)
    assert [w.stem for w in drafts] == ["p915", "f1040v"]                  # f1040sa is a draft pack: re-pin issue
    assert drafts[1].why == ("knowledge/federal/2026.yaml cites the draft at payment_options.citation.url, "
                             "mailing_addresses.citation.source, mailing_addresses.citation.url: re-verify the "
                             "knowledge, not a re-pin")
    assert drafts[1].final_url(2026) == "https://www.irs.gov/pub/irs-prior/f1040v--2026.pdf"
    assert not {w.stem for w in drafts} & {w.stem for w in cf.watch_list(2026)}
    assert cf.knowledge_draft_list(2026, watch, exclude=frozenset({"p915"})) == drafts[1:]


def test_a_posted_knowledge_cited_final_files_its_own_issue_not_the_repin_issue(watch, capsys):
    head, runner = _Head({"f1040v", "i1040gi"}), _Runner()
    assert cf.main([], head=head, runner=runner) == 0
    out = capsys.readouterr().out
    assert "Re-pin list (1): i1040gi" in out and "Knowledge re-verify list (1): f1040v" in out
    bodies = runner.created()
    assert set(bodies) == {REPIN, KNOWLEDGE_LABEL}
    assert "f1040v" not in bodies[REPIN] and "p915" not in bodies[REPIN]
    knowledge = bodies[KNOWLEDGE_LABEL]
    assert "<!-- knowledge-finals-signature: f1040v -->" in knowledge
    assert "finals-signature: f1040v" not in bodies[REPIN]
    assert "https://www.irs.gov/pub/irs-prior/f1040v--2026.pdf" in knowledge and "Still 404 (1): `p915`" in knowledge
    assert "scripts/repin_final.py must not be run on them" in knowledge and cf.CLOSING_NOTE in knowledge
    # each final is HEADed once: the draft pack f1040sa only by the re-pin watch
    assert head.seen.count("https://www.irs.gov/pub/irs-prior/f1040sa--2026.pdf") == 1
    # only knowledge-cited finals posted: JT6's trigger (the re-pin issue) stays quiet
    only = _Runner()
    assert cf.main([], head=_Head({"f1040v", "p915"}), runner=only) == 0
    assert set(only.created()) == {KNOWLEDGE_LABEL} and "Re-pin list (0): none yet" in capsys.readouterr().out
    assert "<!-- knowledge-finals-signature: f1040v,p915 -->" in only.created()[KNOWLEDGE_LABEL]


def test_the_knowledge_issue_is_upserted_and_acknowledged_like_the_others(watch):
    first = _Runner()
    assert cf.main([], head=_Head({"f1040v"}), runner=first) == 0
    body = first.created()[KNOWLEDGE_LABEL]
    same = _Runner(open_issue="31", body=body)
    assert cf.main([], head=_Head({"f1040v"}), runner=same) == 0
    assert [c[:2] for c in same.calls] == [["label", "create"], ["issue", "list"], ["issue", "view"]]
    grown = _Runner(open_issue="31", body=body)
    assert cf.main([], head=_Head({"f1040v", "p915"}), runner=grown) == 0
    assert [c[:2] for c in grown.calls][-2:] == [["issue", "edit"], ["issue", "comment"]]
    # closed by a person (a ticked box): acknowledged, not re-opened; a new posting files anew
    acked = _Runner(closed=[{"number": 31, "body": body.replace("- [ ]", "- [x]")}])
    assert cf.main([], head=_Head({"f1040v"}), runner=acked) == 0
    assert ["issue", "create"] not in [c[:2] for c in acked.calls]
    new = _Runner(closed=[{"number": 31, "body": body}])
    assert cf.main([], head=_Head({"f1040v", "p915"}), runner=new) == 0
    assert [c[:2] for c in new.calls][-1] == ["issue", "create"]
    # the re-pin issue's signature never matches the knowledge issue's (and the other way round)
    repin_closed = _Runner(closed=[{"number": 9, "body": "<!-- finals-signature: f1040v -->"}])
    assert cf.main([], head=_Head({"f1040v"}), runner=repin_closed) == 0
    assert ["issue", "create"] in [c[:2] for c in repin_closed.calls]


def test_once_the_knowledge_cites_the_final_the_stem_leaves_the_list(watch, capsys):
    _knowledge(watch, KNOWLEDGE_2026.replace("irs-dft/f1040v--dft.pdf", "irs-prior/f1040v--2026.pdf"))
    assert [w.stem for w in cf.knowledge_draft_list(2026, watch)] == ["p915"]
    assert set(cf.recorded_finals(2026, watch)) == {"p1040", "f1040v"}
    runner = _Runner()
    assert cf.main([], head=_Head({"f1040v"}), runner=runner) == 0
    assert runner.calls == [] and "Knowledge re-verify list (0): none yet" in capsys.readouterr().out
    # a knowledge pack with no draft left to re-verify prints no knowledge section at all
    _knowledge(watch, "jurisdiction: federal\ntax_year: 2026\n")
    assert cf.knowledge_draft_list(2026, watch) == []
    assert cf.main([], head=_Head(set()), runner=_Runner()) == 0
    assert "Knowledge re-verify list" not in capsys.readouterr().out


def test_a_knowledge_cited_draft_of_a_final_pack_is_listed_and_an_unported_stem_is_headed_once(watch):
    # The Form 1040 pack is final, yet the knowledge pack still cites its draft: exactly what to re-verify.
    _final_pack(watch, 2026, "f1040", "f1040")
    # Form 8995 has a TY2025 pack and none for 2026 (unported), and the knowledge cites its draft.
    _final_pack(watch, 2025, "f8995", "f8995")
    _knowledge(watch, KNOWLEDGE_2026 + 'extra:\n  - url: "https://www.irs.gov/pub/irs-dft/f1040--dft.pdf"\n'
                                       '  - url: "https://www.irs.gov/pub/irs-dft/f8995--dft.pdf"\n')
    assert "f1040" in [w.stem for w in cf.knowledge_draft_list(2026, watch)]
    head = _Head(set())
    assert cf.main([], head=head, runner=_Runner()) == 0
    assert head.seen.count("https://www.irs.gov/pub/irs-prior/f8995--2026.pdf") == 1        # the port watch only
    assert head.seen.count("https://www.irs.gov/pub/irs-prior/f1040--2026.pdf") == 1


def test_assume_posted_rehearses_the_knowledge_issue_offline(watch, capsys):
    runner = _Runner()
    assert cf.main(["--dry-run", "--assume-posted", "f1040v,p1040"], head=_Head(set()), runner=runner) == 0
    out = capsys.readouterr().out
    assert runner.calls == []
    assert "ASSUMED  https://www.irs.gov/pub/irs-prior/f1040v--2026.pdf" in out
    assert "DRY RUN: would file the 'ty2026-finals: re-verify knowledge' issue" in out
    assert "<!-- knowledge-finals-signature: f1040v -->" in out
    assert "Re-pin list (0): none yet" in out
    assert "--assume-posted named 1 stem(s) this run does not watch" in out and out.rstrip().endswith("p1040")


def test_a_blind_knowledge_cited_final_fails_the_watch(watch, capsys):
    head = lambda url: 503 if "/p915--" in url else 404  # noqa: E731
    assert cf.main([], head=head, runner=_Runner()) == 1
    assert "WATCH BLIND for 1 URL(s)" in capsys.readouterr().out


# ── fix 3: a HEAD 200 is a trigger, not evidence ─────────────────────────────

U = "https://www.irs.gov/pub/irs-prior/f1040v--2026.pdf"


def _urlopen(monkeypatch, script: list) -> tuple[list[str], list[float]]:
    """cf.urllib.request.urlopen pops the next scripted answer: an exception to raise, or (status, Content-Type)."""
    seen: list[str] = []
    sleeps: list[float] = []

    class _Resp:
        def __init__(self, code, content_type):
            self.code = code
            self.headers = {} if content_type is None else {"Content-Type": content_type}

        def getcode(self):
            return self.code

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout=None):
        seen.append(req.full_url)
        answer = script.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return _Resp(*answer)

    monkeypatch.setattr(cf.urllib.request, "urlopen", urlopen)
    return seen, sleeps


@pytest.mark.parametrize("content_type", ["text/html; charset=UTF-8", "text/plain", "application/xhtml+xml",
                                          "application/json", "TEXT/HTML"])
def test_a_200_that_is_not_a_pdf_is_blind_and_not_retried(monkeypatch, content_type):
    seen, sleeps = _urlopen(monkeypatch, [(200, content_type), (200, "application/pdf")])
    with pytest.raises(cf.NotAPdf, match="a web page, not the PDF"):
        cf.head_status(U, sleep=sleeps.append)
    assert len(seen) == 1 and sleeps == []


@pytest.mark.parametrize("content_type", ["application/pdf", "application/pdf; qs=0.001", None,
                                          "application/octet-stream"])
def test_a_pdf_or_unclear_200_is_still_the_answer(monkeypatch, content_type):
    seen, sleeps = _urlopen(monkeypatch, [(200, content_type)])
    assert cf.head_status(U, sleep=sleeps.append) == 200 and len(seen) == 1


def test_the_retries_are_unchanged_and_a_web_page_after_a_503_is_still_blind(monkeypatch):
    seen, sleeps = _urlopen(monkeypatch, [urllib.error.HTTPError(U, 503, "Service Unavailable", {}, None),
                                          (200, "text/html")])
    with pytest.raises(cf.NotAPdf):
        cf.head_status(U, sleep=sleeps.append)
    assert len(seen) == 2 and sleeps == [2.0]
    seen, sleeps = _urlopen(monkeypatch, [urllib.error.HTTPError(U, 404, "Not Found", {}, None)])
    assert cf.head_status(U, sleep=sleeps.append) == 404 and sleeps == []      # a 404 is an answer, never retried
    # repin_final.py's posted_stems() catches ValueError: a web page fails it cleanly, never as posted
    assert issubclass(cf.NotAPdf, ValueError)


def test_a_web_page_200_makes_the_watch_blind_not_posted(watch, monkeypatch, capsys):
    """Through main(): the knowledge-cited final answering 200 with an HTML page is an ERROR, nothing is filed."""
    def urlopen(req, timeout=None):
        if "/f1040v--" in req.full_url:
            class _Page:
                code, headers = 200, {"Content-Type": "text/html; charset=UTF-8"}

                def getcode(self):
                    return self.code

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False
            return _Page()
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(cf.urllib.request, "urlopen", urlopen)
    runner = _Runner()
    assert cf.main([], head=lambda url: cf.head_status(url, sleep=lambda s: None), runner=runner) == 1
    out = capsys.readouterr().out
    assert runner.calls == [] and "Knowledge re-verify list (0): none yet" in out
    assert "WATCH BLIND for 1 URL(s)" in out and "f1040v--2026.pdf: HTTP 200 with Content-Type" in out


def test_check_watches_a_web_page_with_a_newer_last_modified_is_blind_not_fired():
    """The same defect class in check_watches.py's drafts watch (JT5g): it used to FIRE as "a newer upload"."""
    nec = cw.DRAFT_URL.format(stem="f1040nrn")
    oi = cw.DRAFT_URL.format(stem="f1040nro")
    page = cw.Reply(200, b"<html><body>Sorry, something went wrong</body></html>", "Mon, 21 Dec 2026 10:00:00 GMT")
    pages = {nec: page, oi: page}
    w = cw.watch_drafts(lambda url: pages.get(url, cw.Reply(404)), 2026)
    assert w.by(cw.FIRED) == [] and [i.target for i in w.by(cw.BLIND)] == ["f1040nrn", "f1040nro"]
    assert all("a web page, not the PDF" in i.detail for i in w.items)


# ── the real tree (merge-stable invariants only) ─────────────────────────────


def test_the_real_tree_no_longer_re_alerts_pub_1040_and_keeps_the_lists_apart(capsys):
    year = cf.provisional_year()
    assert year == 2026
    recorded = cf.recorded_finals(year)
    assert "p1040" in recorded                                              # recorded 2026-12-17
    every = cf.watch_list(year)
    keep, already = cf.split_recorded(every, recorded)
    assert "p1040" in {w.stem for w in already} and all(w.why == cf.PUBLICATION for w in already)
    drafts = cf.knowledge_draft_list(year, exclude=frozenset(w.stem for w in every))
    assert not {w.stem for w in drafts} & {w.stem for w in every}           # never a draft pack or a publication
    assert all(w.why.startswith("knowledge/federal/2026.yaml cites the draft at ") for w in drafts)
    # The evidence of 2026-12-21: Pub 1040's final posted; under the old watch it was the whole re-pin list.
    runner = _Runner()
    assert cf.main(["--dry-run"], head=_Head({"p1040"}), runner=runner) == 0
    out = capsys.readouterr().out
    assert "Re-pin list (0): none yet" in out and "'ty2026-finals: re-pin now'" not in out and runner.calls == []
