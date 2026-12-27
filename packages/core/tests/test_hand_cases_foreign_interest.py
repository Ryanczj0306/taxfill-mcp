"""Interest from banks abroad against returns worked by hand (``foreign_cases.py``): every line, Schedule B, what is said of the
FBAR and Form 8938, the return without the interest, and the wrong answers that the cases name."""
import re
from datetime import date

import pytest

import foreign_cases
import hand_cases
from hand_cases import MAIN, WORKSHEET, amounts, compare, compare_worksheet
from taxfill_core.calc import irs_round
from taxfill_core.checkup import FilingHistory, amendment_draft, checkup, checkup_facts
from taxfill_core.compute_return import NOTE_CODES, compute_return
from taxfill_core.foreign_papers import KINDS
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet import build_packet
from taxfill_core.packet_models import PaperAnswers
from taxfill_core.read_return import combine, filed_from_entries

CASES = {id_: foreign_cases.load(id_) for id_ in foreign_cases.ids()}
RETURNS = [id_ for id_ in CASES if id_[:4] not in ("fb07", "fb11")]  # fb07 has two returns, fb11 an amended one
ASKED = {"foreign_account_products", "foreign_accounts_all_entered", "foreign_trust"}
MORE = {"fb05": set(), "fb10": ASKED | {"deposit_ended_early"}, "fb16": ASKED | {"foreign_interest_left_out"},
        "fb17": ASKED | {"foreign_interest_checked"},
        **dict.fromkeys(("fb18", "fb21", "fb25"), ASKED | {"deposit_ended_early", "deposit_earlier_years"}),
        **dict.fromkeys(("fb19", "fb23"), ASKED | {"deposit_ended_early", "deposit_earlier_years", "deposit_money_after"}),
        # 4 dollars from an account that held 9,246
        "fb24": ASKED | {"deposit_ended_early", "deposit_earlier_years", "deposit_money_after", "foreign_interest_left_out"}}
# Sentences of rules.yaml, message_texts, and the notes that say them.
SAID = {"M1": {"foreign_interest_counted"}, "M2": {"fbar_not_due"}, "M3": {"fbar_due", "fbar_accounts"}, "M4": {"foreign_bank_tax_not_credited"},
        "M5": {"foreign_tax_credit_needs_form_1116"}, "M6": {"long_deposit_part"}, "M9": {"form_8938_due"},
        "M10": {"foreign_interest_not_taxed_here"}, "M11": {"foreign_interest_in_two_parts"}, "M15": {"foreign_interest_looks_low"}}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def work(id_, root, **how):
    result, asked, ws = foreign_cases.settle(CASES[id_], root, **how)
    assert result.problems == []
    return compute_return(result.facts), asked, ws


def case(short):
    return next(id_ for id_ in CASES if id_.startswith(short))


def key_of(expected):
    """In the words of hand_cases.compare, which reads the cases of the whole calculator."""
    book = expected.get("schedule_b")
    out = {k: v for k, v in expected.items() if k in hand_cases.FORMS or k in ("lines", "refund", "amount_owed", "marked")}
    out |= {"form": expected["form"].partition(" ")[0], "lines": {k: v or 0 for k, v in expected["lines"].items()}}
    for name in ("schedule_b", "schedule_3"):
        if isinstance(out.get(name), str):
            del out[name]
    if isinstance(book, dict) and not book["line_1"]:  # Part III alone
        del out["schedule_b"]
    elif isinstance(book, dict):
        out["schedule_b"] = {"1": sum(row["amount"] for row in book["line_1"]), "2": book["2"], "4": book["4"], "7a": book["7a_account_abroad"],
                             "8": book["8"]}
    return out


def check(done, expected, documents):
    key = key_of(expected)
    lines = amounts(done, "sched_b")
    if (fund := lines.get("6")) is not None:  # fb09: the dividends stand on the schedule that is due for the account
        key["schedule_b"]["6"] = fund
    compare(done, key)
    if worksheet := expected.get(WORKSHEET):
        compare_worksheet(done, {line: irs_round(a) for line, a in worksheet.items()})
    if isinstance(expected.get("schedule_b"), dict):
        rows = [lines[n] for n in sorted((n for n in lines if n.startswith("interest_")), key=lambda n: int(re.search(r"\d+", n)[0]))]
        assert rows == [row["amount"] for row in expected["schedule_b"]["line_1"]]
        due = str(expected["schedule_b"]["7a_fincen_form_114_required"])[:3].lower().strip()
        assert done.boxes["sched_b"] == ["8.no", "7a.yes", f"7a.fincen.{due}"]
    said = {n.code for n in done.notes}
    assert said <= NOTE_CODES
    for message in expected.get("messages", expected.get("beside_the_return", {}).get("messages", ())):
        assert SAID.get(message, set()) <= said, message
    held = [a["amount"] for n in done.notes if n.code == "fbar_accounts" for a in n.params["accounts"]]
    shown = expected.get("beside_the_return", {})
    assert ("fbar_due" in said) == (not re.match(r"not due", shown.get("fbar", "not due")))
    assert ("form_8938_due" in said) == (not re.match(r"not due", shown.get("form_8938", "not due")))
    numbers = shown.get("highest_balances_in_dollars")
    if "fbar_due" in said:
        flat = [a for given in numbers.values() for a in given] if isinstance(numbers, dict) else (
            numbers if isinstance(numbers, list) else [int(re.sub(r"\D", "", str(numbers).partition(" ")[0]))])
        assert held == flat
    elif isinstance(numbers, int) and "fbar_not_due" in said:
        assert next(n.params["total"] for n in done.notes if n.code == "fbar_not_due") == numbers


@pytest.mark.parametrize("id_", RETURNS)
def test_every_line(id_, tmp_path):
    done, asked, _ = work(id_, tmp_path)
    check(done, CASES[id_]["expected"], CASES[id_]["facts"]["documents"])
    assert asked == MORE.get(id_[:4], ASKED)
    for text in map(str, CASES[id_]["must_not_be"]):
        for line, wrong in re.findall(r"\bline (\w+) = (-?\d+)", text):
            assert amounts(done, MAIN[done.form]).get(line, 0) != int(wrong), text


@pytest.mark.parametrize("id_", [i for i in RETURNS if set(CASES[i]["expected"]) & {"without_the_interest", "without_the_interest_from_china"}])
def test_the_return_without_the_interest(id_, tmp_path):
    """What it costs to forget it: the same return where nobody has told of the accounts."""
    def forget(read):
        kept = [i for i, (kind, *_) in enumerate(read.documents) if kind not in KINDS]
        read.documents, read.payers = [read.documents[i] for i in kept], [read.payers[i] for i in kept]
        read.credits, read.has_accounts = {}, False

    done, asked, _ = work(id_, tmp_path, change=forget)
    key = next(v for k, v in CASES[id_]["expected"].items() if k.startswith("without_the_interest"))
    assert {k: amounts(done, "f1040").get(k, 0) for k in key} == key
    assert not asked - {"foreign_trust"} and not {n.code for n in done.notes} & {"fbar_due", "form_8938_due", "form_8938_not_checked"}


def test_without_a_choice_and_with_the_first_year_choice(tmp_path):
    id_ = case("fb07")
    done, asked, _ = work(id_, tmp_path / "without")
    check(done, CASES[id_]["expected"]["without_a_choice"], ())
    assert asked == set()

    def choose(read):
        read.told["first_year_choice_wanted"] = True
    done, asked, _ = work(id_, tmp_path / "with", change=choose)
    expected = CASES[id_]["expected"]["with_the_first_year_choice"]
    check(done, expected, ())
    assert asked == ASKED | {"interest_credits"}
    note = next(n.params for n in done.notes if n.code == "foreign_interest_in_two_parts")
    assert note["since"] == expected["resident_from"]
    assert [c["day"] for c in note["counted"]] == ["2025-12-18"] and [c["day"] for c in note["not_counted"]] == ["2025-06-18"]


def test_the_corrected_return(tmp_path):
    id_ = case("fb11")
    done, asked, _ = work(id_, tmp_path)
    expected = CASES[id_]["expected"]
    corrected = expected["corrected_form_1040"]
    lines = {**corrected["lines"], "35a": corrected["lines"]["34"]}
    check(done, {**corrected, "lines": lines, "form": "1040", "refund": 78, "beside_the_return": {
        **expected["beside_the_return"], "fbar": "due"}}, ())
    assert asked == ASKED


def test_the_amount_that_the_treaty_leaves(tmp_path):
    done, *_ = work(case("fb04"), tmp_path)
    expected = CASES[case("fb04")]["expected"]["foreign_tax_not_used"]
    note = next(n.params for n in done.notes if n.code == "foreign_bank_tax_not_credited")
    assert (note["taken_off"], note["at_most"], note["percent"]) == (
        expected["taken_off_in_dollars"], expected["at_most_usable_by_the_treaty"], 15)


def test_the_yearly_part_of_a_long_deposit(tmp_path):
    done, *_ = work(case("fb10"), tmp_path)
    note = next(n.params for n in done.notes if n.code == "long_deposit_part")
    assert (note["foreign"], note["foreign_left"], note["dollars"]) == ("5070.37", "10529.63", 711)


def test_the_two_spouses_send_one_fbar_each(tmp_path):
    done, *_ = work(case("fb03"), tmp_path)
    assert {n.params["person"]: n.params["total"] for n in done.notes if n.code == "fbar_accounts"} == {"taxpayer": 56738, "spouse": 19945}


# ── the return of fb11, which was sent without the interest ──────────────────
def sent_without(done, given):
    """The return as it went out: the same facts without the entries, and no Schedule B."""
    answers = {k: v for k, v in given.facts.answers.items() if "foreign" not in k}
    first = compute_return(given.facts.model_copy(update={
        "documents": [d for d in given.facts.documents if d.kind not in KINDS], "answers": {**answers, "taxpayer.foreign_accounts": False}}))
    return first, filed(first)


def filed(done):
    blank = {f.line: 0 for f in federal_pack("f1040", done.year).fields if f.type == "money"}
    read = filed_from_entries("1040", blank | {k: v for k, v in amounts(done, "f1040").items() if k in blank}, filing_status=done.filing_status)
    out = combine([read])
    assert out.ok, out.problems
    return out


def history(**more):
    return FilingHistory(**{"filed_on": date(2026, 3, 2), "irs_changed": False, "amended_before": False, "extended": False, "abroad": False,
                            "disaster": False, "refund_received": 210, "payments": [], "abroad_before": "no", **more})


def checked(root, balance=None, **more):
    done, _, ws = work(case("fb11"), root)
    today = date(2026, 11, 30)
    given = checkup_facts(ws, today=today)
    if balance:
        papers = [d.model_copy(update={"boxes": {**d.boxes, "highest_balance": balance, "balance_december_31": balance}}) if d.kind in KINDS else d
                  for d in given.facts.documents]
        given = given.model_copy(update={"facts": given.facts.model_copy(update={"documents": papers})})
    first, paper = sent_without(done, given)
    return first, paper, history(**more), checkup(paper, given, history=history(**more), today=today)


def test_the_checkup_names_the_interest_that_was_left_out(tmp_path):
    first, _, _, found = checked(tmp_path)
    original = CASES[case("fb11")]["facts"]["original_return"]["lines"]
    assert {k: v for k, v in amounts(first, "f1040").items() if k in original} == original
    assert (found.totals.direction, found.totals.difference) == ("pay", -132)
    causes = [r for d in found.line_diffs for r in d.reasons if r.code != "follows"]
    assert {r.code for r in causes} == {"foreign_interest_left_out"}
    assert causes[0].params["amount"] == 640 and len(causes[0].params["documents"]) == 1
    row = next(c for c in found.document_checks if c.check == "interest")
    assert (row.code, row.as_filed, row.documents) == ("return_lower", 0, 640)


def test_the_amended_return(tmp_path):
    _, paper, told, found = checked(tmp_path)
    draft = amendment_draft(found, paper, told)
    assert draft.missing == []
    got = draft.result.lines
    for line, amount in CASES[case("fb11")]["expected"]["form_1040x_lines_A_B_C"].items():
        shown = [got.get(f"{line}.{column}", 0) for column in ("original", "net_change", "corrected")] if isinstance(amount, list) else got.get(line, 0)
        if isinstance(amount, list) and f"{line}.corrected" not in got and line in got:
            shown[2] = got[line]
        assert shown == amount, line
    ours = [text for text in draft.explanation if not text.startswith("1040-X line ")]
    assert ours == ["I left out interest of $640 (4,562.56 CNY at 7.129) from a bank account in China. The corrected return "
                    "includes it, with Schedule B."]


@pytest.mark.parametrize(("said", "missing"), [
    (None, "abroad_before_unknown"), ("yes", "abroad_before_not_covered"), ("not_sure", "abroad_before_not_covered")])
def test_earlier_years_that_are_wrong_too_are_for_a_professional(said, missing, tmp_path):
    _, paper, told, found = checked(tmp_path, abroad_before=said)
    draft = amendment_draft(found, paper, told)
    assert draft.result is None and missing in {m.code for m in draft.missing}


def test_a_return_without_form_8938_is_for_a_professional(tmp_path):
    # 420,000 / 6.998 = 60,018, over 50,000 on December 31.
    _, paper, told, found = checked(tmp_path, balance="420000", form_8938_sent="no")
    draft = amendment_draft(found, paper, told)
    assert draft.result is None and {m.code for m in draft.missing} == {"form_8938_left_out"}


# ── on paper ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("id_", [i for i in RETURNS if isinstance(CASES[i]["expected"].get("schedule_b"), dict)
                                 and CASES[i]["facts"]["tax_year"] == 2025])
def test_schedule_b_on_paper(id_, tmp_path):
    """The banks with their country, line 7b from the entries, and Form 8938 as something that the person still adds."""
    result, _, _ = foreign_cases.settle(CASES[id_], tmp_path)
    done, book = compute_return(result.facts), CASES[id_]["expected"]["schedule_b"]
    paper = build_packet("file", result.facts, done, paper=PaperAnswers())
    cells = next(s for s in paper.sheets if s.pack == "sched_b").cells
    names = [c.value for n, c in cells.items() if re.fullmatch(r"interest_\d+\.payer", n)]
    assert names == [row["payer"].partition(", ")[0] for row in book["line_1"]]  # fb10 adds what the amount is
    due = "7a.fincen.yes" in cells
    assert ("7b" in cells) == due and "taxpayer.foreign_account_countries" not in {q.key for q in paper.questions}
    if due:
        assert cells["7b"].value == str(book["7b"])
    more = {entry.code: entry.params for entry in paper.by_hand}
    assert more.get("form_8938") == ({"sequence": "938"} if "form_8938_due" in {n.code for n in done.notes} else None)
