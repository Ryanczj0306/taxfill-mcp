"""The last days of a filed return, worked by hand from the law before the program was run (2026-12-24).

IRC 6072(a) and (c), 6511(a) and (b)(2), 6513(a) and (b), 7503, 7508A(a) and (f); 26 CFR 1.6072-1(c), 1.6081-4, 1.6081-5(a)(5)
and 301.7508A-1; Rev. Rul. 2003-41; Notices 2020-23, 2021-21, 2023-21 and 2025-53; Pub. 519 (2025) pp. 48-51; Pub. 54 (12-2025)
p. 6; IRM 20.2.5.5, 25.6.1.5 and 25.6.1.8.5. All people are invented.

The return for 2025 was due on Wednesday, April 15, 2026, with Form 4868 on October 15. For somebody abroad, and for a nonresident
without wages under withholding, June 15 stands in place of April 15; the six months of that nonresident end on December 15.
Three years later: April 15, 2029 is a Sunday and April 16 Emancipation Day, so April 17; June 15, 2029 a Friday; October 15 a
Monday; December 15 a Saturday, so December 17.

Somebody abroad could get still more time: to December 15, 2026 by letter after Form 4868, or to the day on an approved Form 2350
(Pub. 54 (12-2025), p. 6), at the most March 31, 2027 (Form 2350 (2025), p. 3)."""
import itertools
from datetime import date

import pytest
import test_compute_nonresident as nonresident
from test_checkup import (  # noqa: F401  the law files are read once
    PLAIN,
    TODAY,
    _read_the_law_once,
    as_computed,
    facts,
    filed,
    notes,
    run,
    unable,
    w2,
)

from taxfill_core.checkup import CheckupFacts, FicaCheck, FilingHistory, TaxPayment, _Calendar, _Filed, due_days
from taxfill_core.compute_return import FactDocument, Residency
from taxfill_core.filed_return import FiledReturnError, History, read_history

BY_DAYS, GREEN_CARD = {"is_lawful_permanent_resident": False}, {"is_lawful_permanent_resident": True}
CITIZEN = Residency(status="resident", citizen=True)
IMMIGRANT = Residency(status="resident", result=GREEN_CARD)
RESIDENT = Residency(status="resident", result=BY_DAYS)         # by the days here, on H-1B for example
SPLIT = Residency(status="dual_status", result=BY_DAYS)         # came during the year, a resident at its end
AWAY = Residency(status="nonresident", result=BY_DAYS)
OPEN = None                                                     # nobody has settled the residency
NO = dict(extended=False, abroad=False, disaster=False)         # every question about more time answered with no


def on(day):
    return date.fromisoformat(day) if day else None


def checked(who, sent, form="1040", wages=True, today=TODAY, status="single", spouse=None, spouse_us_person=None, lines=None, **history):
    """A return for 2025 that nobody worked again, so that every day for a claim is named."""
    money = {"l24": 30, **({"l1a": 100} if wages else {"l1a": 0, "l25a": 0}), **(lines or {})}
    given = CheckupFacts(year=2025, residency=who, spouse=spouse, spouse_us_person=spouse_us_person)
    history = FilingHistory(filed_on=on(sent), **{k: on(v) if k == "disaster_until" else v for k, v in history.items()})
    return run(filed(status=status, form=form, **money), given, history, today)


def dates(result):
    """Each day with how it stands today and what would make it later."""
    return {d.code: (d.date.isoformat(), "over" if d.passed else "over for some" if d.unsure else "open",
                     {x.why: x.until and x.until.isoformat() for x in d.later}) for d in result.deadlines}


def shown(result, *codes):
    found = dates(result)
    return [found[code] if code in found else None for code in codes]


# ── one table for the return of 2025 ─────────────────────────────────────────
IN, LATE = "in time", "late"
TABLE = [
    # In the United States, or a nonresident with wages: April 15. An early return counts as sent on April 15.
    *[(who, form, wages, False, *row) for who, form, wages in (
        (CITIZEN, "1040", True), (RESIDENT, "1040", True), (RESIDENT, "1040", False), (SPLIT, "1040", True),
        (AWAY, "1040-NR", True), (AWAY, "1040", True),
        # A resident who sent Form 1040-NR: the day follows the person, not the form.
        (RESIDENT, "1040-NR", False), (RESIDENT, "1040-NR", True), (SPLIT, "1040-NR", False),
    ) for row in (
        (False, "2026-03-10", IN, "2026-04-15", "2029-04-17", None),
        (False, "2026-04-15", IN, "2026-04-15", "2029-04-17", None),
        # Late, so three years from the day it was sent (May 20, 2029 is a Sunday), and tax withheld is as if paid on April 15.
        (False, "2026-05-20", LATE, "2026-04-15", "2029-05-21", "2029-04-15"),
        (False, "2026-10-15", LATE, "2026-04-15", "2029-10-15", "2029-04-15"),
        # With Form 4868 the look-back is six months longer as well.
        (True, "2026-05-20", IN, "2026-10-15", "2029-05-21", None),
        (True, "2026-10-15", IN, "2026-10-15", "2029-10-15", None),
        (True, "2026-11-20", LATE, "2026-10-15", "2029-11-20", "2029-10-15"),
    )],
    # A citizen or a green card holder who lived and worked abroad: June 15, and October 15 with Form 4868. The two months are
    # an extension, so an early return still counts as sent on April 15, and the look-back is two months longer. Late means here:
    # late but for a letter or Form 2350.
    *[(who, "1040", wages, True, *row) for who, wages in ((CITIZEN, True), (IMMIGRANT, True), (CITIZEN, False)) for row in (
        (False, "2026-03-10", IN, "2026-06-15", "2029-04-17", None),
        (False, "2026-05-20", IN, "2026-06-15", "2029-05-21", None),
        (False, "2026-06-15", IN, "2026-06-15", "2029-06-15", None),
        (False, "2026-08-03", LATE, "2026-06-15", "2029-08-03", "2029-06-15"),
        (True, "2026-10-15", IN, "2026-10-15", "2029-10-15", None),
        (True, "2026-11-20", LATE, "2026-10-15", "2029-11-20", "2029-10-15"),
    )],
    # The same people on Form 1040-NR, which was not theirs.
    (CITIZEN, "1040-NR", True, True, False, "2026-05-20", IN, "2026-06-15", "2029-05-21", None),
    (IMMIGRANT, "1040-NR", False, True, False, "2026-08-03", LATE, "2026-06-15", "2029-08-03", "2029-06-15"),
    # A nonresident without wages under withholding: June 15, December 15 with Form 4868. For this person June 15 is the day
    # that the law names, so an early return counts as sent then, and tax withheld as paid then. The two months are not theirs.
    *[(AWAY, "1040-NR", False, abroad, *row) for abroad in (False, True) for row in (
        (False, "2026-03-10", IN, "2026-06-15", "2029-06-15", None),
        (False, "2026-06-15", IN, "2026-06-15", "2029-06-15", None),
        (False, "2026-07-20", LATE, "2026-06-15", "2029-07-20", "2029-06-15"),
        (True, "2026-07-20", IN, "2026-12-15", "2029-07-20", None),
        (True, "2026-12-15", IN, "2026-12-15", "2029-12-17", None),
        (True, "2026-12-20", LATE, "2026-12-15", "2029-12-20", "2029-12-15"),
    )],
    # With wages the two months do nothing either.
    (AWAY, "1040-NR", True, True, False, "2026-05-20", LATE, "2026-04-15", "2029-05-21", "2029-04-15"),
]


@pytest.mark.parametrize("who, form, wages, abroad, extended, sent, verdict, last, claim, withheld", TABLE)
def test_the_days_of_a_return_for_2025(who, form, wages, abroad, extended, sent, verdict, last, claim, withheld):
    result = checked(who, sent, form, wages, abroad=abroad, extended=extended, disaster=False)
    found = dates(result)
    code = "filed_on_time" if verdict == IN else "extended_due" if extended else "return_due"
    # The IRS can have given somebody abroad more time than these.
    more = abroad and who is not AWAY and verdict == LATE
    assert found[code] == ((last, "over for some", {**({"abroad_letter": "2026-12-15"} if extended else {}), "form_2350": None})
                           if more else (last, "over", {}))
    if verdict == IN:
        assert not found.keys() & {"return_due", "extended_due"}
    else:
        assert "filed_on_time" not in found
    assert found["refund_claim"] == (claim, "open", {})
    # The three years from the last day itself end on a weekend in April and in December: that day, and the next working day.
    later = {"2029-04-15": {"weekend": "2029-04-17"}, "2029-12-15": {"weekend": "2029-12-17"}}.get(withheld, {})
    if more:    # in time with it, so the tax withheld would be in reach as long as the claim itself
        later = {**({"abroad_letter": claim} if extended else {}), "form_2350": None}
    assert found.get("refund_claim_prepaid") == (withheld and (withheld, "open", later))


def test_each_day_is_worked_out_for_every_reading_that_is_left():
    """Residency, Form 4868, the two months, a disaster and the wrong form, each known or open: the day shown is the earliest of
    all readings, it is called over only when it is over in each of them, and every later one is named."""
    def by_hand(sent, june, extended, abroad, disaster, letter=False):
        """The last day in time, the last for a claim, and the last for tax withheld on a Form 1042-S."""
        first = "2026-06-15" if june or abroad else "2026-04-15"
        last = max(first, disaster or "", ("2026-12-15" if june or letter else "2026-10-15") if extended else "")
        claim = max(sent, "2026-06-15" if june else "2026-04-15").replace("2026", "2029")
        rolled = {"2029-04-15": "2029-04-17", "2029-05-20": "2029-05-21", "2029-10-20": "2029-10-22"}.get(claim, claim)
        return last, rolled, rolled if sent <= last else min(rolled, last.replace("2026", "2029"))

    yes_no, notice = (None, False, True), "2026-11-02"
    for who, form in ((OPEN, "1040-NR"), (OPEN, "1040"), (AWAY, "1040"), (AWAY, "1040-NR"), (CITIZEN, "1040"), (CITIZEN, "1040-NR")):
        june = (False, True) if who is OPEN or (who is AWAY and form == "1040") else (True,) if who is AWAY else (False,)
        for sent, extended, abroad, disaster in itertools.product(
                ("2026-03-10", "2026-05-20", "2026-08-03", "2026-10-20"), yes_no, yes_no, (False, True)):
            result = checked(who, sent, form, False, extended=extended, abroad=abroad, disaster=disaster,
                             disaster_until=notice if disaster else None)
            # A nonresident has no two months, and a "yes" of somebody whose residency is open may be that of one.
            two_months = (False,) if who is AWAY or abroad is False else (True,) if abroad and who is CITIZEN else (False, True)
            left = [by_hand(sent, j, e, a and not j, notice if disaster else None)
                    for j in june for e in ((extended,) if extended is not None else (False, True)) for a in two_months]
            # Abroad, with Form 4868 and a letter; and with Form 2350, which gives enough for each of these days of sending.
            lived_abroad = True in two_months
            if lived_abroad and extended is not False and sent > "2026-10-15":
                left.append(by_hand(sent, False, True, True, notice if disaster else None, letter=True))
            form_2350 = lived_abroad and sent > ("2026-10-15" if extended else "2026-06-15")
            found, case = dates(result), (form, sent, extended, abroad, disaster)
            in_time = [sent <= last for last, _, _ in left]
            assert ("filed_on_time" in found) is all(in_time), case
            if not all(in_time):
                day, state, later = found["extended_due" if extended else "return_due"]
                assert day == min(last for last, _, _ in left), case
                assert state == ("over for some" if any(in_time) or form_2350 else "over"), case
                assert ("form_2350" in later) is form_2350, case
                if state != "over":
                    assert max([day, *filter(None, later.values())]) == max(last for last, _, _ in left), case
            day, state, later = found["refund_claim"]
            assert (day, max([day, *later.values()])) == (min(c for _, c, _ in left), max(c for _, c, _ in left)), case
            day = found.get("refund_claim_prepaid", found["refund_claim"])[0]
            assert day == min(w for _, _, w in left), case
            # The day of a return that was in time is certain, and the page has no other sentence for it.
            assert found.get("filed_on_time", ("", "over", {}))[1:] == ("over", {}), case
            # What moves a day stands in the order of the days, and what has no day of its own at the end.
            for d in result.deadlines:
                until = [x.until or date.max for x in d.later if x.why != "together"]
                assert until == sorted(until), case


# ── the people, one by one ───────────────────────────────────────────────────
HAWAII, JULY_8 = "2026-07-08", dict(extended=False, abroad=False, disaster=True, disaster_until="2026-07-08")     # HI-2026-01
LOOK_BACK = {"weekend": "2029-04-17"}


@pytest.mark.parametrize("who, sent, more, expected", [
    # The day after. April 16, 2029 is Emancipation Day; June 16, 2029 a Saturday.
    (RESIDENT, "2026-04-16", NO, {"return_due": ("2026-04-15", "over", {}), "refund_claim": ("2029-04-17", "open", {}),
                                  "refund_claim_prepaid": ("2029-04-15", "open", LOOK_BACK)}),
    (RESIDENT, "2026-06-16", NO, {"return_due": ("2026-04-15", "over", {}), "refund_claim": ("2029-06-18", "open", {})}),
    (RESIDENT, "2026-10-16", {**NO, "extended": True}, {
        "extended_due": ("2026-10-15", "over", {}), "refund_claim": ("2029-10-16", "open", {}),
        "refund_claim_prepaid": ("2029-10-15", "open", {})}),
    # Nobody answered anything.
    (RESIDENT, "2026-05-20", {}, {
        "return_due": ("2026-04-15", "over for some", {"abroad": "2026-06-15", "extension": "2026-10-15", "disaster": None}),
        "refund_claim_prepaid": ("2029-04-15", "open", {**LOOK_BACK, "abroad": "2029-05-21", "extension": "2029-05-21", "disaster": None})}),
    (RESIDENT, "2026-12-15", {}, {"return_due": ("2026-04-15", "over for some", {
        "abroad": "2026-06-15", "extension": "2026-10-15", "abroad_letter": "2026-12-15", "form_2350": None, "disaster": None})}),
    # A green card holder abroad with Form 4868, a day after it; on H-1B, gone before April 15, without it.
    (IMMIGRANT, "2026-10-16", {**NO, "extended": True, "abroad": True}, {
        "extended_due": ("2026-10-15", "over for some", {"abroad_letter": "2026-12-15", "form_2350": None}),
        "refund_claim_prepaid": ("2029-10-15", "open", {"abroad_letter": "2029-10-16", "form_2350": None})}),
    (RESIDENT, "2026-10-15", {**NO, "abroad": True}, {
        "return_due": ("2026-04-15", "over for some", {"abroad_left": "2026-06-15", "form_2350": None}),
        "refund_claim_prepaid": ("2029-04-15", "open", {**LOOK_BACK, "abroad_left": "2029-06-15", "form_2350": None})}),
    # A nonresident without wages, a day late; with backup withholding of 600, in time without and with Form 4868.
    (AWAY, "2026-06-16", {**NO, "form": "1040-NR", "wages": False}, {
        "return_due": ("2026-06-15", "over", {}), "refund_claim": ("2029-06-18", "open", {}),
        "refund_claim_prepaid": ("2029-06-15", "open", {})}),
    (AWAY, "2026-06-15", {**NO, "form": "1040-NR", "wages": False, "lines": {"l25b": 600}}, {
        "filed_on_time": ("2026-06-15", "over", {}), "refund_claim": ("2029-06-15", "open", {}),
        "refund_claim_1099": ("2029-04-15", "open", LOOK_BACK)}),
    (AWAY, "2026-12-15", {**NO, "extended": True, "form": "1040-NR", "wages": False, "lines": {"l25b": 600}}, {
        "filed_on_time": ("2026-12-15", "over", {}), "refund_claim": ("2029-12-17", "open", {}),
        "refund_claim_1099": ("2029-10-15", "open", {})}),
    # A couple that chose to be residents for the year (IRC 6013(g)): April, without wages too.
    (AWAY, "2026-05-20", {**NO, "wages": False, "status": "mfj", "spouse": "resident", "spouse_us_person": True, "joint_statement": True},
     {"return_due": ("2026-04-15", "over", {})}),
    # Hawaii. July 1 and July 8, 2029 are Sundays.
    (RESIDENT, "2026-07-01", JULY_8, {"filed_on_time": (HAWAII, "over", {}), "refund_claim": ("2029-07-02", "open", {})}),
    (RESIDENT, "2026-10-15", JULY_8, {"return_due": (HAWAII, "over", {}), "refund_claim": ("2029-10-15", "open", {}),
                                      "refund_claim_prepaid": ("2029-07-08", "open", {"weekend": "2029-07-09"})}),
    # A notice that ends before the day the person has anyway.
    (AWAY, "2026-06-10", {**JULY_8, "disaster_until": "2026-05-01", "form": "1040-NR", "wages": False},
     {"filed_on_time": ("2026-06-15", "over", {}), "refund_claim": ("2029-06-15", "open", {})}),
])
def test_people_worked_by_hand(who, sent, more, expected):
    found = dates(checked(who, sent, **more))
    assert {code: found.get(code) for code in expected} == expected
    assert found.keys() <= {*expected, "return_due", "extended_due", "refund_claim", "refund_claim_prepaid"}


def test_the_day_in_june_goes_with_the_person_and_not_with_the_form():
    # Lines 1a and 25a decide for a nonresident. While they are not known, the day is April 15 and can be June 15.
    unknown = checked(AWAY, "2026-05-20", "1040-NR", lines={"l1a": None, "l25a": None}, **NO)
    assert "due_date_depends_on_wages" in unable(unknown)
    assert dates(unknown)["return_due"] == ("2026-04-15", "over for some", {"wages": "2026-06-15"})
    assert dates(unknown)["refund_claim"] == ("2029-05-21", "open", {"wages": "2029-06-15"})
    # A resident has no use for that answer.
    known = checked(RESIDENT, "2026-05-20", "1040-NR", lines={"l1a": None, "l25a": None}, **NO)
    assert "due_date_depends_on_wages" not in unable(known) and dates(known)["return_due"] == ("2026-04-15", "over", {})


def test_a_filing_date_just_after_the_day_in_june():
    # Sent on June 15 and accepted on June 17: in time (Pub. 17 (2025) ch. 1). The date that was entered may be the second one.
    for who, form, wages, last in ((AWAY, "1040-NR", False, "2026-06-15"), (AWAY, "1040-NR", True, None),
                                   (AWAY, "1040", False, "2026-06-15"), (RESIDENT, "1040-NR", False, None)):
        result = checked(who, "2026-06-17", form, wages, **NO)
        assert [u.params for u in result.unable if u.code == "filed_just_after_due"] == (
            [{"filed_on": "2026-06-17", "due": last}] if last else []), (who, form, wages)


def test_somebody_whose_residency_is_not_settled():
    # Sent early. April 17, 2029 is safe; for a nonresident it would be June 15.
    early = dates(checked(OPEN, "2026-03-10", "1040-NR", False, lines={"l25b": 600}, **NO))
    assert early == {"filed_on_time": ("2026-04-15", "over", {}),
                     "refund_claim": ("2029-04-17", "open", {"nonresident": "2029-06-15"}),
                     "refund_claim_1099": ("2029-04-15", "open", {"weekend": "2029-04-17"})}
    # Abroad on April 15 with wages: in time until June 15 if the person was a resident.
    found = dates(checked(OPEN, "2026-05-20", extended=False, abroad=True, disaster=False))
    assert found["return_due"] == ("2026-04-15", "over for some", {"abroad_residency": "2026-06-15"})
    assert found["refund_claim_prepaid"] == (
        "2029-04-15", "open", {"abroad_residency": "2029-05-21", "weekend": "2029-04-17"})
    # In August it was late either way, and the tax withheld is in reach until June 15 only for a resident.
    # But a resident can have had Form 2350.
    found = dates(checked(OPEN, "2026-08-03", extended=False, abroad=True, disaster=False))
    assert found["return_due"] == ("2026-04-15", "over for some", {"abroad_residency": "2026-06-15", "form_2350": None})
    assert found["refund_claim_prepaid"][2] == {"abroad_residency": "2029-06-15", "weekend": "2029-04-17", "form_2350": None}


def test_an_extension_that_nobody_was_asked_about():
    result = checked(RESIDENT, "2026-10-15", abroad=False, disaster=False)
    assert "extension_unknown" in unable(result)
    assert dates(result)["return_due"] == ("2026-04-15", "over for some", {"extension": "2026-10-15"})
    assert dates(result)["refund_claim_prepaid"] == (
        "2029-04-15", "open", {"extension": "2029-10-15", "weekend": "2029-04-17"})
    # After October 15 it was late with Form 4868 too.
    result = checked(RESIDENT, "2026-11-20", abroad=False, disaster=False)
    assert dates(result)["return_due"] == ("2026-04-15", "over", {})
    assert dates(result)["refund_claim_prepaid"][2] == {"extension": "2029-10-15", "weekend": "2029-04-17"}


BANK = FactDocument(id="i", kind="1099-INT", payer="Example Bank", boxes={"1": "40000.00"})


def test_a_nonresident_without_wages_who_sent_form_1040():
    """Interest from a U.S. bank, 40,000. Form 1040: 40,000 - 15,750 = 24,250; row 24,250-24,300 at 24,275: 1,192.50 + 12% x
    12,350 = 2,674.50 -> 2,675, paid with the return. A nonresident owes nothing on it: IRC 871(i)(2)(A). The law gives the person
    June 15, and no text says whether that holds for a return on the wrong form."""
    given = nonresident.facts("Brazil", BANK, interest_from_bank_deposits=True)
    lines = {"l2b": 40000, "l9": 40000, "l11a": 40000, "l11b": 40000, "l12e": 15750, "l14": 15750, "l15": 24250, "l16": 2675,
             "l18": 2675, "l22": 2675, "l24": 2675, "l37": 2675}

    def after(today, sent="2026-03-10", **more):
        paid = [TaxPayment(kind="with_return", amount=2675, paid_on=on(sent))]
        return run(filed(**lines), given, FilingHistory(**{**PLAIN, **NO, **more}, filed_on=on(sent), payments=paid), on(today))

    first = after("2026-12-24")
    assert (first.totals.difference, first.totals.still_open, first.totals.direction) == (2675, 2675, "claim")
    assert dates(first) == {"filed_on_time": ("2026-04-15", "over", {}),
                            "refund_claim": ("2029-04-17", "open", {"other_form": "2029-06-15"})}
    # Between the two days it is not said that the time is over, and a claim is still prepared.
    for today, state, said in (("2029-04-17", "open", []), ("2029-04-18", "over for some", [("claim_may_be_late", {})]),
                               ("2029-06-15", "over for some", [("claim_may_be_late", {})]),
                               ("2029-06-16", "over", [("claim_time_passed", {})])):
        result = after(today)
        assert (dates(result)["refund_claim"][:2], notes(result)) == (("2029-04-17", state), said), today
        assert result.totals.direction == (None if state == "over" else "claim")
    # Sent on May 20: late or in time, nobody can say. In July it was late by both days.
    assert dates(after("2026-12-24", "2026-05-20"))["return_due"] == ("2026-04-15", "over for some", {"other_form": "2026-06-15"})
    assert dates(after("2026-12-24", "2026-07-20"))["return_due"] == ("2026-04-15", "over", {})
    # With Form 4868: October 15 or December 15.
    found = dates(after("2026-12-24", "2026-11-20", extended=True))
    assert found["extended_due"] == ("2026-10-15", "over for some", {"other_form": "2026-12-15"})


def test_tax_withheld_on_a_form_1099_of_a_nonresident_without_wages():
    """Backup withholding is under chapter 24, so it counts as paid on April 15 (IRC 6513(b)(1)), also where the return was due in
    June. The return left out line 25b: 24% of 2,500 = 600."""
    bank = FactDocument(id="i", kind="1099-INT", payer="Example Bank", boxes={"1": "2500.00", "4": "600.00"})
    dividends = nonresident.slip(b1="06", b2="1000", b3b="30.00", b7a="300")     # taxed 300, withheld 300

    def after(today, documents, sent="2026-03-10", form="1040-NR", lines=None, **more):
        given = nonresident.facts("Brazil", *documents, interest_from_bank_deposits=True)
        return run(filed(form=form, **(lines or {})), given,
                   FilingHistory(**{**PLAIN, **NO, **more}, filed_on=on(sent), refund_received=0), on(today))

    first = after("2026-12-24", [bank])
    assert (first.totals.difference, first.totals.direction) == (600, "claim")
    assert dates(first) == {"filed_on_time": ("2026-06-15", "over", {}), "refund_claim": ("2029-06-15", "open", {}),
                            "refund_claim_1099": ("2029-04-15", "open", {"weekend": "2029-04-17"})}
    # April 16 and 17: IRC 7503. From April 18 on the claim is in time and the 600 are out of its reach.
    for today, said in (("2029-04-15", []), ("2029-04-17", [("claim_may_be_late", {})]), ("2029-04-18", [("claim_time_passed", {})])):
        assert notes(after(today, [bank])) == said, today
    # With Form 1042-S beside it: those 300 count as paid on June 15, so up to 300 can still come back (IRC 6511(b)(2)(A)).
    both = {"l23a": 300, "l24": 300, "l25g": 300, "l33": 300}
    result = after("2029-05-02", [bank, dividends], lines=both)
    assert (result.totals.difference, notes(result)) == (600, [("claim_limited", {"limit": 300})])
    # With Form 4868 every payment is in reach for six months more.
    longer = after("2026-12-24", [bank], "2026-11-20", extended=True)
    assert dates(longer)["refund_claim_1099"] == ("2029-10-15", "open", {})
    # Nobody else has that day: April 15 is the day of all their tax, or nothing was withheld on a Form 1099.
    assert "refund_claim_1099" not in dates(checked(RESIDENT, "2026-03-10", "1040-NR", False, lines={"l25b": 600}, **NO))
    assert "refund_claim_1099" not in dates(checked(AWAY, "2026-03-10", "1040-NR", False, lines={"l25b": 0}, **NO))
    assert "refund_claim_1099" in dates(checked(AWAY, "2026-03-10", "1040-NR", False, lines={"l25b": 600}, **NO))


def test_the_two_months_of_a_couple():
    """Pub. 54 (12-2025) p. 6: "If you file a joint return, either you or your spouse can qualify for the automatic extension.
    If you and your spouse file separate returns, this automatic extension applies only to the spouse who qualifies for it"."""
    away = dict(sent="2026-05-20", extended=False, abroad=True, disaster=False)
    # Whoever of the two is entered first, and also on the return of a couple that chose to be treated as residents.
    for who, spouse in ((AWAY, dict(spouse="resident", spouse_us_person=True)), (CITIZEN, dict(spouse="nonresident"))):
        found = dates(checked(who, status="mfj", joint_statement=True, **spouse, **away))
        assert found["filed_on_time"] == ("2026-06-15", "over", {}) and "refund_claim_prepaid" not in found
    # On a separate return only the person's own status counts.
    assert dates(checked(AWAY, status="mfs", spouse="resident", spouse_us_person=True, **away))["return_due"][:2] == ("2026-04-15", "over")
    # Two nonresidents have no two months.
    assert dates(checked(AWAY, status="mfj", spouse="nonresident", **away))["return_due"] == ("2026-04-15", "over", {})


def test_two_months_that_do_not_count_are_named():
    sent = dict(sent="2026-05-20", extended=False, disaster=False)
    assert "abroad_not_counted" in unable(checked(AWAY, abroad=True, **sent))
    assert "abroad_not_counted" not in unable(checked(CITIZEN, abroad=True, **sent))
    assert "abroad_not_counted" not in unable(checked(AWAY, abroad=False, **sent))
    # With Form 4868, and on a return that was in time without them, they would have changed nothing.
    assert "abroad_not_counted" not in unable(checked(AWAY, abroad=True, **{**sent, "extended": True}))
    assert "abroad_not_counted" not in unable(checked(AWAY, abroad=True, **{**sent, "sent": "2026-04-10"}))
    # The question that nobody has answered.
    result = checked(CITIZEN, **sent)
    assert "abroad_unknown" in unable(result)
    assert dates(result)["return_due"] == ("2026-04-15", "over for some", {"abroad": "2026-06-15"})
    # It is no question for a nonresident, after June 15, with Form 4868, or for a return that was in time.
    for who, more in ((AWAY, {}), (CITIZEN, {"extended": True}), (CITIZEN, {"sent": "2026-04-10"})):
        assert "abroad_unknown" not in unable(checked(who, **{**sent, **more}))


def test_a_resident_by_days_who_lives_abroad():
    """26 CFR 1.6081-5(a)(5) speaks of "United States citizens or residents". A person on H-1B who left for good can be none any
    more in April, and no text says which day decides."""
    found = dates(checked(RESIDENT, "2026-05-20", extended=False, abroad=True, disaster=False))
    assert found["return_due"] == ("2026-04-15", "over for some", {"abroad_left": "2026-06-15"})
    # In August it was late with the two months as well, but for Form 2350.
    found = dates(checked(RESIDENT, "2026-08-03", extended=False, abroad=True, disaster=False))
    assert found["return_due"] == ("2026-04-15", "over for some", {"abroad_left": "2026-06-15", "form_2350": None})
    assert found["refund_claim_prepaid"] == (
        "2029-04-15", "open", {"abroad_left": "2029-06-15", "weekend": "2029-04-17", "form_2350": None})


def test_more_time_from_abroad_than_form_4868_gives():
    """Pub. 54 (12-2025) p. 6: with Form 4868, "taxpayers who are out of the country can request a discretionary 2-month additional
    extension of time" by letter, to December 15, and the IRS answers only when it denies it. IRC 6511(b)(2)(A) adds "the period of
    any extension" to the look-back, so with the letter the claim reaches the tax withheld as long as it is in time itself."""
    asked = dict(extended=True, abroad=True, disaster=False)
    # December 1, 2029 is a Saturday.
    result = checked(CITIZEN, "2026-12-01", **asked)
    assert dates(result)["extended_due"] == ("2026-10-15", "over for some", {"abroad_letter": "2026-12-15", "form_2350": None})
    assert dates(result)["refund_claim"] == ("2029-12-03", "open", {})
    assert dates(result)["refund_claim_prepaid"] == ("2029-10-15", "open", {"abroad_letter": "2029-12-03", "form_2350": None})
    # The last day of the letter, and the days behind it, when it may be the day the IRS accepted the return.
    assert dates(checked(CITIZEN, "2026-12-15", **asked))["extended_due"][2]["abroad_letter"] == "2026-12-15"
    assert "filed_just_after_due" in unable(checked(CITIZEN, "2026-12-17", **asked))
    # Sent on December 18: late with the letter too. December 15, 2029 is a Saturday.
    after = dates(checked(CITIZEN, "2026-12-18", **asked))
    assert after["extended_due"][:2] == ("2026-10-15", "over for some")
    assert after["refund_claim_prepaid"][2] == {"abroad_letter": "2029-12-15", "form_2350": None}
    # Without Form 4868 there is no such letter, and Form 2350 is left. It gives March 31, 2027 at the most.
    alone = dates(checked(CITIZEN, "2026-12-01", extended=False, abroad=True, disaster=False))
    assert alone["return_due"] == ("2026-06-15", "over for some", {"form_2350": None})
    for sent, state in (("2027-03-31", "over for some"), ("2027-04-01", "over")):
        assert dates(checked(CITIZEN, sent, today=date(2027, 5, 3), **asked))["extended_due"][1] == state, sent
    # Sent by October 15 none of this matters, and it is not for a nonresident or for somebody who lived in the United States.
    assert dates(checked(CITIZEN, "2026-10-15", **asked)) == {
        "filed_on_time": ("2026-10-15", "over", {}), "refund_claim": ("2029-10-15", "open", {})}
    assert dates(checked(AWAY, "2026-12-01", **asked))["extended_due"] == ("2026-10-15", "over", {})
    assert dates(checked(CITIZEN, "2026-12-01", **{**asked, "abroad": False}))["extended_due"] == ("2026-10-15", "over", {})
    # Nobody has said where the person lived: that is asked, also with Form 4868.
    unsaid = checked(CITIZEN, "2026-12-01", extended=True, disaster=False)
    assert "abroad_unknown" in unable(unsaid) and dates(unsaid)["extended_due"] == dates(result)["extended_due"]
    # Residency and Form 4868 are open: a nonresident without wages has December 15 with that form, and no letter.
    both = dates(checked(OPEN, "2026-12-01", "1040-NR", False, abroad=True, disaster=False))["return_due"]
    assert both == ("2026-04-15", "over for some", {
        "nonresident": "2026-06-15", "abroad_residency": "2026-06-15", "extension": "2026-10-15", "abroad_letter": "2026-12-15",
        "form_2350": None, "together": "2026-12-15"})
    # Without a day of sending, it is today that counts.
    assert dates(checked(CITIZEN, None, today=date(2026, 12, 1), **asked))["extended_due"][1] == "over for some"


def test_a_claim_of_somebody_abroad_is_not_called_lost():
    """600 of tax withheld was left out of a return sent on December 1, 2026. After October 15, 2029 they are out of reach with Form
    4868 alone, and in reach until December 3 with the letter."""
    given = facts()
    given = given.model_copy(update={"residency": CITIZEN})
    wrong = filed(**as_computed(given, l25a=6200, l25d=6200, l33=6200, l34=0, l35a=0, l37=215))
    history = FilingHistory(**PLAIN, extended=True, abroad=True, disaster=False, filed_on=date(2026, 12, 1), payments=[])
    for today, said, direction in (("2029-10-15", [], "claim"), ("2029-10-16", [("claim_may_be_late", {})], "claim"),
                                   ("2029-12-03", [("claim_may_be_late", {})], "claim"),
                                   ("2029-12-04", [("claim_time_passed", {})], None)):
        result = run(wrong, given, history, on(today))
        assert (notes(result), result.totals.direction) == (said, direction), today
    # In the United States they are lost on October 16.
    here = run(wrong, given, history.model_copy(update={"abroad": False}), date(2029, 10, 16))
    assert (notes(here), here.totals.direction) == ([("claim_time_passed", {})], None)


# ── a disaster ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("notice, sent, claim", [
    # MI-2026-02: until November 2, 2026. IRC 7508A(f): the time counts as an extension for the look-back, so a claim within
    # three years of the return reaches the tax withheld. October 1, 2029 is a Monday.
    ("2026-11-02", "2026-10-01", "2029-10-01"),
    # WA-2025-03: until May 1, 2026. April 28, 2029 is a Saturday.
    ("2026-05-01", "2026-04-28", "2029-04-30"),
    # Notice 2025-53, Israel, the West Bank and Gaza: until September 30, 2026, which in 2029 is a Sunday.
    ("2026-09-30", "2026-09-30", "2029-10-01"),
])
def test_more_time_after_a_disaster(notice, sent, claim):
    result = checked(RESIDENT, sent, extended=False, abroad=False, disaster=True, disaster_until=notice)
    assert dates(result) == {"filed_on_time": (notice, "over", {}), "refund_claim": (claim, "open", {})}
    # Sent later: late, and the tax withheld is in reach until three years after that day.
    late = dates(checked(RESIDENT, "2026-11-20", extended=False, abroad=False, disaster=True, disaster_until=notice))
    assert late["return_due"] == (notice, "over", {})
    assert late["refund_claim_prepaid"][0] == notice.replace("2026", "2029")


def test_a_disaster_that_nobody_was_asked_about():
    sent = dict(sent="2026-10-01", extended=False, abroad=False)
    result = checked(RESIDENT, **sent)
    assert "disaster_unknown" in unable(result)
    # No text of this program knows the day: it is in the notice. So none is named, and "late" is not said either.
    assert dates(result)["return_due"] == ("2026-04-15", "over for some", {"disaster": None})
    assert dates(result)["refund_claim_prepaid"] == ("2029-04-15", "open", {"disaster": None, "weekend": "2029-04-17"})
    assert dates(checked(RESIDENT, today=date(2029, 6, 1), **sent))["refund_claim_prepaid"][1] == "over for some"
    # "Yes" without the day leaves it open, and so does a day that no notice can have given.
    for day in (None, "2026-04-15", "2028-01-01"):
        assert dates(checked(RESIDENT, disaster=True, disaster_until=day, **sent)) == dates(result)
    # A notice moves a day by a year at most (IRC 7508A(a)): in May 2028 a return for 2025 is late in any place.
    assert dates(checked(RESIDENT, "2028-05-02", extended=False, abroad=False, today=date(2028, 6, 1)))["return_due"] == (
        "2026-04-15", "over", {})
    # In time without it: nobody asks, and nothing is said to be open about that day.
    in_time = checked(RESIDENT, "2026-04-10")
    assert not {"disaster_unknown", "abroad_unknown", "extension_unknown"} & unable(in_time)
    assert dates(in_time) == {"filed_on_time": ("2026-04-15", "over", {}), "refund_claim": ("2029-04-17", "open", {})}


def test_a_disaster_after_an_extension():
    # 26 CFR 301.7508A-1(f), example 6: the blizzard of September moves October 15 to December 2, and interest still runs from
    # April 15. Two times that run together are not added (IRM 25.6.1.5): the look-back ends on November 2, 2029.
    asked = dict(extended=True, abroad=False, disaster=True, disaster_until="2026-11-02")
    assert dates(checked(RESIDENT, "2026-10-30", **asked)) == {
        "filed_on_time": ("2026-11-02", "over", {}), "refund_claim": ("2029-10-30", "open", {})}
    late = dates(checked(RESIDENT, "2026-11-20", **asked))
    assert late["return_due"][:2] == ("2026-04-15", "over") and late["extended_due"] == ("2026-11-02", "over", {})
    assert late["refund_claim_prepaid"] == ("2029-11-02", "open", {})


def test_the_day_that_a_notice_gave_is_stored_and_checked():
    said = {"filed_on": "2026-10-01", "disaster": True, "disaster_until": "2026-11-02"}
    kept = read_history(said, year=2025, today=TODAY).facts()
    assert (kept.disaster, kept.disaster_until) == (True, date(2026, 11, 2))
    for day in ("2026-04-15", "2028-01-01"):
        with pytest.raises(FiledReturnError) as refused:
            read_history({**said, "disaster_until": day}, year=2025, today=TODAY)
        assert refused.value.problems == [{"code": "invalid", "params": {"fields": ["history.disaster_until"]}}]
    assert History(filed_on="2026-06-10", abroad=True).facts().abroad is True


# ── the end of the three years ───────────────────────────────────────────────
def test_the_weekend_at_the_end_of_the_three_years_for_tax_withheld():
    """April 15, 2029 is a Sunday. IRC 7503 speaks of every act, and IRM 25.6.1.8.5 of a late return; about the look-back of an
    amended one the IRS says nothing. Until April 17 nobody calls it over, and April 15 is the day to act by."""
    given = facts()
    wrong = filed(**as_computed(given, l25a=6200, l25d=6200, l33=6200, l34=0, l35a=0, l37=215))
    for today, state, said in (("2029-04-15", "open", []), ("2029-04-16", "over for some", [("claim_may_be_late", {})]),
                               ("2029-04-17", "over for some", [("claim_may_be_late", {})]),
                               ("2029-04-18", "over", [("claim_time_passed", {})])):
        result = run(wrong, given, FilingHistory(**PLAIN, **NO, filed_on=date(2026, 8, 20), payments=[]), on(today))
        assert (dates(result)["refund_claim_prepaid"][:2], notes(result)) == (("2029-04-15", state), said), today


def test_a_limit_and_a_doubt_side_by_side():
    # Sent in August with the 215 that were owed on it, and nobody has said whether there was an extension: in June 2029 those 215
    # can come back for sure, and all 600 if there was one.
    given = facts()
    wrong = filed(**as_computed(given, l25a=6200, l25d=6200, l33=6200, l34=0, l35a=0, l37=215))
    paid = [TaxPayment(kind="with_return", amount=215, paid_on=date(2026, 8, 20)),
            TaxPayment(kind="after_filing", amount=300, paid_on=date(2028, 5, 2), interest=0)]
    history = FilingHistory(**PLAIN, abroad=False, disaster=False, filed_on=date(2026, 8, 20), payments=paid[:1])
    assert notes(run(wrong, given, history, date(2029, 6, 1))) == [("claim_may_be_late", {})]
    # After August 20, 2029 the three years are over in every reading, and only the payment of 2028 is less than two years old.
    known = history.model_copy(update={"extended": False, "payments": paid})
    result = run(wrong, given, known, date(2029, 9, 3))
    assert notes(result) == [("claim_limited", {"limit": 300})]


# ── interest ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("year, who, form, wages, day, free", [
    # IRM 20.2.5.5: interest runs from the 15th itself. A payment by the next working day is in time and costs none (IRC 7503):
    # April 15, 2023 was a Saturday and April 17 Emancipation Day; June 15, 2024 a Saturday; June 15, 2025 a Sunday.
    (2022, CITIZEN, "1040", True, "2023-04-15", "2023-04-18"),
    (2023, AWAY, "1040-NR", False, "2024-06-15", "2024-06-17"),
    (2024, AWAY, "1040-NR", False, "2025-06-15", "2025-06-16"),
    (2025, CITIZEN, "1040", True, "2026-04-15", "2026-04-15"),
    (2025, AWAY, "1040-NR", False, "2026-06-15", "2026-06-15"),
    # A postponement itself is free of interest: Notice 2020-23 and Notice 2021-21.
    (2019, CITIZEN, "1040", True, "2020-07-15", "2020-07-15"), (2020, CITIZEN, "1040", True, "2021-05-17", "2021-05-17"),
])
def test_interest_runs_from_the_15th_itself(year, who, form, wages, day, free):
    def interest(today):
        return next(d for d in days(year, form, today, wages, who, filed_on=on(f"{year + 1}-03-01"), **NO) if d.code == "interest_from")
    found = interest(on(free))
    assert (found.date.isoformat(), found.passed, found.unsure) == (day, False, False)
    assert interest(date.fromordinal(on(free).toordinal() + 1)).passed


def test_interest_and_more_time():
    owing = facts(w2(b1="68000.00", b2="6200.00"))      # 6,415 of tax, 215 to pay

    def interest(sent, **more):
        history = FilingHistory(**{**PLAIN, **NO, **more}, filed_on=on(sent), payments=[])
        return dates(run(filed(**as_computed(owing)), owing, history))["interest_from"]
    # Neither Form 4868 nor the two months abroad is more time to pay: 26 CFR 1.6081-4(c) and 1.6081-5(b)(1).
    for more in ({"extended": True}, {"abroad": True}):
        assert interest("2026-06-10", **more) == ("2026-04-15", "over", {})
    # A notice about a disaster is, when it holds for a return and a payment due on April 15.
    until = {"disaster": True, "disaster_until": on("2026-11-02")}
    assert interest("2026-10-01", **until) == ("2026-11-02", "over", {})
    # With Form 4868 the notice may have come after April 15, and then it moved the return alone.
    assert interest("2026-10-30", extended=True, **until) == ("2026-04-15", "over", {"disaster_payment": "2026-11-02"})
    assert interest("2026-10-01", disaster=None) == ("2026-04-15", "over for some", {"disaster": None})


@pytest.mark.parametrize("sent, disaster, said", [
    # In time, so nobody is asked about a disaster: that one would move this day is said beside it.
    ("2026-04-10", None, {"disaster": "unknown"}), (None, None, {"disaster": "unknown"}),
    # After an answer the day is settled, and behind a late return it is an open point of its own.
    ("2026-04-10", False, {}), ("2026-10-01", False, {}), ("2026-10-01", True, {}), ("2026-10-01", None, {}),
])
def test_a_disaster_is_named_beside_the_interest_only_while_it_is_open(sent, disaster, said):
    owing = facts(w2(b1="68000.00", b2="6200.00"))
    history = FilingHistory(**PLAIN, extended=False, abroad=False, disaster=disaster, disaster_until=on("2026-11-02") if disaster else None,
                            filed_on=on(sent), payments=[])
    result = run(filed(**as_computed(owing)), owing, history)
    assert next(d.params for d in result.deadlines if d.code == "interest_from") == said


def test_who_still_owes_tax_is_asked_about_a_disaster_alone():
    # Nothing is to be claimed, so whether there was an extension changes no day that matters. A disaster moves the interest.
    owing = facts(w2(b1="68000.00", b2="6200.00"))
    history = FilingHistory(**PLAIN, filed_on=on("2026-10-01"), payments=[])
    assert unable(run(filed(**as_computed(owing)), owing, history)) & {
        "disaster_unknown", "extension_unknown", "abroad_unknown"} == {"disaster_unknown"}
    paid = history.model_copy(update={"payments": [TaxPayment(kind="with_return", amount=215, paid_on=on("2026-10-01"), interest=0)]})
    assert not unable(run(filed(**as_computed(owing)), owing, paid)) & {"disaster_unknown", "extension_unknown", "abroad_unknown"}


# ── other years ──────────────────────────────────────────────────────────────
LATER = date(2032, 1, 1)


def days(year, form="1040", today=LATER, wages=True, who=CITIZEN, **history):
    """The checkup is open for 2025 alone. The days of the other years follow the same rules, on other weekdays."""
    lines = {"l24": 30, **({"l1a": 100} if wages else {"l1a": 0, "l25a": 0})}
    sent, history = filed(form=form, **lines), FilingHistory(**history)
    calendar = _Calendar(sent, _Filed(sent, year), CheckupFacts(year=year, residency=who), history, year, today)
    return calendar.deadlines(FicaCheck(), False)


def day(found, code):
    return next((d.date.isoformat() for d in found if d.code == code), None)


@pytest.mark.parametrize("year, filed_on, claim, withheld", [
    # Filed by April 15: counts from April 15, whatever a notice did to the due date.
    (2019, "2020-03-01", "2023-04-18", None), (2020, "2021-03-01", "2024-04-15", None),
    # Filed after it and by the postponed day: from the day it came in.
    (2019, "2020-07-15", "2023-07-17", None), (2020, "2021-05-17", "2024-05-17", None),
    # Filed late: the claim reaches the tax withheld for three years from the postponed day (Notice 2023-21), and not later.
    (2019, "2020-09-14", "2023-09-14", "2023-07-15"), (2020, "2021-07-16", "2024-07-16", "2024-05-17"),
    # A weekend moves neither of the two.
    (2022, "2023-03-01", "2026-04-15", None), (2022, "2023-04-18", "2026-04-20", None),
    (2025, "2026-04-15", "2029-04-17", None), (2025, "2026-06-20", "2029-06-20", "2029-04-15"),
])
def test_what_a_claim_counts_from(year, filed_on, claim, withheld):
    found = days(year, filed_on=on(filed_on), **NO)
    assert (day(found, "refund_claim"), day(found, "refund_claim_prepaid")) == (claim, withheld)


@pytest.mark.parametrize("year, who, filed_on, extended, due, longer, claim, prepaid", [
    # June 15, 2025 was a Sunday. "If your regular due date is June 16, 2025, this will extend the due date to December 15,
    # 2025" (Pub. 519 (2024), ch. 7). A return before June 15 counts as filed on June 15 (IRC 6513(a)), one on June 16 as of then.
    (2024, AWAY, "2025-06-02", False, "2025-06-16", "2025-12-15", "2028-06-15", None),
    (2024, AWAY, "2025-06-16", False, "2025-06-16", "2025-12-15", "2028-06-16", None),
    # June 15, 2024 was a Saturday, December 15, 2024 a Sunday.
    (2023, AWAY, "2024-06-01", False, "2024-06-17", "2024-12-16", "2027-06-15", None),
    # April 15, 2023 was a Saturday and April 17 Emancipation Day; October 15, 2023 a Sunday. Rev. Rul. 2003-41: situation 1,
    # a return before the weekend counts as of April 15; situation 3, one on the next working day as of that day (April 18,
    # 2026 is a Saturday); situation 2, tax withheld is out of reach three years after April 15, and with an extension after
    # October 15.
    (2022, CITIZEN, "2023-04-01", False, "2023-04-18", "2023-10-16", "2026-04-15", None),
    (2022, CITIZEN, "2023-04-18", False, "2023-04-18", "2023-10-16", "2026-04-20", None),
    (2022, CITIZEN, "2023-08-01", False, "2023-04-18", "2023-10-16", "2026-08-03", "2026-04-15"),
    (2022, CITIZEN, "2023-11-01", True, "2023-04-18", "2023-10-16", "2026-11-02", "2026-10-15"),
    # Notice 2020-23 put the return for 2019 on July 15, 2020 like every other. An early one still counts from June 15.
    (2019, AWAY, "2020-05-01", False, "2020-07-15", "2020-12-15", "2023-06-15", None),
])
def test_a_weekend_moves_the_last_day_and_not_what_is_counted_from_it(year, who, filed_on, extended, due, longer, claim, prepaid):
    found = days(year, "1040-NR" if who is AWAY else "1040", wages=who is not AWAY, who=who, filed_on=on(filed_on), extended=extended,
                 abroad=False, disaster=False)
    assert [day(found, code) for code in ("return_due", "extended_due", "refund_claim", "refund_claim_prepaid")] == [
        due, longer, claim, prepaid]


def test_a_payment_in_reach_for_the_two_months_as_well():
    # 90 paid on May 4, 2026, and the return sent on August 3. A claim on June 20, 2029 reaches back to June 20, 2026, and with
    # the two months to April 20 (IRC 6511(b)(2)(A)).
    paid = [TaxPayment(kind="after_filing", amount=90, paid_on=date(2026, 5, 4))]
    # Abroad it can be more: with Form 2350 the claim reaches everything.
    for abroad, back, most in ((False, 0, 0), (True, 90, None)):
        sent, history = filed(l1a=100), FilingHistory(filed_on=date(2026, 8, 3), extended=False, abroad=abroad, disaster=False, payments=paid)
        calendar = _Calendar(sent, _Filed(sent, 2025), CheckupFacts(year=2025, residency=CITIZEN), history, 2025, date(2029, 6, 20))
        assert (calendar.claimable(calendar.known, None), calendar.claimable(calendar.latest, None)) == (back, most)


# ── what the page about the return asks ──────────────────────────────────────
@pytest.mark.parametrize("who, form, wages, status, spouse, due, two_months, sure, longer", [
    (CITIZEN, "1040", True, "single", {}, "2026-04-15", "2026-06-15", True, "2026-10-15"),
    (RESIDENT, "1040-NR", False, "single", {}, "2026-04-15", "2026-06-15", False, "2026-10-15"),
    (AWAY, "1040-NR", False, "single", {}, "2026-06-15", None, False, "2026-12-15"),
    (AWAY, "1040-NR", True, "single", {}, "2026-04-15", None, False, "2026-10-15"),
    (AWAY, "1040", False, "single", {}, "2026-04-15", None, False, "2026-10-15"),       # nobody knows whether June 15 holds
    (OPEN, "1040-NR", False, "single", {}, "2026-04-15", "2026-06-15", False, "2026-10-15"),
    (AWAY, "1040", True, "mfj", dict(spouse="resident", spouse_us_person=True), "2026-04-15", "2026-06-15", True, "2026-10-15"),
])
def test_the_days_that_the_questions_go_by(who, form, wages, status, spouse, due, two_months, sure, longer):
    sent = filed(status=status, form=form, **({"l1a": 100} if wages else {"l1a": 0, "l25a": 0}))
    # What was answered before does not move them.
    for said in (None, FilingHistory(filed_on=date(2026, 10, 1), extended=True, abroad=True, disaster=True)):
        assert due_days(sent, CheckupFacts(year=2025, residency=who, **spouse), said) == (on(due), on(two_months), sure, on(longer))
