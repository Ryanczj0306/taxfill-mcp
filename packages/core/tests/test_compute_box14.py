"""Boxes 14 and 19 of Form W-2: what counts as state income tax, what does not, and who has to say it. The rules are quoted in
compute/w2.py, every figure is worked by hand beside it. All data is invented."""
from decimal import Decimal as D

import pytest
import test_compute_abroad_2026 as abroad_2026
import test_compute_common as common
import test_compute_dual_status as split
import test_compute_nonresident as abroad
import test_compute_residents_2026 as residents_2026
from test_compute_nonresident import amounts, codes, w2

import hand_cases
from taxfill_core.compute.w2 import state_rows
from taxfill_core.compute_return import OutOfScope, compute_return

PLAN, FLAT, CARES = "voluntary_plan_not_deducted", "flat_local_tax_not_deducted", "wa_cares_not_deducted"
NEW_YORK = "new_york_insurance_not_deducted"


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def kinds(text, state="", **boxes):
    """{kind: amount} of a Form W-2 with this box 14."""
    out = {}
    for _, kind, amount in state_rows(w2(b14a=text, b15_state=state, **boxes)):
        out[kind] = out.get(kind, 0) + amount
    return {kind: str(amount) for kind, amount in out.items()}


def told(done):
    return [(n.code, n.params) for n in done.notes if n.code in (PLAN, FLAT, CARES, NEW_YORK)]


def stops(given):
    with pytest.raises(OutOfScope) as exc:
        compute_return(given)
    return [(p.code, p.params) for p in exc.value.problems]


# ── what a label stands for ──────────────────────────────────────────────────
@pytest.mark.parametrize("text,state,found", [
    # California: the state's fund counts, a voluntary plan in its place does not (Pub. 17 (2025) p. 97).
    ("CASDI 840.00", "CA", {"fund": "840.00"}), ("SDI 840.00", "CA", {"fund": "840.00"}), ("CA SDI 480", "", {"fund": "480"}),
    ("VPDI 780.00", "CA", {"voluntary_plan": "780.00"}), ("CAVPDI 780.00", "", {"voluntary_plan": "780.00"}),
    ("VDI 780.00", "CA", {"voluntary_plan": "780.00"}),
    # New Jersey, as its Division of Taxation prints it (M-6025). A private plan has its number on a line of its own.
    ("UI/WF/SWF - 184.02; DI - 184.00; FLI - 264.00", "NJ", {"fund": "632.02"}),
    ("UI/WF/SWF 184.02 DI 184.00 FLI 264.00", "NJ", {"fund": "632.02"}),  # the page keeps one line
    ("UI/WF/SWF 184.02; DI 184.00; DI P.P. # 1234567890; FLI 264.00", "NJ", {"fund": "448.02", "voluntary_plan": "184.00"}),
    ("DI 184.00; FLI 264.00; FLI P.P. # 1234567890", "NJ", {"fund": "184.00", "voluntary_plan": "264.00"}),
    ("DI P.P. #; DI 184.00", "", {"voluntary_plan": "184.00"}),
    ("NYSDI 31.20; NJ SDI 184.00; NJ DI P.P. NO. 12-345", "NY", {"new_york_insurance": "31.20", "voluntary_plan": "184.00"}),
    ("NJ SUI 165.62; NJ SDI 184.00; NJ FLI 264.00", "", {"fund": "613.62"}),
    ("184.02 - UI/WF/SWF; 264.00 - FLI", "NJ", {"fund": "448.02"}),  # the amount first, as in the state's sample
    # Lives in one state, works in New Jersey: the rows beside UI/WF/SWF are New Jersey's.
    ("UI/WF/SWF 184.02; DI 184.00; FLI 264.00", "PA", {"fund": "632.02"}),
    ("UI/WF/SWF 184.02; DI 184.00; DI P.P. #; FLI 264.00", "PA", {"fund": "448.02", "voluntary_plan": "184.00"}),
    # New York: "state income taxes" with the state's own insurer, "not 'taxes'" with any other (Rev. Rul. 81-192). The form
    # names neither, the person can.
    ("NYS PFL 354.53; NYSDI 31.20", "NY", {"new_york_insurance": "385.73"}),
    ("NY-PFL $354.53; DBL 31.20", "NY", {"new_york_insurance": "385.73"}), ("FLI 354.53", "NY", {"new_york_insurance": "354.53"}),
    ("NYSDI 31.20; NYPFL 354.53; NYSIF", "NY", {"fund": "385.73"}), ("nysif DBL 31.20", "NY", {"fund": "31.20"}),
    ("UI/WF/SWF 184.02; DI 184.00; NYSDI 31.20", "NY", {"fund": "368.02", "new_york_insurance": "31.20"}),  # works in both
    ("RI TDI 1,000.00", "", {"fund": "1000.00"}), ("TDI 1,000.00", "RI", {"fund": "1000.00"}),
    # "The State of Hawaii does not assess a disability tax (SDI)": the employer buys the insurance.
    ("TDI 300.00", "HI", {"voluntary_plan": "300.00"}), ("HI TDI 300.00", "", {"voluntary_plan": "300.00"}),
    ("MAPFML 207.00", "MA", {"fund": "207.00"}), ("MA PFL 40; MA PML 167", "", {"fund": "207"}), ("CTPL 300.00", "CT", {"fund": "300.00"}),
    ("FAMLI 315.00", "CO", {"fund": "315.00"}), ("DE PFML 200.00", "", {"fund": "200.00"}), ("MEPFML 250.00", "ME", {"fund": "250.00"}),
    ("DE PL 200.00", "PA", {"fund": "200.00"}), ("DEPL 200.00", "DE", {"fund": "200.00"}),
    ("PFML 220.00", "MN", {"fund": "220.00"}), ("ORPFML 420.00; OR-STT 70.00", "OR", {"fund": "490.00"}),
    ("WA PFML 559.00; WA CARES FUND 493.00", "", {"fund": "559.00", "wa_cares": "493.00"}),
    ("PFML 60.00", "NH", {"voluntary_plan": "60.00"}), ("NH FLI 60.00", "", {"voluntary_plan": "60.00"}),
    ("AK SUI 258.50", "AK", {"fund": "258.50"}), ("PA SUI 52.50; LST 52.00", "PA", {"fund": "52.50", "flat_local_tax": "52.00"}),
    ("PA UC 52.50; PALST 52.00", "", {"fund": "52.50", "flat_local_tax": "52.00"}),
    ("DENVER OPT 69.00", "CO", {"flat_local_tax": "69.00"}), ("OPT 69.00", "CO", {"flat_local_tax": "69.00"}),
    ("CSF 156.00", "WV", {"flat_local_tax": "156.00"}),
    # Only the state tells these apart.
    ("DI 184.00", "", {"unclear": "184.00"}), ("PFML 200.00", "TX", {"unclear": "200.00"}), ("SUI 90.00", "NV", {"unclear": "90.00"}),
    ("FAMLI 240.00", "TX", {"unclear": "240.00"}), ("STT 70.00", "WA", {"unclear": "70.00"}), ("FLI 60.00", "", {"unclear": "60.00"}),
    ("RSU 10,000.00; S125: 1,200.00", "CA", {}),
])
def test_what_a_label_stands_for(text, state, found):
    assert kinds(text, state) == found


@pytest.mark.parametrize("text,state", [
    ("OPT 5,000.00", "TX"), ("CSF 50.00", "NJ"), ("NJ LTD 90.00", "NJ"), ("FERS 700", ""), ("DI P.P. # 1234567890 FLI 545.82", "NJ"),
    # Stock options and life insurance: no tax, whatever is left when the blanks are taken out.
    ("STOCK OPT 12,345.00", "CO"), ("OPT LIFE 120.00", "PA"), ("DEP L 24.00", "DE"), ("DEPL 24.00", "TX"),
    ("NY SUI 40.00", "NY"), ("MEDI 500.00", "ME")])  # no fund of that state takes this from the pay
def test_a_label_nobody_here_knows_still_stops(text, state):
    assert codes(abroad.facts("Brazil", w2(b1="40000", b2="4500", b14a=text, b15_state=state))) == {"box_14_not_covered"}


@pytest.mark.parametrize("town,state,counts", [
    ("NYC", "NY", True), ("EXAMPLE TWP", "PA", True), ("LOUISVILLE OCC", "KY", True), ("", "", True),
    ("LST", "PA", False), ("HARRISBURG LST", "PA", False), ("CHARLESTON CSF", "WV", False),
    # No town of these two states has an income tax. Denver takes $5.75 a month, Morgantown $3 a week.
    ("DENVER", "CO", False), ("MORGANTOWN", "WV", False),
])
def test_box_19_by_the_name_in_box_20(town, state, counts):
    assert kinds("", state, b17="1000", b19="69", b20=town) == (
        {"fund": "1069"} if counts else {"fund": "1000", "flat_local_tax": "69"})


@pytest.mark.parametrize("name,kind", [
    ("CASDI", "fund"), ("SDI", "fund"), ("CA SDI", "fund"), ("VPDI", "voluntary_plan"), ("CA VPDI", "voluntary_plan"),
    ("VPDI CA", "voluntary_plan"), ("", "unclear")])
def test_california_shows_its_insurance_in_box_19(name, kind):
    # For 2025: "Box 19 (local income tax): The abbreviation CASDI or SDI withheld ... If Box 19 has local taxes, use Box
    # 14-Other" (EDD, DE 44 (1-25), p. 70).
    rest = {"fund": "1480"} if kind == "fund" else {"fund": "1000", kind: "480"}
    assert kinds("", "CA", b17="1000", b19="480", b20=name) == rest


def test_new_jerseys_other_layouts():
    # M-6025: the rows can stand in boxes 19 and 20. In another layout those boxes have the number of a private plan and its name:
    # no amount, and the row DI of box 14 goes to that plan.
    rows = "UI/WF/SWF 184.02; DI 380.42; FLI 545.82"
    number = dict(b17="1000", b19="1234567890", b20="DI P.P. #")
    assert kinds(rows, "NJ", **number) == {"fund": "1729.84", "voluntary_plan": "380.42"}
    assert kinds("", "NJ", b17="1000", b19="184.02", b20="UI/WF/SWF") == {"fund": "1184.02"}
    # The same row in both places is one.
    assert kinds(rows, "NJ", b17="1000", b19="184.02", b20="UI/WF/SWF") == {"fund": "2110.26"}
    assert kinds("CASDI 480.00", "CA", b17="1000", b19="480", b20="SDI") == {"fund": "1480.00"}
    # A town's tax of the same amount is a tax of its own.
    assert kinds("DI 184.00", "NJ", b17="1000", b19="184", b20="NEWARK") == {"fund": "1368.00"}


# ── on the returns ───────────────────────────────────────────────────────────
def test_a_voluntary_plan_on_form_1040_nr():
    # Schedule A line 1a is box 17 alone: 1,000. 40,000 - 1,000 = 39,000; row 39,000-39,050 at 39,025: 1,192.50 + 12% x 27,100
    # = 4,444.50 -> 4,445. With the 480 of the plan it was 1,480.
    done = compute_return(abroad.facts("Brazil", w2(b1="40000", b2="4500", b14a="VPDI 480.00", b15_state="CA", b17="1000")))
    assert amounts(done, "sched_a_nr") == {"1a": 1000, "1b": 1000, "8": 1000} and amounts(done)["16"] == 4445
    assert told(done) == [(PLAN, {"document_id": "w", "box": "14a", "amount": 480})]
    # The state's own fund is on that line like box 17.
    done = compute_return(abroad.facts("Brazil", w2(b1="40000", b2="4500", b14a="CASDI 480.00", b17="1000")))
    assert amounts(done, "sched_a_nr")["1a"] == 1480 and told(done) == []
    # Nothing else to deduct: no schedule, and still a word about it.
    done = compute_return(abroad.facts("Brazil", w2(b1="40000", b2="4500", b14a="VPDI 480.00")))
    assert "sched_a_nr" not in done.forms and [code for code, _ in told(done)] == [PLAN]


def test_new_yorks_insurance():
    # 1,000 + 500 = 1,500; with 385.73 it is 1,885.73 -> 1,886. One note, not one for each row.
    paid = dict(b1="40000", b2="4500", b14a="NYSDI 31.20; NYPFL 354.53", b15_state="NY", b17="1000", b19="500", b20="NYC")
    done = compute_return(abroad.facts("Brazil", w2(**paid)))
    assert amounts(done, "sched_a_nr")["1a"] == 1500
    assert told(done) == [(NEW_YORK, {"document_id": "w", "box": "14a", "amount": 386})]
    done = compute_return(abroad.facts("Brazil", w2(**paid | {"b14a": paid["b14a"] + "; NYSIF"})))
    assert amounts(done, "sched_a_nr")["1a"] == 1886 and told(done) == []
    # In box 19, the word still goes into box 14.
    beside = dict(b1="40000", b2="4500", b15_state="NY", b17="1000", b19="31.20", b20="NYSDI")
    assert told(compute_return(abroad.facts("Brazil", w2(**beside)))) == [(NEW_YORK, {"document_id": "w", "box": "19", "amount": 31})]
    assert amounts(compute_return(abroad.facts("Brazil", w2(**beside, b14a="; NYSIF"))), "sched_a_nr")["1a"] == 1031


def test_the_name_beside_box_19_in_california():
    paid = dict(b1="40000", b2="4500", b15_state="CA", b17="1000", b19="480.00")
    done = compute_return(abroad.facts("Brazil", w2(**paid, b20="VPDI")))
    assert amounts(done, "sched_a_nr")["1a"] == 1000 and told(done) == [(PLAN, {"document_id": "w", "box": "19", "amount": 480})]
    done = compute_return(abroad.facts("Brazil", w2(**paid, b20="CASDI")))
    assert amounts(done, "sched_a_nr")["1a"] == 1480 and told(done) == []
    # Without the name it can be either. Nobody is asked where the standard deduction is the larger one.
    assert stops(abroad.facts("Brazil", w2(**paid))) == [("document_box_missing", {"document_id": "w", "box": "20"})]
    done = compute_return(common.facts(common.w2("70000", "9000", b15_state="CA", b17="3600", b19="840.00")))
    assert amounts(done, "f1040")["12e"] == 15750


def test_a_student_from_india_with_the_standard_deduction_needs_no_word():
    paid = w2(b1="40000", b2="4500", b14a="VPDI 480.00; SDI 10.00", b17="1000", b15_state="CA")
    done = compute_return(abroad.facts("India", paid, treaty_standard_deduction="claim", blind=False, claimed_as_dependent=False))
    assert amounts(done)["12"] == 15750 and told(done) == []


def test_a_flat_tax_in_box_14_and_in_box_19():
    # Pennsylvania: 1,228 + 400 of earned income tax + 28 to the unemployment fund = 1,656, without the 52 of LST.
    done = compute_return(abroad.facts("Brazil", w2(
        b1="40000", b2="4500", b14a="SUI 28.00; LST 52.00", b15_state="PA", b17="1228", b19="400", b20="EXAMPLE TWP")))
    assert amounts(done, "sched_a_nr")["1a"] == 1656
    assert told(done) == [(FLAT, {"document_id": "w", "box": "14a", "amount": 52})]
    # Denver: 1,500 + 180 of FAMLI, without 12 x 5.75.
    done = compute_return(abroad.facts("Brazil", w2(
        b1="40000", b2="4500", b14a="FAMLI 180.00", b15_state="CO", b17="1500", b19="69.00", b20="DENVER")))
    assert amounts(done, "sched_a_nr")["1a"] == 1680
    assert told(done) == [(FLAT, {"document_id": "w", "box": "19", "amount": 69})]


def test_the_share_of_a_treaty_is_taken_from_what_counts():
    # 5,000 of 30,000 is exempt: 150 of the 900 in box 17 stay out, and all of the 360 for the plan.
    done = compute_return(abroad.facts("China", w2(b1="30000", b2="2000", b14a="VPDI 360.00", b16="30000", b17="900"), **abroad.CHINA))
    assert amounts(done, "sched_a_nr")["1a"] == 750 and [code for code, _ in told(done)] == [PLAN]


def test_the_two_parts_of_a_split_year():
    # 2,000 of state tax, 500 of it before June: 500 and 1,500, whatever went to the plan and to WA Cares.
    paid = w2(b1="60000", b2="6000", b14a="VPDI 720.00; WA CARES 100", b17="2000")
    done = compute_return(split.facts(paid, nonresident_period_state_tax=D(500)))
    assert (amounts(done, "sched_a")["5a"], amounts(done, "sched_a_nr")["1a"], amounts(done, "f1040")["12e"]) == (1500, 500, 2000)
    assert [code for code, _ in told(done)] == [PLAN, CARES]


OWNER = {"itemizable_items": "yes", "mortgage_fully_deductible": True, "itemized_amounts": {"mortgage_interest": D(14000)}}


def test_schedule_a_of_a_resident():
    # 3,600 + 840 for the state's plan of one employer; the 780 for the other's own plan stay out. 4,440 + 14,000 = 18,440.
    done = compute_return(common.facts(
        common.w2("70000", "9000", b14a="CASDI 840.00", b17="3600"), common.w2("65000", "8700", b14a="VPDI 780.00"), **OWNER))
    assert amounts(done, "sched_a")["5a"] == 4440 and amounts(done, "f1040")["12e"] == 18440
    assert told(done) == [(PLAN, {"document_id": "d1", "box": "14a", "amount": 780})]


def test_a_plan_that_would_have_made_schedule_a_the_larger_one():
    # 1,700 + 14,000 = 15,700 is less than 15,750; with the 100 for the plan it was 15,800. That is worth a word.
    done = compute_return(common.facts(common.w2("70000", "9000", b14a="VPDI 100.00", b17="1700"), **OWNER))
    assert "sched_a" not in done.forms and amounts(done, "f1040")["12e"] == 15750
    assert [code for code, _ in told(done)] == [PLAN]
    # Far from it, and nobody has to read about it.
    assert told(compute_return(common.facts(common.w2("70000", "9000", b14a="VPDI 100.00", b17="1600"), **OWNER))) == []
    assert told(compute_return(common.facts(common.w2("70000", "9000", b14a="VPDI 840.00", b17="3600")))) == []


# ── 2026, where gifts of money count without Schedule A ──────────────────────
def test_a_nonresident_in_2026():
    # Schedule A line 1a is box 17 alone, as in 2025.
    paid = dict(b1="40000", b2="4500", b14a="NYSDI 31.20; NYPFL 354.53", b15_state="NY")
    done = abroad_2026.computed(abroad_2026.facts("Brazil", w2(**paid, b17="1000")))
    assert amounts(done, "sched_a_nr")["1a"] == 1000
    assert told(done) == [(NEW_YORK, {"document_id": "w", "box": "14a", "amount": 386})]
    # Nothing else to deduct: no schedule, and still a word about it.
    done = abroad_2026.computed(abroad_2026.facts("Brazil", w2(**paid)))
    assert "sched_a_nr" not in done.forms and [code for code, _ in told(done)] == [NEW_YORK]


@pytest.mark.parametrize("plan,said", [("210.00", [PLAN]), ("200.00", [])])
def test_a_nonresidents_gifts_and_a_plan_in_2026(plan, said):
    # Schedule A: 500 - 0.5% x 40,000 = 300. Line 12b: 500, the larger one, but not beside 300 + 210.
    given = abroad_2026.facts("Brazil", w2(b1="40000", b2="4500", b14a=f"VPDI {plan}"), **abroad_2026.gave("500"))
    done = abroad_2026.computed(given)
    assert "sched_a_nr" not in done.forms and amounts(done)["12b"] == 500
    assert [code for code, _ in told(done)] == said


@pytest.mark.parametrize("plan,said", [("560.00", [PLAN]), ("550.00", [])])
def test_a_residents_gifts_and_a_plan_in_2026(plan, said):
    # Schedule A: 2,000 + 14,000 + 1,000 - 0.5% x 90,000 = 16,550. Without it 16,100 + 1,000 = 17,100, and 550 more is no more.
    done = residents_2026.computed(common.w2("90000", "12000", b14a=f"VPDI {plan}", b17="2000"),
                                   **residents_2026.paid(mortgage_interest=14000, charity=1000), **residents_2026.HOUSE)
    assert "sched_a" not in done.forms and amounts(done, "f1040")["14"] == 17100
    assert [code for code, _ in told(done)] == said


# ── the state decides ────────────────────────────────────────────────────────
def test_the_state_is_asked_where_the_label_needs_it():
    paid = dict(b1="40000", b2="4500", b14a="DI 184.00", b17="1000")
    missing = [("document_box_missing", {"document_id": "w", "box": "15_state"})]
    assert stops(abroad.facts("Brazil", w2(**paid))) == missing
    assert stops(split.facts(w2(**paid), nonresident_period_state_tax=D(0), nonresident_period_wages=D(0),
                             nonresident_period_withholding=D(0))) == missing
    # A state without such a program: the row belongs to another line of the form, and only its owner can say which.
    assert stops(abroad.facts("Brazil", w2(**paid, b15_state="TX"))) == [("box_14_not_covered", {"document_id": "w", "box": "14a"})]
    done = compute_return(abroad.facts("Brazil", w2(**paid, b15_state="NJ")))
    assert amounts(done, "sched_a_nr")["1a"] == 1184


def test_the_state_is_not_asked_where_nothing_hangs_on_it():
    # The standard deduction, with or without the 184.
    given = common.facts(common.w2("70000", "9000", b14a="DI 184.00", b17="3600"))
    assert amounts(compute_return(given), "f1040")["12e"] == 15750
    given = common.facts(common.w2("70000", "9000", b14a="DI 184.00", b17="3600"), **OWNER)
    assert stops(given) == [("document_box_missing", {"document_id": "d0", "box": "15_state"})]
