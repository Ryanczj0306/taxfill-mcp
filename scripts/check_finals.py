#!/usr/bin/env python
"""Finals watch (Phase J JT0c): has the IRS posted the final revision of a form a draft pack mirrors?

A draft pack (``source_status: draft``) is authored against ``irs.gov/pub/irs-dft/<form>--dft.pdf``
while its year's knowledge pack is provisional. The final revision lands at
``irs.gov/pub/irs-prior/<form>--<year>.pdf``. This script HEADs that URL for every draft pack of the
oldest provisional federal year (the season in progress; see provisional_year), plus the publications the year's knowledge pack waits on (Pub 1040,
the Form 1040 instructions and Pub 501; all 404 for 2026 on 2026-09-23). Any that answer 200 are
the re-pin list, and the script opens or updates ONE issue labeled ``ty<year>-finals: re-pin now``.
That issue is JT6's only trigger, so the watch runs in its own workflow (.github/workflows/finals.yml),
not in freshness.yml, whose failures carry other reds. The workflow also runs scripts/check_watches.py (Phase K
JK8), the named watches that each file their own issue (JT5g drafts, the next year's Rev. Proc., revised
non-draft forms, the tier-1 state blanks).

Unported finals (TY2026 fix, 2026-12-17): a form the newest EARLIER year ships a pack for, with no pack at all in
the watched year (Schedule NEC / OI of Form 1040-NR, f1040nrn / f1040nro, and f8995 for TY2026), has no draft to
watch, so its final was never HEADed. unported_list() derives those stems from the packs themselves (the baseline
year moves with the watched year, so rollover needs no edit) and HEADs their irs-prior finals too. A posted one
goes to its OWN issue, ``ty<year>-finals: port new packs``, never into the re-pin issue or watch_list(): there
is no pack to re-pin, and scripts/repin_final.py reads watch_list() only. A stem leaves the list once its pack
is ported: all three TY2026 stems were ported 2026-12-17 (f8995 as a draft, so it is now on watch_list()), so the
TY2026 unported list is empty; the mechanism stays for the next year's new forms.

Three fixes (2026-12-21), each read off the year's knowledge pack (knowledge/federal/<year>.yaml), never a hand list,
so they roll over with the watched year:

  1. A recorded publication leaves the re-pin list. A publication's final was re-alerted every run once posted:
     the final Pub 1040 (2026) (PDF created 2026-12-01) is recorded in the knowledge pack since 2026-12-17, yet the
     dry run still listed p1040 alone, so every run would re-file the re-pin issue for it. recorded_finals() is the stems whose
     final (https://www.irs.gov/pub/irs-prior/<stem>--<year>.pdf) the knowledge pack cites while it no longer cites
     their irs-dft draft; such a publication is printed as "already recorded" and not HEADed. watch_list() itself is
     unchanged (every draft pack plus the publications): a draft pack is never dropped, its pack still needs the
     re-pin.
  2. The irs-dft drafts the knowledge pack cites are watched. The provisional pack cited drafts that are not draft
     packs (for 2026 the Form 1040-V and Pub 915 drafts); their finals posted in November 2026 unseen, and the
     1040-V final moved five states' with-payment address. knowledge_draft_list() derives those stems (an irs-dft
     citation whose stem is no draft pack of the year, not already watched, not recorded final) and HEADs their
     irs-prior finals like the rest. A posted one goes to its OWN issue, ``ty<year>-finals: re-verify knowledge``,
     with its own signature marker; never into the re-pin issue or watch_list(), which scripts/repin_final.py
     reads. A stem leaves the list once the knowledge pack no longer cites its draft. Only a full irs-dft URL in a
     YAML value counts (see KNOWLEDGE below): a draft named by title alone is invisible, so the knowledge pack gives
     every draft a block names its URL (2026-12-21 review: the 2026 pack named the Form 2441 and Form 8863
     instructions, Form 8863 and the Schedule 8812 instructions by title, and this list was empty; it now holds the
     i8863, i1040s8 and i1040nr drafts, and the posted Form 2441, its instructions and Form 8863 are recorded
     finals; packages/core/tests/test_dec21_fed_fixes.py guards the pack).
  3. A HEAD 200 is a trigger, not evidence. irs.gov can answer 200 with an HTML page; a 200 whose Content-Type is
     clearly not a PDF (text/*, HTML, XML, JSON) raises NotAPdf, so the URL is reported as an ERROR (the watch is
     blind) and never as posted. It is not retried (retrying a web page will not help); the 5xx, timeout and
     connection retries are unchanged, and a 200 with no Content-Type or application/pdf is still the answer.

    python scripts/check_finals.py                 # HEAD, then file/update the issue via gh
    python scripts/check_finals.py --dry-run       # HEAD, print the re-pin list and the issue; file nothing
    python scripts/check_finals.py --dry-run --assume-posted f1040es   # rehearse the issue offline

Exit 0 when the watch ran (whether or not anything posted), 1 when a HEAD failed for a reason
other than 404 (a blind watch must not look like a quiet one).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "packages" / "core" / "src"))

from taxfill_core.fetch import _USER_AGENT, ensure_certificates  # noqa: E402
from taxfill_core.knowledge import provisional_marker  # noqa: E402
from taxfill_core.schemas.formpack import load_pack  # noqa: E402

# The year-level publications the provisional knowledge pack waits on (docs/dev/ROADMAP.md JT0c).
PUBLICATIONS = ("p1040", "i1040gi", "p501")
FINAL_URL = "https://www.irs.gov/pub/irs-prior/{stem}--{year}.pdf"
TIMEOUT = 30.0
# A 5xx, a timeout or a connection failure gets three attempts (about 2 s, then 6 s apart) before it blinds the
# watch: run 37363005332 (2026-10-05) went red on a single HTTP 503 from irs.gov, and the next scheduled run
# was green (re-plan JK2). A 200 or a 404 on any attempt is the answer; a 404 is never retried.
RETRY_ATTEMPTS = 3
RETRY_BACKOFF = (2.0, 6.0)
# The year's knowledge pack, read for what it cites (fixes 1 and 2 of 2026-12-21). Only a full irs.gov URL in a YAML
# value is a citation: a comment, or a bare "irs-dft/<stem>--dft.pdf" remark in prose, is not.
KNOWLEDGE = "knowledge/federal/{year}.yaml"
_IRS_PDF = re.compile(r"https?://(?:www\.)?irs\.gov/pub/(irs-prior|irs-dft)/([a-z0-9]+)--([0-9]{4}|dft)\.pdf",
                      re.IGNORECASE)
PUBLICATION = "publication"


@dataclass(frozen=True)
class Watched:
    stem: str      # the IRS file stem, e.g. "f1040s1a"
    why: str       # "draft pack formpacks/federal/2026/sched_1a (Created 4/27/26)" or "publication"

    def final_url(self, year: int) -> str:
        return FINAL_URL.format(stem=self.stem, year=year)


def provisional_year(repo: Path = REPO) -> int | None:
    """The OLDEST federal year whose knowledge pack is provisional (the season in progress); None when every year
    is filing-grade.

    Phase K JK8 (2026-10-24): oldest, not newest. The next year's provisional pack can be started before this
    year's finals land (its Rev. Proc. posts in October-November, the finals December-March); watching the newest
    year would then move every watch to it and silence this season's triggers (JT6 finals, the revised non-draft
    packs, JS7a state blanks). The year moves on only when JT6 flips this year to filing-grade.
    """
    years = sorted(int(p.stem) for p in (repo / "knowledge" / "federal").glob("[0-9][0-9][0-9][0-9].yaml"))
    provisional = [y for y in years if provisional_marker("federal", y, base_dir=repo / "knowledge") is not None]
    return provisional[0] if provisional else None


def _draft_stem(source_url: str) -> str:
    name = source_url.rstrip("/").rsplit("/", 1)[-1]
    return name.removesuffix(".pdf").removesuffix("--dft")


def watch_list(year: int, repo: Path = REPO) -> list[Watched]:
    """Every federal draft pack of ``year`` (by its IRS file stem) plus the year-level publications."""
    watched: dict[str, Watched] = {}
    for path in sorted((repo / "formpacks" / "federal" / str(year)).glob("*/pack.yaml")):
        pack = load_pack(path)
        if pack.source_status == "draft":
            stem = _draft_stem(pack.source_url)
            rel = path.parent.relative_to(repo).as_posix()
            watched.setdefault(stem, Watched(stem, f"draft pack {rel} (Created {pack.draft_created})"))
    for stem in PUBLICATIONS:
        watched.setdefault(stem, Watched(stem, PUBLICATION))
    return list(watched.values())


def _stem(source_url: str) -> str:
    """The IRS file stem of any pack's source: irs-dft f1040s1a--dft.pdf, irs-prior f8995--2025.pdf and irs-pdf
    f1040es.pdf all reduce to the form's stem."""
    return source_url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".pdf").split("--")[0]


def _federal_stems(year: int, repo: Path) -> dict[str, str]:
    """IRS file stem -> pack directory for every federal pack of ``year``, whatever its source_status."""
    out: dict[str, str] = {}
    for path in sorted((repo / "formpacks" / "federal" / str(year)).glob("*/pack.yaml")):
        url = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("source_url") or ""
        if url:
            out.setdefault(_stem(url), path.parent.relative_to(repo).as_posix())
    return out


def baseline_year(year: int, repo: Path = REPO) -> int | None:
    """The newest federal pack year before ``year`` (the forms the tool already supports)."""
    prior = [int(p.name) for p in (repo / "formpacks" / "federal").glob("[0-9][0-9][0-9][0-9]")
             if p.is_dir() and int(p.name) < year]
    return max(prior, default=None)


def unported_list(year: int, repo: Path = REPO, exclude: frozenset[str] = frozenset()) -> list[Watched]:
    """Every stem the baseline year ships a pack for that has NO ``year`` pack (no draft to watch, nothing to
    re-pin), minus ``exclude`` (the watch_list stems). Never part of watch_list(), so never fed to repin_final.py."""
    base = baseline_year(year, repo)
    if base is None:
        return []
    skip = set(_federal_stems(year, repo)) | set(exclude)
    return [Watched(stem, f"no TY{year} pack; last ported as {rel} (TY{base}): port, not a re-pin")
            for stem, rel in _federal_stems(base, repo).items() if stem not in skip]


def _strings(node, path: str = ""):
    """(dotted path, text) for every string value of a parsed YAML tree ("mailing_addresses.citation.url", …)."""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _strings(value, f"{path}[{i}]")


def knowledge_citations(year: int, repo: Path = REPO) -> dict[tuple[str, str], list[str]]:
    """(kind, stem) -> the YAML paths of knowledge/federal/<year>.yaml that cite it, where kind is "final" (a full
    https://www.irs.gov/pub/irs-prior/<stem>--<year>.pdf URL, this year only) or "draft" (irs-dft/<stem>--dft.pdf).
    Empty when the year has no knowledge pack. Fix 1 and 2 of 2026-12-21 read it."""
    path = repo / KNOWLEDGE.format(year=year)
    if not path.is_file():
        return {}
    cites: dict[tuple[str, str], list[str]] = {}
    for where, text in _strings(yaml.safe_load(path.read_text(encoding="utf-8")) or {}):
        for folder, stem, rev in _IRS_PDF.findall(text):
            folder, stem, rev = folder.lower(), stem.lower(), rev.lower()
            if folder == "irs-dft" and rev == "dft":
                kind = "draft"
            elif folder == "irs-prior" and rev == str(year):
                kind = "final"
            else:   # another year's final (e.g. irs-prior/i8938--2021.pdf), or a malformed pairing
                continue
            paths = cites.setdefault((kind, stem), [])
            if where not in paths:
                paths.append(where)
    return cites


def _where(paths: list[str], shown: int = 3) -> str:
    more = f" (+{len(paths) - shown} more)" if len(paths) > shown else ""
    return ", ".join(paths[:shown]) + more


def recorded_finals(year: int, repo: Path = REPO) -> dict[str, list[str]]:
    """Stem -> the YAML paths citing its final, for every stem whose ``year`` final the knowledge pack cites while it
    no longer cites the stem's irs-dft draft (fix 1, 2026-12-21): the final is recorded, so a publication among
    them is not re-alerted. A stem still cited as a draft anywhere is not recorded (its knowledge still rests on
    the draft somewhere)."""
    return _recorded(knowledge_citations(year, repo))


def _recorded(cites: dict[tuple[str, str], list[str]]) -> dict[str, list[str]]:
    return {stem: paths for (kind, stem), paths in cites.items() if kind == "final" and ("draft", stem) not in cites}


def split_recorded(watched: list[Watched], recorded: dict[str, list[str]]) -> tuple[list[Watched], list[Watched]]:
    """(still watched, already recorded): a PUBLICATION whose final is recorded leaves the re-pin list. A draft pack
    never does, whatever the knowledge cites: its pack still needs the re-pin."""
    keep = [w for w in watched if not (w.why == PUBLICATION and w.stem in recorded)]
    return keep, [w for w in watched if w not in keep]


def _draft_pack_stems(year: int, repo: Path) -> set[str]:
    """The IRS file stems of the ``year`` federal packs still pinned to a draft (source_status: draft)."""
    out = set()
    for path in sorted((repo / "formpacks" / "federal" / str(year)).glob("*/pack.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if data.get("source_status") == "draft" and data.get("source_url"):
            out.add(_stem(data["source_url"]))
    return out


def knowledge_draft_list(year: int, repo: Path = REPO, exclude: frozenset[str] = frozenset()) -> list[Watched]:
    """Every irs-dft draft the ``year`` knowledge pack cites whose stem is no draft pack of the year and not already
    recorded final, minus ``exclude`` (the stems this run already watches: the draft packs, the publications and the
    unported forms), so each final is HEADed and filed once (fix 2, 2026-12-21). A final pack's stem may be listed:
    its knowledge still citing the draft is exactly what to re-verify. Never part of watch_list(), so never fed to
    repin_final.py."""
    cites = knowledge_citations(year, repo)
    skip = _draft_pack_stems(year, repo) | set(_recorded(cites)) | set(exclude)
    rel = KNOWLEDGE.format(year=year)
    return [Watched(stem, f"{rel} cites the draft at {_where(paths)}: re-verify the knowledge, not a re-pin")
            for (kind, stem), paths in cites.items() if kind == "draft" and stem not in skip]


class NotAPdf(ValueError):
    """A 200 whose Content-Type is clearly not a PDF (fix 3, 2026-12-21): the watch cannot see the final, so the URL
    is an ERROR (blind), never posted. A ValueError, so scripts/repin_final.py's posted_stems() fails cleanly too."""


def not_a_pdf(content_type: str | None) -> bool:
    """True when a Content-Type header clearly names something other than a PDF (text/*, HTML, XML, JSON). A missing
    header, application/pdf and application/octet-stream are not clear, so a 200 carrying one stays the answer."""
    media = (content_type or "").split(";", 1)[0].strip().lower()
    return media.startswith("text/") or any(word in media for word in ("html", "xml", "json"))


def head_status(url: str, sleep: Callable[[float], None] = time.sleep) -> int:
    """The HTTP status of a HEAD request (404 is an answer, not an error); transient failures are retried.

    ``sleep`` is the backoff's injection point (tests pass a recorder). After RETRY_ATTEMPTS a 5xx is returned
    as the status and a connection failure is raised, so run_watch reports either as an ERROR. A 200 that is clearly
    not a PDF (not_a_pdf) raises NotAPdf at once, unretried: a web page served with 200 is blind, not posted.
    """
    ensure_certificates()
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": _USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                code, content_type = resp.getcode(), resp.headers.get("Content-Type")
        except urllib.error.HTTPError as exc:
            if attempt == RETRY_ATTEMPTS or not 500 <= exc.code <= 599:
                return exc.code
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            if attempt == RETRY_ATTEMPTS:
                raise
        else:
            if code == 200 and not_a_pdf(content_type):
                raise NotAPdf(f"HTTP 200 with Content-Type {content_type!r}: a web page, not the PDF "
                              "(a 200 is a trigger, not evidence) — check the final by hand")
            return code
        sleep(RETRY_BACKOFF[min(attempt, len(RETRY_BACKOFF)) - 1])
    raise AssertionError("unreachable")  # pragma: no cover


@dataclass
class WatchResult:
    year: int
    posted: list[Watched]
    missing: list[Watched]
    errors: list[str]


def run_watch(year: int, watched: list[Watched], head: Callable[[str], int] = head_status,
              assume_posted: frozenset[str] = frozenset()) -> WatchResult:
    result = WatchResult(year, [], [], [])
    for w in watched:
        url = w.final_url(year)
        if w.stem in assume_posted:
            result.posted.append(w)
            print(f"  ASSUMED  {url}  ({w.why})")
            continue
        try:
            code = head(url)
        except Exception as exc:  # a timeout or DNS failure blinds the watch
            result.errors.append(f"{url}: {exc}")
            print(f"  ERROR    {url}  {exc}")
            continue
        if code == 200:
            result.posted.append(w)
            print(f"  POSTED   {url}  ({w.why})")
        elif code == 404:
            result.missing.append(w)
            print(f"  404      {url}")
        else:
            result.errors.append(f"{url}: HTTP {code}")
            print(f"  ERROR    {url}  HTTP {code}")
    return result


def issue_label(year: int) -> str:
    return f"ty{year}-finals: re-pin now"


def issue_title(year: int) -> str:
    return f"TY{year} finals posted: re-pin the draft packs (JT6)"


def issue_body(result: WatchResult) -> str:
    lines = [
        f"The finals watch (scripts/check_finals.py) found {len(result.posted)} TY{result.year} final revision(s) "
        f"on irs.gov/pub/irs-prior/:",
        "",
    ]
    lines += [f"- [ ] `{w.stem}` — {w.final_url(result.year)} ({w.why})" for w in result.posted]
    lines += [
        "",
        f"Still 404 ({len(result.missing)}): " + (", ".join(f"`{w.stem}`" for w in result.missing) or "none"),
        "",
        "Re-pin per docs/dev/ROADMAP.md JT6: re-audit each pack against the FINAL face, set source_status: final, "
        "record the final's pdf_sha256, and re-read every form_line off the final.",
        "",
        CLOSING_NOTE,
    ]
    return "\n".join(lines)


def _gh(args: list[str], dry_run: bool, runner=subprocess.run) -> str:
    shown = ("<the issue body below>" if "\n" in a else json.dumps(a) if " " in a else a for a in args)
    print("  $ gh " + " ".join(shown))
    if dry_run:
        return ""
    out = runner(["gh", *args], check=True, capture_output=True, text=True)
    return out.stdout.strip()


# Phase K JK8 (2026-10-24): a watch's condition can hold all season (a revised form, a release that stays on the
# newsroom, a host that refuses scripts), so a person must be able to acknowledge an issue by closing it.
CLOSING_NOTE = ("Closing this issue acknowledges it: while the watch keeps finding the same thing, the issue stays "
                "closed; when it finds something new, it opens a fresh issue.")


def _closed_match(label: str, body: str, signature: str | None, dry_run: bool, runner) -> str | None:
    """The number of a closed ``label`` issue that already said this (the same ``signature`` or, without one, the
    same body), or None."""
    out = _gh(["issue", "list", "--label", label, "--state", "closed", "--limit", "30", "--json", "number,body"],
              dry_run, runner)
    try:
        issues = json.loads(out) if out else []
    except json.JSONDecodeError:
        issues = []
    for issue in issues if isinstance(issues, list) else []:
        if not isinstance(issue, dict):
            continue
        text = issue.get("body") or ""
        if (signature in text) if signature else text == body:
            return str(issue.get("number"))
    return None


def upsert_issue(label: str, title: str, body: str, *, comment: str, color: str, description: str, dry_run: bool,
                 runner=subprocess.run, signature: str | None = None) -> None:
    """Open the issue labeled ``label``, or update the open one's title and body and comment on it when the body
    changed. With no open issue, a closed one that already said this (the same ``signature`` string in its body,
    or the same body when none is given) means a person acknowledged it: nothing is re-opened (CLOSING_NOTE).

    Phase K JK8 (2026-10-24): shared with scripts/check_watches.py, whose named watches each file their own issue.
    """
    print(f"\n=== {'DRY RUN: would file' if dry_run else 'Filing'} the '{label}' issue ===")
    _gh(["label", "create", label, "--color", color, "--force", "--description", description], dry_run, runner)
    found = _gh(["issue", "list", "--label", label, "--state", "open", "--json", "number", "--jq", ".[0].number"],
                dry_run, runner)
    if found:
        # The daily run comments only when the body changed, so the issue is not a daily echo.
        if _gh(["issue", "view", found, "--json", "body", "--jq", ".body"], dry_run, runner) == body:
            print(f"  issue #{found} already says this; unchanged")
            return
        _gh(["issue", "edit", found, "--title", title, "--body", body], dry_run, runner)
        _gh(["issue", "comment", found, "--body", comment], dry_run, runner)
    elif (closed := _closed_match(label, body, signature, dry_run, runner)) is not None:
        print(f"  issue #{closed} was closed with this same content: acknowledged, not re-opened")
        return
    else:
        _gh(["issue", "create", "--title", title, "--label", label, "--body", body], dry_run, runner)
    if dry_run:
        print("\n--- issue body ---\n" + body)


def finals_signature(result: WatchResult) -> str:
    """The posted stems as an HTML comment, so a person's edits to a closed issue (a ticked box, a note) do not count
    as a different finding (JK8 re-verify, 2026-10-24: matching the whole body re-filed one duplicate)."""
    return f"<!-- finals-signature: {','.join(sorted(w.stem for w in result.posted))} -->"


def file_issue(result: WatchResult, dry_run: bool, runner=subprocess.run) -> None:
    """Open the re-pin issue, or update the open one's body and comment on it."""
    signature = finals_signature(result)
    upsert_issue(issue_label(result.year), issue_title(result.year), f"{issue_body(result)}\n\n{signature}",
                 comment=f"Finals watch: now {len(result.posted)} posted.", color="D93F0B",
                 description=f"TY{result.year} IRS finals posted; JT6 re-pins the draft packs", dry_run=dry_run,
                 runner=runner, signature=signature)


def port_issue_label(year: int) -> str:
    return f"ty{year}-finals: port new packs"


def port_signature(result: WatchResult) -> str:
    """Its own marker, so it can never match (or be matched by) the re-pin issue's finals-signature."""
    return f"<!-- unported-finals-signature: {','.join(sorted(w.stem for w in result.posted))} -->"


def port_issue_body(result: WatchResult) -> str:
    lines = [
        f"The finals watch (scripts/check_finals.py) found {len(result.posted)} TY{result.year} final(s) on "
        f"irs.gov/pub/irs-prior/ for forms with NO TY{result.year} pack (no draft was ever watched):",
        "",
    ]
    lines += [f"- [ ] `{w.stem}` — {w.final_url(result.year)} ({w.why})" for w in result.posted]
    lines += [
        "",
        f"Still 404 ({len(result.missing)}): " + (", ".join(f"`{w.stem}`" for w in result.missing) or "none"),
        "",
        f"Port each as a new TY{result.year} pack authored against the FINAL (source_status: final, its pdf_sha256, "
        "every form_line read off the final), per docs/dev/CONTRIBUTING-PACKS.md. These are not re-pins: "
        "scripts/repin_final.py has no pack to compare and must not be run on them. A ported stem leaves this list.",
        "",
        CLOSING_NOTE,
    ]
    return "\n".join(lines)


def file_port_issue(result: WatchResult, dry_run: bool, runner=subprocess.run) -> None:
    signature = port_signature(result)
    upsert_issue(port_issue_label(result.year), f"TY{result.year} finals posted for unported forms: port new packs",
                 f"{port_issue_body(result)}\n\n{signature}",
                 comment=f"Finals watch: now {len(result.posted)} unported final(s) posted.", color="BFD4F2",
                 description=f"TY{result.year} IRS finals posted for forms with no TY{result.year} pack: port them",
                 dry_run=dry_run, runner=runner, signature=signature)


def knowledge_issue_label(year: int) -> str:
    return f"ty{year}-finals: re-verify knowledge"


def knowledge_signature(result: WatchResult) -> str:
    """Its own marker (fix 2, 2026-12-21), so it never matches, or is matched by, the re-pin or port signatures."""
    return f"<!-- knowledge-finals-signature: {','.join(sorted(w.stem for w in result.posted))} -->"


def knowledge_issue_body(result: WatchResult) -> str:
    rel = KNOWLEDGE.format(year=result.year)
    lines = [
        f"The finals watch (scripts/check_finals.py) found {len(result.posted)} TY{result.year} final(s) on "
        f"irs.gov/pub/irs-prior/ for irs-dft drafts that {rel} still cites (no draft pack mirrors them):",
        "",
    ]
    lines += [f"- [ ] `{w.stem}` — {w.final_url(result.year)} ({w.why})" for w in result.posted]
    lines += [
        "",
        f"Still 404 ({len(result.missing)}): " + (", ".join(f"`{w.stem}`" for w in result.missing) or "none"),
        "",
        "Re-verify each knowledge entry that cites the draft against the FINAL: read every figure, address and quoted "
        "word it takes from the draft off the final (a changed one is a knowledge fix with its tests), then cite the "
        "final (its irs-prior URL, source_status final, no draft_created). A 200 is the trigger, not the evidence: "
        f"open the final itself. A stem leaves this list once {rel} no longer cites its draft. These are not "
        "re-pins: no pack mirrors them, and scripts/repin_final.py must not be run on them. The year stays "
        "provisional until JT6 flips it.",
        "",
        CLOSING_NOTE,
    ]
    return "\n".join(lines)


def file_knowledge_issue(result: WatchResult, dry_run: bool, runner=subprocess.run) -> None:
    signature = knowledge_signature(result)
    upsert_issue(knowledge_issue_label(result.year),
                 f"TY{result.year} finals posted for drafts the knowledge pack cites: re-verify knowledge",
                 f"{knowledge_issue_body(result)}\n\n{signature}",
                 comment=f"Finals watch: now {len(result.posted)} knowledge-cited final(s) posted.", color="5319E7",
                 description=f"TY{result.year} IRS finals posted for drafts knowledge/federal/{result.year}.yaml "
                             "cites: re-verify",
                 dry_run=dry_run, runner=runner, signature=signature)


def main(argv: list[str] | None = None, head: Callable[[str], int] = head_status, runner=subprocess.run) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="print the re-pin list and the issue; file nothing")
    parser.add_argument("--year", type=int, help="the watched tax year (default: the oldest provisional year)")
    parser.add_argument("--assume-posted", default="", help="dry run only: comma-separated stems to treat as posted")
    args = parser.parse_args(argv)
    assume = frozenset(s.strip() for s in args.assume_posted.split(",") if s.strip())
    if assume and not args.dry_run:
        parser.error("--assume-posted is for --dry-run only")
    year = args.year or provisional_year()
    if year is None:
        print("No provisional federal knowledge pack ships: every year is filing-grade, nothing to watch.")
        return 0
    every = watch_list(year)
    # Fix 1 (2026-12-21): a publication whose final the knowledge pack records is not HEADed or re-alerted.
    recorded = recorded_finals(year)
    watched, already = split_recorded(every, recorded)
    print(f"=== TY{year} finals watch ({len(watched)} watched) ===")
    result = run_watch(year, watched, head=head, assume_posted=assume)
    print(f"\nRe-pin list ({len(result.posted)}): " + (", ".join(w.stem for w in result.posted) or "none yet"))
    if already:
        print(f"Already recorded, not re-alerted ({len(already)}; {KNOWLEDGE.format(year=year)} cites the final, not "
              "the draft): " + "; ".join(f"{w.stem} at {_where(recorded[w.stem])}" for w in already))
    if result.posted:
        file_issue(result, args.dry_run, runner)
    # Unported finals: HEADed like the rest, filed apart, never in the re-pin list (see the module docstring).
    unported = unported_list(year, exclude=frozenset(w.stem for w in every))
    if unported:
        print(f"\n=== TY{year} finals of unported forms ({len(unported)} watched; port, never re-pin) ===")
        port = run_watch(year, unported, head=head, assume_posted=assume)
        print(f"\nPort list ({len(port.posted)}): " + (", ".join(w.stem for w in port.posted) or "none yet"))
        if port.posted:
            file_port_issue(port, args.dry_run, runner)
        result.errors += port.errors
    # Fix 2 (2026-12-21): the irs-dft drafts the knowledge pack cites. HEADed like the rest, filed apart, never in the
    # re-pin list or watch_list(); a stem this run already watches is not HEADed twice.
    drafts = knowledge_draft_list(year, exclude=frozenset(w.stem for w in every) | {w.stem for w in unported})
    if drafts:
        print(f"\n=== TY{year} finals of drafts the knowledge pack cites ({len(drafts)} watched; re-verify the "
              "knowledge, never re-pin) ===")
        knowledge = run_watch(year, drafts, head=head, assume_posted=assume)
        print(f"\nKnowledge re-verify list ({len(knowledge.posted)}): "
              + (", ".join(w.stem for w in knowledge.posted) or "none yet"))
        if knowledge.posted:
            file_knowledge_issue(knowledge, args.dry_run, runner)
        result.errors += knowledge.errors
    unknown = sorted(assume - {w.stem for w in [*watched, *unported, *drafts]})
    if unknown:
        print(f"\n--assume-posted named {len(unknown)} stem(s) this run does not watch (a recorded final, or no "
              "draft pack, publication, unported form or knowledge-cited draft): " + ", ".join(unknown))
    if result.errors:
        print(f"\nWATCH BLIND for {len(result.errors)} URL(s):")
        for e in result.errors:
            print(f"  • {e}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
