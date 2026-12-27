"""Shares from an employer against returns worked by hand by someone who had not seen the calculator (ADR-0003): cs01 to cs12, line
by line, with the variants the cases name, the wrong answers they warn of (``must_not_be``), and the same returns as somebody
sends them who takes the broker's cost over. Then the people from cs13 on, with the lines that their shares move."""
import re
from datetime import date
from decimal import Decimal

import pytest

import hand_cases
import stock_cases
from hand_cases import MAIN, WORKSHEET, amounts, check_inputs, compare_worksheet, line_key
from taxfill_core.calc import irs_round
from taxfill_core.checkup import FilingHistory, TaxPayment, amendment_draft, checkup, checkup_facts
from taxfill_core.compute_return import NOTE_CODES, PROBLEM_CODES, compute_return
from taxfill_core.compute.lines import form_of
from taxfill_core.line_boxes import federal_pack
from taxfill_core.read_return import combine, filed_from_entries

CASES = {id_: stock_cases.load(id_) for id_ in stock_cases.ids()}
PEOPLE = {id_: stock_cases.load(id_) for id_ in stock_cases.people()}
RETURNS = [i for i in CASES if i != "cs10"]  # cs10 amends the return of cs09
# The questions about shares that each case leads to; the number is that of the Form 1099-B.
_PARENTHESES = ("6", "14", "21", "17f")  # Schedule D and Schedule NEC print these for losses
_RSU = {"share_source", "adjusted_cost"}
ASKED = {
    "cs01": {"1.share_source", "1.adjusted_cost", "1.replacement_shares"},
    "cs02": {"sold_employer_stock", "1.share_source", "1.adjusted_cost", "1.taxed_as_pay"},  # no label, and the pay is of 2024
    "cs03": set(),                                                                          # Form 3922 and box 14 say it all
    "cs04": {"1.taxed_as_pay"},
    "cs05": {"1.share_source", "1.adjusted_cost", "1.replacement_shares"},
    "cs06": {"1.replacement_shares", "incentive_shares_kept"},
    "cs07": {"1.share_source", "1.adjusted_cost", "1.replacement_shares", "1.replacement_in_ira", "1.split_in_the_year"},
    "cs08": {f"{i}.{q}" for i in (1, 2, 3, 4) for q in (*_RSU, "loss_in_a_lot")} | {
        "2.taxed_as_pay", "4.taxed_as_pay", "3.grant_work_abroad", "4.grant_work_abroad"},
    "cs09": {"1.share_source", "1.adjusted_cost", "1.grant_work_abroad"},
    "cs11": {"1.share_source", "1.adjusted_cost", "2.share_source", "3.share_source"},
    "cs12": {"1.share_source", "1.adjusted_cost", "2.share_source", "2.adjusted_cost", "2.taxed_as_pay"},
}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def work(id_, root, **how):
    result, asked, ws = stock_cases.settle(CASES[id_], root, **how)
    assert result.problems == []
    return compute_return(result.facts), asked, ws


def lines_of(done):
    return amounts(done, MAIN[done.form])


def compare(done, expected):
    """Every line both ways: one that only the calculator fills must be zero, one that is empty in the key must be too."""
    check_inputs(done)
    wrong = {}

    def held(where, key, got):
        for name in {*key, *got}:
            if (key.get(name) or 0) != (got.get(name) or 0):
                wrong[f"{where}.{name}"] = (key.get(name), got.get(name))

    held("main", expected["lines"], lines_of(done))
    held("sched_1", expected.get("schedule_1", {}), amounts(done, "sched_1"))
    for form, key in (("sched_d", expected.get("schedule_d")), ("sched_nec", expected.get("schedule_nec"))):
        got, ticked = amounts(done, form), done.boxes.get(form, ())
        if key is None:
            assert not got
            continue
        words = {name: word for name, word in key.items() if word in ("Yes", "No")}
        assert all(f"{name}.{word.lower()}" in ticked for name, word in words.items()), (words, ticked)
        rows = {re.sub(r"\.row1\.", "", n) if n.startswith("16.") else n: abs(a) if n in _PARENTHESES else a for n, a in got.items()}
        key = {line_key(form, n): a if isinstance(a, int) or a is None else 0 for n, a in key.items() if n not in words and
               not (form == "sched_nec" and n in ("16(a)", "16(b)", "16(c)"))}
        held(form, {n: abs(a) if n in _PARENTHESES and a else a for n, a in key.items()}, rows)
    forms = expected.get("form_8949") or []
    found = stock_cases.rows_of(done)
    assert set(found) == {row["box"] for row in (forms if isinstance(forms, list) else [forms])}
    for row in forms if isinstance(forms, list) else [forms]:
        got = dict(found[row["box"]])
        for name in ("1(f)", "1(a)"):  # the other descriptions are the document's own words
            if name == "1(f)" or name in got:
                assert got.pop(name, None) == row[name], (row["box"], name)
        held(row["box"], {n: a for n, a in row.items() if n[-2] in "degh"}, got)
        assert got.keys() >= {n for n, a in row.items() if n[-2] in "deg" and n[0] == "1" and a is not None}  # a printed 0 too
    assert wrong == {}
    if expected.get("refund"):
        assert (done.outcome.kind, done.outcome.amount) == ("refund", expected["refund"])


# ── the cases ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("id_", RETURNS)
def test_every_line(id_, tmp_path):
    done, asked, ws = work(id_, tmp_path)
    expected = CASES[id_]["expected"]
    compare(done, expected)
    if key := expected.get(WORKSHEET):  # it keeps the cents that the lines of the return leave out
        compare_worksheet(done, {line: irs_round(Decimal(str(a))) for line, a in key.items()})
    assert asked == ASKED[id_]
    assert {n.code for n in done.notes} <= NOTE_CODES
    left = expected.get("capital_loss_carryover_to_2026")
    assert [n.params for n in done.notes if n.code == "capital_loss_left_for_next_year"] == ([left] if left else [])
    for text in map(str, CASES[id_]["must_not_be"]):  # "line 7a = 11975"
        for line, wrong in re.findall(r"\bline (\w+) = (-?\d+)", text):
            assert lines_of(done).get(line, 0) != int(wrong), text
    if done.year != 2025:
        return
    # The same figures as a return that was sent: the checkup finds nothing.
    result = checkup(filed(done), checkup_facts(ws, today=hand_cases.TODAY), today=hand_cases.TODAY)
    assert (result.line_diffs, result.arithmetic, result.totals.difference) == ([], [], 0)


def test_an_answer_to_the_question_that_is_gone_is_passed_over(tmp_path):
    done, _, ws = work("cs01", tmp_path)
    saved = ws.load_interview()
    sale = next(k for k in saved["return_answers"] if k.endswith(".adjusted_cost")).partition(".")[0]
    saved["return_answers"][f"{sale}.stock_pay_not_in_cost"] = "12000.00"
    ws.save_answers(profile=ws.load_profile(), interview=saved, expected_revision=None)
    assert compute_return(checkup_facts(ws, today=hand_cases.TODAY).facts).forms == done.forms


def test_the_loss_that_moves_on_is_named(tmp_path):
    done, *_ = work("cs07", tmp_path)
    keep, new = next(n.params for n in done.notes if n.code == "wash_sale_keep"), CASES["cs07"]["expected"]["the_40_new_shares"]
    assert (keep["amount"], keep["shares"], keep["days"]) == (new["cost"] - 3280, "40", new["days_added_to_the_holding_period"])


def test_a_loss_that_rests_on_the_answer_is_said(tmp_path):
    done, *_ = work("cs01", tmp_path)
    assert next(n.params for n in done.notes if n.code == "share_loss_rests_on_answer").items() >= {
        "amount": 25, "first": "2025-04-15", "last": "2025-06-14"}.items()


# ── the variants the cases name ──────────────────────────────────────────────
def test_the_wash_sale_with_a_cost_that_was_reported(tmp_path):
    def reported(read):
        boxes = read.documents[1][2]
        del boxes["5"]
        boxes["12"] = True

    done, *_ = work("cs07", tmp_path, change=reported)
    key = CASES["cs07"]["expected"]["same_papers_but_box_12_checked"]
    row = stock_cases.rows_of(done)["A"]
    assert {k: row.get(k) for k in key["form_8949"] if k != "box"} == {k: v for k, v in key["form_8949"].items() if k != "box"}
    assert {k: amounts(done, "sched_d")[line_key("sched_d", k)] for k in key["schedule_d"]} == key["schedule_d"]


def test_an_incentive_option_with_other_shares_bought_in_time(tmp_path):
    done, *_ = work("cs06", tmp_path, instead={"replacement_shares": {"2025-09-26": 200}})
    key = CASES["cs06"]["expected"]["if_he_had_bought_200_other_shares_of_the_company_on_2025-09-26_at_23.00_with_his_own_money"]
    assert {k: lines_of(done).get(k, 0) for k in key["lines"]} == key["lines"]
    assert amounts(done, "sched_1") == key["schedule_1"]
    row = stock_cases.rows_of(done)["A"]
    assert {k: row.get(k) for k in key["form_8949"] if k != "box"} == {k: v for k, v in key["form_8949"].items() if k != "box"}
    keep, new = next(n.params for n in done.notes if n.code == "wash_sale_keep"), key["the_200_new_shares"]
    assert (keep["amount"], keep["days"]) == (new["cost"] - new["paid"], new["days_added_to_the_holding_period"])


def test_shares_that_the_employer_kept_back_are_no_sale(tmp_path):
    def without_the_38(read):
        del read.documents[1], read.payers[1], read.answers_of[0]

    done, *_ = work("cs12", tmp_path, change=without_the_38)
    assert {k: lines_of(done)[k] for k in ("1a", "7a")} == CASES["cs12"]["expected"][
        "same_vesting_but_the_employer_keeps_38_shares_back"]["lines"]


def test_a_grant_for_work_abroad_refuses(tmp_path):
    """The variant of cs09: whether that part of the pay is a cost is open (IRC 83(c)(4) with 72(w))."""
    result, *_ = stock_cases.settle(CASES["cs09"], tmp_path, instead={"grant_work_abroad": True})
    assert result.facts is None and [p.code for p in result.problems] == ["share_pay_from_abroad_not_covered"]
    assert {p.code for p in result.problems} <= PROBLEM_CODES


# ── a return that was sent with the broker's cost ────────────────────────────
def filed(done, only=None):
    main = MAIN[done.form]

    def lines(form):
        blank = {f.line: 0 for f in federal_pack(form_of(form), 2025).fields if f.type == "money"}
        return blank | {k: v for k, v in amounts(done, form).items() if k in blank}

    forms = [main, *(f for f in done.forms if f != main and f == form_of(f))]
    out = combine([filed_from_entries(done.form if f == main else f, lines(f), **(
        {"filing_status": done.filing_status} if f == main else {})) for f in forms if only is None or f in only])
    assert out.ok, out.problems
    return out


def with_the_cost_on_the_paper(facts):
    """Nor is the pay on it that no Form W-2 has."""
    return compute_return(facts.model_copy(update={"share_pay_left_out": True, "printed_cost": [d.id for d in facts.documents if d.kind == "1099-B"]}))


@pytest.mark.parametrize("only", [None, "main"])
@pytest.mark.parametrize("id_", ["cs01", "cs02", "cs03", "cs04", "cs05", "cs06", "cs08", "cs09", "cs11"])
def test_the_pay_that_was_taxed_twice_is_found(id_, only, tmp_path):
    done, _, ws = work(id_, tmp_path)
    given = checkup_facts(ws, today=hand_cases.TODAY)
    sent = with_the_cost_on_the_paper(given.facts)
    main = MAIN[done.form]
    result = checkup(filed(sent, only=[main] if only else None), given, today=hand_cases.TODAY)
    causes = {(d.form, d.line): r for d in result.line_diffs for r in d.reasons if r.code != "follows"}
    own = {n.params["document_id"]: n.params for n in done.notes if n.code == "share_cost"}
    twice = [r for r in causes.values() if r.code == "share_cost_as_printed"]
    assert twice and {r.code for r in causes.values()} <= {"share_cost_as_printed", "share_pay_not_on_return"}
    for r in twice:
        assert set(r.params["documents"]) == set(own)
        assert r.params["cost"] == sum(p["cost"] for p in own.values()) and r.params["pay"] == sum(p["pay"] for p in own.values())
    tax = "24"
    assert result.totals.difference == (sent.forms[main][tax].amount - done.forms[main][tax].amount)
    assert ("share_pay_not_on_return" in {r.code for r in causes.values()}) == (id_ == "cs04")


def test_one_of_several_costs_that_was_left_as_printed_is_named_alone(tmp_path):
    _, _, ws = work("cs08", tmp_path)
    given = checkup_facts(ws, today=hand_cases.TODAY)
    one = next(d.id for d in given.facts.documents if d.kind == "1099-B")
    sent = compute_return(given.facts.model_copy(update={"printed_cost": [one]}))
    result = checkup(filed(sent), given, today=hand_cases.TODAY)
    assert [r.params["documents"] for d in result.line_diffs for r in d.reasons if r.code == "share_cost_as_printed"][0] == [one]


def test_pay_that_only_line_8k_leaves_out(tmp_path):
    """The cost is as it should be, and line 8k is missing: only that is said."""
    done, _, ws = work("cs04", tmp_path)
    given = checkup_facts(ws, today=hand_cases.TODAY)
    sent = compute_return(given.facts.model_copy(update={"share_pay_left_out": True}))
    for only in (None, ["f1040"]):
        result = checkup(filed(sent, only=only), given, today=hand_cases.TODAY)
        assert {r.code for d in result.line_diffs for r in d.reasons} == {"follows", "share_pay_not_on_return"}


def test_the_return_of_cs01_that_was_sent_with_cost_0(tmp_path):
    key = CASES["cs01"]["expected"]["if_the_return_was_already_sent_with_cost_0"]
    _, _, ws = work("cs01", tmp_path)
    given = checkup_facts(ws, today=hand_cases.TODAY)
    sent = with_the_cost_on_the_paper(given.facts)
    assert {f"line_{k}": v for k, v in lines_of(sent).items()}.items() >= key["original_return"].items()
    paper, history = filed(sent), FilingHistory(filed_on=date(2026, 4, 10), payments=[TaxPayment(kind="with_return", paid_on=date(2026, 4, 10), amount=304)],
                                                irs_changed=False, amended_before=False, extended=False, abroad=False, disaster=False)
    result = checkup(paper, given, history=history, today=hand_cases.TODAY)
    assert (result.totals.direction, result.totals.difference) == ("claim", 2640)
    draft = amendment_draft(result, paper, history)
    assert draft.missing == []
    got = {**draft.result.lines}
    for line, amount in key["form_1040x"].items():
        if line.isdigit():
            found = [got.get(f"{line}{column}", 0) for column in (".original", ".net_change", "")] if isinstance(amount, list) else got.get(line, 0)
            assert found == amount, line
    assert any("Form 1099-B, $0. My cost is $12,000, of which $12,000 was taxed as pay." in t for t in draft.explanation)


def test_the_return_of_cs10_is_amended(tmp_path):
    case = CASES["cs10"]
    key, original = case["expected"], case["facts"]["original_return"]
    result, _, ws = stock_cases.settle(case, tmp_path)
    assert result.problems == []
    given = checkup_facts(ws, today=date(2026, 11, 16))
    sent = with_the_cost_on_the_paper(given.facts)
    assert {k: v for k, v in lines_of(sent).items() if k in original["lines"]} == original["lines"]
    paper = filed(sent)
    history = FilingHistory(filed_on=date.fromisoformat(original["sent"]), irs_changed=False, amended_before=False, extended=False,
                            abroad=False, disaster=False,
                            payments=[TaxPayment(kind="with_return", paid_on=date(2026, 4, 10), amount=original["paid_with_the_return"])])
    found = checkup(paper, given, history=history, today=date(2026, 11, 16))
    assert (found.totals.direction, found.totals.difference) == ("claim", key["refund"])
    assert {k: found.computed.forms["f1040nr"][k].amount for k, v in key["corrected_form_1040nr"]["lines"].items() if v} == {
        k: v for k, v in key["corrected_form_1040nr"]["lines"].items() if v}
    assert {r.code for d in found.line_diffs for r in d.reasons} == {"follows", "share_cost_as_printed"}
    draft = amendment_draft(found, paper, history)
    assert draft.op == "amend_1040nr" and draft.missing == []
    assert any("My cost is $8,400" in t for t in draft.explanation)
    # The case names the Friday before, to be careful; by law it is the Tuesday after a Sunday and Emancipation Day.
    last = {str(d.date) for d in found.deadlines}
    assert key["last_day_for_the_claim"]["safe_last_day"] < "2029-04-17" and "2029-04-17" in last


def test_nothing_is_said_about_the_sale_while_a_question_is_open(tmp_path):
    done, _, ws = work("cs01", tmp_path)
    saved = ws.load_interview()
    saved["return_answers"] = {k: v for k, v in saved["return_answers"].items() if not k.endswith(".adjusted_cost")}
    ws.save_answers(profile=ws.load_profile(), interview=saved, expected_revision=None)
    result = checkup(filed(done), checkup_facts(ws, today=hand_cases.TODAY), today=hand_cases.TODAY)
    assert (result.computed, result.line_diffs, result.totals.difference) == (None, [], None)
    assert [p.params["question"] for p in result.problems] == ["adjusted_cost"]


# ── the people from cs13 on ──────────────────────────────────────────────────
def of_person(id_, root, variant=None):
    """The person, or the ``variant`` of one: other boxes on a Form 1099-B, other answers about a sale."""
    variant = variant or {}

    def change(read):
        sales = [boxes for kind, _, boxes in read.documents if kind == "1099-B"]
        for boxes, others in zip(sales, variant.get("boxes", ())):
            boxes |= others
            for name in [n for n, value in boxes.items() if value is None]:
                del boxes[name]
        for given, others in zip(read.answers_of, variant.get("about_the_sales", ())):
            given |= others

    instead = {q: variant[q] for q in ("stay_over_a_year", "incentive_shares_kept") if q in variant}
    return stock_cases.settle(PEOPLE[id_], root, instead=instead, change=change)


def rows(done):
    """Every sale on Form 8949 in the order of the paper, the long-term ones after the short-term ones."""
    out = []
    for form in sorted(f for f in done.forms if form_of(f) == "f8949"):
        cells = {**amounts(done, form), **done.entries.get(form, {})}
        for start in sorted({n.rpartition(".")[0] for n in cells if ".1.row" in n}):
            out.append((not start.startswith("short"), form, start, {c: cells.get(f"{start}.{c}") for c in "defgh"}))
    return [row for *_, row in sorted(out, key=lambda x: x[:3])]


def held(done, key):
    got = {**amounts(done, "sched_1"), **lines_of(done)}
    assert {n: got.get(n, 0) for n in key} == key


@pytest.mark.parametrize("id_", [i for i in PEOPLE if "some_lines" in PEOPLE[i]["expected"]])
def test_the_lines_that_the_shares_move(id_, tmp_path):
    case, expected = PEOPLE[id_], PEOPLE[id_]["expected"]
    result, _, ws = of_person(id_, tmp_path)
    assert result.problems == []
    done = compute_return(result.facts)
    assert done.form == expected["form"]
    held(done, expected["some_lines"])
    assert set(expected.get("notes", ())) <= {n.code for n in done.notes}
    assert not set(expected.get("no_notes", ())) & {n.code for n in done.notes}
    if "rows" in expected:
        by_day = sorted(rows(done), key=lambda row: str(row))
        assert by_day == sorted(expected["rows"], key=lambda row: str({c: row[c] for c in "defgh"}))
    for text in case.get("must_not_be", ()):
        for line, wrong in re.findall(r"\bline (\w+) = (-?\d+)", text):
            assert lines_of(done).get(line, 0) != int(wrong), text
    if sent := expected.get("as_sent"):
        given = checkup_facts(ws, today=hand_cases.TODAY)
        wrong = with_the_cost_on_the_paper(given.facts)
        if id_ == "cs33":  # nobody saw the wash sale either
            wrong = compute_return(given.facts.model_copy(update={"printed_cost": [d.id for d in given.facts.documents if d.kind == "1099-B"]}))
        held(wrong, sent)
        found = checkup(filed(wrong), given, today=hand_cases.TODAY)
        assert found.totals.difference == sent["24"] - expected["some_lines"]["24"]
        assert {r.code for d in found.line_diffs for r in d.reasons} <= {
            "follows", "share_cost_as_printed", "share_pay_not_on_return", "wash_sale_not_on_return"}


VARIANTS = [(i, n) for i, case in PEOPLE.items() for n in range(len(case["expected"].get("variants", ())))]


@pytest.mark.parametrize("id_,number", VARIANTS)
def test_a_variant_of_a_person(id_, number, tmp_path):
    variant = PEOPLE[id_]["expected"]["variants"][number]
    result, *_ = of_person(id_, tmp_path, variant)
    if "stop" in variant:
        assert [p.code for p in result.problems] == [variant["stop"]]
        return
    assert result.problems == [], variant["why"]
    done = compute_return(result.facts)
    held(done, variant["some_lines"])
    if key := variant.get("share_cost"):
        assert next(n.params for n in done.notes if n.code == "share_cost").items() >= key.items()


@pytest.mark.parametrize("id_", [i for i in PEOPLE if "stop" in PEOPLE[i]["expected"]])
def test_who_gets_no_figure_and_why(id_, tmp_path):
    result, *_ = of_person(id_, tmp_path)
    assert result.facts is None and PEOPLE[id_]["expected"]["stop"] in {p.code for p in result.problems}
