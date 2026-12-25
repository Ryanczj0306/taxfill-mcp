"""TY2026 knowledge on the finals and re-drafts read 2026-12-21 (F4: 2026-12-23). Offline; synthetic manifests only.

* F1: Form 1040-V (2026) is final (irs-prior/f1040v--2026.pdf, footer "Created 8/19/26"). Against the 5/21/26
  draft only its "Mailing Address for Payments" table changed: Arizona, Colorado, Oregon, Pennsylvania and Washington
  moved from P.O. Box 931000, Louisville to P.O. Box 1214, Charlotte. The no-payment addresses and both Form 1040-NR
  addresses still wait for the final 2026 instructions (only drafts are posted), so they stay None.
* F2: Pub 915 (2026) is final (irs-prior/p915--2026.pdf, Nov 13, 2026): the taxable_social_security second pass
  is recorded on it, so that block is no longer verified only against a draft.
* F3: the draft Schedule A (2026) was re-posted at its URL as "Created 12/9/26" (lines 13 and 15 re-worded).
* F4: Form 4868 (2026) is final (irs-prior/f4868--2026.pdf, posted 2026-12-23, footer "Created 12/18/26"); the
  deadline quotes, first read on its drafts (Created 5/13/26 and 12/1/26), print on its page 2.
* C.10: FinCEN moved its FBAR line-item instructions from /sites/default/files/ to /system/files/.

The face excerpts below are verbatim pypdf text of the documents named (read on the dates above), just enough of
each for the checks to fail on the wrong data without the network.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from taxfill_core.file_and_pay import FilingManifestItem, file_and_pay
from taxfill_core.knowledge import FormLineEntry, load_knowledge
from test_form_lines import face_quote_problems

REPO_ROOT = Path(__file__).resolve().parents[3]
YEAR = 2026
F1040V_FINAL = "https://www.irs.gov/pub/irs-prior/f1040v--2026.pdf"
P915_FINAL = "https://www.irs.gov/pub/irs-prior/p915--2026.pdf"
F4868_FINAL = "https://www.irs.gov/pub/irs-prior/f4868--2026.pdf"
SCHED_A_DRAFT = "https://www.irs.gov/pub/irs-dft/f1040sa--dft.pdf"
FBAR_NEW = "https://www.fincen.gov/system/files/shared/FBAR%20Line%20Item%20Filing%20Instructions.pdf"
FBAR_OLD = "https://www.fincen.gov/sites/default/files/shared/FBAR%20Line%20Item%20Filing%20Instructions.pdf"
CHARLOTTE_1214 = "Internal Revenue Service, P.O. Box 1214, Charlotte, NC 28201-1214"
LOUISVILLE = "Internal Revenue Service, P.O. Box 931000, Louisville, KY 40293-1000"
CHARLOTTE_1303 = "Internal Revenue Service, P.O. Box 1303, Charlotte, NC 28201-1303"
MOVED = ("Arizona", "Colorado", "Oregon", "Pennsylvania", "Washington")
MOVED_CODES = ("AZ", "CO", "OR", "PA", "WA")

# Form 1040-V (2026), final (Created 8/19/26), page 2, "Mailing Address for Payments" — verbatim.
_FINAL_1040V_TABLE = """Mailing Address for Payments
IF you live in... THEN use this address to send in your payment...
Alabama, Arizona, Colorado, Florida, Georgia, Louisiana,
Mississippi, North Carolina, Oregon, Pennsylvania, South
Carolina, Tennessee, Texas, or Washington
Internal Revenue Service
P.O. Box 1214
Charlotte, NC 28201-1214
Alaska, Arkansas, California, Connecticut, Delaware, District of
Columbia, Hawaii, Idaho, Illinois, Indiana, Iowa, Kansas,
Kentucky, Maine, Maryland, Massachusetts, Michigan,
Minnesota, Missouri, Montana, Nebraska, Nevada, New
Hampshire, New Jersey, New Mexico, New York, North Dakota,
Ohio, Oklahoma, Rhode Island, South Dakota, Utah, Vermont,
Virginia, West Virginia, Wisconsin, or Wyoming
Internal Revenue Service
P.O. Box 931000
Louisville, KY 40293-1000
A foreign country, American Samoa, or Puerto Rico (or are
excluding income under Internal Revenue Code section 933), or
use an APO or FPO address, or file Form 2555 or 4563, or are a
dual-status alien or nonpermanent resident of Guam or the U.S.
Virgin Islands
Internal Revenue Service
P.O. Box 1303
Charlotte, NC 28201-1303"""

# The draft (Created 5/21/26) Charlotte 1214 row, verbatim — the grouping this pack carried until 2026-12-21.
_DRAFT_1040V_CHARLOTTE_ROW = (
    "Alabama, Florida, Georgia, Louisiana, Mississippi, North Carolina, South Carolina, Tennessee, Texas")

# Form 1040-V (2026), final, page 1 — the headings payment_options cites and the cash sentence, verbatim.
_FINAL_1040V_PAGE1 = (
    "How To Prepare Your Payment • Make your check or money order payable to “United States Treasury.” Don’t send "
    "cash. ... Also enter “2026 Form 1040,” “2026 Form 1040-SR,” or “2026 Form 1040-NR,” whichever is appropriate. "
    "... Pay by cash. You can pay your taxes in cash. To find out about the different cash payment methods, go to "
    "www.irs.gov/PayCash. Don’t send cash payments through the mail. ... How To Pay Electronically Pay Online ... "
    "IRS Direct Pay ... Cat. No. 20975C Form 1040-V (2026) Created 8/19/26"
)

# Form 4868 (2026), final (Created 12/18/26), page 2, and page 1's footer — verbatim.
_FINAL_4868 = (
    "When To File Form 4868 File Form 4868 by the due date of your Form 1040, 1040-SR, 1040-NR, or 1040-SS. For a "
    "2026 calendar-year return, this is April 15, 2027, for most people. ... If you’re out of the country and file a "
    "calendar-year income tax return, you can pay the tax and file your return or this form by June 15, 2027. ... "
    "Form 1040-NR filers. If you can’t file your return by the due date, you should file Form 4868. You must file "
    "Form 4868 by the due date of the return. If you didn’t receive wages as an employee subject to U.S. income tax "
    "withholding, and your return is due June 15, 2027, check the box on line 9. ... Generally, we can’t extend the "
    "due date of your return for more than 6 months (October 15, 2027, for most calendar-year taxpayers). ... "
    "Cat. No. 13141W Form 4868 (2026) Created 12/18/26"
)

# Draft Schedule A (Form 1040) 2026: the re-post (Created 12/9/26) and the draft it replaced (Created 5/12/26),
# lines 13-17h — verbatim pypdf text.
_SCHED_A_REDRAFT = (
    "13 Reserved . . . . . . . . . . . . . . . . . . 13 14 Carryover from prior year . . . . . . . . . . . . . 14 "
    "15 Enter the amount from line 7 of the Charitable Contribution Limitation Worksheet . . 15 ... "
    "17 h Deduction for repayment of amounts under a claim of right if over $3,000 . . . . . . . . . . . . . . . . . "
    "17h 17i Certain unrecovered investment in a pension ... Schedule A (Form 1040) 2026 Created 12/9/26"
)
_SCHED_A_MAY_DRAFT = (
    "13 Enter the amount from line 6 of the Charitable Contribution Limitation Worksheet . . . . . . . . . . . . . . "
    "13 14 Carryover from prior year . . . . . . . . . . . . . 14 15 Add lines 13 and 14 . . . . . . . . . . . . . . "
    "15 ... 17 h Deduction for repayment of amounts under a claim of right if over $3,000 . . . . . . . . . . . . . "
    "17h ... Schedule A (Form 1040) 2026 Created 5/12/26"
)


def _norm(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip()


def _quoted(source: str) -> list[str]:
    """The double-quoted spans of a citation's source text."""
    return re.findall(r'"([^"]+)"', _norm(source))


def _table_rows(table: str) -> list[tuple[list[str], str]]:
    """(states, address) per row of the 1040-V table: a run of non-address lines, then the three address lines."""
    lines = [ln.strip() for ln in table.splitlines()[2:]]
    rows, words = [], []
    i = 0
    while i < len(lines):
        if lines[i] == "Internal Revenue Service":
            address = f"{lines[i]}, {lines[i + 1]}, {lines[i + 2]}"
            rows.append((" ".join(words), address))
            words = []
            i += 3
        else:
            words.append(lines[i])
            i += 1
    out = []
    for text, address in rows:
        names = [n.strip() for n in re.split(r",\s*(?:or\s+)?", text.removesuffix(".")) if n.strip()]
        out.append((names, address))
    return out


def _fp(**kw):
    return file_and_pay([FilingManifestItem(form="1040", tax_year=YEAR, **kw)]).returns[0]


@pytest.fixture(scope="module")
def pack():
    return load_knowledge("federal", YEAR)


@pytest.fixture(scope="module")
def raw() -> str:
    return (REPO_ROOT / "knowledge" / "federal" / f"{YEAR}.yaml").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def data(raw) -> dict:
    return yaml.safe_load(raw)


# ══ F1: Form 1040-V (2026) final ═════════════════════════════════════════════


def test_f1_the_with_payment_groups_are_the_final_1040v_table(pack):
    rows = _table_rows(_FINAL_1040V_TABLE)
    assert [address for _, address in rows] == [CHARLOTTE_1214, LOUISVILLE, CHARLOTTE_1303]
    groups = pack.mailing_addresses.f1040_groups
    assert [g.with_payment for g in groups] == [CHARLOTTE_1214, LOUISVILLE, CHARLOTTE_1303]
    for (states, _), group in list(zip(rows, groups))[:2]:       # the two state rows, name for name
        assert sorted(group.states) == sorted(states)
    assert len(groups[0].states) + len(groups[1].states) == 51   # 50 states and DC, each once
    assert not set(groups[0].states) & set(groups[1].states)


def test_f1_the_five_states_moved_off_the_draft_grouping(pack):
    draft_charlotte = {s.strip() for s in _DRAFT_1040V_CHARLOTTE_ROW.split(",")}
    final_charlotte = set(pack.mailing_addresses.f1040_groups[0].states)
    assert final_charlotte - draft_charlotte == set(MOVED)
    assert draft_charlotte <= final_charlotte
    for state in MOVED:
        assert pack.mailing_addresses.f1040_for_state(state).with_payment == CHARLOTTE_1214
    # the negative control: the draft's row would not reproduce the final table
    assert sorted(draft_charlotte) != sorted(_table_rows(_FINAL_1040V_TABLE)[0][0])


def test_f1_both_blocks_cite_the_final_and_its_words(pack, raw):
    for block in (pack.payment_options, pack.mailing_addresses):
        assert block.citation.url == F1040V_FINAL
        assert "Created 8/19/26" in block.citation.source and "Draft" not in block.citation.source
    assert "f1040v--dft" not in raw
    face = _norm(_FINAL_1040V_PAGE1)
    for heading in _quoted(pack.payment_options.citation.source):
        assert heading in face, heading
    assert pack.payment_options.check.payee == "United States Treasury"
    assert '"United States Treasury."' in face and '"2026 Form 1040-NR,"' in face
    assert "Mailing Address for Payments" in _quoted(pack.mailing_addresses.citation.source)
    assert "Mailing Address for Payments" in _FINAL_1040V_TABLE


def test_f1_the_unpublished_addresses_stay_unstated(pack):
    ma = pack.mailing_addresses
    assert all(g.no_payment is None for g in ma.f1040_groups)
    assert ma.f1040nr.no_payment is None and ma.f1040nr.with_payment is None
    assert "filing_thresholds" in pack.provisional.blocks_deliberately_absent
    assert pack.provisional is not None and pack.provisional.status == "planning_only"


@pytest.mark.parametrize("state", [*MOVED, *MOVED_CODES])
def test_f1_file_and_pay_sends_the_moved_states_to_charlotte_1214(state):
    r = _fp(bottom_line=-425, state=state)
    assert r.mailing_address == CHARLOTTE_1214
    assert any(c.url == F1040V_FINAL for c in r.citations)
    assert not any("f1040v--dft" in c.url for c in r.citations)


def test_f1_file_and_pay_leaves_every_other_state_where_it_was(pack):
    # The 5/21/26 draft's grouping, less the five moved states, must resolve exactly as before.
    draft_charlotte = {s.strip() for s in _DRAFT_1040V_CHARLOTTE_ROW.split(",")}
    everyone = set(pack.mailing_addresses.f1040_groups[0].states) | set(pack.mailing_addresses.f1040_groups[1].states)
    for state in sorted(everyone - set(MOVED)):
        expected = CHARLOTTE_1214 if state in draft_charlotte else LOUISVILLE
        assert _fp(bottom_line=-90, state=state).mailing_address == expected, state


def test_f1_a_moved_state_refund_or_online_payment_still_names_no_address():
    for item in ({"bottom_line": 700}, {"bottom_line": -300, "paid_online": True}):
        r = _fp(state="Pennsylvania", **item)
        assert r.mailing_address is None
        assert any("no-payment" in n and "not published yet" in n for n in r.notes)


def test_f1_a_2026_form_1040nr_address_is_still_unpublished():
    r = file_and_pay([FilingManifestItem(form="1040-NR", tax_year=YEAR, bottom_line=-100)]).returns[0]
    assert r.mailing_address is None and any("Form 1040-NR" in n and "not published" in n for n in r.notes)


def test_f1_tax_year_2025_is_untouched():
    pack_2025 = load_knowledge("federal", 2025)
    for state in MOVED:
        expected = pack_2025.mailing_addresses.f1040_for_state(state).with_payment
        r = file_and_pay([FilingManifestItem(form="1040", tax_year=2025, bottom_line=-50, state=state)]).returns[0]
        assert r.mailing_address == expected


# ══ F2: Pub 915 (2026) final ═════════════════════════════════════════════════


def test_f2_the_social_security_pass_reads_the_final_pub_915(pack, data):
    [sp] = [p for p in pack.provisional.second_passes if "taxable_social_security" in p.verified_blocks]
    assert (sp.url, sp.source_status, sp.draft_created, sp.date) == (P915_FINAL, "final", None, "2026-12-21")
    assert "Nov 13, 2026" in sp.source and "DRAFT" not in sp.source
    assert "taxable_social_security" not in pack.provisional.draft_only_blocks()
    assert not any("p915--dft" in p.url for p in pack.provisional.second_passes)
    block = data["tax"]["taxable_social_security"]
    base, adjusted = block["base_amount"], block["adjusted_base_amount"]
    assert pack.tax.taxable_social_security is not None                     # the typed block loads
    text = _norm(sp.result)
    assert f"${base['single']:,} if you are single, head of household, or qualifying surviving spouse" in text
    assert f"${base['married_filing_jointly']:,} if you are married filing jointly" in text
    assert f"${block['mfs_living_with_spouse_base']} if you are married filing separately and lived with" in text
    assert (f"${adjusted['single']:,} (${adjusted['married_filing_jointly']:,} if you are married filing jointly)"
            in text)
    assert '"50% (0.50)"' in text and '"85% (0.85)"' in text
    assert "Pub 915 (2026) (Nov 13, 2026)" in block["citation"]["source"]


def test_f2_the_remaining_draft_only_blocks_are_the_schedule_a_pair(pack):
    # 2026-12-22: the line 18 worksheet joined, read off the draft instructions for Schedule A.
    assert pack.provisional.draft_only_blocks() == [
        "itemized_limitation.bracket_starts_over", "itemized_limitation.schedule_a_screen_over",
        "itemized_limitation.worksheet_rate", "salt_cap"]


# ══ F3: the draft Schedule A (2026) re-posted as Created 12/9/26 ══════════════


def test_f3_claim_of_right_is_read_off_the_redraft(pack):
    entry = pack.form_lines["scheda.claim_of_right"]
    assert (entry.line, entry.line_source, entry.url, entry.read) == (
        "17h", "draft Created 12/9/26", SCHED_A_DRAFT, "2026-12-21")
    assert face_quote_problems(entry, _SCHED_A_REDRAFT) == []
    # the May draft is not the face this entry now cites: its stamp is gone
    problems = face_quote_problems(entry, _SCHED_A_MAY_DRAFT)
    assert any("'Created 12/9/26' is not on the face" in p for p in problems), problems
    stale = FormLineEntry(**{**entry.model_dump(), "line_source": "draft Created 5/12/26"})
    assert any("'Created 5/12/26' is not on the face" in p for p in face_quote_problems(stale, _SCHED_A_REDRAFT))


def test_f3_the_schedule_a_pass_records_the_redraft_and_what_was_reread(pack, data):
    [sp] = [p for p in pack.provisional.second_passes if p.url == SCHED_A_DRAFT]
    assert (sp.source_status, sp.draft_created, sp.date) == ("draft", "12/9/26", "2026-12-21")
    assert sp.verified_blocks == ["salt_cap", "itemized_limitation.schedule_a_screen_over"]
    text = _norm(sp.result)
    assert "$40,400 ($20,200 if married filing separately)" in text and "$505,000 ($252,500" in text
    assert "more than $384,350?" in text
    assert '"Reserved"' in text and "line 7 of the Charitable Contribution Limitation Worksheet" in text
    assert "born before January 2, 1962" not in text          # the Schedule 1-A result no longer sits here
    lim, salt = data["tax"]["itemized_limitation"], data["tax"]["salt_cap"]
    assert (lim["schedule_a_screen_over"], salt["cap"], salt["cap_mfs"]) == (384_350, 40_400, 20_200)
    assert "Created 12/9/26" in salt["citation"]["source"] and "Created 12/9/26" in lim["citation"]["source"]


def test_f3_the_schedule_1a_pass_carries_its_own_result_again(pack):
    [sp] = [p for p in pack.provisional.second_passes if p.verified_blocks == ["obbba_schedule_1a"]]
    assert sp.url == "https://www.irs.gov/pub/irs-prior/f1040s1a--2026.pdf"
    assert "born before January 2, 1962" in sp.result and "$6,000 (41)" in sp.result
    row = yaml.safe_load((REPO_ROOT / "formpacks" / "federal" / "repins.yaml").read_text(encoding="utf-8"))
    [ledger] = [r for r in row["repins"] if r["stem"] == "f1040s1a"]
    assert (ledger["final_created"], ledger["words_changed"]) == ("6/16/26", 0)   # read on the draft, holds


def _cited_stamps(node, path=""):
    """(path, value) of every citation-bearing string: a `source`, `line_source` or `draft_created` value."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("source", "line_source", "draft_created") and isinstance(value, str):
                yield f"{path}.{key}", value
            else:
                yield from _cited_stamps(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _cited_stamps(value, f"{path}[{i}]")


def test_f3_f4_no_citation_names_a_superseded_draft(data):
    # The re-posted drafts and the finals replace the ones first read: a citation names the face served today. The
    # dated history (comments, a note or a result saying what was first read) may still name the earlier stamps.
    old = r"5/1[23]/26|5/21/26|Aug 17, 2026|4868.*12/1/26"
    stale = [(where, v) for where, v in _cited_stamps(data) if re.search(old, v)]
    assert stale == []


# ══ F4: Form 4868 (2026) final ════════════════════════════════════════════════


def test_f4_the_deadline_quotes_print_on_the_final(pack, data, raw):
    face = _norm(_FINAL_4868)
    d = pack.deadlines
    nr = data["deadlines"]["citation_1040nr"]
    for source in (d.citation.source, nr["source"]):
        assert source.startswith("Form 4868 (2026) (Created 12/18/26), page 2, ") and "Created 12/18/26" in face
        quotes = _quoted(source)
        assert quotes
        for q in quotes:
            assert q in face, q
    assert d.citation.url == nr["url"] == F4868_FINAL and "f4868--dft" not in raw
    assert d.filing_due_date == "2027-04-15"
    raw_d = data["deadlines"]
    assert "by June 15, 2027" in face and raw_d["abroad_automatic_extension_date"] == "2027-06-15"
    assert "(October 15, 2027, for most calendar-year taxpayers)" in face
    assert raw_d["extended_due_date"] == "2027-10-15"


# ══ The comment above deadlines, and the provisional wording ══════════════════


def test_the_instructions_drafts_are_dated_not_called_2025(raw, pack):
    assert "i1040nr--dft.pdf still serve" not in raw and "still serve\n# the 2025 drafts" not in raw
    assert "2026 DRAFT Instructions for Form 1040" in raw and "Nov 24, 2026" in raw and "2026-12-10" in raw
    assert "not posted at all" not in pack.provisional.reason
    assert "Publication 1040 is not posted" not in pack.provisional.still_assumed
    assert pack.provisional.still_assumed.startswith("tax_table.row_bands")


# ══ C.10: the FBAR line-item instructions moved ══════════════════════════════


def test_c10_the_fbar_instructions_url_is_the_moved_one(data):
    fbar = data["foreign_account_reporting"]["fbar"]
    assert fbar["citation"]["url"] == FBAR_NEW
    sources = (REPO_ROOT / "knowledge" / "sources.yaml").read_text(encoding="utf-8")
    assert f"- url: {FBAR_NEW}" in sources and f"- url: {FBAR_OLD}" not in sources


def test_c10_sources_registry_dates_the_schedule_a_redraft():
    data = yaml.safe_load((REPO_ROOT / "knowledge" / "sources.yaml").read_text(encoding="utf-8"))
    [entry] = [e for e in data["federal"]["by_topic"]["itemized_limitation_2026"] if e["url"] == SCHED_A_DRAFT]
    assert "Created 12/9/26" in entry["answers"] and "5/12/26" not in entry["answers"]
    assert "more than $384,350?" in _norm(entry["answers"])
