"""What the paper says about shares from an employer besides the amounts: the page about the cost, the list behind a row with totals,
Part II of Form 1040-X, and the Form W-2 that goes along. The amounts are those of the hand cases cs01 to cs12, which were worked
by someone who had not seen the calculator (ADR-0003), and of returns written here with their sums in the comment."""
import re
from datetime import date
from decimal import Decimal as D

import pytest

import hand_cases
import stock_cases
import test_compute_common as common
from taxfill_core.checkup import FilingHistory, TaxPayment, amendment_draft, checkup, checkup_facts
from taxfill_core.compute.models import Outcome
from taxfill_core.compute_return import compute_return
from taxfill_core.filing_steps import filing_steps
from taxfill_core.packet import build_packet
from taxfill_core.packet_models import PaperAnswers
from test_hand_cases_stock import filed, with_the_cost_on_the_paper


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def settled(id_, root):
    result, _, ws = stock_cases.settle(stock_cases.load(id_), root)
    assert result.problems == []
    return result.facts, ws


def packet(facts):
    done = compute_return(facts)
    return build_packet("estimate" if done.year == 2026 else "file", facts, done, paper=PaperAnswers())


def cost_page(given):
    (page,) = [page for page in given.statements if page.code == "share_cost"]
    return page


def sales(given):
    """Each sale of the page: {what stands before the colon: the rest}, and its first line under ""."""
    out = []
    for text in cost_page(given).text:
        if re.match(r"\d+\. ", text):
            first, *lines = text.split("\n")
            out.append({"": first, **{line.partition(": ")[0]: line.partition(": ")[2] for line in lines}})
    return out


def dollars(text):
    return D(re.search(r"-?\$[\d,.]*\d", text)[0].replace("$", "").replace(",", ""))


def steps(given, **more):
    done = filing_steps(given, outcome=Outcome(kind="refund", amount=1), **{
        "stamp": [], "state": "NY", "foreign": False, "paid_online": False, "deposit": True, "today": date(2026, 12, 20), **more})
    return {step.code: step for section in type(done).model_fields for step in getattr(done, section)}


# What was paid, taxed as pay and shown by the broker, and the cost: from the working of each case.
@pytest.mark.parametrize("id_, plan, paid, pay, cost, shown", [
    ("cs01", "restricted stock units", 0, 12000, 12000, "$0.00"),
    ("cs03", "sold early (26 CFR 1.421-2", 4250, 1750, 6000, "$4,250.00"),
    ("cs04", "both holding periods kept (section 423(c))", 4590, 900, 5490, "$4,590.00"),
    ("cs06", "incentive stock option", 2000, 2800, 4800, "$2,000.00"),
    ("cs09", "restricted stock units", 0, 8400, 8400, "$0.00"),
    ("cs12", "restricted stock units", 0, 5700, 5700, "none"),
])
def test_the_parts_of_each_cost(id_, plan, paid, pay, cost, shown, tmp_path):
    given = packet(settled(id_, tmp_path)[0])
    said = sales(given)[0]
    taxed = [text for name, text in said.items() if name.startswith("Taxed as pay")]
    assert plan in said["Plan"]
    assert (dollars(said["Amount paid"]), *map(dollars, taxed), dollars(said["My cost"])) == (paid, pay, cost)
    assert said["Cost shown on Form 1099-B"] == shown
    assert not cost_page(given).signed and cost_page(given).citations
    assert "share_cost" in steps(given)["stack"].params["statements"] if id_ != "cs12" else True  # nobody can file 2026 yet


def test_where_the_pay_was_taxed(tmp_path):
    """cs04: 900 on no Form W-2, so on line 8k of Schedule 1. cs12: shares of 2024 and of 2026, each on the form of its year."""
    given = packet(settled("cs04", tmp_path / "a")[0])
    assert given.sheet("sched_1").cells["8k"].value == 900
    assert "Taxed as pay (Schedule 1 (Form 1040), line 8k, of this return)" in sales(given)[0]
    new, old = sales(packet(settled("cs12", tmp_path / "b")[0]))
    assert "Taxed as pay (Form W-2 for 2026)" in new and "Taxed as pay (Form W-2 for 2024)" in old


def test_the_day_on_form_3922_is_not_taken_for_a_box_of_the_broker(tmp_path):
    """Form 3922 has a box 1 and a box 2 too, so what stands in columns (a) to (c) comes from Form 1099-B alone."""
    given = packet(settled("cs04", tmp_path)[0])
    row = {column: given.sheet("f8949").cells[f"long_term.1.row01.{column}"] for column in "abcdefgh"}
    assert [row[column].value for column in "abcdefgh"] == [
        "150 sh. Exemplar Robotics Inc.", "06/30/2023", "02/20/2025", 8700, 4590, "B", -900, 3210]
    broker = {d.id for d in given.facts.documents if d.kind == "1099-B"}
    assert {ref.document_id for column in "abc" for ref in row[column].source.inputs} <= broker


def test_totals_need_a_list_from_the_person(tmp_path):
    """cs08: forty lots on four rows. The person adds a list for each letter, behind the pages of our own (i1040 p. 67)."""
    given = packet(settled("cs08", tmp_path)[0])
    (entry,) = [entry for entry in given.by_hand if entry.code == "list_of_lots"]
    assert (entry.needed, entry.at, entry.params) == (True, [], {"forms": ["f8949"], "boxes": ["A", "D", "B", "E"]})
    assert "list_of_lots_needed" not in {note.code for note in given.notes}
    assert all("many lots" in " ".join(said) for said in sales(given))
    rows = [(sheet.key, line) for sheet in given.sheets for line, cell in sheet.cells.items() if line.endswith(".f") and "M" in cell.value]
    assert len(rows) == 4
    done = steps(given)
    assert done["stack"].params["by_hand"] == [{"code": "list_of_lots", "params": entry.params, "before": None}]
    assert "Form 8453" in done["efile_lots"].citations[0].source and not done["efile_lots"].needed
    # One sale on its own row needs no list.
    alone = packet(settled("cs01", tmp_path / "one")[0])
    assert "list_of_lots" not in {entry.code for entry in alone.by_hand} and "efile_lots" not in steps(alone)


def test_a_total_on_schedule_nec(tmp_path):
    """Its row has no code and no place for the days of many lots; the sales price less the cost stands on the page: 9,360 - 8,400."""
    facts, _ = settled("cs09", tmp_path)
    (sale,) = [d for d in facts.documents if d.kind == "1099-B"]
    papers = [d if d.id != sale.id else d.model_copy(update={"boxes": {**d.boxes, "1b": "VARIOUS"}}) for d in facts.documents]
    given = packet(facts.model_copy(update={"documents": papers, "answers": facts.answers | {
        f"{sale.id}.loss_in_a_lot": False, f"{sale.id}.taxed_as_pay": D(8400)}}))
    sheet = given.sheet("sched_nec")
    assert sheet.cells["16.row1.a"].value.lower().endswith("see attached statement")
    assert {"16.row1.b", "16.row1.c"} <= set(sheet.not_asked) and [sheet.cells[f"16.row1.{c}"].value for c in "deg"] == [9360, 8400, 960]
    assert sales(given)[0]["Sales price"] == "$9,360.00; gain: $960.00"
    (entry,) = [entry for entry in given.by_hand if entry.code == "list_of_lots"]
    assert entry.params == {"forms": ["sched_nec"], "boxes": []} and "efile_lots" not in steps(given)


def test_a_sale_on_two_rows_is_one_entry_that_says_why():
    """20 old shares lose 200, and 20 of 50 new ones take it with the 460 days that the old ones were held: February 15, 2024 to May 20,
    2025. 50 are sold for 2,500: 30 cost 1,260, and 20 cost 840 + 200 = 1,040. A split sale goes into both parts of Form 8949."""
    given = common.facts(common.w2("100000", "15000"), *(("1099-B", "taxpayer", {
        "1a": f"{n} sh Example Corp", "1b": came, "1c": gone, "1d": price, "1e": "0", "5": True, term: True}) for n, came, gone, price, term in (
            (20, "02/15/2024", "05/20/2025", "800", "2_long_term"), (50, "06/02/2025", "11/10/2025", "2500", "2_short_term"))),
        sales_adjustments=False, sold_employer_stock=True)
    for id_, cost in (("d1", 1000), ("d2", 2100)):
        given.answers |= {f"{id_}.share_source": "rsu", f"{id_}.adjusted_cost": D(cost), f"{id_}.taxed_as_pay": D(cost), f"{id_}.replacement_shares": []}
    given.answers |= {"d1.split_in_the_year": False, "d2.wash_sale_in_cost": D(0)}
    made = packet(given)
    second, first = [text for text in cost_page(made).text if re.match(r"\d+\. ", text)]  # in the order of the rows
    assert first.startswith("2. 20 sh") and "Loss not allowed because of a wash sale: $200.00" in first
    lines = second.split("\n")
    assert [line for line in lines if line.startswith("Form 8949")] == ["Form 8949, Part I, box B, row 1", "Form 8949, Part II, box E, row 2"]
    assert "Because of a wash sale, the time that shares sold before were held counts too (section 1223(3)). 20 of these shares count as held since February 28, 2024." in lines
    assert "Loss of an earlier wash sale, added to the cost: $200.00" in lines and "My cost: $2,300.00" in lines
    cells = made.sheet("f8949").cells
    assert [cells[f"short_term.1.row01.{c}"].value for c in "abcdeh"] == ["30 sh Example Corp", "06/02/2025", "11/10/2025", 1500, 1260, 240]
    assert [cells[f"long_term.1.row02.{c}"].value for c in "adefgh"] == ["20 sh Example Corp", 1000, 1040, "BT", 0, -40]


def test_what_nobody_was_asked_about_is_not_called_pay():
    """Box 14 covers the cost of shares of January and has more. Part of that cost can be the loss of a sale of the year before."""
    for label, together in (("RSU 12000.00", True), ("RSU 3280.00", False)):
        given = common.facts(("W-2", "taxpayer", {**common.w2("100000", "15000")[2], "14a": label}), ("1099-B", "taxpayer", {
            "1a": "40 sh Example Corp", "1b": "01/17/2025", "1c": "02/03/2025", "1d": "3000", "1e": "0", "5": True, "2_short_term": True}),
            sales_adjustments=False, sold_employer_stock=True)
        given.answers |= {"d1.share_source": "rsu", "d1.adjusted_cost": D(3280), "d1.replacement_shares": []}
        text = "\n".join(cost_page(packet(given)).text)
        assert ("Amount paid, amount taxed as pay, and any loss of a sale in an earlier year (section 1091(d)), together: $3,280.00" in text) == together
        assert ("and the loss of an earlier wash sale where there was one" in text) == together
        assert ("Taxed as pay (Form W-2 for 2025): $3,280.00" in text) != together and "My cost: $3,280.00" in text


def of_both():
    """Each sold 10 shares that cost 20,000 and came by vesting; the broker shows 0."""
    (kind, _, boxes), (_, _, other) = common.sale(1000, long=False, reported=False, **{"1e": "0"}), common.sale(500, long=False, reported=False, **{"1e": "0"})
    given = common.facts(common.w2("90000", "12000"), common.w2("80000", "9000", "spouse"), (kind, "spouse", other), (kind, "taxpayer", boxes),
                         status=common.JOINT, sales_adjustments=False, sold_employer_stock=True)
    for d in ("d2", "d3"):
        given.answers |= {f"{d}.share_source": "rsu", f"{d}.adjusted_cost": D(20000), f"{d}.taxed_as_pay": D(20000)}
    return given


def test_on_a_joint_return_each_sale_is_under_a_name():
    page = cost_page(packet(of_both()))
    order = [page.details.get(i) or text.split(". ")[0] for i, text in enumerate(page.text)][1:]
    assert order == ["taxpayer.full", "1", "spouse.full", "2"]
    assert "row 2" in page.text[2] and "row 1" in page.text[4]  # where each stands on the one Form 8949 of both


def test_a_smaller_wash_sale_is_explained():
    """10 shares sold for 19,600. By the broker's 20,000 the loss is 400, by the right 20,100 it is 500; one share was replaced: 50."""
    from test_packet import packet as made

    said = "\n".join(cost_page(made("lots_and_a_smaller_wash_sale")).text)
    assert ("Wash sale: Form 1099-B shows $400.00 in box 1g. With my cost the loss is $500.00. The "
            "number of these shares that were replaced within 30 days before or after the sale is 1, so $50.00 of the loss is not allowed.") in said
    assert "Amount paid and amount taxed as pay, together: $20,100.00" in said  # no paper says what was paid


def test_shares_that_were_gone_are_named_beside_a_smaller_wash_sale(tmp_path):
    """The broker counts 40 shares that came on June 2 and were sold before the 100 of June 10."""
    given = packet(settled("cs56", tmp_path)[0])
    assert ("Wash sale: Form 1099-B shows $400.00 in box 1g. With my cost the loss is $1,000.00. None of these shares were replaced within 30 "
            "days before or after the sale, not counting shares that came in that time and were sold before these or with them, so no loss is "
            "disallowed.") in "\n".join(cost_page(given).text)


def test_the_page_names_bought_shares_apart(tmp_path):
    text = "\n".join(cost_page(packet(settled("cs54", tmp_path)[0])).text)
    assert "except those marked as bought with my own money" in text


def test_no_page_where_the_brokers_cost_stands():
    given = packet(common.facts(common.w2("90000", "12000"), common.sale(3000, reported=False), sales_adjustments=False, sold_employer_stock=False))
    assert given.sheet("f8949") and given.statements == []


# ── the return was sent with the broker's cost ───────────────────────────────
def amended(id_, root, paid):
    result, _, ws = stock_cases.settle(stock_cases.load(id_), root)
    today = date(2026, 11, 16)
    given = checkup_facts(ws, today=today)
    paper = filed(with_the_cost_on_the_paper(given.facts))
    history = FilingHistory(filed_on=date(2026, 4, 10), irs_changed=False, amended_before=False, extended=False, abroad=False, disaster=False,
                            payments=[TaxPayment(kind="with_return", paid_on=date(2026, 4, 10), amount=paid)])
    found = checkup(paper, given, history=history, today=today)
    draft = amendment_draft(found, paper, history)
    made = build_packet("amend", given.facts, found.computed, paper=PaperAnswers(), amendment=draft, filed=paper)
    return made, steps(made, today=today, history=history, facts=given)


def test_the_paper_of_cs01_after_it_was_sent_with_cost_0(tmp_path):
    given, done = amended("cs01", tmp_path, 304)
    assert [sheet.key for sheet in given.sheets] == ["f1040x", "f1040", "sched_d", "f8949"]
    # Part II has the reason by itself, so nobody is asked for one.
    assert "taxpayer.change_reason" not in {question.key for question in given.questions}
    part_2 = given.sheet("f1040x").cells["explanation"].value
    assert part_2.startswith("I sold shares that I received from my employer. The original return used the cost shown on Form 1099-B, $0. My "
                             "cost is $12,000, of which $12,000 was taxed as pay. The attached statement explains it sale by sale.")
    assert dollars(sales(given)[0]["My cost"]) == 12000
    assert given.sheet("f1040x").cells["22"].value == 2640
    assert done["attach_income_forms"].params["front"] == [{"form": "W-2", "copy": "B"}]  # the pay in the cost is on it


def test_the_paper_of_cs10(tmp_path):
    """Form 1040-NR: name, address and number, no column and no Part I, the reason, "Amended" on the return behind it, and Austin."""
    given, done = amended("cs10", tmp_path, 1876)
    front = given.sheet("f1040x")
    assert front.cells.keys() == {"explanation"}
    text = front.cells["explanation"].value
    assert "Form 1099-B, $0. My cost is $8,400, of which $8,400 was taxed as pay." in text and "2,520" in text
    assert given.sheet("f1040nr").cells["special_processing.other_text"].value == "Amended"
    assert [given.sheet("sched_nec").cells[f"16.row1.{c}"].value for c in "deg"] == [9360, 8400, 960]
    assert sales(given)[0]["Sales price"] == "$9,360.00; gain: $960.00"
    assert "Austin, TX 73301-0215" in " ".join(done["mail_to"].params["address"])
    assert done["stack"].params["statements"][-1] == "share_cost"
    assert done["attach_income_forms"].params["front"] == [{"form": "W-2", "copy": "B"}]
