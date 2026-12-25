"""The calculator against returns worked by hand by someone who had not seen it (ADR-0003, verification rule). Ten of them,
rt01 to rt04, nw14 to nw18 and rc20, are by the one who wrote or reviewed that part (hand_cases.py).

Every line of every form is compared, both ways: a line only the calculator fills must be zero, and one that is "blank" in
the key must not be there. A case outside the calculator's scopes must refuse with the codes its file names, never give a
figure. A key was changed only where an official source proves it wrong; its file says what was changed and quotes the source
(``corrections``)."""
import copy
import re

import pytest

import hand_cases
from taxfill_core import calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d
from taxfill_core.checkup import checkup, checkup_facts
from taxfill_core.compute import engine
from taxfill_core.compute_return import NOTE_CODES, PROBLEM_CODES, compute_return, scopes
from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.line_boxes import federal_pack
from taxfill_core.read_return import combine, filed_from_entries, read_return

CASES = {id_: hand_cases.load(id_) for id_ in hand_cases.ids()}
REFUSED = [i for i, c in CASES.items() if "calculator" in c]
COMPUTED = [i for i in CASES if i not in REFUSED]
# Worked by hand, but outside what is built. Taking one off this list is progress; adding one needs a decision.
OUTSIDE = {"ds02_departure", "ds10_arrival_us_dividend_before"}

FORMS = {
    "schedule_1": "sched_1", "schedule_1a": "sched_1a", "schedule_2": "sched_2", "schedule_3": "sched_3",
    "schedule_a": "sched_a", "schedule_a_1040nr": "sched_a_nr", "schedule_b": "sched_b", "schedule_d": "sched_d",
    "schedule_8812": "sched_8812", "schedule_nec": "sched_nec", "schedule_oi": "sched_oi", "form_8949": "f8949",
    "form_8959": "f8959",
}
WORKSHEET = "qualified_dividends_and_capital_gain_tax_worksheet"
_BESIDE = {"form", "lines", "refund", "amount_owed", "marked", "separate_claim", "state_tax_left_out", "capital_loss_carryover_to_2026", WORKSHEET}
# Lines the keys give in another way: rows behind a total, a printed count, the sale prices behind a gain.
_DETAIL = re.compile(r"sched_b\.(interest|dividend)_\d+\.amount|sched_8812\.16b\.num_children|"
                     r"sched_nec\.16\.row\d\.[defg]|sched_oi\.treaty_1\.exempt_amount")
# Printed inside ( ), so the form takes the size where a key may write the sign.
_BRACKETS = {"sched_d.21", "sched_nec.17f"}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    for module in (calc, form_8949, form_8959, schedule_a, schedule_b, schedule_d):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda *a, **k: engine.law(2025))


def _amounts(done, form):
    return {name: line.amount for name, line in done.forms.get(form, {}).items()}


def _line(form, name):
    """The key's name of a line, as the form pack has it: '1a(d)' is 1a.d, '13(c)' of Schedule NEC is 13c."""
    if form == "sched_oi":
        return {"L.1(e)": "1e"}[name]
    if form == "f8949":
        row, column = re.fullmatch(r"([12])\((\w)\)", name).groups()
        return f"short_term.1.row01.{column}" if row == "1" else f"short_term.2.{column}"
    found = re.fullmatch(r"(\w+)\((\w+)\)", name)
    if not found:
        return name
    dotted = form != "sched_nec" or found[1] in ("1a",)
    return f"{found[1]}.{found[2]}" if dotted else found[1] + found[2]


def _compare(done, expected):
    main = {"1040": "f1040", "1040-NR": "f1040nr"}[done.form]
    assert expected["form"] == done.form
    parts = {k: v for k, v in expected.items() if k not in _BESIDE}
    assert set(parts) <= set(FORMS)
    keys = {main: expected["lines"], **{FORMS[k]: v for k, v in parts.items()}}
    # The keys of a dual-status year name the statement (Form 1040-NR) and give no lines of it: here it is empty.
    if expected.get("marked", "").startswith("Dual-Status Return"):
        assert not any(_amounts(done, "f1040nr").values())
        keys["f1040nr"] = {}
    assert set(done.forms) == set(keys)
    wrong = {}
    for form, key in keys.items():
        got, seen, ticked = _amounts(done, form), set(), set(done.boxes.get(form, ()))
        for name, amount in key.items():
            if form == "sched_b" and name in ("1", "5"):
                part = "interest" if name == "1" else "dividend"
                found = sum(a for n, a in got.items() if n.startswith(part))
            elif form == "sched_nec" and name.startswith("16("):
                found = sum(a for n, a in got.items() if n.startswith("16.") and n.endswith(name[3]))
            elif amount in ("Yes", "No"):
                found = amount if f"{name}.{amount.lower()}" in ticked else "not ticked"
            elif amount == "blank":  # not even a zero
                found = got.get(_line(form, name), "blank")
            elif name == "box":
                found = amount if f"short_term.box.{amount.lower()}" in ticked else sorted(ticked)
            elif not isinstance(amount, int):
                continue  # the code of an adjustment: text
            else:
                line = _line(form, name)
                seen.add(line)
                found = got.get(line, 0)
                if f"{form}.{line}" in _BRACKETS:
                    found, amount = abs(found), abs(amount)
            if found != amount:
                wrong[f"{form}.{name}"] = {"key": amount, "calculator": found}
        for line, amount in got.items():
            if line not in seen and amount and not _DETAIL.fullmatch(f"{form}.{line}"):
                wrong.setdefault(f"{form}.{line}", {"key": None, "calculator": amount})
    assert wrong == {}
    refund, owed = expected.get("refund", 0), expected.get("amount_owed", 0)
    kind = "refund" if refund else "owed" if owed else "even"
    assert (done.outcome.kind, done.outcome.amount) == (kind, refund or owed)


# ── the cases ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("id_", COMPUTED)
def test_every_line(id_, tmp_path):
    case = CASES[id_]
    result, _, ws = hand_cases.settle(case, tmp_path)
    assert result.problems == []
    done = compute_return(result.facts)
    assert done.scope_id == case["scope"]
    assert {n.code for n in done.notes} <= NOTE_CODES
    _compare(done, case["expected"])
    _worksheet(done, case["expected"].get(WORKSHEET))
    if "state_tax_left_out" in case["expected"]:
        paid = sum(d.get("box_17", 0) for d in case["facts"]["documents"])
        assert paid - _amounts(done, "sched_a_nr")["1a"] == case["expected"]["state_tax_left_out"]
    left = case["expected"].get("capital_loss_carryover_to_2026")
    assert [n.params for n in done.notes if n.code == "capital_loss_left_for_next_year"] == ([left] if left else [])

    # The same figures as a filed return: the checkup finds nothing, and FICA only where the case says so.
    result = checkup(_filed(done), checkup_facts(ws, today=hand_cases.TODAY), today=hand_cases.TODAY)
    assert result.line_diffs == [] and result.arithmetic == []
    assert (result.form_check.code, result.totals.code, result.totals.difference) == (
        "dual_status_statement" if done.scope_id == "dual_status_wages" else "same_form", "no_difference", 0)
    claim = case["expected"].get("separate_claim", {}).get("fica_withheld_in_error")
    assert claim is None or (result.fica.amount, result.fica.route) == (
        claim, ["ask_employer_first", "form_843_with_form_8316"])


def _worksheet(done, key):
    """Lines 1 to 3 are the return's own, line 25 its tax; the bands and the two tax figures are calc's."""
    if key is None:
        return
    lines = _amounts(done, "f1040")
    gain = max(0, min(_amounts(done, "sched_d").get("15", 0), _amounts(done, "sched_d").get("16", 0)))
    assert (key["1"], key["2"], key["3"], key["25"]) == (lines["15"], lines.get("3a", 0), gain, lines["16"])
    got = calc.tax_with_preferential_rates(key["1"], key["2"], gain, 0, done.filing_status, 2025)
    assert (got.preferential_income, got.ordinary_part, got.amount_at_0pct, got.amount_at_15pct, got.amount_at_20pct,
            got.tax_on_ordinary_part, got.all_ordinary_tax) == tuple(key[n] for n in ("10", "5", "9", "17", "20", "22", "24"))


def _filed(done):
    main = {"1040": "f1040", "1040-NR": "f1040nr"}[done.form]

    def lines(form):
        blank = {f.line: 0 for f in federal_pack(form, 2025).fields if f.type == "money"}
        return blank | {k: v for k, v in _amounts(done, form).items() if k in blank}

    parts = [filed_from_entries(done.form, lines(main), filing_status=done.filing_status)]
    # A dual-status statement is a second return to the reader, and is empty in these cases.
    parts += [filed_from_entries(form, lines(form)) for form in done.forms if form not in (main, "f1040nr")]
    filed = combine(parts)
    assert filed.ok, filed.problems
    return filed


@pytest.mark.parametrize("id_", REFUSED)
def test_a_refusal_has_fitting_codes_and_no_figure(id_, tmp_path):
    result, *_ = hand_cases.settle(CASES[id_], tmp_path)
    assert result.facts is None
    assert {p.code for p in result.problems} <= PROBLEM_CODES
    assert sorted({p.code for p in result.problems}) == sorted(CASES[id_]["calculator"]["refuses"])
    named = {str(v) for p in result.problems for v in p.params.values()}
    for word in {"rf01": ["filing_status"], "rf02": ["presence"], "rf03": ["claimed_as_dependent"], "rf04": ["1099-NEC"],
                 "rf05": ["K-1"], "rf06": ["1099-MISC"], "rf07": ["300"], "rf08": ["1099-SA"], "rf09": ["1095-A"],
                 "rf10": ["1099-LTC"], "rf11": ["1099-NEC"],
                 "rf12": ["300"], "rf13": [], "rf14": ["wages_while_student"], "ds10": ["1042-S"]}.get(id_[:4], []):
        assert word in named


def test_no_case_is_left_out():
    assert len(CASES) == 91
    assert {i for i in REFUSED if CASES[i]["expected"] is not None} == OUTSIDE
    assert all(CASES[i]["expected"] for i in COMPUTED)
    assert {CASES[i]["scope"] for i in COMPUTED} == {s.id for s in scopes()}


# ── the wages of the dual-status cases ───────────────────────────────────────
# Without their Form 1099-INT the two cases are worked again here, by the arbiter from the
# printed 2025 Tax Table (i1040gi pp. 68-79) and not by the independent worker.
@pytest.mark.parametrize("id_, wages, state, taxable, tax, withheld", [
    ("ds01_arrival", 90000, 4000, 86000, 13840, 13000),            # row 86,000-86,050, single: 13,840. Owed 840
    ("ds03_first_year_choice", 30000, 1300, 28700, 3209, 3900),    # row 28,700-28,750, single: 3,209. Refund 691
])
def test_dual_status_wages_without_the_interest(id_, wages, state, taxable, tax, withheld, tmp_path):
    case = copy.deepcopy(CASES[id_])
    case["facts"]["documents"] = [d for d in case["facts"]["documents"] if d["form"] == "W-2"]
    result, *_ = hand_cases.settle(case, tmp_path)
    assert result.problems == []  # ds03: the First-Year Choice is settled from the recorded stays alone
    done = compute_return(result.facts)
    got = {k: v for k, v in _amounts(done, "f1040").items() if v}
    rest = {"37": tax - withheld} if tax > withheld else {"34": withheld - tax, "35a": withheld - tax}
    assert got == {**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), wages), "12e": state, "14": state, "15": taxable,
                   **dict.fromkeys(("16", "18", "22", "24"), tax), "25a": withheld, "25d": withheld, "33": withheld, **rest}
    assert not any(_amounts(done, "f1040nr").values())  # nothing was earned here before the starting date
    assert (done.form, done.scope_id) == ("1040", "dual_status_wages")


def test_a_dividend_of_the_nonresident_part_on_a_1099(tmp_path):
    """ds10 has it on Form 1042-S, which refuses. On a Form 1099-DIV the same key holds: only the withholding is then on
    line 25b and not on 25c."""
    case = copy.deepcopy(CASES["ds10_arrival_us_dividend_before"])
    slip = case["facts"]["documents"][1]
    assert (slip["box_2"], slip["box_10"]) == (800, 240)
    case["facts"]["documents"][1] = {"form": "1099-DIV", "for": "Marta", "box_1a": 800, "box_4": 240, "period": "nonresident part"}
    case["facts"]["answers"]["dividends_all_from_us_corporations"] = True  # "dividends on U.S. shares"
    result, *_ = hand_cases.settle(case, tmp_path)
    assert result.problems == []
    done, key = compute_return(result.facts), case["expected"]

    def filled(form):
        return {name: amount for name, amount in _amounts(done, form).items() if amount}

    lines = {**key["lines"], "25b": key["lines"]["25c"]}
    del lines["25c"]
    assert filled("f1040") == lines
    assert (filled("sched_2"), filled("sched_a")) == (key["schedule_2"], key["schedule_a"])
    assert filled("sched_nec") == {_line("sched_nec", name): a for name, a in key["schedule_nec_on_statement"].items()}
    assert filled("f1040nr") == {**dict.fromkeys(("23a", "23d", "24"), 240), "25b": 240, "25d": 240}
    assert (done.outcome.kind, done.outcome.amount) == ("owed", key["amount_owed"])


# ── the gate ─────────────────────────────────────────────────────────────────
def test_the_filed_pdf_against_the_w2(tmp_path):
    """$68,000 of wages. The return says $6,200 was withheld and $215 is owed; the W-2 says $6,800, so $385 comes back:
    a difference of $600 with one cause. The filed return is a PDF that taxfill filled and read_return read back."""
    pack = federal_pack("f1040", 2025)
    blank = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if blank is None:
        pytest.skip("the 2025 Form 1040 blank is not cached")
    case = CASES["rw01_single_68000"]
    lines = {k: v for k, v in case["expected"]["lines"].items() if k not in ("34", "35a")}
    lines |= {"25a": 6200, "25d": 6200, "33": 6200, "37": 215}
    fill_form(pack, {"name.first": "Test", "name.last": "Person", "identifying_number": "999-88-4586",
                     "filing_status.single": True, **lines}, blank, tmp_path / "filed.pdf")
    filed = read_return(tmp_path / "filed.pdf")
    assert filed.ok and (filed.form, filed.filing_status) == ("1040", "single")
    assert {k: v.amount for k, v in filed.forms["f1040"].lines.items() if v.amount} == lines

    settled, _, ws = hand_cases.settle(case, tmp_path / "ws")
    computed = compute_return(settled.facts)
    assert (computed.outcome.kind, computed.outcome.amount) == ("refund", 385)

    result = checkup(filed, checkup_facts(ws, today=hand_cases.TODAY), today=hand_cases.TODAY)
    assert result.computed == computed and result.form_check.code == "same_form" and result.arithmetic == []
    assert (result.totals.as_filed.owed, result.totals.recomputed.overpaid, result.totals.difference) == (215, 385, 600)
    changed = {d.line: (d.as_filed, d.recomputed, d.difference) for d in result.line_diffs}
    assert changed == {"25a": (6200, 6800, 600), "25d": (6200, 6800, 600), "33": (6200, 6800, 600), "34": (0, 385, 385),
                       "35a": (0, 385, 385), "37": (215, 0, -215)}
    roots = {ref.line for d in result.line_diffs for r in d.reasons for ref in r.caused_by}
    assert roots == {"25a"}
    withheld = next(c for c in result.document_checks if c.check == "withheld_w2")
    assert (withheld.as_filed, withheld.documents, withheld.difference) == (6200, 6800, 600)
