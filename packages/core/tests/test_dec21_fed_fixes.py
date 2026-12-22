"""The 2026-12-21 review's federal-finals findings, fixed. Offline (no HEAD, no download); synthetic manifests only.

1. scripts/check_finals.py fix 2 watches only a FULL irs-dft URL in a YAML value. The TY2026 pack named several drafts
   by title alone (the 2026 Instructions for Form 2441, Form 8863 and its instructions, the Schedule 8812
   instructions), so on the real tree knowledge_draft_list(2026) was empty. Every value that names a draft by title
   now carries the draft's irs-dft URL in its block, and the blocks whose finals are posted rest on the finals:
   dependent_care on the final 2026 Instructions for Form 2441 (2026 Phaseout Schedule) and Form 2441 line 21,
   education_credits' form side on the final Form 8863 (lines 2 and 13), ptc on the final Form 8962, the Schedule
   1-A block on the final Schedule 1-A.
2. file_and_pay: a TY2026 dual-status return WITH a payment printed the address for the filer's state, though the
   final 2026 Form 1040-V sends "a dual-status alien" to P.O. Box 1303, Charlotte. It now takes the with-payment
   address from the year's dual-status where-to-file row; without a payment the address stays None (unpublished).
   TY2025 keeps its i1040nr (2025) p. 13 path.
3. The unpublished-address note said the year's instructions "are not posted"; the 2026 DRAFTS are posted. It now
   says the FINAL instructions are not posted and that no address is taken from a draft.
4. knowledge/anchor/selection.yaml: federal/2026/sched_a dropped its line-13 binding at the 12/9/26 re-draft, so its
   scorable count is 37, not 38.
5. The Pub 915 (2026) second pass quoted a four-bullet list as one sentence; it now quotes each bullet.

The face excerpts below are verbatim pypdf text of the documents named (read 2026-12-21; "Y our"-style extraction
splits and soft hyphens rejoined), just enough for each check to fail on the wrong data without the network.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from taxfill_core.calc import dependent_care_credit, education_credits
from taxfill_core.file_and_pay import FilingManifestItem, file_and_pay
from taxfill_core.knowledge import load_knowledge

REPO = Path(__file__).resolve().parents[3]
YEAR = 2026


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cf = _load("check_finals")

I2441_FINAL = "https://www.irs.gov/pub/irs-prior/i2441--2026.pdf"
F2441_FINAL = "https://www.irs.gov/pub/irs-prior/f2441--2026.pdf"
F8863_FINAL = "https://www.irs.gov/pub/irs-prior/f8863--2026.pdf"
F8962_FINAL = "https://www.irs.gov/pub/irs-prior/f8962--2026.pdf"
F1040S1A_FINAL = "https://www.irs.gov/pub/irs-prior/f1040s1a--2026.pdf"
F1040_FINAL = "https://www.irs.gov/pub/irs-prior/f1040--2026.pdf"
F1040V_FINAL = "https://www.irs.gov/pub/irs-prior/f1040v--2026.pdf"
P915_FINAL = "https://www.irs.gov/pub/irs-prior/p915--2026.pdf"
I8863_DRAFT = "https://www.irs.gov/pub/irs-dft/i8863--dft.pdf"
I1040S8_DRAFT = "https://www.irs.gov/pub/irs-dft/i1040s8--dft.pdf"
I1040NR_DRAFT = "https://www.irs.gov/pub/irs-dft/i1040nr--dft.pdf"
SCHED_3A_DRAFT = "https://www.irs.gov/pub/irs-dft/f1040s3a--dft.pdf"
SCHED_A_DRAFT = "https://www.irs.gov/pub/irs-dft/f1040sa--dft.pdf"
CHARLOTTE_1303 = "Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303"
LOUISVILLE = "Internal Revenue Service, P.O. Box 931000, Louisville, KY 40293-1000"

# 2026 Instructions for Form 2441 (final; PDF created 2026-12-15), page 5, "2026 Phaseout Schedule" — verbatim rows,
# joint column then the any-other-filing-status column.
_I2441_PHASEOUT = """\
$0 –  $15,000 .50 $0 –  $15,000 .50
 15,000 – 17,000 .49  15,000 – 17,000 .49
17,000 – 19,000 .48 17,000 – 19,000 .48
19,000 – 21,000 .47 19,000 – 21,000 .47
 21,000 – 23,000 .46  21,000 – 23,000 .46
 23,000 – 25,000 .45  23,000 – 25,000 .45
 25,000 – 27,000 .44  25,000 – 27,000 .44
 27,000 – 29,000 .43  27,000 – 29,000 .43
 29,000 – 31,000 .42  29,000 – 31,000 .42
 31,000 – 33,000 .41  31,000 – 33,000 .41
 33,000 – 35,000 .40  33,000 – 35,000 .40
 35,000 – 37,000 .39  35,000 – 37,000 .39
 37,000 – 39,000 .38  37,000 – 39,000 .38
 39,000 – 41,000 .37  39,000 – 41,000 .37
 41,000 – 43,000 .36  41,000 – 43,000 .36
43,000 – 150,000 .35 43,000 – 75,000 .35
 150,000 – 154,000 .34  75,000 – 77,000 .34
 154,000 – 158,000 .33  77,000 – 79,000 .33
 158,000 – 162,000 .32  79,000 – 81,000 .32
 162,000 – 166,000 .31  81,000 – 83,000 .31
 166,000 – 170,000 .30  83,000 – 85,000 .30
 170,000 – 174,000 .29 85,000 – 87,000 .29
 174,000 – 178,000 .28  87,000 – 89,000 .28
 178,000 – 182,000 .27  89,000 – 91,000 .27
 182,000 – 186,000 .26  91,000 – 93,000 .26
 186,000 – 190,000 .25 93,000 – 95,000 .25
 190,000 – 194,000 .24 95,000 – 97,000 .24
 194,000 – 198,000 .23  97,000 – 99,000 .23
 198,000 – 202,000 .22  99,000 – 101,000 .22
 202,000 – 206,000 .21  101,000 – 103,000 .21
 206,000 – No limit .20 103,000 – No limit .20"""

# The same instructions, "Married Persons Filing Separately" (page 2) — verbatim.
_I2441_MFS = (
    "Married Persons Filing Separately Generally, married persons must file a joint return to claim the credit. If "
    "your filing status is married filing separately and all of the following apply, you are considered unmarried for "
    "purposes of claiming the credit on Form 2441. • You lived apart from your spouse during the last 6 months of "
    "2026. • Your home was the qualifying person’s main home for more than half of 2026. • You paid more than half of "
    "the cost of keeping up that home for 2026."
)

# Form 2441 (2026), final (Created 4/30/26), line 21 — verbatim.
_F2441_LINE_21 = (
    "21 Enter $7,500 ($3,750 if married filing separately and you were required to enter your spouse’s earned income "
    "on line 19). However, don’t enter more than the maximum amount allowed under your dependent care plan. See "
    "instructions . . . . . 21 ... Cat. No. 11862M Form 2441 (2026) Created 4/30/26"
)

# Form 8863 (2026), final (Created 4/28/26), lines 2 and 13 — verbatim.
_F8863_LINES = (
    "2 Enter $180,000 if married filing jointly; or $90,000 if single, head of household, or qualifying surviving "
    "spouse . . . 2 ... 5 Enter $20,000 if married filing jointly; or $10,000 if single, head of household, or "
    "qualifying surviving spouse . . . 5 ... 13 Enter $180,000 if married filing jointly; or $90,000 if single, head "
    "of household, or qualifying surviving spouse . . . 13 ... Cat. No. 25379M Form 8863 (2026) Created 4/28/26"
)

# Pub 915 (2026), final (Nov 13, 2026): Base amount (p. 3), Maximum taxable part (p. 6) and Worksheet 1 — verbatim.
_P915_FINAL = (
    "Base amount. Your base amount is: • $25,000 if you are single, head of household, or qualifying surviving "
    "spouse; • $25,000 if you are married filing separately and lived apart from your spouse for all of 2026; • "
    "$32,000 if you are married filing jointly; or • $0 if you are married filing separately and lived with your "
    "spouse at any time during 2026. ... • The total of one-half of your benefits and all your other income is more "
    "than $34,000 ($44,000 if you are married filing jointly). ... 2. Multiply line 1 by 50% (0.50) ... 9. If you "
    "are: • Married filing jointly, enter $32,000; or • Single, head of household, qualifying surviving spouse, or "
    "married filing separately and you lived apart from your spouse for all of 2026, enter $25,000 ... 11. Enter "
    "$12,000 if married filing jointly; or $9,000 if single, ... 14. Multiply line 13 by 50% (0.50) ... 16. Multiply "
    "line 12 by 85% (0.85). ... 18. Multiply line 1 by 85% (0.85)"
)

# Form 1040-V (2026), final (Created 8/19/26), "Mailing Address for Payments", third row — verbatim.
_F1040V_DUAL_ROW = (
    "A foreign country, American Samoa, or Puerto Rico (or are excluding income under Internal Revenue Code section "
    "933), or use an APO or FPO address, or file Form 2555 or 4563, or are a dual-status alien or nonpermanent "
    "resident of Guam or the U.S. Virgin Islands Internal Revenue Service P.O. Box 1303 Charlotte, NC 28201-1303"
)


def _norm(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip()


def _quoted(text: str) -> list[str]:
    return re.findall(r'"([^"]+)"', _norm(text))


@pytest.fixture(scope="module")
def pack():
    return load_knowledge("federal", YEAR)


@pytest.fixture(scope="module")
def data() -> dict:
    return yaml.safe_load((REPO / "knowledge" / "federal" / f"{YEAR}.yaml").read_text(encoding="utf-8"))


# ══ 1. the finals watch sees every draft the knowledge pack rests on ══════════

# A value names an IRS draft document by title ("draft Form 8863", "Draft Instructions for Form 8863", "the draft 2026
# Schedule 8812 instructions"); a history remark ("the draft prints", "match the draft") does not.
_DRAFT_TITLE = re.compile(r"\bdraft\s+(?:\d{4}\s+)?(?:Form|Schedule|Instructions|Pub(?:lication)?)\b", re.IGNORECASE)
_IRS_DFT = re.compile(r"https?://(?:www\.)?irs\.gov/pub/irs-dft/[a-z0-9]+--dft\.pdf", re.IGNORECASE)


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def _title_only_drafts(node, path: str = "", ancestors: tuple = ()) -> list[str]:
    """Paths of the string values naming a draft by title whose block carries no irs-dft URL in any value under it:
    drafts the finals watch cannot see. The block is the nearest enclosing mapping that cites (a `citation` or `url`
    key) or is a list entry; failing both, the mapping holding the value."""
    out: list[str] = []
    is_dict = isinstance(node, dict)
    items = node.items() if is_dict else enumerate(node) if isinstance(node, list) else ()
    for key, value in items:
        where = (f"{path}.{key}" if path else str(key)) if is_dict else f"{path}[{key}]"
        if isinstance(value, str):
            if _DRAFT_TITLE.search(value):
                chain = (*ancestors, node) if is_dict else ancestors
                block = next((m for m in reversed(chain) if m.get("_list_entry") or {"citation", "url"} & set(m)),
                             chain[-1] if chain else {})
                if not any(_IRS_DFT.search(s) for s in _strings(block)):
                    out.append(where)
        else:
            child = {**value, "_list_entry": True} if isinstance(node, list) and isinstance(value, dict) else value
            out += _title_only_drafts(child, where, (*ancestors, node) if is_dict else ancestors)
    return out


def test_the_guard_sees_a_title_only_draft_and_its_url():
    assert _title_only_drafts({"a": {"source": "checked against the draft Form 8863 (2026)"}}) == ["a.source"]
    assert _title_only_drafts({"a": {"source": "Draft Instructions for Form 8863 (2026)",
                                     "url": "https://www.irs.gov/pub/irs-dft/i8863--dft.pdf"}}) == []
    assert _title_only_drafts({"e": [{"description": "the draft 2026 Form 1040 line 12f",
                                      "citation": {"url": "https://www.irs.gov/pub/irs-dft/f1040--dft.pdf"}}]}) == []
    assert _title_only_drafts({"t": {"source": "match the draft checked against all cells"}}) == []
    # a quote nested under a cited block is covered by the block's citation, and only by its own block's
    cited = {"citation": {"source": "the draft instructions (https://www.irs.gov/pub/irs-dft/i8863--dft.pdf)"},
             "rule": {"instructions": "Draft Instructions for Form 8863 (2026): \"...\""}}
    assert _title_only_drafts({"tax": {"edu": cited}}) == []
    assert _title_only_drafts({"tax": {"edu": {**cited, "citation": {"source": "IRC 25A"}}}}) == \
        ["tax.edu.rule.instructions"]
    assert _title_only_drafts({"tax": {"edu": {"citation": {"source": "IRC 25A"}, "rule": cited["rule"]},
                                       "other": cited}}) == ["tax.edu.rule.instructions"]


def test_every_draft_the_2026_pack_names_by_title_carries_its_irs_dft_url(data):
    """The review's evidence: dependent_care, education_credits (citation and SSN quote), the Schedule 8812 quote and
    others named a draft with no URL, so no check_finals list ever HEADed its final."""
    assert cf.provisional_year() == YEAR
    assert _title_only_drafts(data) == []


def test_the_real_2026_watch_lists_the_url_cited_drafts_and_records_the_finals():
    every = cf.watch_list(YEAR)
    unported = cf.unported_list(YEAR, exclude=frozenset(w.stem for w in every))
    drafts = cf.knowledge_draft_list(YEAR, exclude=frozenset(w.stem for w in every) | {w.stem for w in unported})
    stems = {w.stem for w in drafts}
    # The finals of these are not posted (irs-prior answers 404 on 2026-12-21); the knowledge rests on their drafts.
    assert {"i8863", "i1040s8", "i1040nr"} <= stems
    cites = cf.knowledge_citations(YEAR)
    assert ("draft", "i8863") in cites and ("draft", "i1040s8") in cites
    assert ("final", "f8863") in cites                     # the form side rests on the final Form 8863
    # Posted finals the knowledge now cites, and no longer their drafts: recorded, never HEADed as drafts.
    recorded = cf.recorded_finals(YEAR)
    finals = {"i2441", "f2441", "f8863", "f8962", "f1040s1a"}
    assert finals <= set(recorded)
    assert not finals & stems
    assert not {("draft", s) for s in finals} & set(cites)
    assert all(w.why.startswith("knowledge/federal/2026.yaml cites the draft at ") for w in drafts)


class _Head:
    def __init__(self, posted: set[str]):
        self.posted, self.seen = posted, []

    def __call__(self, url: str) -> int:
        self.seen.append(url)
        return 200 if any(f"/{s}--" in url for s in self.posted) else 404


def test_the_real_2026_dry_run_heads_the_knowledge_drafts_offline(capsys):
    head = _Head(set())
    assert cf.main(["--dry-run"], head=head, runner=lambda *a, **k: None) == 0
    out = capsys.readouterr().out
    assert "finals of drafts the knowledge pack cites" in out
    for stem in ("i8863", "i1040s8", "i1040nr"):
        assert f"https://www.irs.gov/pub/irs-prior/{stem}--2026.pdf" in head.seen, stem
    for stem in ("i2441", "f2441", "f8863"):                      # recorded finals: not watched as drafts
        assert f"https://www.irs.gov/pub/irs-prior/{stem}--2026.pdf" not in head.seen, stem
    # The final i8863 posting would file the knowledge issue, never the re-pin issue (rehearsed, nothing filed).
    assert cf.main(["--dry-run", "--assume-posted", "i8863"], head=_Head(set()), runner=lambda *a, **k: None) == 0
    out = capsys.readouterr().out
    assert "DRY RUN: would file the 'ty2026-finals: re-verify knowledge' issue" in out
    assert "<!-- knowledge-finals-signature: i8863 -->" in out and "Re-pin list (0): none yet" in out


def test_a_draft_named_by_title_alone_is_invisible_and_its_url_makes_it_watched(tmp_path):
    """The rule scripts/README.md now states: only a URL-cited draft is watched."""
    path = tmp_path / "knowledge" / "federal" / "2026.yaml"
    path.parent.mkdir(parents=True)
    path.write_text('tax:\n  x:\n    citation:\n      source: "checked against the draft Form 8863 (2026)"\n'
                    '      url: "https://uscode.house.gov/us/usc/t26/s25A/"\n', encoding="utf-8")
    assert cf.knowledge_draft_list(YEAR, tmp_path) == []
    path.write_text('tax:\n  x:\n    citation:\n      source: >-\n        checked against the final Form 8863 (2026)'
                    ' (https://www.irs.gov/pub/irs-prior/f8863--2026.pdf) and the draft instructions\n'
                    '        (https://www.irs.gov/pub/irs-dft/i8863--dft.pdf)\n', encoding="utf-8")
    assert [w.stem for w in cf.knowledge_draft_list(YEAR, tmp_path)] == ["i8863"]
    assert set(cf.recorded_finals(YEAR, tmp_path)) == {"f8863"}


def test_scripts_readme_says_only_url_cited_drafts_are_watched():
    row = next(line for line in (REPO / "scripts" / "README.md").read_text(encoding="utf-8").splitlines()
               if line.startswith("| `check_finals.py`"))
    assert "only a draft cited by its full irs-dft url in a yaml value is watched" in row.lower()
    assert "TY2026: Form 1040-V, Pub 915" not in row
    assert "i8863" in row and "i1040s8" in row


# ══ 1b. the blocks whose finals are posted rest on the finals ═════════════════


def _phaseout_rows() -> tuple[list, list]:
    joint, other = [], []
    for line in _I2441_PHASEOUT.splitlines():
        cells = re.findall(r"\$?([\d,]+)\s*–\s*\$?([\d,]+|No limit)\s+(\.\d\d)", line)
        assert len(cells) == 2, line
        for column, (over, not_over, decimal) in zip((joint, other), cells):
            column.append((int(over.replace(",", "")),
                           None if not_over == "No limit" else int(not_over.replace(",", "")), Decimal("0" + decimal)))
    return joint, other


def test_dependent_care_cites_the_final_2441_and_its_instructions(pack, data):
    source = _norm(data["tax"]["dependent_care"]["citation"]["source"])
    assert I2441_FINAL in source and F2441_FINAL in source
    assert "2026 Phaseout Schedule" in source and "line 21" in source and "Created 4/30/26" in source
    assert "draft" not in source.lower()
    [sp] = [p for p in pack.provisional.second_passes if p.url == I2441_FINAL]
    assert (sp.date, sp.source_status, sp.draft_created) == ("2026-12-21", "final", None)
    assert sp.verified_blocks == ["dependent_care.phase_downs", "dependent_care.dependent_care_benefits"]
    table = _norm(_I2441_PHASEOUT)
    rows = [q for q in _quoted(sp.result) if q[:1] in "$0123456789"]
    assert len(rows) >= 4
    for row in rows:                                             # each quoted row prints as quoted
        assert row in table, row
    assert _norm("Enter $7,500 ($3,750 if married filing separately and you were required to enter your spouse’s "
                 "earned income on line 19)") in _norm(sp.result)


@pytest.mark.parametrize("status, column", [("married_filing_jointly", 0), ("single", 1), ("head_of_household", 1)])
def test_every_row_of_the_final_2026_phaseout_schedule_reproduces(status, column):
    rows = _phaseout_rows()[column]
    assert len(rows) == 31
    for over, not_over, decimal in rows:
        for agi in ([over + 1] if not_over is None else [over + 1, not_over]):
            r = dependent_care_credit(3_000, 1, 300_000, spouse_earned_income=300_000, agi=agi,
                                      filing_status=status, year=YEAR)
            assert r.applicable_percentage == decimal, (status, agi, r.applicable_percentage, decimal)


def test_line_21_and_the_mfs_rule_are_the_finals(pack, data):
    benefits = pack.tax.dependent_care.dependent_care_benefits
    assert (benefits.exclusion_max, benefits.exclusion_max_mfs) == (7_500, 3_750)
    assert "Enter $7,500 ($3,750 if married filing separately" in _norm(_F2441_LINE_21)
    note = _norm(pack.tax.dependent_care.married_filing_separately_note)
    assert "still a draft" not in note
    assert "Instructions for Form 2441" in note
    face = _norm(_I2441_MFS)
    assert "Generally, married persons must file a joint return to claim the credit." in note
    assert "Generally, married persons must file a joint return to claim the credit." in face
    for condition in ("lived apart from your spouse during the last 6 months of 2026",
                      "main home for more than half of 2026", "more than half of the cost of keeping up that home"):
        assert condition in face
    comment = (REPO / "knowledge" / "federal" / f"{YEAR}.yaml").read_text(encoding="utf-8")
    assert "The draft 2026 Instructions for Form 2441's" not in comment


def test_education_credits_rest_on_the_final_8863_and_name_the_draft_instructions_by_url(pack, data):
    ec = data["tax"]["education_credits"]
    source = _norm(ec["citation"]["source"])
    assert F8863_FINAL in source and I8863_DRAFT in source and "lines 2 and 13" in source
    assert "draft Form 8863" not in source
    face = _norm(_F8863_LINES)
    for name in ("aotc", "llc"):
        phaseout = ec[name]["phaseout"]
        end_mfj, end_other = phaseout["married_filing_jointly"]["end"], phaseout["other"]["end"]
        assert f"Enter ${end_mfj:,} if married filing jointly; or ${end_other:,} if single" in face
        width_mfj = end_mfj - phaseout["married_filing_jointly"]["start"]
        width_other = end_other - phaseout["other"]["start"]
        assert f"5 Enter ${width_mfj:,} if married filing jointly; or ${width_other:,} if single" in face
    # The SSN quote keeps the prefix calc op education_credits strips; the block's citation names its draft by URL.
    assert ec["ssn_requirement"]["instructions"].startswith("Draft Instructions for Form 8863 (2026): ")
    assert "Draft Instructions for Form 8863" not in education_credits([4_000], 0, magi=50_000, year=YEAR).work


def test_the_other_title_only_drafts_now_carry_urls_or_the_finals(data):
    ctc = _norm(data["credits"]["child_tax_credit"]["taxpayer_ssn_requirement"])
    assert I1040S8_DRAFT in ctc
    ptc = _norm(data["tax"]["ptc"]["citation"]["source"])
    assert F8962_FINAL in ptc and "draft" not in ptc.lower()
    obbba = data["tax"]["obbba_schedule_1a"]
    assert F1040S1A_FINAL in _norm(obbba["citation"]["source"]) and "draft" not in obbba["citation"]["source"].lower()
    assert "draft" not in obbba["magi_definition"].lower()
    assert SCHED_3A_DRAFT in _norm(data["federal_public_benefit"]["citation"]["source"])
    for block in ("salt_cap", "itemized_limitation"):
        assert SCHED_A_DRAFT in _norm(data["tax"][block]["citation"]["source"])
    ma = _norm(data["mailing_addresses"]["citation"]["source"])
    assert I1040NR_DRAFT in ma and "https://www.irs.gov/pub/irs-dft/i1040gi--dft.pdf" in ma
    [line_12f] = [_norm(c["description"]) for c in data["effective_law_changes"] if "line 12f" in c["description"]]
    assert F1040_FINAL in line_12f and "draft 2026 Form 1040" not in line_12f
    [sched_1a] = [_norm(c["description"]) for c in data["effective_law_changes"]
                  if c.get("affects") == ["tax.obbba_schedule_1a"]]
    assert F1040S1A_FINAL in sched_1a


# ══ 2-3. file_and_pay: the dual-status row, and the unpublished note ═════════


def _fp(**kw):
    kw.setdefault("tax_year", YEAR)
    return file_and_pay([FilingManifestItem(**kw)]).returns[0]


@pytest.mark.parametrize("state", ["CA", "Texas", None])
def test_a_2026_dual_status_payment_mails_to_the_final_1040v_dual_status_row(state):
    r = _fp(form="1040", bottom_line=-100, state=state, dual_status=True)
    assert r.mailing_address == CHARLOTTE_1303
    face = _norm(_F1040V_DUAL_ROW)
    [note] = [n for n in r.notes if n.startswith("A dual-status return mails to the dual-status row")]
    quoted = _quoted(note)
    assert quoted and quoted[0] in face and "or are a dual-status alien" in quoted[0]
    assert F1040V_FINAL in note and CHARLOTTE_1303 in note
    assert any(c.url == F1040V_FINAL for c in r.citations)
    assert not any("No state given" in n for n in r.notes)
    # the 2026 Form 1040-NR instructions print their own dual-status section; their final is not posted yet
    assert any("Instructions for Form 1040-NR (2026)" in n and "final 2026 edition is not posted yet" in n
               for n in r.notes)


def test_a_2026_dual_status_departure_year_payment_mails_there_too():
    r = _fp(form="1040-NR", bottom_line=-250, dual_status=True)
    assert r.mailing_address == CHARLOTTE_1303
    assert any(n.startswith("A dual-status return mails to the dual-status row") for n in r.notes)


@pytest.mark.parametrize("form, item", [("1040", {"bottom_line": 400}), ("1040", {"bottom_line": -90, "paid_online": True}),
                                        ("1040-NR", {"bottom_line": 400})])
def test_a_2026_dual_status_return_without_a_check_still_names_no_address(form, item):
    r = _fp(form=form, state="CA", dual_status=True, **item)
    assert r.mailing_address is None
    assert any("no-payment" in n and "not published yet" in n for n in r.notes)
    assert not any(n.startswith("A dual-status return mails to the dual-status row") for n in r.notes)


def test_tax_year_2025_dual_status_keeps_its_i1040nr_p13_address():
    owe = _fp(form="1040", tax_year=2025, bottom_line=-100, state="CA", dual_status=True)
    assert owe.mailing_address == "Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303, U.S.A."
    assert any(n.startswith("A dual-status return mails to the dual-status address") and "p. 13" in n
               for n in owe.notes)
    assert not any(n.startswith("A dual-status return mails to the dual-status row") for n in owe.notes)
    refund = _fp(form="1040", tax_year=2025, bottom_line=100, state="CA", dual_status=True)
    assert refund.mailing_address == "Department of the Treasury, Internal Revenue Service, Austin, TX 73301-0215, U.S.A."


def test_an_earlier_year_with_a_dual_status_row_uses_that_row_not_the_state():
    """The rule is read off the year's knowledge (its where-to-file row naming a dual-status alien), not a year list."""
    pack_2024 = load_knowledge("federal", 2024)
    [row] = [g for g in pack_2024.mailing_addresses.f1040_groups if any("dual-status" in s for s in g.states)]
    texas = pack_2024.mailing_addresses.f1040_for_state("Texas")
    assert texas.with_payment != row.with_payment                      # the row and the state differ: a real test
    owe = _fp(form="1040", tax_year=2024, bottom_line=-100, state="Texas", dual_status=True)
    refund = _fp(form="1040", tax_year=2024, bottom_line=100, state="Texas", dual_status=True)
    assert (owe.mailing_address, refund.mailing_address) == (row.with_payment, row.no_payment)
    plain = _fp(form="1040", tax_year=2024, bottom_line=-100, state="Texas")
    assert plain.mailing_address == texas.with_payment                  # a resident return keeps the state row


def test_the_unpublished_note_says_the_final_instructions_are_not_posted():
    refund = _fp(form="1040", bottom_line=900, state="Texas")
    [note] = [n for n in refund.notes if "not published yet" in n]
    assert "final 2026 Form 1040 instructions, which are not posted" in note
    assert "no address is taken from a draft" in note
    assert "it prints in the 2026 Form 1040 instructions, which are not posted" not in note
    nr = _fp(form="1040-NR", bottom_line=-100)
    [nr_note] = [n for n in nr.notes if "not published yet" in n]
    assert "with-payment Form 1040-NR" in nr_note and "final 2026 Form 1040-NR instructions" in nr_note


def test_the_dual_status_row_carries_the_1040v_words(pack):
    [row] = [g for g in pack.mailing_addresses.f1040_groups if any("dual-status" in s for s in g.states)]
    assert row.with_payment == CHARLOTTE_1303 and row.no_payment is None
    assert _norm(row.printed) in _norm(_F1040V_DUAL_ROW)
    assert _norm(row.printed).endswith("or are a dual-status alien or nonpermanent resident of Guam or the U.S. "
                                       "Virgin Islands")


# ══ 4. the anchor selection's Schedule A count ═══════════════════════════════


def test_the_2026_schedule_a_scorable_count_is_recomputed():
    ab = _load("anchor_benchmark")
    from taxfill_core.schemas.formpack import load_pack  # noqa: PLC0415

    pack = load_pack(REPO / "formpacks" / "federal" / "2026" / "sched_a" / "pack.yaml")
    sel = yaml.safe_load((REPO / "knowledge" / "anchor" / "selection.yaml").read_text(encoding="utf-8"))
    [row] = [r for r in sel["dev"] + sel["test"] if r["pack"] == "federal/2026/sched_a"]
    assert row["pdf_sha256"] == pack.pdf_sha256
    assert row["scorable"] == 37
    blank = ab.cached_blank(pack.source_url)
    if blank is None or ab.sha256_of(blank) != pack.pdf_sha256:
        pytest.skip(f"the Schedule A 2026 blank is not cached ({pack.source_url}); this test never downloads")
    scorable = len(ab.truth_map(ab.pack_keys(pack), ab.extract_fields(blank), pack.acroform_root))
    assert scorable == row["scorable"]
    assert "13" not in {f.line for f in pack.fields}                   # the binding the re-draft removed


# ══ 5. the Pub 915 second pass quotes each bullet ════════════════════════════


def test_the_pub_915_pass_quotes_every_span_verbatim(pack):
    [sp] = [p for p in pack.provisional.second_passes if p.url == P915_FINAL]
    face = _norm(_P915_FINAL)
    spans = _quoted(sp.result)
    assert spans
    for span in spans:                                          # whitespace and quote marks normalised only
        assert span in face, span
    for bullet in ("$25,000 if you are single, head of household, or qualifying surviving spouse;",
                   "$25,000 if you are married filing separately and lived apart from your spouse for all of 2026;",
                   "$32,000 if you are married filing jointly; or",
                   "$0 if you are married filing separately and lived with your spouse at any time during 2026."):
        assert bullet in spans, bullet
