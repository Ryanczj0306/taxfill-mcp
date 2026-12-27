"""Which sheets go together, and what stands in every cell of them besides the calculator's amounts.

:func:`build_packet` makes a sheet of each form in a :class:`~taxfill_core.compute.models.ComputedReturn`, adds the forms
that go along without a figure (Form 8843, Form 1040-X), and puts them in the order in which they are fastened together.
Amounts are taken over as they are, those of Form 1040-X from the calc op's own ``lines``; what is added here are words and
boxes, each with the facts it rests on. A place that nothing settles is left open in one of three ways: a personal detail,
typed for one export; a question that only the paper asks (:mod:`taxfill_core.paper_questions`); or the person's own pen.

:data:`CELL_RULES` says for every text cell and every checkbox of every pack where its content comes from, and for those that
are never filled, why. "No" is written only when a person said it, or when one of :data:`SCOPE_FACTS` makes it true.

Read 2026-12-22. "i1040" is the Instructions for Form 1040 (2025), "i1040nr" those for Form 1040-NR (2025), "i1040x" those
for Form 1040-X (Rev. December 2025).

* Order: "assemble any schedules and forms behind Form 1040 or 1040-SR in order of the 'Attachment Sequence No.'", supporting
  statements last (i1040 p. 67).
* A year with two residencies: a resident at its end files Form 1040 marked "Dual Status Return" and attaches Form 1040-NR as
  the statement, marked "Dual Status Stmt", with "Don't sign the Form 1040-NR" (i1040nr p. 13; Pub. 519 (2025) p. 48).
  Schedule OI goes behind that statement: "You will need to complete the applicable items on Schedule OI (Form 1040-NR),
  Other Information, and include that schedule with your Form 1040-NR" (i1040nr p. 2), as in the example of Pub. 519 (2009),
  pp. 36 and 45. "Use Schedule OI (Form 1040-NR) only with Form 1040-NR" (p. 44), and one of those is what it goes with. Form
  8843 goes with the return, which is a Form 1040 here, so it says itself what Schedule OI says too.
* Form 1040-X: a corrected Form 1040 goes along. "You must place behind your completed paper-filed Form 1040-X a completed
  and updated Form 1040, 1040-SR, or 1040-NR with the changes you are submitting" (i1040x p. 11; p. 1 and the form's face
  say so too). Of its schedules, "any new or changed" ones (p. 11), so one that says what the filed one said stays out. The
  refund of a paper Form 1040-X comes as a check: "Do not complete lines 35b through 35d" (p. 11).
* An amended Form 1040-NR, or a change between the two forms: Form 1040-X with name, address and tax ID, "Don't enter any
  other information on page 1. Also don't complete Part I on page 2", the reason in Part II, and behind it the corrected
  return with "Amended" across the top (i1040x p. 2).
* Part II of Form 1040-X: "tell us why you are filing Form 1040-X" (the form; i1040x p. 10). Figures are no reason, so the
  person is asked for one, unless it is that the other form should have been filed.
* The joint return by choice (section 6013(g) or (h)), read 2026-12-26: the box and the name on Form 1040, the statement signed
  by both in the first year of the choice, and before it the statement of each who makes the First-Year Choice (Pub. 519 (2025)
  pp. 11-13; 26 CFR 1.6013-6(a)(4) and 1.6013-7). Such a return has no second part and no "Dual Status" words. Form 8843 goes
  along for each who left out days. Behind Form 1040-X the corrected return has "Amended" across the top (pp. 12 and 13). For
  a spouse without a number the place stays empty and Form W-7 goes in front (Instructions for Form W-7 (Rev. December 2024) p. 5).

2026, read 2026-12-24 off the blanks and in the instructions that :data:`_DOCUMENTS` names, those for the main forms and Form
8863 still drafts. A page number in this file is that of 2025; :data:`_PAGES` has those of each year.

* Nobody can file it yet, so it goes on paper as an estimate and as nothing else. An estimate has nothing to sign, no detail
  that only a return in the mail needs (occupation, phone, bank account), and no job that must be done with a pen.
* Order and copies are as in 2025 (i1040 p. 71, i1040nr pp. 14-16). The questions of Schedule OI and Form 8843 are too.
* New is the question after the digital assets, to each filer: "At the time you file your return, are you ... a U.S. citizen,
  U.S. national, or an alien lawfully authorized to work in the U.S.?" (the forms; i1040 p. 19). In a year with two
  residencies both main forms ask it, and they have to agree.
* New lines of Schedule 1-A name each employer, with the EIN, and the car: its VIN and the two boxes that are true of every
  car that the calculator asks about (i1040 pp. 107, 109, 111). Schedule 3-A is the calculator's (i1040 pp. 122-125).
* Residents of Canada and Mexico list their dependents on Form 1040-NR (i1040nr p. 18).
"""
from __future__ import annotations

import functools
import re
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from decimal import Decimal
from fnmatch import fnmatchcase
from itertools import groupby
from typing import Any, Literal, NamedTuple

from taxfill_core import calc, foreign_papers, residency, share_pages
from taxfill_core.checkup import _WHY, AmendmentDraft, _Filed, _relation  # private in core: the sentences of Part II, a filed line, the sum it prints
from taxfill_core.compute import deductions, employer_stock, foreign_interest, nonresident
from taxfill_core.compute import people as people_rules
from taxfill_core.compute.common import RELATIONS
from taxfill_core.compute.engine import money
from taxfill_core.compute.lines import count_lines, form_of, printed
from taxfill_core.compute.models import ComputedReturn, FactDocument, Note, Ref, ReturnFacts
from taxfill_core.compute.questions import ABOUT_DOCUMENTS
from taxfill_core.compute.scopes import dual_status_wages
from taxfill_core.compute.shared import read_day
from taxfill_core.compute.sheet import Sheet as Figures
from taxfill_core.compute.years import ESTIMATE_YEARS
from taxfill_core.form_1040x import CROSSWALK
from taxfill_core.knowledge import Citation, form_line_entry, load_treaty, normalize_treaty_country
from taxfill_core.line_boxes import federal_pack
from taxfill_core.packet_models import (
    Blank,
    ByHand,
    Cell,
    CellAt,
    CellSource,
    Goal,
    Packet,
    PacketError,
    PaperAnswers,
    PaperQuestion,
    Sheet,
    Statement,
    source_of,
)
from taxfill_core.paper_questions import PAPER_QUESTIONS, read_paper_answer
from taxfill_core.read_return import FiledReturn
from taxfill_core.residency import ExemptYearsResult
from taxfill_core.residency_profile import answered, lpr_view
from taxfill_core.schemas.profile import Profile
from taxfill_core.textfit import WidgetBox, advance, fit

__all__ = [
    "BY_HAND_CODES", "CELL_RULES", "NEVER_CODES", "ON_PAPER", "PACKET_NOTES", "ROOM", "SCOPE_FACTS", "SEQUENCE",
    "STATEMENT_CODES", "Rule", "build_packet", "cell_rules", "instructions", "spouse_died_in",
]

BY_HAND_CODES = frozenset({
    "signature",                 # {people, page}: with the date, on the main form of the packet and on a page of our own
    "paper_question",            # {questions}: what the person chose to write themselves
    "not_printed",               # {}: words too long for the cell, or with letters that the form's font lacks
    "not_on_document",           # {}: words the form wants from a document, which has none there
    "statement_details",         # {}: lines left open on a page of our own, ``at`` its code and the names of the lines
    "schedule_eic",              # {sequence}: Schedule EIC goes along; there is no pack of it
    "form_8938",                 # {sequence}: Form 8938 goes along with the return; no pack of it
    "form_2120",                 # {people, sequence}: Form 2120 for each person whom several support; no pack of it either
    "care_providers",            # {}: Form 2441, Part I: who gave the care, with address, tax ID and what was paid
    "care_persons_statement",    # {count}: a page with the persons after the third
    "dependents_statement",      # {count}: a page with the dependents after the fourth
    "school_ein",                # {}: Form 8863, line 22(4)
    "vehicle_number",            # {}: Schedule 1-A, line 22a, from 2026 on 28a: the VIN
    "employer_number",           # {}: Schedule 1-A from 2026 on, lines 4 and 16: the EIN in box b of the Form W-2
    "tips_by_employer",          # {}: the same, line 4: which tips of which employer count, where only their sum is known
    "withholding_beside_25d",    # {amount}: tax withheld that the statement of a dual-status year shows
    "india_standard_deduction",  # {}: the words Pub. 519 wants to the left of Form 1040-NR, line 12, from 2026 on 12a
    "spouse_without_number",     # {}: "NRA" behind the name of a spouse who has no tax ID and needs none
    "qualifying_child_name",     # {}: a child who gives the filing status and is no dependent
    "former_spouse_number",      # {}: beside line 26, for estimated tax paid together
    "surviving_spouse",          # {}: "Filing as surviving spouse", where the spouse would sign
    "passport_number",           # {}: Form 8843, line 3b
    "information_on_1040nr",     # {}: Form 8843, line 1a: "Information provided on Form 1040-NR", too long for the cell of 2026
    "exempt_years_statement",    # {lines}, on a return by choice {people} too: the facts behind a "Yes" on Form 8843, line 8 or 12
    "competent_authority_letter",  # {}: a copy goes along
    "dependent_counts",          # {}: Form 1040-X, lines 25 and 27
    "list_of_lots",              # {forms, boxes}: every lot behind a row with totals, a list for each letter of a box of Form 8949
    "form_w7",                   # {people}: an application for an ITIN, in front of the return; no pack of it
})
STATEMENT_CODES = frozenset({
    "first_year_choice",  # {year}: Pub. 519 (2025) p. 11
    "joint_choice",       # {section, year}: the choice of a couple under section 6013(g) or (h), signed by both; p. 12 or 13
    "treaty_wages",       # {country, article}: what Form 8233 would have said
    "treaty_rates",       # {country}: what Form W-8BEN would have said
    "visits",             # {count}: Schedule OI, item G, after the eighth
    "status_changes",     # {count}: Schedule OI, item F
    "visa_types",         # {line}: Form 8843, line 7 or 11
    "share_cost",         # {}: how the cost of shares from an employer was worked out; Form 8949, column (e), or Schedule NEC, line 16
    "foreign_accounts",   # {count}: Schedule B, line 7b
    "more_payers",        # {count}: Schedule B, lines 1 and 5: the payers from the last row on
    "explanation",        # {}: Form 1040-X, Part II
    "deductions_by_period",  # {}: Form 1040, line 12e, of a dual-status year with a Schedule A (Form 1040-NR)
})
# What nobody said and is still true of every return the calculator takes. The value is the reason.
SCOPE_FACTS: dict[str, str] = {
    "not_a_trust": "the questionnaire is about people; an estate or a trust has no return here",
    "work_only_in_us": "a nonresident's pay for work outside the United States refuses (worked_outside_us), so no source is "
                       "divided by any method",
    "tax_year": "the year of the return that is amended",
    "amended_return": "i1040x p. 2: \"Across the top of the new or corrected return, write 'Amended.'\"",
    "on_schedule_oi": "Form 8843, p. 3: with Form 1040-NR, \"enter 'Information provided on Form 1040-NR' on line "
                      "1a\"",
}
PACKET_NOTES = frozenset({
    "schedules_not_changed",  # {forms}: they say what the filed ones said, so they do not go with Form 1040-X
    "expatriation_rules",     # {}: a former citizen or green card holder: Pub. 519, ch. 4
    # {since}: "No" to steps toward a green card in the year (Form 8843, line 13), and one that began in it or later
    "green_card_without_steps",
    # {}: a "Yes" to the question about digital assets. What was received or sold has to be in the figures too (i1040 p. 16),
    # and they come from the documents alone
    "digital_assets_in_figures",
    # {treaty, residence}: a treaty is for residents of its country, and the person claimed residence in another one
    "treaty_residence_differs",
})
# The calculator's notes that ask for something on paper. The packet has it, as a sheet, a page, a question or a job for the
# pen, so they are not said twice.
ON_PAPER = frozenset({
    "schedule_oi_open", "form_8843_goes_with_it", "first_year_choice_statement_needed", "treaty_statement_for_w2_wages",
    "schedule_eic_needed", "care_provider_needed", "care_statement_needed", "dependents_statement_needed",
    "school_details_needed", "vehicle_number_needed", "dual_status_statement_withholding", "employer_number_needed",
    "tips_by_employer_needed", "work_authorization_not_answered",
    "form_2120_needed", "form_8938_due", "list_of_lots_needed", "wash_sale_smaller_than_box_1g",
    "main_home_not_answered",  # the packet asks for the box, unless the day of the first entry has the answer
})
NEVER_CODES = frozenset({
    "calendar_year",      # every return here is for the calendar year
    "not_covered",        # the calculator refuses what it is for
    "not_offered",        # a choice nobody has to make, and this app does not put it
    "designee",           # a third party who may talk to the IRS: never on a sheet
    "preparer",           # a paid preparer: never on a sheet
    "filer_is_alive",     # the person who answers signs
    "no_joint_return",    # Form 1040-NR has none
    "one_entry",          # a further line for a second entry, and there is only one
    "goes_with_return",   # only for a Form 8843 that is filed by itself
})

R, NR, X, OI, NEC, S8843 = "f1040", "f1040nr", "f1040x", "sched_oi", "sched_nec", "f8843"
ME, SPOUSE = "taxpayer", "spouse"
JOINT, SEPARATE = "married_filing_jointly", "married_filing_separately"
HOUSEHOLD, SURVIVING = "head_of_household", "qualifying_surviving_spouse"


# ── where each cell comes from ───────────────────────────────────────────────
class Rule(NamedTuple):
    """One way a cell is filled. A cell may have several: the calculator's word, and a question where it has none.

    ``what``, by ``how``: ``calculator`` and ``facts``: what the cell rests on, in the words of :meth:`_Builder.refs`;
    ``personal``: the :attr:`Blank.field`; ``question``: an id of PAPER_QUESTIONS; ``by_hand``, ``scope`` and ``never``: a
    code of the lists above. A leading dot is the person the row or the sheet is about."""

    how: Literal["calculator", "facts", "personal", "question", "by_hand", "scope", "never"]
    what: str
    when: str = ""  # personal: only with all of these flags


Rules = tuple[Rule, ...]


def _calc(rests: str) -> Rules:
    return (Rule("calculator", rests),)


def _facts(rests: str) -> Rules:
    return (Rule("facts", rests),)


def _own(field: str, when: str = "") -> Rules:
    return (Rule("personal", field, when),)


def _ask(question: str) -> Rules:
    return (Rule("question", question),)


def _pen(code: str) -> Rules:
    return (Rule("by_hand", code),)


def _scope(fact: str) -> Rules:
    return (Rule("scope", fact),)


def _never(reason: str) -> Rules:
    return (Rule("never", reason),)


_ID = {"name": _own("couple.full"), "identifying_number": _own("taxpayer.tax_id")}
_ME = {"name.first": _own("taxpayer.first"), "name.last": _own("taxpayer.last"),
       "identifying_number": _own("taxpayer.tax_id")}
_SPOUSE_NUMBER = {"spouse.identifying_number": _own("spouse.tax_id", "joint") + _own("spouse.tax_id", "number")
                  + _ask("spouse_has_tax_id")}
_STATUS = {"filing_status.single filing_status.mfj filing_status.mfs filing_status.hoh filing_status.qss": _calc(
    "taxpayer.filing_status")}
_ADDRESS = {f"mailing_address.{part}": _own(f"address.{part.removesuffix('_code')}") for part in (
    "street", "apt", "city", "state", "zip", "foreign_country", "foreign_province", "foreign_postal_code")}
_BANK = {"35b": _own("bank.routing", "refund"), "35c.checking": _own("bank.checking", "refund"),
         "35c.savings": _own("bank.savings", "refund"), "35d": _own("bank.account", "refund")}
_SIGNER = {"occupation": _own("taxpayer.occupation", "signed"), "identity_protection_pin": _own("taxpayer.ip_pin", "signed"),
           "phone": _own("phone", "signed"), "email": _own("email", "signed")}
_RESIDENCY = "taxpayer.visa_periods taxpayer.presence taxpayer.green_card_since"
_MARKED = {"special_processing.other special_processing.other_text": _calc(_RESIDENCY) + _scope("amended_return"),
           "special_processing.other_text_2 special_processing.other_text_3": _never("one_entry")}
_DEPENDENTS = {  # what Form 1040-NR prints too
    "dependents.more_than_four": _calc("taxpayer.dependents"),
    "dependent_*.first_name": _own(".first"), "dependent_*.last_name": _own(".last"), "dependent_*.ssn": _own(".tax_id"),
    "dependent_*.relationship": _facts(".relation") + _ask("relationship_word"),
    "dependent_*.lived_with_you": _calc(".lived_with_you"),
    "dependent_*.child_tax_credit dependent_*.credit_for_other_dependents": _calc(
        ".can_be_claimed .lived_with_you .birth_date .relation .has_ssn .has_itin_or_atin .us_status"),
}
_DEPENDENTS_1040 = {
    **_DEPENDENTS, "dependent_*.lived_with_you_in_us": _calc(".lived_with_you_in_us"),
    "dependent_*.full_time_student": _calc(".full_time_student") + _ask("full_time_student"),
    "dependent_*.permanently_disabled": _calc(".permanently_disabled") + _ask("permanently_disabled"),
    "mfs_hoh_lived_apart": _calc("taxpayer.apart_last_six_months taxpayer.separated_from_spouse") + _ask("separated_from_spouse"),
}
_ON_BOTH = {
    "digital_assets.*": _ask("digital_assets"),
    "special_processing.section_301_9100_2 special_processing.combat_zone*": _never("not_covered"),
    "1h.type 3c.* 4c.* 5c.* 7b.includes_childs_capital_gain 16.*": _never("not_covered"),
    "35a.form_8888": _never("not_offered"),
    "third_party_designee.*": _never("designee"),
}
_EIC = ("taxpayer.ssn_valid_for_work spouse.ssn_valid_for_work taxpayer.main_home_in_us spouse.main_home_in_us "
        "taxpayer.eic_child_of_another spouse.eic_child_of_another taxpayer.eic_disallowed_before")
_STUDENT = {"23.*": _calc(".aotc_claimed_four_years"), "24.*": _calc(".half_time_toward_degree"),
            "25.*": _calc(".finished_four_years"), "26.*": _calc(".drug_felony")}
_WORK = _calc("taxpayer.citizen_or_work_authorized") + _ask("citizen_or_work_authorized")
_SPOUSE_WORK = _calc("spouse.citizen_or_work_authorized") + _ask("citizen_or_work_authorized")
_BASIS = "@12 @5 @applicable_8949_checkbox @2_short_term @2_long_term @1b @1c"  # a broker need not name the term
_LAST_ENTRY = _scope("on_schedule_oi") + _facts(".visa_periods .presence") + _ask("last_entry")

_IN_BOTH_YEARS: dict[str, dict[str, Rules]] = {
    R: {
        "fiscal_year.*": _never("calendar_year"),
        **_ME, **_ADDRESS, **_MARKED, **_ON_BOTH, **_DEPENDENTS_1040, **_BANK, **_SIGNER, **_STATUS,
        **_SPOUSE_NUMBER,
        "special_processing.deceased special_processing.spouse_deceased_*": _calc("taxpayer.spouse_died_on")
            + _ask("spouse_died_on"),
        "special_processing.deceased_*": _never("filer_is_alive"),
        "spouse.first_name": _own("spouse.first", "joint"), "spouse.last_name": _own("spouse.last", "joint"),
        "spouse.occupation": _own("spouse.occupation", "signed joint"),
        "spouse.identity_protection_pin": _own("spouse.ip_pin", "signed joint"),
        "main_home_in_us": _calc("taxpayer.main_home_in_us spouse.main_home_in_us") + _facts(
            "dependent_*.lived_with_you_in_us") + _ask("main_home_in_us"),
        "presidential_campaign.*": _ask("presidential_fund"),
        "filing_status.mfs_spouse_name": _own("spouse.full", "separate"),
        "filing_status.hoh_qss_child_name": _own(".full") + _pen("qualifying_child_name"),
        "filing_status.nra_spouse_election": _calc(
            "taxpayer.joint_choice spouse.joint_choice taxpayer.earlier_joint_choice"),
        "filing_status.nra_spouse_name": _own(".full"),  # the spouse, the filer, or both of them
        "6c 6d 27b": _never("not_covered"), "7b.schedule_d_not_required": _calc("f1040.7a"),
        "12a.you_dependent": _calc("taxpayer.claimed_as_dependent"),
        "12a.spouse_dependent": _calc("spouse.claimed_as_dependent"),
        "12b": _calc("taxpayer.spouse_itemizes"), "12c": _calc(_RESIDENCY),
        # On a return without the spouse the boxes for the spouse rest on an answer more: i1040 p. 33, and for a head of
        # household Pub. 501 (2025) p. 23.
        "12d.you_born_before_jan_2_*": _calc("taxpayer.birth_date"), "12d.you_blind": _calc("taxpayer.blind"),
        "12d.spouse_born_before_jan_2_*": _calc("spouse.birth_date taxpayer.spouse_no_income_not_filing"),
        "12d.spouse_blind": _calc("spouse.blind taxpayer.spouse_no_income_not_filing"),
        "26.former_spouse_ssn": _pen("former_spouse_number"),
        "27c": _calc(_EIC),
    },
    NR: {
        "other_tax_year.*": _never("calendar_year"),
        **_ME, **_ADDRESS, **_MARKED, **_ON_BOTH, **_BANK, **_SIGNER,
        "special_processing.deceased special_processing.deceased_*": _never("filer_is_alive"),
        "special_processing.spouse_deceased_*": _never("no_joint_return"),
        "filing_status.single filing_status.married_filing_separately": _calc("taxpayer.filing_status"),
        # its scopes refuse a surviving spouse's rate, an estate and a trust
        "filing_status.qualifying_surviving_spouse filing_status.estate filing_status.trust filing_status.qss_child_name":
            _never("not_covered"),
        "7b.schedule_d_not_required": _never("not_covered"), "35e": _never("not_offered"),
    },
    "sched_1": {**_ID, "2b 4.* 7.repaid 14.* 19b 19c 20.* 24z.type": _never("not_covered"),
                "8z.type": _calc("sched_1.8z") + _never("not_covered")},  # wages that a treaty exempts for a resident
    "sched_1a": _ID,
    "sched_2": {**_ID, "1e.* 1f.* 1y.type 4.*": _never("not_covered")},
    "sched_3": {**_ID, "6z.type 13z.type": _never("not_covered")},
    "sched_a": {**_ID, "5a.general_sales_tax": _never("not_offered"),
                "6.type 8.mortgage_not_for_home 8b.payee": _never("not_covered")},
    "sched_a_nr": _ID,
    "sched_b": {
        **_ID, "interest_*.payer dividend_*.payer": _facts("@payer"),
        "7a.yes 7a.no": _calc("taxpayer.foreign_accounts"), "7a.fincen.*": _calc(
            "@highest_balance @deposit_amount taxpayer.foreign_accounts_all_entered taxpayer.foreign_accounts_over_10000"),
        "7b 7b.continued": _calc("taxpayer.foreign_accounts_all_entered") + _ask("foreign_account_countries"),
        "8.yes": _never("not_covered"), "8.no": _calc("taxpayer.foreign_trust"),
    },
    "sched_d": {**_ID, "qof.yes": _never("not_covered"), "qof.no": _calc("taxpayer.sales_adjustments taxpayer.other_items"),
                "17.*": _calc("sched_d.15 sched_d.16"), "20.*": _calc("sched_d.18 sched_d.19"), "22.*": _calc("f1040.3a")},
    NEC: {**_ID, "d.rate e.rate": _calc("taxpayer.treaty_investment_rates taxpayer.citizenship"),
          "12.type 12.type_continued": _never("not_covered"),
          "16.*.a": _facts("@1a"), "16.*.b": _facts("@1b"), "16.*.c": _facts("@1c")},
    OI: {
        **_ID,
        "a": _calc("taxpayer.citizenship") + _ask("other_citizenships"), "b": _ask("tax_residence"),
        "c.*": _facts("taxpayer.green_card_since") + _ask("green_card_applied"), "d1.*": _ask("us_citizen_before"),
        "d2.*": _facts("taxpayer.green_card_since") + _ask("green_card_before"),
        "e": _calc("taxpayer.visa_periods") + _facts("taxpayer.citizenship taxpayer.green_card_since")
             + _ask("visa_on_last_day"),
        "f.*": _calc("taxpayer.visa_periods") + _facts("taxpayer.green_card_since") + _ask("visa_changes"),
        "g.canada g.mexico": _ask("regular_commuter"), "g.visit_*": _calc("taxpayer.presence") + _ask("visits"),
        "h.*": _calc("taxpayer.presence") + _ask("days_present"),
        "i.*": _calc("taxpayer.filed_forms") + _ask("last_return"),
        "j.yes j.grantor.*": _never("not_covered"), "j.no": _scope("not_a_trust"),
        "k.yes k.no": _calc("f1040.1a f1040nr.1a f1040nr.1k taxpayer.other_items"),
        "k.alt_method.yes": _never("not_covered"), "k.alt_method.no": _scope("work_only_in_us"),
        "treaty_*.country": _calc("taxpayer.citizenship"),
        "treaty_*.article": _calc("taxpayer.treaty_exemption taxpayer.treaty_investment_rates taxpayer.citizenship"),
        "treaty_*.months_claimed": _calc("taxpayer.first_entry") + _ask("treaty_months_claimed"),
        "l2.*": _ask("treaty_taxed_abroad"), "l3.*": _ask("treaty_competent_authority"),
        "m1 m2": _never("not_covered"),
    },
    "sched_8812": {**_ID, "12.no": _never("not_covered"), "12.yes": _calc("sched_8812.8 sched_8812.11"),
                   "19.*": _calc("sched_8812.18a"), "20.next.*": _calc("sched_8812.16b sched_8812.20")},
    "f2441": {
        **_ID, "mfs_exception student_or_disabled 22.yes": _never("not_covered"),
        "care_providers.more_than_three care_provider_*": _pen("care_providers"),
        "qualifying_persons.more_than_three": _calc("taxpayer.dependents"),
        "qualifying_person_*.first_name": _own(".first"), "qualifying_person_*.last_name": _own(".last"),
        "qualifying_person_*.ssn": _own(".tax_id"), "qualifying_person_*.disabled": _calc(".unable_to_care_for_self"),
        "8": _facts("f2441.7"), "22.no": _calc("taxpayer.other_items"),
    },
    "f8863": {
        "name name_p2": _own("couple.full"), "ssn_area ssn_group ssn_serial ssn_p2_*": _own("taxpayer.tax_id"),
        "6.*": _facts("f8863.4 f8863.5"), "17.*": _facts("f8863.15 f8863.16"),
        "7.box": _calc(
            "taxpayer.birth_date taxpayer.full_time_student taxpayer.earned_over_half_support taxpayer.parent_alive"),
        "20": _own(".full"), "21.*": _own(".tax_id"),
        "22a.name 22a.address 22a.q2.* 22a.q3.* 22b.name 22b.address 22b.q2.* 22b.q3.*": _ask("schools"),
        "22a.ein.* 22b.ein.*": _pen("school_ein"), **_STUDENT,
    },
    "f8949": {
        **_ID, "page2_name": _own("couple.full"), "page2_identifying_number": _own("taxpayer.tax_id"),
        "short_term.box.a short_term.box.b long_term.box.d long_term.box.e": _calc(_BASIS),
        "short_term.box.[cghi] long_term.box.[fjkl]": _never("not_covered"),
        "*_term.1.*.a": _facts("@1a"), "*_term.1.*.b": _facts("@1b"), "*_term.1.*.c": _facts("@1c"),
        "*_term.1.*.f": _facts(  # box 2: of the Form 3921 or 3922 behind the cost
            ".adjusted_cost .share_value .share_count .share_split .taxed_as_pay .replacement_shares .split_in_the_year .split_day .wash_sale_in_cost .earlier_wash_sale .last_year_loss_in_every_share .taken_last_year .same_company @2 @1g"),
    },
    "f8959": _ID,
    # of its lines the calculator has those for the dividends of real estate funds: no business, and no trust
    "f8995": {**_ID, "1.*": _never("not_covered")},
    "f8960": {**_ID, "elections.section_6013?": _calc("taxpayer.investment_tax_together taxpayer.investment_tax_together_before"),
              "elections.regulations_1411_10g": _never("not_covered")},
    S8843: {
        "tax_period.*": _never("calendar_year"), "name.first": _own(".first"), "name.last": _own(".last"),
        "identifying_number": _own(".tax_id"), "home_country_address mailing_address": _never("goes_with_return"),
        "1a": _LAST_ENTRY, "1b": _facts(".visa_periods .green_card_since") + _ask("visa_on_last_day"),
        "2": _facts(".citizenship") + _ask("citizenship") + _ask("other_citizenships"),
        "3a": _ask("passport_country"), "3b": _pen("passport_number"),
        "4a.*": _facts(".presence") + _ask("days_present"),
        "4b": _facts(".presence .visa_periods .green_card_since") + _ask("days_present")
              + _ask("days_excluded"),
        "5": _ask("teaching_institution"), "6 10": _ask("program_director"), "9": _ask("school"),
        "7.* 11.* 8.* 12.*": _facts(".visa_periods"),
        "13.*": _ask("green_card_steps"), "14": _ask("green_card_steps_explained"),
        "15 16 17a 17b 17c 18.*": _never("not_covered"),
    },
}
_IN_ONE_YEAR: dict[int, dict[str, dict[str, Rules]]] = {
    2025: {
        R: {"28.do_not_claim_actc": _never("not_offered")},
        # its scopes refuse a dependent
        NR: {"28.do_not_claim_actc": _never("not_offered"), "dependents.more_than_four dependent_*": _never("not_covered")},
        X: {
            "amended_year": _scope("tax_year"), "fiscal_year_ended": _never("calendar_year"),
            **_ME, **_ADDRESS, **_DEPENDENTS_1040, **_SIGNER, **_STATUS, **_SPOUSE_NUMBER,
            "spouse.first_name": _own("spouse.first", "joint"), "spouse.last_name": _own("spouse.last", "joint"),
            "spouse_occupation": _own("spouse.occupation", "signed joint"),
            "spouse_identity_protection_pin": _own("spouse.ip_pin", "signed joint"),
            "presidential_campaign.* 23.estimated_tax_year": _never("not_offered"),
            "filing_status.spouse_or_qualifying_person_name": (
                _own("spouse.full", "separate") + _own(".full") + _pen("qualifying_child_name")),
            "1.nol_carryback 7.gbc_carryback 15.form_8885": _never("not_covered"),
            "6.method": _calc("f1040.16"), "15.schedule_8812": _calc("f1040.28"), "15.form_8863": _calc("f1040.29"),
            # credits that no scope computes: only the return as it was filed can have them
            "15.form_2439": _calc("sched_3.13a"), "15.form_4136": _calc("sched_3.12"), "15.form_8962": _calc("sched_3.9"),
            "15.other 15.other_specify": _calc("f1040.30 sched_3.13b sched_3.13z"),
            "explanation": _facts("explanation") + _ask("change_reason"),
            "preparer.*": _never("preparer"),
        },
        "sched_1a": {"22a.i": _pen("vehicle_number"), "22b.i": _never("one_entry")},
        "sched_2": {"8.not_required 17a.type 17z.type": _never("not_covered")},
        "sched_a": {"16.type": _never("not_covered"), "18": _never("not_offered")},
        "sched_a_nr": {"7.type": _never("not_covered")},
    },
    2026: {
        R: {"citizen_or_work_authorized.you.*": _WORK, "citizen_or_work_authorized.spouse.*": _SPOUSE_WORK},
        NR: {"citizen_or_work_authorized.*": _WORK, **_DEPENDENTS},
        "sched_1a": {
            # a row for each employer; lines 6 and 18 are for a business and for pay on a Form 1099
            "4?.i": _calc("@payer") + _pen("tips_by_employer"), "4?.ii": _pen("employer_number") + _pen("tips_by_employer"),
            "16?.i": _calc("@payer"), "16?.ii": _pen("employer_number"), "6?.* 18?.*": _never("not_covered"),
            # the calculator asks for the interest on a new car alone, and one with final assembly in the United States
            "28a.i": _pen("vehicle_number"), "28a.*.yes": _calc("taxpayer.car_loan_interest"),
            "28a.*.no": _never("not_covered"), "28b.*": _never("one_entry"),
        },
        "sched_2": {"5.not_required 13a.type 13z.type": _never("not_covered")},
        "sched_3a": {
            **_ID, "6.*": _calc("sched_3a.2 sched_3a.5"), "7.yes": _calc("sched_3a.6"), "7.no": _never("not_offered"),
            "8.*": _calc("taxpayer.citizen_or_qualified_alien"),
        },
        "sched_a": {"17a.winnings_on_sched_c_or_e": _never("not_covered"), "18.*": _calc("f1040.11b f1040.13a"),
                    "19": _never("not_offered")},
        "sched_a_nr": {"8a.winnings_on_sched_c_or_e": _never("not_covered"), "9.*": _calc("f1040nr.11b f1040nr.13a")},
        S8843: {"1a": _LAST_ENTRY + _pen("information_on_1040nr")},
        "f8995": {"20": _never("not_covered")},
    },
}
CELL_RULES: dict[int, dict[str, dict[str, Rules]]] = {
    year: {pack: {**_IN_BOTH_YEARS.get(pack, {}), **own.get(pack, {})} for pack in {**_IN_BOTH_YEARS, **own}}
    for year, own in _IN_ONE_YEAR.items()}

# Attachment Sequence No., as printed at the top right of each form. The main forms have none. The test reads them there.
_NUMBERS = {
    "sched_1": "01", "sched_1a": "1A", "sched_2": "02", "sched_3": "03", "sched_a": "07", "sched_a_nr": "7A", NEC: "7B",
    OI: "7C", "sched_b": "08", "sched_d": "12", "f8949": "12A", "f2441": "21", "sched_8812": "47", "f8863": "50",
    "f8995": "55", "f8959": "71", "f8960": "72", S8843: "102",
}
SEQUENCE: dict[int, dict[str, str]] = {2025: _NUMBERS, 2026: {**_NUMBERS, "sched_3a": "3A"}}
_EIC_SEQUENCE = {2025: "43", 2026: "43"}  # Schedule EIC, which has no pack
_FORM_2120_SEQUENCE = "114"  # Form 2120 (Rev. December 2025), for every year
_FORM_8938_SEQUENCE = "938"  # Form 8938 (Rev. December 2026) and the one before

# Points of width and lines of text in the cells whose words can be long, as measured on the blanks. All of them print
# Helvetica Bold, in the size of _SIZE.
ROOM: dict[int, dict[str, dict[str, tuple[float, int]]]] = {2025: {
    R: {"dependent_*.relationship": (106.2, 1)},
    X: {"dependent_*.relationship": (106.2, 1), "15.other_specify": (79.2, 1), "explanation": (511.2, 17)},
    "sched_b": {"dividend_1.payer": (259.2, 1), "interest_*.payer dividend_*.payer": (331.2, 1), "7b": (252.0, 1),
                "7b.continued": (396.0, 1)},
    NEC: {"16.*.a": (178.2, 1)},
    OI: {"a b": (208.8, 1), "e": (244.8, 1), "f.details": (172.8, 1)},
    "f8863": {"22?.name": (265.4, 1), "22?.address": (265.4, 2)},
    "f8949": {"*.a": (136.1, 2)},
    S8843: {"1a": (156.2, 1), "1b": (511.2, 1), "2": (234.2, 1), "3a": (306.2, 1), "5 6 9 10 14": (511.2, 2)},
}, 2026: {
    R: {"dependent_*.relationship": (106.0, 1)},
    NR: {"dependent_*.relationship": (106.0, 1)},
    "sched_1a": {"4?.i": (222.2, 1), "16?.i": (366.2, 1)},
    "sched_b": {"dividend_1.payer": (259.2, 1), "interest_*.payer dividend_*.payer": (331.2, 1), "7b": (252.0, 1),
                "7b.continued": (396.0, 1)},
    NEC: {"16.*.a": (178.2, 1)},
    OI: {"a b": (208.8, 1), "e": (244.8, 1), "f.details": (172.8, 1)},
    "f8863": {"22?.name": (265.4, 1), "22?.address": (265.4, 2)},
    "f8949": {"*.a": (136.1, 2)},
    S8843: {"1a": (158.4, 1), "1b": (511.2, 1), "2": (237.6, 1), "3a": (309.6, 1), "5 6 9 10 14": (511.2, 2)},
}}
_SIZE = {2025: dict.fromkeys(ROOM[2025], 8), 2026: {**dict.fromkeys(ROOM[2026], 9), "f8949": 8}}  # points; a draft has 8 still

# The official page behind a question, a page of our own, a job for the pen or a scope fact.
_ON_SHARES = {  # the instructions of 2025 are the last ones
    "i8949": ("Instructions for Form 8949 (2025)", "https://www.irs.gov/pub/irs-prior/i8949--2025.pdf"),
    "reg83": ("26 CFR 1.83-4(b)(1)", "https://www.ecfr.gov/current/title-26/section-1.83-4"),
    "reg421": ("26 CFR 1.421-2(b)(1)", "https://www.ecfr.gov/current/title-26/section-1.421-2"),
    "reg6045": ("26 CFR 1.6045-1(d)(6)(ii)(A)", "https://www.ecfr.gov/current/title-26/section-1.6045-1"),
}
_DOCUMENTS = {2025: {
    "i1040": ("Instructions for Form 1040 (2025)", "https://www.irs.gov/pub/irs-prior/i1040gi--2025.pdf"),
    "i1040nr": ("Instructions for Form 1040-NR (2025)", "https://www.irs.gov/pub/irs-prior/i1040nr--2025.pdf"),
    "p519": ("Pub. 519 (2025)", "https://www.irs.gov/pub/irs-prior/p519--2025.pdf"),
    "f8843": ("Form 8843 (2025)", "https://www.irs.gov/pub/irs-prior/f8843--2025.pdf"),
    "i1040sb": ("Instructions for Schedule B (Form 1040) (2025)", "https://www.irs.gov/pub/irs-prior/i1040sb--2025.pdf"),
    "i8863": ("Instructions for Form 8863 (2025)", "https://www.irs.gov/pub/irs-prior/i8863--2025.pdf"),
    "i1040x": ("Instructions for Form 1040-X (Rev. December 2025)", "https://www.irs.gov/pub/irs-pdf/i1040x.pdf"),
    "reg": ("26 CFR 301.7701(b)-4(c)(3)(v)(C)", "https://www.ecfr.gov/current/title-26/section-301.7701(b)-4"),
    "reg6013": ("26 CFR 1.6013-6(a)(4)", "https://www.ecfr.gov/current/title-26/section-1.6013-6"),
    **_ON_SHARES,
}, 2026: {
    "i1040": ("DRAFT Instructions for Form 1040 (2026), Nov 24, 2026", "https://www.irs.gov/pub/irs-dft/i1040gi--dft.pdf"),
    "i1040nr": ("DRAFT Instructions for Form 1040-NR (2026), Dec 10, 2026",
                "https://www.irs.gov/pub/irs-dft/i1040nr--dft.pdf"),
    "p519": ("Pub. 519 (2025)", "https://www.irs.gov/pub/irs-prior/p519--2025.pdf"),  # there is none for 2026 yet
    "f8843": ("Form 8843 (2026)", "https://www.irs.gov/pub/irs-prior/f8843--2026.pdf"),
    "i1040sb": ("Instructions for Schedule B (Form 1040) (2026)", "https://www.irs.gov/pub/irs-prior/i1040sb--2026.pdf"),
    "i8863": ("DRAFT Instructions for Form 8863 (2026), Sep 11, 2026", "https://www.irs.gov/pub/irs-dft/i8863--dft.pdf"),
    "reg": ("26 CFR 301.7701(b)-4(c)(3)(v)(C)", "https://www.ecfr.gov/current/title-26/section-301.7701(b)-4"),
    "reg6013": ("26 CFR 1.6013-6(a)(4)", "https://www.ecfr.gov/current/title-26/section-1.6013-6"),
    **_ON_SHARES,
}}
_PAGES = {2025: {  # and those of Form 1040-X, which no other year has here
    "main_home_in_us": "i1040 13", "presidential_fund": "i1040 13", "separated_from_spouse": "i1040 44",
    "spouse_has_tax_id": "i1040 14", "spouse_died_on": "i1040 12", "relationship_word": "i1040 17",
    "full_time_student": "i1040 17", "permanently_disabled": "i1040 17", "foreign_account_countries": "i1040sb 3",
    "schools": "i8863 8", "dependents_changed": "i1040x 10", "change_reason": "i1040x 10", "digital_assets": "i1040 16",
    **dict.fromkeys(("other_citizenships", "tax_residence", "green_card_applied", "us_citizen_before", "green_card_before",
                     "visa_on_last_day", "visa_changes", "visits", "regular_commuter", "days_present", "last_return"),
                    "i1040nr 45"),
    **dict.fromkeys(("treaty_months_claimed", "treaty_taxed_abroad", "treaty_competent_authority"), "i1040nr 46"),
    **dict.fromkeys(("passport_country", "days_excluded", "school", "program_director", "teaching_institution",
                     "green_card_steps", "green_card_steps_explained"), "f8843 1"),
    "last_entry": "f8843 3", "citizenship": "f8843 1", "arrived_to_study_on": "p519 80", "treaty_claimed_before": "p519 82",
    "services_described": "i1040nr 18",
    "joint_choice": "p519 12; p519 13; reg6013", "share_cost": "i8949 6; i8949 10; reg83; reg421; reg6045",
    "first_year_choice": "p519 11; reg", "treaty_wages": "i1040nr 18", "treaty_rates": "i1040nr 46",
    "status_changes": "i1040nr 45", "visa_types": "f8843 1", "foreign_accounts": "i1040sb 3", "more_payers": "i1040sb 1", "explanation": "i1040x 7",
    "deductions_by_period": "p519 46",
    "not_a_trust": "i1040nr 45", "work_only_in_us": "i1040nr 45", "amended_return": "i1040x 2", "tax_year": "i1040x 6",
    "on_schedule_oi": "f8843 3",
}, 2026: {
    "main_home_in_us": "i1040 16", "presidential_fund": "i1040 16", "separated_from_spouse": "i1040 49",
    "spouse_has_tax_id": "i1040 17", "spouse_died_on": "i1040 15", "relationship_word": "i1040 21",
    "full_time_student": "i1040 20", "permanently_disabled": "i1040 20", "foreign_account_countries": "i1040sb 3",
    "schools": "i8863 8", "digital_assets": "i1040 19", "citizen_or_work_authorized": "i1040 19",
    **dict.fromkeys(("other_citizenships", "tax_residence", "green_card_applied", "us_citizen_before", "green_card_before",
                     "visa_on_last_day", "visa_changes"), "i1040nr 49"),
    **dict.fromkeys(("visits", "regular_commuter", "days_present", "last_return", "treaty_months_claimed"), "i1040nr 50"),
    **dict.fromkeys(("treaty_taxed_abroad", "treaty_competent_authority"), "i1040nr 51"),
    **dict.fromkeys(("passport_country", "days_excluded", "school", "program_director", "teaching_institution",
                     "green_card_steps", "green_card_steps_explained"), "f8843 1"),
    "last_entry": "f8843 3", "citizenship": "f8843 1", "arrived_to_study_on": "p519 80", "treaty_claimed_before": "p519 82",
    "services_described": "i1040nr 19",
    "joint_choice": "p519 12; p519 13; reg6013", "share_cost": "i8949 6; i8949 10; reg83; reg421; reg6045",
    "first_year_choice": "p519 11; reg", "treaty_wages": "i1040nr 19", "treaty_rates": "i1040nr 51",
    "status_changes": "i1040nr 49", "visa_types": "f8843 1", "foreign_accounts": "i1040sb 3", "more_payers": "i1040sb 1", "deductions_by_period": "p519 46",
    "not_a_trust": "i1040nr 50", "work_only_in_us": "i1040nr 50", "on_schedule_oi": "f8843 3",
}}

# What the questionnaire and the calculator were told that a page of our own says again.
_RESTS_ON = {
    "first_year_choice": "taxpayer.presence taxpayer.visa_periods",
    "joint_choice": "taxpayer.joint_choice spouse.joint_choice taxpayer.earlier_joint_choice taxpayer.presence spouse.presence "
                    "taxpayer.visa_periods spouse.visa_periods taxpayer.green_card_since spouse.green_card_since",
    "treaty_wages": "taxpayer.citizenship taxpayer.visa_periods taxpayer.first_entry taxpayer.treaty_exemption",
    "treaty_rates": "taxpayer.citizenship taxpayer.treaty_investment_rates taxpayer.birth_date",
    "visits": "taxpayer.presence", "status_changes": "taxpayer.visa_periods taxpayer.green_card_since",
    "visa_types": "taxpayer.visa_periods", "deductions_by_period": "taxpayer.presence taxpayer.visa_periods"}

_WORDS = {"child": "Child", "stepchild": "Stepchild", "foster_child": "Foster child", "grandchild": "Grandchild",
          "sibling": "Sibling", "niece_or_nephew": "Niece or nephew", "parent": "Parent", "grandparent": "Grandparent"}
# What the questionnaire offers, and offered once, is a choice and no word of the person.
_CHOICES = {*RELATIONS, "other_relative"}
_GREEN_CARD = "lawful permanent resident"
_SEE_PAGE = "See attached statement"
_PEN_LINE = "_" * 60


@functools.lru_cache(maxsize=64)
def cell_rules(year: int, pack: str) -> dict[str, Rules]:
    """The rules of every text cell and checkbox of a pack, by line. The first pattern that fits a line has it."""
    patterns = [(names.split(), rules) for names, rules in CELL_RULES[year][pack].items()]
    out: dict[str, Rules] = {}
    for field in federal_pack(pack, year).fields:
        found = next((rules for names, rules in patterns if any(fnmatchcase(field.line, n) for n in names)), None)
        if field.type != "money" and found is not None:
            out[field.line] = found
    return out


# ── words on paper ───────────────────────────────────────────────────────────
def _full(day: str) -> str:
    return date.fromisoformat(day).strftime("%m/%d/%Y")


def _spelled(day: str) -> str:
    found = date.fromisoformat(day)
    return f"{found:%B} {found.day}, {found.year}"


def _day_before(day: str) -> str:
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


# Both measured on every letter that can be printed, as pdfium sets it in a cell. The font of the entries has no width for
# these few, and they come out wider than the filler and ``advance`` count: points at 8 pt.
_WIDER = {"\u00b2": 1.35, "\u00b9": 1.33, "\u00b3": 1.33}
# No line is broken before a word that begins with one of these marks (the word before it comes along to the next line), and
# none after an opening bracket. That one can be broken at some marks inside a word is left out: it only makes room.
_BREAK = re.compile(r"""(?<![(\[{]) (?![-'"./,;:!?)\]}\u00b4\u00b8])""")


def _advance(text: str, size: float = 8) -> float:
    return advance(text, size, bold=True) + sum(_WIDER.get(letter, 0) for letter in text) * size / 8


def _wrapped(text: str, width: float, size: float = 8) -> int:
    """How many lines the text takes. What cannot be broken and is wider than the cell never fits."""
    lines = 0
    for paragraph in text.split("\n"):
        lines, used = lines + 1, ""
        for words in _BREAK.split(" ".join(paragraph.split())):
            if _advance(words, size) > width:
                return 1000
            if used and _advance(f"{used} {words}", size) > width:
                lines, used = lines + 1, ""
            used = f"{used} {words}".strip()
    return lines


def _printable(text: str) -> bool:
    from taxfill_core.packet_pdf import unprintable  # it loads pdfium, which nothing else here needs

    return not unprintable(text)


@functools.lru_cache(maxsize=64)
def _lines(pack: str, year: int) -> dict[str, int | None]:
    """Every line of a pack, with the most letters it takes."""
    return {field.line: field.maxlen for field in federal_pack(pack, year).fields}


def _fits(year: int, pack: str, line: str, text: str) -> bool:
    from taxfill_core.packet_pdf import _plain

    if not _printable(text) or len(text := _plain(text)) > (_lines(pack, year)[line] or len(text)):
        return False
    for names, (width, lines) in ROOM[year].get(pack, {}).items():
        if any(fnmatchcase(line, name) for name in names.split()):
            size = _SIZE[year][pack]
            if lines == 1:
                width -= _advance(text, size) - advance(text, size, bold=True)
                return bool(fit(text, [WidgetBox(width, size, bold=True)]).fits)
            return _wrapped(text, width - 6, size) <= lines  # a cell with several lines has a padding inside its border
    return True


# ── putting the sheets together ──────────────────────────────────────────────
def build_packet(
    goal: Goal, facts: ReturnFacts, computed: ComputedReturn | None, *, paper: PaperAnswers,
    amendment: AmendmentDraft | None = None, filed: FiledReturn | None = None, explanation: str | None = None,
    profile: Profile | None = None,
) -> Packet:
    """The sheets that go together for ``goal``, in order, and what each cell of them says or waits for.

    ``compare`` is the recomputed return as it would be filed, and so is ``estimate``. A year that nobody can file yet
    (ESTIMATE_YEARS) has ``estimate`` alone, with nothing in it to sign. ``amend`` needs ``amendment`` and ``filed``;
    ``explanation`` is the person's own Part II of Form 1040-X. ``profile`` is the questionnaire's, for what the calculator
    has no use for: which form was filed last, when a spouse died, and a green card that came after the year. Raises
    :class:`PacketError`: ``year_not_covered``, or ``amendment_incomplete`` with every reason the draft gives, also where
    nothing could be recomputed and ``computed`` is None."""
    known = computed or facts
    if known is not None and (known.year not in CELL_RULES or known.year in ESTIMATE_YEARS and goal != "estimate"):
        raise PacketError("year_not_covered", year=known.year)
    if goal != "amend":
        amendment = explanation = None
    elif computed is None or amendment is None or filed is None or amendment.result is None:
        missing = amendment.missing if amendment is not None else []
        raise PacketError("amendment_incomplete", missing=[reason.model_dump(mode="json") for reason in missing])
    return _Builder(goal, facts, computed, paper, amendment, filed, profile).build(explanation)


def instructions(document: str, year: int) -> tuple[str, str]:
    """Title and address of an official document of the year: "i1040nr"."""
    return _DOCUMENTS[year][document]


def _cite(year: int, code: str) -> list[Citation]:
    out = []
    for place in filter(None, _PAGES[year].get(code, "").split("; ")):
        document, _, page = place.partition(" ")
        title, url = _DOCUMENTS[year][document]
        out.append(Citation(source=f"{title}, p. {page}" if page else title, url=url))
    return out


def _told(*questions: str) -> CellSource:
    return CellSource(kind="answer", inputs=[Ref(question=question) for question in questions])


# What the residency was settled on, by the names of the questions behind it.
_SETTLED_ON = {"visa_periods": "visa_periods", "presence": "days_by_year", "green_card_since": "lpr_start",
               "first_entry": "first_us_entry", "filed_forms": "prior_year_return_form"}
# Form 1040-X: the lines of the return that a line takes over, and the steps printed on its own face.
_X_FROM = {**dict(CROSSWALK), "5": ("f1040.taxable_income",), "8": ("f1040.tax_after_credits",), "11": ("f1040.total_tax",),
           "18": ("f1040.overpaid",)}
_X_STEPS = {
    "3": ("subtract", "1", "2"), "5": ("subtract_not_below_zero", "3", "4a", "4b"),
    "8": ("subtract_not_below_zero", "6", "7"), "11": ("add", "8", "10"), "17": ("add", "12", "13", "14", "15", "16"),
    "19": ("subtract", "17", "18"), "20": ("subtract_not_below_zero", "11", "19"),
    "21": ("subtract_not_below_zero", "19", "11"), "22": ("subtract", "21", "23"),
}
_METHODS = {"tax_table": "Table", "tax_schedule": "TCW", "capital_gain_worksheet": "QDCGTW"}  # Form 1040-X line 6 (p. 8)
_ON_SHARE_COST = tuple(_WHY[code].partition("{")[0] for code in ("share_cost_as_printed", "share_pay_not_on_return", "wash_sale_not_on_return"))
_NEW_STATUS = "Changing the filing status"  # "In Part II of Form 1040-X, you should state" this (i1040x p. 6)
# More reasons for Part II, after the examples of i1040x p. 10, by the lines of the return where there is more than before.
_REASONS = {
    "1a 25a": "I received another Form W-2 after I filed my return.",
    "2b 3b 25b": "I received another Form 1099 after I filed my return.",
    "19 28": "I forgot to claim the child tax credit or the credit for other dependents.",
}
_NO_TREATY = ("I did not claim the exemption under article {articles} of the income tax treaty between the United States and "
              "{treaty} on my original return.")
_TREATY_NAMES = {"china": "the People's Republic of China", "korea": "the Republic of Korea"}
# Form 8233, line 14: for a student the statements of Pub. 519 (2025), App. A (pp. 80 and 82), told of a year that is over;
# for Canada its Art. XV(2)(a).
_PERSONAL_SERVICES = (
    "I received compensation for personal services performed in the United States. This compensation qualifies for "
    "exemption from federal income tax under the tax treaty between the United States and {treaty} in an amount not in "
    "excess of ${limit:,} for any tax year.")
_TREATY_FACTS = {
    "china": (
        "I was a resident of {treaty} on the date of my arrival in the United States. I am not a U.S. citizen.",
        "I was present in the United States solely for the purpose of my education or training when I earned this pay.",
        _PERSONAL_SERVICES,
        "I arrived in the United States on the date above. I am claiming this exemption only for such period of time as is "
        "reasonably necessary to complete the education or training."),
    "korea": (
        "I was a resident of {treaty} on the date of my arrival in the United States. I am not a U.S. citizen. I have not "
        "been lawfully accorded the privilege of residing permanently in the United States as an immigrant.",
        "I was temporarily present in the United States for the primary purpose of studying at the school named above when "
        "I earned this pay.",
        _PERSONAL_SERVICES,
        "I arrived in the United States on the date above. The treaty exemption is available only for compensation paid "
        "during a period of 5 tax years beginning with the tax year that includes my arrival date."),
    "canada": (
        "I was a resident of {treaty} when I earned this pay. I am not a U.S. citizen.",
        "My pay for work in the United States in {year}, from all employers together, was not more than ${limit:,} in U.S. "
        "currency."),
}
_INCOME_WORDS = {
    "dividends": "Dividends", "interest": "Interest", "royalties_industrial": "Industrial royalties",
    "royalties_film_tv": "Motion picture or TV copyright royalties",
    "royalties_copyright": "Other royalties (copyrights, recording, publishing)"}


def _visa(status: str) -> str:
    """The type alone: "J-1" of "J-1 research scholar" (i1040nr p. 45, Item E)."""
    found = re.match(r"[A-Z]{1,2}-\d\w?(?= )", status)
    return found[0] if found else status


def _article(name: str) -> str:
    """"Art. 21(1) (students)" as a form wants it: "21(1)"."""
    return name.partition(" (")[0].removeprefix("Art. ")


def spouse_died_in(profile: Profile | None, year: int) -> int | None:
    """The year of a death before a joint return for ``year`` was made: then the other one signs alone (i1040 p. 12)."""
    died = profile.household.spouse_death_year if profile and profile.household else None
    return died.value if answered(died) and died.value in (year, year + 1) else None


def reason_given(draft: AmendmentDraft) -> bool:
    """The draft names the cost of shares from an employer, their pay or interest from a bank abroad that was left out, and
    nothing else: that is the whole reason."""
    given = [text for text in draft.explanation if text not in draft.result.explanation_points
             and not text.startswith("Amending Form 1040-NR")]  # the draft adds the year to that one
    return bool(given) and all(text.startswith((*_ON_SHARE_COST, "I left out interest of ")) for text in given)


class _Running(NamedTuple):
    """A paragraph with a count that goes on every day, and ``same``, what stays: :attr:`Statement.running`."""

    text: str
    same: int


class _Person:
    """The filer, or a spouse who has chosen with them to be treated as a resident: what settled the residency of each, without
    that choice. A return by choice needs a Form 8843 of either."""

    def __init__(self, name: str, facts: ReturnFacts, year: int, green: str | None = None):
        self.name, self.facts, self.year, self.country = name, facts, year, facts.residency.country
        self.given: dict[str, Any] = (facts.residency.result or {}).get("inputs") or {}
        self.stays = [(str(came), str(left)) for came, left in self.given.get("stays") or ()]
        # (start, end, status), an open end as a day nobody reaches. Schedule OI asks for what "ever" was, so a status of a
        # later year counts, but only one that has begun: the stays go up to today.
        begun = max([f"{year}-12-31", *(left for _, left in self.stays)])
        self.periods = sorted((str(p["start"]), str(p.get("end") or "9999-12-31"), str(p["status"]).strip())
                              for p in self.given.get("visa_periods") or () if str(p["start"]) <= begun)
        self.green: str | None = green or self.given.get("lpr_start")
        if self.green:  # it ends whatever status came before
            self.periods = [(start, min(end, _day_before(self.green)), status) for start, end, status in self.periods
                            if start < self.green] + [(self.green, "9999-12-31", _GREEN_CARD)]
        self.here: int | None = None  # the days of this year, once Schedule OI or Form 8843 has asked for what is missing

    def in_the_year(self) -> list[str]:
        """The visas of the year, in capitals."""
        return [status.upper() for _, status in self.held(f"{self.year}-01-01", f"{self.year}-12-31") if status != _GREEN_CARD]

    def held(self, first: str, last: str) -> list[tuple[str, str]]:
        """(start, status) of each status that reaches into these days."""
        return [(start, status) for start, end, status in self.periods if start <= last and end >= first]

    def kinds(self) -> list[tuple[str, str, str]]:
        """The periods by type of visa: time for practical training after the studies is one F-1 with them."""
        return [(run[0][0], run[-1][1], kind) for kind, found in groupby(self.periods, lambda period: _visa(period[2]))
                if (run := list(found))]

    def changes(self) -> list[tuple[str, str, str]]:
        """(before, after, day) of each change of status."""
        return [(was, now, day) for (*_, was), (day, _, now) in zip(self.periods, self.periods[1:]) if was != now]

    def entered_last(self) -> str | None:
        """The day of the last entry, if it is known: trips are asked only for the years that count."""
        day = max((came for came, _ in self.stays if came <= f"{self.year}-12-31"), default="")
        return day if day >= f"{self.year - 2}-01-01" else None


class _Builder:
    """One packet while it is put together. A method with the name of a pack adds what that form has besides figures; what is
    empty after it and has a personal rule waits for that detail."""

    def __init__(self, goal: Goal, facts: ReturnFacts, computed: ComputedReturn, paper: PaperAnswers,
                 draft: AmendmentDraft | None, filed: FiledReturn | None, profile: Profile | None):
        self.goal, self.facts, self.computed, self.paper = goal, facts, computed, paper
        self.draft, self.filed, self.profile = draft, filed, profile
        self.year, self.status = computed.year, computed.filing_status
        self.planning = self.year in ESTIMATE_YEARS  # nobody can file it yet: nothing to sign, and no job for the pen that must be
        self.main, other = (R, NR) if computed.form == "1040" else (NR, R)
        self.statement_form = other if other in computed.forms else None  # of a dual-status year
        self.boxes, self.entries = computed.boxes, computed.entries
        if self.statement_form == NR:  # its Schedule OI, which the calculator leaves out because it has no figure
            behind, words = Figures(self.year), {}
            nonresident._schedule_oi(behind, facts, [], words, [])  # no treaty items: a claim to them refuses in such a year
            self.boxes, self.entries = {**self.boxes, **behind.boxes}, {**self.entries, **words}
        self.noted = {note.code: note.params for note in computed.notes}
        # The list can have people who are no dependents. They have no row, so that row 2 may be the third person of the list.
        none = {note.params["person"] for note in computed.notes if note.code == "not_a_dependent"}
        self.dependents_listed = [person for i, _ in enumerate(facts.dependents, 1) if (person := f"dependent_{i}") not in none]
        self.first_day, self.last_day = f"{self.year}-01-01", f"{self.year}-12-31"
        self.short = functools.partial(nonresident._us_date, Figures(self.year))  # a day as item G of Schedule OI has room for
        self.choice = facts.by_choice
        # The residency of this year leaves out a green card of a later one.
        _, since = lpr_view(profile.identity if profile is not None else None, None)
        self.people = {ME: _Person(ME, facts, self.year, str(since) if since else None)}
        if self.choice is not None:
            self.people[SPOUSE] = _Person(
                SPOUSE, facts.model_copy(update={"residency": self.choice.own[SPOUSE]}), self.year)
        self.who = self.people[ME]  # whom the sheet that is being filled is about
        # The choice is made on this return, and not on an earlier one: the draft of an amended return says so.
        self.choosing = self.choice is not None and not self.choice.in_force and (
            draft is None or any(f"under section 6013({self.choice.section})" in reason for reason in draft.explanation))
        self.without_number = False  # a spouse who applies for a number with this return
        self.sheets: dict[str, Sheet] = {}
        self.about: dict[str, dict[str, str]] = {}  # sheet: row: the person it is about; "" is the whole sheet
        self.flags: dict[str, set[str]] = {}
        self.questions: dict[str, PaperQuestion] = {}
        self.pen: dict[str, ByHand] = {}
        self.pages: list[Statement] = []  # made in the order of the sheets they support, as they are attached (i1040 p. 67)
        self.notes: list[Note] = []
        self.explanation: str | None = None
        self.share_rows = share_pages.rows(facts, computed)
        self.widowed = False  # a joint return with a spouse who died, on ``died_on`` once that day is known
        self.died_on: str | None = None

    def build(self, explanation: str | None) -> Packet:
        for key in dict.fromkeys([*self.computed.forms, *self.boxes, *self.entries]):
            self.add(key)
        self.forms_8843()
        if self.draft is not None:
            self.amend(explanation)
        for key, people in self.about.items():
            self.sheets[key].people = people
        self.sheets = dict(sorted(self.sheets.items(), key=self.place))
        for key in sorted(self.sheets, key=lambda key: key == X):  # its Part I repeats rows of Form 1040
            pack = self.sheets[key].pack
            self.who = self.people[self.person(key, "") if pack == S8843 else ME]
            if fill := getattr(self, pack, None):
                fill(key)
            self.leftover(key)
        self.who = self.people[ME]
        lead = next(iter(self.sheets))
        people = [ME, SPOUSE] if self.status == JOINT and not self.widowed else [ME]
        self.hand("signature", lead, "signature", people=people, page=federal_pack(lead, self.year).signature.page)
        for page in self.pages:
            if page.signed:
                self.hand("signature", page.code, "signature")
        # What only a page of our own asks comes last, as that page does.
        asked = sorted(self.questions.values(), key=lambda question: all(at.sheet not in self.sheets for at in question.at))
        return Packet(
            goal=self.goal, year=self.year, sheets=list(self.sheets.values()), questions=asked,
            by_hand=list(self.pen.values()), statements=self.pages, explanation=self.explanation,
            notes=[note for note in self.computed.notes if note.code not in ON_PAPER] + self.notes,
            facts=self.facts, computed=self.computed, filed=self.filed)

    def place(self, item: tuple[str, Sheet]) -> tuple[Any, ...]:
        """Form 1040-X, the return, its forms by Attachment Sequence No., and then the same of the statement."""
        key, sheet = item
        statement = key == self.statement_form or self.statement_form == NR and sheet.pack in ("sched_a_nr", NEC, OI)
        number, letter = re.fullmatch(r"(\d*)([A-Z]?)", sheet.sequence or "").groups()
        return key != X, statement, sheet.sequence is not None, int(number or 0), letter, sheet.copy_no

    # what is known
    def says(self, question: str) -> Any:
        return self.facts.answers.get(question)

    def known(self, question: str) -> bool:
        person, _, name = question.partition(".")
        if question in self.facts.answers or question == f"{ME}.filing_status":
            return True
        if person.startswith("dependent_"):
            dependent = self.facts.dependents[int(person.removeprefix("dependent_")) - 1]
            return getattr(dependent, {"birth_date": "born", "relation": "relationship"}.get(name, name), None) is not None
        if (who := self.people.get(person)) is None:
            return False
        if name in _SETTLED_ON:
            return bool(who.given.get(_SETTLED_ON[name]))
        return bool({"citizenship": who.country, "dependents": self.facts.dependents}.get(name))

    def treaty_with(self) -> str:
        """The country as the title of its treaty names it."""
        return _TREATY_NAMES.get(normalize_treaty_country(self.who.country), self.who.country)

    def resident_from(self) -> str:
        """The first day as a resident, in a year with two residencies."""
        chosen = dual_status_wages._by_choice(self.facts)
        return dual_status_wages._elected(self.facts).residency_starting_date if chosen else str(
            self.facts.residency.starting_date)

    def filed_box(self, line: str) -> CellSource | None:
        """A tick on the front of the Form 1040 that is amended."""
        found = self.filed.forms.get(R) if self.draft is not None else None
        ticked = found is not None and line in found.boxes and found.boxes[line].checked
        return CellSource(kind="filed", inputs=[Ref(form=R, line=line)]) if ticked else None

    def person(self, key: str, line: str) -> str:
        rows = self.about.get(key, {})
        return rows.get(line.partition(".")[0]) or rows.get("") or (ME if self.sheets[key].pack == S8843 else "")

    def documents(self, key: str, line: str) -> list[FactDocument]:
        """What the figures in the row of ``line`` come from; for a box at the head of Form 8949, those of its whole part,
        and for the question about the FBAR on Schedule B every account abroad."""
        if line.startswith("7a.fincen."):
            return [d for d in self.facts.documents if d.kind in foreign_papers.KINDS]
        row = line.partition(".box.")[0] if ".box." in line else line.rpartition(".")[0]
        ids = {ref.document_id for name, found in self.computed.forms.get(key, {}).items() if name.startswith(f"{row}.")
               for ref in found.source.inputs}
        return [d for d in self.facts.documents if d.id in ids]

    def rests(self, key: str, line: str) -> list[str]:
        """What the rule says that a cell of the calculator or of the facts rests on."""
        rules = cell_rules(self.year, self.sheets[key].pack)[line]
        return next(rule.what for rule in rules if rule.how in ("calculator", "facts")).split()

    def refs(self, key: str, line: str) -> list[Ref]:
        """The same as inputs. "taxpayer.x" and ".x": an answer, of the person (or the document) the row is about; "@x": a box of the documents
        behind the row; "f1040.7a": a line. Only what there is, because many a box rests on one of several facts. If there is
        nothing, the box says so of a line that is empty."""
        out: list[Ref] = []
        empty: list[Ref] = []
        for name in self.rests(key, line):
            form, _, rest = name.partition(".")
            if name.startswith("@"):
                # Behind the cost of shares stands a Form 3921 or 3922 too. Its boxes have the same numbers and mean something else:
                # "@2", the day the shares came, is the one that is asked of it.
                out += [Ref(document_id=d.id, box=name[1:]) for d in self.documents(key, line)
                        if (d.boxes.get(name[1:]) or name == "@payer") and (d.kind in employer_stock.PAPERS) == (name == "@2")]
            elif (form := key if form == self.sheets[key].pack else form) in self.computed.forms:  # its own copy
                (out if rest in self.computed.forms[form] else empty).append(Ref(form=form, line=rest))
            elif form == "" and rest in ABOUT_DOCUMENTS:  # an answer about the document behind the row
                out += [Ref(question=question) for d in self.documents(key, line) if self.says(question := f"{d.id}{name}")]
            elif self.known(question := self.person(key, line) + name if name.startswith(".") else name):
                out.append(Ref(question=question))
        return out or empty

    def source(self, key: str, line: str) -> CellSource:
        inputs = self.refs(key, line)
        kind = "answer" if any(r.question for r in inputs) else "calculation" if any(r.form for r in inputs) else "document"
        return CellSource(kind=kind, inputs=inputs)

    def scope(self, fact: str) -> CellSource:
        assert fact in SCOPE_FACTS, fact
        return CellSource(kind="scope", code=fact, citations=_cite(self.year, fact))

    # what is written
    def add(self, key: str) -> None:
        """A sheet with the calculator's figures as they are, its ticks and its words."""
        pack, lines = form_of(key), self.computed.forms.get(key, {})
        role = ("amended_return" if key == X else "return" if key == self.main else "statement" if key == self.statement_form
                else "schedule" if pack.startswith("sched_") else "attachment")
        sheet = self.sheets[key] = Sheet(key=key, pack=pack, copy_no=1 if key == pack else int(key.rpartition("_")[2]),
                                         role=role, sequence=SEQUENCE[self.year].get(pack))
        self.flags[key] = {flag for flag, on in (
            ("joint", self.status == JOINT), ("signed", role != "statement" and not self.planning),
            ("refund", role == "return" and self.goal != "amend" and not self.planning
             and self.computed.outcome.kind == "refund")) if on}
        if pack == R or key == self.main and nonresident._claims_dependents(self.facts):
            self.about[key] = {f"dependent_{row}": person for row, person in enumerate(self.dependents_listed[:4], 1)}
        elif found := {"f2441": r"(qualifying_person_\d)\.expenses", "f8863": r"()(?:27|31)"}.get(pack):
            self.about[key] = {match[1]: line.source.inputs[0].question.partition(".")[0]
                               for name, line in lines.items() if (match := re.fullmatch(found, name))}
        for name, line in lines.items():
            sheet.cells[name] = Cell(kind="count" if name in count_lines(pack, self.year) else "amount", value=line.amount,
                                     source=source_of(line.source))
        for name in self.boxes.get(key, ()):
            if not name.startswith("digital_assets."):  # its "No" is only that a list has none beside the documents: front()
                self.tick(key, name)
        for name, text in self.words(key).items():
            if _fits(self.year, pack, name, text):
                sheet.cells[name] = Cell(kind="text", value=text, source=self.source(key, name))
        if sheet.copy_no > 1 and pack != S8843:  # a second one of those is that of the other spouse, and whole
            # "Use additional copies of page 2 as needed for each student" (Form 8863 (2025), p. 2); "a separate Form 8949,
            # page 1, for each applicable box" (Form 8949 (2025), p. 1, and p. 2 says the same of itself).
            pages = {field.line: field.field.partition(".")[0] for field in federal_pack(pack, self.year).fields}
            used = {pages[name] for name in sheet.cells}
            self.leave_empty(key, *(name for name, page in pages.items() if page not in used))
        if role == "statement":  # its tax withheld is in line 25d of the return, which adds up the payments (i1040nr p. 14)
            self.leave_empty(key, "33", "34", "35a", "37")

    def leave_empty(self, key: str, *names: str) -> None:
        sheet = self.sheets[key]
        sheet.not_asked += [line for line in _lines(sheet.pack, self.year) if any(fnmatchcase(line, name) for name in names)]

    def words(self, key: str) -> dict[str, str]:
        return {name: text for name, text in self.entries.get(key, {}).items() if text}

    def leftover(self, key: str) -> None:
        """After everything else: words of the calculator that did not fit, and the personal details."""
        sheet = self.sheets[key]
        if lost := [name for name in self.words(key) if name not in sheet.cells and name not in sheet.blanks
                    and name != "f.details"]:  # visa_changes sees to that one, and it may be empty
            self.hand("not_printed", key, *lost)
        for line, rules in cell_rules(self.year, sheet.pack).items():
            field = next((r.what for r in rules if r.how == "personal" and set(r.when.split()) <= self.flags[key]), "")
            if field.startswith("."):
                field = person + field if (person := self.person(key, line)) else ""
            if field == f"{SPOUSE}.tax_id" and self.without_number:
                self.leave_empty(key, line)  # "Leave the area of the SSN blank" (Instructions for Form W-7, p. 5)
            elif field:
                self.wait(key, line, Blank(field=field))

    def tick(self, key: str, line: str, source: CellSource | None = None) -> None:
        self.sheets[key].cells[line] = Cell(kind="box", value=True, source=source or self.source(key, line))

    def put(self, key: str, line: str, text: str, source: CellSource, by_hand: str = "not_printed", page: str | None = None) -> None:
        """Words, if they fit the cell. If not, they are written by hand, and never cut. ``page``: where the rest stands."""
        sheet = self.sheets[key]
        sheet.cells.pop(line, None)
        sheet.blanks.pop(line, None)
        if _fits(self.year, sheet.pack, line, text):
            sheet.cells[line] = Cell(kind="text", value=text, source=source, statement=page)
        else:
            self.hand(by_hand, key, line)

    def wait(self, key: str, line: str, blank: Blank) -> None:
        """The first reason why a place is empty stays. A page of our own, and a line that no pack has, are only named."""
        sheet = self.sheets.get(key)
        if sheet is not None and line in _lines(sheet.pack, self.year) and line not in [*sheet.cells, *sheet.not_asked]:
            sheet.blanks.setdefault(line, blank)

    def hand(self, code: str, key: str | None = None, *lines: str, needed: bool = True, **params: Any) -> None:
        """A job for the pen. All of one kind are one entry, because the person says once that they will do it. On an estimate
        it says why a place is empty, and what the return will want there."""
        assert code in BY_HAND_CODES, code
        if self.planning and "signature" in lines:
            return
        entry = self.pen.setdefault(code, ByHand(code=code, needed=False))
        entry.needed |= needed and not self.planning
        for name, value in params.items():
            before = entry.params.get(name, [])
            entry.params[name] = [*before, *(v for v in value if v not in before)] if isinstance(value, list) else value
        for line in lines:
            if (at := CellAt(sheet=key, line=line)) not in entry.at:
                entry.at.append(at)
            self.wait(key, line, Blank(by_hand=code))

    def ask(self, id_: str, key: str, *lines: str, person: str | None = None, fits: Callable[[Any], bool] | None = None,
            options: list[str] | None = None, **params: Any) -> Any:
        """The person's answer. None: the places wait for it, or for the pen if that is what the person chose. An answer that
        does not go with the facts any more, as a visit in another year, is asked for again."""
        person = person or self.who.name
        name = f"{person}.{id_}"
        asked = self.questions.get(name)
        if asked is None:
            asked = self.questions[name] = PAPER_QUESTIONS[id_].model_copy(deep=True, update={
                "person": person, "params": {"year": self.year, **params}, "citations": _cite(self.year, id_),
                **({"options": options} if options else {})})
            if name in self.paper.by_hand:
                asked.state = "by_hand"
            elif name in self.paper.answers:
                try:
                    said = read_paper_answer(asked, self.paper.answers[name])
                except ValueError:  # kept by another version
                    said = None
                if said is not None and (fits is None or fits(said)):
                    asked.state, asked.value = "answered", said
        asked.at += [at for line in lines if (at := CellAt(sheet=key, line=line)) not in asked.at]
        if asked.state == "by_hand":
            self.hand("paper_question", key, *lines, needed=not asked.optional, questions=[name])
        for line in lines if asked.state == "open" else ():
            self.wait(key, line, Blank(question=name))
        return asked.value

    def learn(self, id_: str, key: str, *lines: str, person: str = ME) -> Any:
        """What the calculator was told, else what the same question of the paper says."""
        said = self.says(f"{person}.{id_}")
        return said if said is not None else self.ask(id_, key, *lines, person=person)

    def write_answer(self, id_: str, key: str, line: str, person: str | None = None) -> None:
        if said := self.ask(id_, key, line, person=person):
            self.put(key, line, said, _told(f"{person or self.who.name}.{id_}"))

    def yes_no(self, id_: str, key: str, item: str, **params: Any) -> bool | None:
        said = self.ask(id_, key, f"{item}.yes", f"{item}.no", **params)
        if said is not None:
            self.tick(key, f"{item}.{'yes' if said else 'no'}", _told(f"{self.who.name}.{id_}"))
        return said

    def note(self, code: str, **params: Any) -> None:
        assert code in PACKET_NOTES, code
        if (found := Note(code=code, params=params)) not in self.notes:
            self.notes.append(found)

    def statement(self, code: str, title: str, *text: "str | tuple[str, str, str | Blank | None] | _Running",
                  signed: bool = False, people: list[str] | None = None, inputs: Iterable[Ref] = (), **params: Any) -> None:
        """A page of our own. A line of it is (name, what it is, the words). A personal detail comes at the export. A line
        without words, or with letters that the font lacks, is left to the pen, unless it waits for a question. ``people``:
        :attr:`Statement.people`."""
        assert code in STATEMENT_CODES, code
        asked = {at.line for q in self.questions.values() for at in q.at if at.sheet == code}
        out, details, running = [], {}, {}
        for item in text:
            if isinstance(item, _Running):
                running[len(out)], item = item.same, item.text
            elif isinstance(item, tuple):
                name, what, words = item
                if isinstance(words, Blank):
                    details[len(out)], words = words.field, _PEN_LINE
                elif not words or not _printable(words):
                    words = _PEN_LINE
                    if name not in asked:
                        self.hand("statement_details", code, name)
                item = f"{what}: {words}"
            out.append(item)
        rests = _RESTS_ON.get(code, "")
        if people == [SPOUSE]:
            rests = rests.replace(f"{ME}.", f"{SPOUSE}.")
        self.pages.append(Statement(code=code, params=params, title=title, text=out, details=details, running=running,
                                    signed=signed and not self.planning, people=people or [], citations=_cite(self.year, code),
                                    inputs=[*inputs, *(Ref(question=name) for name in rests.split() if self.known(name))]))

    # the main forms
    def f1040(self, key: str) -> None:
        cells, people = self.sheets[key].cells, [ME, SPOUSE][:1 + (self.status == JOINT)]
        self.front(key)
        self.couple(key, "filing_status.mfs_spouse_name", "filing_status.hoh_qss_child_name")
        self.dependents(key)
        self.main_home(key, people)
        self.by_choice(key)
        for person, box in zip(people, ("presidential_campaign.you", "presidential_campaign.spouse")):
            if self.goal != "amend":
                if self.ask("presidential_fund", key, box, person=person):
                    self.tick(key, box, _told(f"{person}.presidential_fund"))
            elif (was := self.filed_box(box)) is not None:  # "can't be changed" (i1040x p. 6)
                self.tick(key, box, was)
        if self.status == JOINT and (died := spouse_died_in(self.profile, self.year)):
            self.spouse_died(key, died)
        if "26" in cells:  # also with a new spouse on a joint return (i1040 p. 39)
            self.hand("former_spouse_number", key, "26.former_spouse_ssn", needed=False)
        if "first_year_choice_statement_needed" in self.noted:
            self.first_year_choice()
        if "sched_a_nr" in self.computed.forms:
            self.deductions_by_period()
        if "dual_status_statement_withholding" in self.noted:
            self.hand("withholding_beside_25d", key, "25d", **self.noted["dual_status_statement_withholding"])
        self.more_dependents()
        self.accounts_abroad()
        # With Form 1040-X it goes along if the person claims the credit there (i1040x p. 9), or if it has changed.
        if "schedule_eic_needed" in self.noted and (X not in self.sheets or "14.net_change" in self.sheets[X].cells):
            self.hand("schedule_eic", sequence=_EIC_SEQUENCE[self.year])

    def f1040nr(self, key: str) -> None:
        cells = self.sheets[key].cells
        self.front(key)
        if key == self.main:  # of a year with two residencies the return has them
            self.dependents(key)
            self.more_dependents()
        deduction = printed(NR, "deduction", self.year)
        if deduction in cells and cells[deduction].source.op == "standard_deduction":
            self.hand("india_standard_deduction", key, deduction)
        if "treaty_statement_for_w2_wages" in self.noted:
            self.treaty_wages()
        if self.says(f"{ME}.treaty_investment_rates") == "claim":
            self.treaty_rates()

    def front(self, key: str) -> None:
        """"Do not leave the question unanswered": also for a sale on a Form 1099-B, or pay in digital assets on a Form W-2
        (i1040 p. 16), which nobody lists beside their documents. So it is asked as the form asks it, for both spouses. The
        question of 2026 after it goes to each: on the day the return is filed, or was due, whoever may lawfully work here."""
        if self.yes_no("digital_assets", key, "digital_assets", joint=self.status == JOINT):
            self.note("digital_assets_in_figures")
        id_, lines = "citizen_or_work_authorized", _lines(self.sheets[key].pack, self.year)
        for person, item in (ME, id_), (ME, f"{id_}.you"), (SPOUSE, f"{id_}.spouse"):
            if f"{item}.yes" in lines and (person == ME or self.status == JOINT):
                said = self.learn(id_, key, f"{item}.yes", f"{item}.no", person=person)
                if said is not None:
                    self.tick(key, f"{item}.{'yes' if said else 'no'}", _told(f"{person}.{id_}"))

    def by_choice(self, key: str) -> None:
        """The names beside the box for a spouse who is treated as a resident, also "if you and your nonresident spouse made the
        choice ... in a prior year and the choice remains in effect" (Pub. 519 (2025) p. 13), and the pages for a choice that is
        made on this return. The First-Year Choice comes first, because the other one rests on it."""
        if self.choice is None:
            return
        if "filing_status.nra_spouse_election" in self.sheets[key].cells:
            names = self.choice.names
            self.wait(key, "filing_status.nra_spouse_name", Blank(field=f"{names[0] if len(names) == 1 else 'couple'}.full"))
        if self.status == JOINT:
            self.number_of_spouse(key)
        if self.choosing:
            for person in self.choice.first_year:
                self.first_year_choice_of(person)
            self.joint_choice()

    def number_of_spouse(self, key: str) -> None:
        """Whoever has no number applies for one with this return: "Attach Form W-7 to the front of your tax return ... Leave the
        area of the SSN blank on the tax return for each person who is applying for an ITIN" (Instructions for Form W-7 (Rev.
        December 2024) p. 5)."""
        if self.has_number(key, joint=True) is False:
            self.without_number = True
            self.hand("form_w7", people=[SPOUSE])

    def has_number(self, key: str, **params: Any) -> bool | None:
        spouse = self.profile.household.spouse if self.profile and self.profile.household else None
        if spouse is not None and answered(spouse.tax_id):
            return spouse.tax_id.value.strip().upper() != "NRA"  # how a profile says that there is none
        return self.ask("spouse_has_tax_id", key, "spouse.identifying_number", **params)

    def couple(self, key: str, entry: str, child: str) -> None:
        """The entry space beside the filing status, and the number of a spouse who files alone (i1040 p. 14)."""
        if self.status == SEPARATE:
            self.flags[key].add("separate")
            if has_number := self.has_number(key):
                self.flags[key].add("number")
            elif has_number is False:
                self.wait(key, entry, Blank(field=f"{SPOUSE}.full"))
                self.hand("spouse_without_number", key, entry)
        elif self.status in (HOUSEHOLD, SURVIVING) and (name := self.child_beside()) is not None:
            if name:
                self.wait(key, child, Blank(field=f"{name}.full"))
            else:
                self.hand("qualifying_child_name", key, child)

    def child_beside(self) -> str | None:
        """Who gives the status and is no dependent: "enter the child's name if the qualifying person is a child but not your
        dependent" (the form), as with a child whom the other parent claims by Form 8332. None: a dependent gives it. "": the
        list does not say who it is."""
        def said(question: str, person: str) -> Any:
            return self.says(f"{person}.{question}")

        born = self.says(f"{ME}.birth_date")
        found = [people_rules.look(self.year, f"dependent_{i}", d, [born] if born else [], said, for_home=True)
                 for i, d in enumerate(self.facts.dependents, 1)]
        gives = people_rules.surviving_child if self.status == SURVIVING else people_rules.keeps_home_for
        found = [p for p in found if gives([p], said)]
        if any(p.dependent for p in found) or not found and self.dependents_listed:
            return None
        return found[0].key if found else ""

    def dependents(self, key: str) -> None:
        """Rows (4) to (6), and the box below row (7). i1040 pp. 17-19: "Complete rows (1) through (4), (5)(a), and (6)". Row
        (5)(b) is only for a child who brings the earned income credit (p. 41), and there the calculator asks. Form 1040-NR
        has neither that one, nor row (6), nor the box."""
        for row, person in self.about.get(key, {}).items():
            line = f"{row}.relationship"
            typed = " ".join((self.facts.dependents[int(person.removeprefix("dependent_")) - 1].relationship or "").split())
            codes = typed.casefold().replace(" ", "_"), self.says(f"{person}.relation")
            word = next((_WORDS[code] for code in codes if code in _WORDS), None)
            if word is None and codes[0] not in _CHOICES and _fits(self.year, self.sheets[key].pack, line, typed):
                word = typed  # a profile that the questionnaire did not make has it in the person's own words
            if word:
                self.put(key, line, word, self.source(key, line))
            else:
                self.write_answer("relationship_word", key, line, person)
            if self.sheets[key].pack == NR:
                continue
            if self.says(f"{person}.lived_with_you_in_us"):
                self.tick(key, f"{row}.lived_with_you_in_us")
            for box in ("full_time_student", "permanently_disabled"):
                if self.learn(box, key, f"{row}.{box}", person=person):
                    self.tick(key, f"{row}.{box}", _told(f"{person}.{box}"))
        if self.sheets[key].pack == R and (
                self.status == SEPARATE or self.status == HOUSEHOLD and self.says(f"{ME}.married_at_year_end")):
            # "Lived apart from your spouse for the last 6 months", or legally separated: only then the paper has to ask.
            if self.says(f"{ME}.apart_last_six_months"):
                self.tick(key, "mfs_hoh_lived_apart", _told(f"{ME}.apart_last_six_months"))
            elif self.learn("separated_from_spouse", key, "mfs_hoh_lived_apart"):
                self.tick(key, "mfs_hoh_lived_apart", _told(f"{ME}.separated_from_spouse"))

    def accounts_abroad(self) -> None:
        """"Attach Form 8938 to your annual return" (Instructions for Form 8938, When To File). Until it is there the file is
        not finished."""
        if "form_8938_due" in self.noted:
            self.hand("form_8938", sequence=_FORM_8938_SEQUENCE)

    def more_dependents(self) -> None:
        """What goes along with the list. "The one who claims your parent as a dependent must attach Form 2120": Pub. 501
        (2025), p. 21; "your qualifying relative" on that form is one person, so there is one for each."""
        if "dependents_statement_needed" in self.noted:
            self.hand("dependents_statement", count=len(self.dependents_listed) - 4)
        if shared := [note.params["person"] for note in self.computed.notes if note.code == "form_2120_needed"]:
            self.hand("form_2120", people=shared, sequence=_FORM_2120_SEQUENCE)

    def main_home(self, key: str, people: list[str]) -> None:
        """"Check here if your main home, and your spouse's if filing a joint return, was in the U.S. for more than half of
        2025": the form. A child who lived there with the filer (i1040 p. 41) says it for the filer alone, as for the calculator."""
        line = "main_home_in_us"
        self.sheets[key].cells.pop(line, None)  # the calculator does not look at the day somebody came
        children = [name for i, _ in enumerate(self.facts.dependents, 1)
                    if self.says(name := f"dependent_{i}.lived_with_you_in_us")]
        said = {person: self.says(f"{person}.{line}") for person in people}
        for name in said.keys() & self.people.keys():  # 182 days are left, less than half of any year
            if (self.people[name].given.get("first_us_entry") or "") > f"{self.year}-07-02":
                said[name] = False
        if children and len(people) == 1:
            self.tick(key, line, _told(*children))
        elif False in said.values():
            return
        elif None in said.values() and (was := self.filed_box(line)) is not None:
            self.tick(key, line, was)
        elif all([self.learn(line, key, line, person=person) for person in people]):
            self.tick(key, line, _told(*(f"{person}.{line}" for person in people)))

    def spouse_died(self, key: str, died: int) -> None:
        """i1040 p. 12: the box and the date, and "Filing as surviving spouse" in the signature area. The calculator asks for the
        day where an age rests on it."""
        self.widowed = True
        parts = {"month": "%m", "day": "%d", "year": "%Y"}
        lines = ["special_processing.deceased", *(f"special_processing.spouse_deceased_{part}" for part in parts)]
        told = str(self.says(f"{ME}.spouse_died_on") or "")
        self.died_on = told if told.startswith(f"{died}-") else self.ask(
            "spouse_died_on", key, *lines, fits=lambda day: day.startswith(f"{died}-"), died=died)
        if day := self.died_on:
            self.tick(key, lines[0], _told(f"{ME}.spouse_died_on"))
            for line, shape in zip(lines[1:], parts.values(), strict=True):
                self.put(key, line, date.fromisoformat(day).strftime(shape), _told(f"{ME}.spouse_died_on"))
        self.hand("surviving_spouse", X if X in self.sheets else key, "signature")

    # schedules and forms
    def from_document(self, key: str, line: str) -> None:
        """What the box named by the rule says on the document behind the row: a payer, the shares, a day."""
        source, text = self.source(key, line), ""
        if box := next((ref.box for ref in source.inputs), None):
            found = next(d for d in self.facts.documents if d.id == source.inputs[0].document_id)
            text = foreign_interest.payer(found) if found.kind in foreign_papers.KINDS else (
                found.payer if box == "payer" else str(found.boxes[box]))
        if day := read_day(text) if box in ("1b", "1c") else None:
            text = _full(day) if day[0].isdigit() else day
        if text.strip():
            self.put(key, line, " ".join(text.split()), source)
        else:
            self.hand("not_on_document", key, line)

    def sched_1a(self, key: str) -> None:
        car = printed(key, "car_first", self.year)
        if car in self.sheets[key].cells:
            self.hand("vehicle_number", key, f"{car.rpartition('.')[0]}.i")
        for line in self.noted.get("employer_number_needed", {}).get("lines", ()):  # with a name that no Form W-2 has
            self.hand("employer_number" if line.endswith(".ii") else "not_on_document", key, line)
        if "tips_by_employer_needed" in self.noted:  # line 5 names the people whose tips count, and each job has a row
            people = [ref.question.partition(".")[0] for ref in self.sheets[key].cells["5"].source.inputs]
            forms = [d for d in self.facts.documents if d.kind == "W-2"]
            jobs = sum(len(deductions._tips_paid(forms, person)) for person in people)
            self.hand("tips_by_employer", key, *(
                f"4{row}.{column}" for row in "abcde"[:jobs] for column in ("i", "ii", "iii", "iv", "v")))

    def sched_b(self, key: str) -> None:
        for line in [line for line in self.computed.forms.get(key, {}) if line.endswith(".amount")]:
            if (row := f"{line.removesuffix('.amount')}.payer") not in self.words(key):
                self.from_document(key, row)
        self.more_payers(key)
        if "7a.fincen.yes" not in self.sheets[key].cells:
            return
        names, told = foreign_interest.countries(self.facts), f"{ME}.{foreign_interest.ALL_ENTERED}"
        if not names:
            rows, told = self.ask("foreign_account_countries", key, "7b", "7b.continued"), f"{ME}.foreign_account_countries"
            names = [row["country"] for row in rows or ()]
        if names:
            pack = self.sheets[key].pack
            first = next(n for n in range(len(names), -1, -1) if _fits(self.year, pack, "7b", ", ".join(names[:n])))
            parts, page = (", ".join(names[:first]), ", ".join(names[first:])), None
            if not _fits(self.year, pack, "7b.continued", parts[1]):  # "Attach additional statements if you need more space"
                parts, page = (_SEE_PAGE, ""), "foreign_accounts"
                self.statement("foreign_accounts", "Schedule B (Form 1040), Line 7b: Foreign Countries of My Accounts",
                               "\n".join(names), count=len(names))
            for line, text in zip(("7b", "7b.continued"), parts, strict=True):
                if text:
                    self.put(key, line, text, _told(told), page=page)

    def more_payers(self, key: str) -> None:
        """"attach separate statements using the same format as lines 1 and 5, but show your totals on Schedule B" (its
        instructions, p. 1): with cents, and the sum that the last row has in whole dollars."""
        dollars, text, count = foreign_interest.dollars(self.computed.notes), [], 0
        for row in self.words(key):
            paid: dict[str, Decimal] = {}
            for ref in self.computed.forms[key][f"{row.removesuffix('.payer')}.amount"].source.inputs:
                d = next(d for d in self.facts.documents if d.id == ref.document_id)
                abroad = d.kind in foreign_papers.KINDS
                name = foreign_interest.payer(d) if abroad else d.payer.strip()
                paid[name] = paid.get(name, Decimal(0)) + (dollars[d.id] if abroad else money(d, ref.box) or Decimal(0))
            text.append("Line 1, interest:" if row.startswith("interest") else "Line 5, ordinary dividends:")
            for name, amount in paid.items():
                count += 1
                if not _printable(name):
                    self.hand("statement_details", "more_payers", "payer")
                    name = _PEN_LINE
                text.append(f"{name}: ${amount:,.2f}")
            text.append(f"Total: ${sum(paid.values()):,.2f}")
            self.put(key, row, _SEE_PAGE, self.source(key, row), page="more_payers")
        if text:
            self.statement("more_payers", "Schedule B (Form 1040): Payers That Are Not Listed on the Form", *text, count=count)

    def shares(self) -> None:
        """Beside the first form with a sale of shares from an employer: the page about the cost of all of them, and the lists that
        the person adds, because only the totals of such a row were entered (Instructions for Form 8949 (2025), Exception 2)."""
        if self.share_rows and not any(page.code == "share_cost" for page in self.pages):
            text, inputs = share_pages.explanation(self.share_rows, self.facts, self.status == JOINT)
            self.statement("share_cost", "Explanation of the Cost of Shares from an Employer", *text, inputs=inputs)
            for row in self.share_rows:
                if row.sale.many:
                    self.hand("list_of_lots", forms=[self.sheets[row.sheet].pack], boxes=[row.box] if row.box else [])

    def sched_nec(self, key: str) -> None:
        many = {row.line: row.sale.document for row in self.share_rows if row.sheet == key and row.sale.many}
        for line in [line for line in self.computed.forms.get(key, {}) if re.fullmatch(r"16\.row\d\.d", line)]:
            for column in "abc":
                if (document := many.get(line[:-2])) is None:
                    self.from_document(key, line[:-1] + column)
                elif column != "a":  # as on Form 8949: a total of many lots has no day of its own
                    self.sheets[key].cells.pop(line[:-1] + column, None)
                    self.leave_empty(key, line[:-1] + column)
                else:
                    named = ", ".join(filter(None, (document.payer.strip(), "see attached statement")))
                    fits = _fits(self.year, key, line[:-1] + column, named)
                    self.put(key, line[:-1] + column, named if fits else _SEE_PAGE, self.source(key, line[:-1] + column))
        self.shares()

    def f8949(self, key: str) -> None:
        self.shares()
        for line in [line for line in self.computed.forms[key] if re.search(r"\.row\d+\.[dg]$", line)]:
            # A row for many lots names the broker and the list behind it, and has no days (i8949 p. 4, Exception 2).
            what = self.words(key).get(line[:-1] + "a", "")  # of a part of a sale: its shares, not all that box 1a has
            many = "M" in self.words(key).get(line[:-1] + "f", "") or what.endswith("see attached statement")
            if many and line.endswith("d"):
                self.leave_empty(key, line[:-1] + "b", line[:-1] + "c")
            for column in ("bc" if what else "abc") if line.endswith("d") and not many else "":
                self.from_document(key, line[:-1] + column)
            if line.endswith("g"):  # the calculator's codes for shares of an employer, else W with the loss of a wash sale
                self.put(key, line[:-1] + "f", self.words(key).get(line[:-1] + "f", "W"), self.source(key, line[:-1] + "f"))

    def f2441(self, key: str) -> None:
        lines, cells = self.computed.forms[key], self.sheets[key].cells
        self.hand("care_providers", key, *sorted(n for n in _lines("f2441", self.year) if n.startswith("care_provider_1.")))
        for name, person in (("4", ME), ("5", SPOUSE)) if self.status == JOINT and self.is_now(R, "1e") else ():
            # Earned income has the taxed benefits too (i2441 p. 4), of each by box 10. The calculator names box 1 alone.
            shares = [Ref(document_id=d.id, box="10") for d in self.facts.documents
                      if d.kind == "W-2" and d.owner == person and money(d, "10")]
            if name in cells and shares:
                source = cells[name].source
                source.kind, source.op = "calculation", "calculate"
                source.inputs += [*shares, Ref(form=R, line="1e")]
        if "9a" in lines:  # line 8 is read from a table by line 7; line 9a was worked with it
            rate = calc.dependent_care_credit(1, 1, 1, 1 if self.status == JOINT else None, max(0, lines["7"].amount),
                                              self.status, self.year).applicable_percentage
            self.put(key, "8", f"{rate * 100:02.0f}", CellSource(
                kind="law", op="care_credit_rate", inputs=[Ref(form=key, line="7")], citations=lines["9a"].source.citations))
        if "qualifying_persons.more_than_three" in self.sheets[key].cells:
            whose = {ref.question for ref in lines["30" if "30" in lines else "3"].source.inputs if ref.question}
            count = len(whose)  # without those whose care does not count, whatever was typed for them
            self.hand("care_persons_statement", count=count)

    def f8863(self, key: str) -> None:
        lines, student = self.computed.forms[key], self.person(key, "")
        # Line 6 "rounded to at least three places", and line 17: as many as it takes to come to the credit below it.
        for name, reads in {"6": ("4", "5", "1", "7"), "17": ("15", "16", "12", "18")}.items():
            if reads[3] in lines:
                left, width, credit, kept = (lines[n].amount for n in reads)
                share = min(Decimal(1), Decimal(left) / width)
                places = next(n for n in range(3, 10) if calc.irs_round(credit * round(share, n)) == kept)
                source = CellSource(kind="calculation", op="credit_phaseout", inputs=self.refs(key, f"{name}.units"))
                for part, text in zip(("units", "decimal"), f"{round(share, places):.{places}f}".split("."), strict=True):
                    self.put(key, f"{name}.{part}", text, source)
        first = "27" in lines  # "You must provide the EIN" for the American opportunity credit, or with a "Yes" (i8863 p. 8)
        payers = [d.payer for d in self.facts.documents if d.kind == "1098-T"]  # whose form it is, no document says
        asked = [f"22a.{part}" for part in ("name", "address", "q2.yes", "q2.no", "q3.yes", "q3.no")]
        rows = self.ask("schools", key, *asked, person=student, payers=payers)
        source = _told(f"{student}.schools")
        for school, row in zip(("22a", "22b"), rows or ([{}] if first else [])):
            for part in ("name", "address") if row else ():
                self.put(key, f"{school}.{part}", row[part], source)
            for part, column in (("q2", "form_1098t"), ("q3", "form_1098t_before")) if row else ():
                self.tick(key, f"{school}.{part}.{'yes' if row[column] else 'no'}", source)
            if first or row["form_1098t"] or row["form_1098t_before"]:
                self.hand("school_ein", key, *(f"{school}.ein.{n}" for n in range(1, 10)))

    # amended returns
    def amend(self, explanation: str | None) -> None:
        """Form 1040-X in front, and what of the corrected return goes behind it."""
        self.add(X)
        if self.draft.op == "form_1040x":
            self.columns()
            self.leave_unchanged()
        if self.draft.op != "form_1040x" or self.choosing:
            # "Attach Form 1040 or 1040-SR and enter 'Amended' across the top of the corrected return" (Pub. 519 (2025) pp. 12
            # and 13): with the choice of a couple also behind a Form 1040-X that has figures.
            source = self.scope("amended_return")
            if self.choosing:
                source.citations = _cite(self.year, "joint_choice")
            self.tick(self.main, "special_processing.other", source)
            self.put(self.main, "special_processing.other_text", "Amended", source)
        self.explain(explanation)

    def columns(self) -> None:
        """Every entry that the calc op made on Form 1040-X, with the lines it comes from."""
        def only_filed(line: str) -> CellSource:
            places = [name.partition(".") for name in self.rests(X, line)]
            return CellSource(kind="filed", inputs=[
                Ref(form=form, line=name) for form, _, name in places if self.was(form, name)])

        cells = self.sheets[X].cells
        for line, value in self.draft.result.lines.items():
            if type(value) is int:
                cells[line] = Cell(kind="amount", value=value, source=self.x_source(line, value))
                continue
            source = self.scope("tax_year") if line == "amended_year" else self.source(X, line)
            if line.startswith("15.") and not any(self.is_now(r.form, r.line) for r in source.inputs):
                source = only_filed(line)
            if value is True:
                self.tick(X, line, source)
            else:
                self.put(X, line, value, source)
        # "Indicate the method(s) you used to figure the tax entered on line 6" (i1040x p. 8). The draft does that for a
        # changed tax only, and has no word for the worksheet.
        if "6" in cells:
            self.put(X, "6.method", _METHODS[self.computed.forms[R]["16"].source.op], self.source(X, "6.method"))
        # Line 13 of the filed Schedule 3, which the draft does not look at, and where the calculator has nothing: a box, or
        # the credit's name where there is no box (i1040x p. 9), in the op's words.
        if self.was("sched_3", "13a"):
            self.tick(X, "15.form_2439", only_filed("15.form_2439"))
        if more := [name for line, name in (("13b", "Section 1341 credit"), ("13z", "other refundable credits"))
                    if self.was("sched_3", line)]:
            named = cells.get("15.other_specify")
            self.tick(X, "15.other", only_filed("15.other"))
            self.put(X, "15.other_specify", "; ".join([*([named.value] if named else []), *more]), only_filed("15.other"))

    def was(self, form: str, line: str) -> int | None:
        return _Filed(self.filed, self.year).get(form, line)

    def is_now(self, form: str, line: str) -> int | None:
        return found.amount if (found := self.computed.forms.get(form, {}).get(line)) else None

    def x_source(self, line: str, value: int) -> CellSource:
        """Column A is the return as it was filed, or as the IRS has it since; column C the corrected return; column B, and
        what neither return has, the arithmetic that the form prints."""
        number, _, column = line.partition(".")
        given, adjusted = self.draft.result.lines, self.draft.result.inputs["previously_adjusted"] is not None
        if line == "16":
            with_extension = self.draft.result.line_16["extension_payment"]
            inputs = [Ref(form="sched_3", line=self.line_of("sched3.extension_payment")[1])] if with_extension else []
            if value == with_extension:
                return CellSource(kind="calculation", op="copy", inputs=inputs)
            return CellSource(kind="answer", op="add" if inputs else "", inputs=[*inputs, Ref(question="history.payments")])
        if column == "net_change":
            if value == given[number] - given[f"{number}.original"]:
                return self.step("subtract", number, f"{number}.original")
            return self.step("calculate", "3", "4a", "4b", "5.original")  # from the actual taxable income (i1040x p. 8)
        before = column == "original" or number == "18"
        if before and adjusted and number not in _X_STEPS:
            return _told("history.irs_adjusted")
        if number in _X_FROM and not (before and adjusted):
            places = [place for role in _X_FROM[number] if (place := self.line_of(role))[1]]
            found = {place: amount for place in places if (amount := (self.was if before else self.is_now)(*place))}
            if sum(found.values()) == value:
                return CellSource(kind="filed" if before else "calculation", op="add" if len(found) > 1 else "copy",
                                  inputs=[Ref(form=form, line=name) for form, name in found or places[:1]])
            if number not in _X_STEPS:
                return self.not_typed(places, value)
        op, *reads = _X_STEPS[number]
        dot = f".{column}" if column else ""
        return self.step("subtract" if value < 0 else op, *(f"{n}{dot}" for n in reads))

    def not_typed(self, places: list[tuple[str, str]], value: int) -> CellSource:
        """An amount of column A whose own line nobody gave: the draft had it from the printed arithmetic, as line 18 of Form
        1040 from line 16. Its parts are named where they add up to it, and the line itself where it follows some other way."""
        parts = []
        for form, line in places:
            rule = _relation(form, self.year, line) if self.was(form, line) is None else None
            parts += [(form, name) for name in rule[2]] if rule else [(form, line)]
        parts = [place for place in parts if self.was(*place)]
        if sum(self.was(*place) for place in parts) != value:
            parts = places
        return CellSource(kind="filed", op="add" if len(parts) > 1 else "copy",
                          inputs=[Ref(form=form, line=line) for form, line in parts])

    def line_of(self, role: str) -> tuple[str, str | None]:
        """"sched3.fuel_tax_credit": the pack, and its line in this year."""
        form = role.partition(".")[0]
        return {"sched3": "sched_3"}.get(form, form), form_line_entry(self.year, role).line

    def step(self, op: str, first: str, *rest: str) -> CellSource:
        """A line that is blank on Form 1040-X takes no part."""
        names = [first, *(n for n in rest if n in self.draft.result.lines)]
        return CellSource(kind="calculation", op=op if len(names) > 1 else "copy",
                          inputs=[Ref(form=X, line=name) for name in names])

    def leave_unchanged(self) -> None:
        """"Any new or changed schedules and forms" go along (i1040x p. 11), so one that is known to say what the filed one
        said stays out. Schedule 1-A goes along with its deductions on line 4b in any case (p. 8)."""
        def same(key: str) -> bool:
            was, now = self.filed.forms.get(key), self.computed.forms.get(key, {})
            ticks = self.computed.boxes.get(key, ())
            if was is None or key in self.filed.copies or f"{key}_2" in self.sheets:
                return False
            return all(self.was(key, f.line) == (now[f.line].amount if f.line in now else 0) if f.type == "money" else
                       f.type != "checkbox" or f.line in was.boxes and was.boxes[f.line].checked == (f.line in ticks)
                       for f in federal_pack(key, self.year).fields)

        kept = {X, self.main} | ({"sched_1a"} if "4b" in self.sheets[X].cells else set())
        out = [key for key in self.sheets if key not in kept and same(key)]
        if "f8949" in self.sheets.keys() - set(out) and "sched_d" in out:
            out.remove("sched_d")  # "File with your Schedule D": the face of Form 8949
        for key in out:
            del self.sheets[key]
        if out:
            self.note("schedules_not_changed", forms=out)

    def explain(self, said: str | None) -> None:
        """Part II: the person's own words. Without them the reason, which only the person knows, and after it the sentences
        of the draft; until the reason is given they are only in ``explanation``. "If you need more space, attach a
        statement" (i1040x p. 7)."""
        said = (said or "").strip()
        told = [Ref(question="explanation")] if said else []
        changed = [Ref(form=X, line=line) for line in self.sheets[X].cells if line.endswith(".net_change")]
        # The last one: none of the lines on the front changes.
        words = [said or "\n".join(self.draft.explanation) or "The corrected return is attached."]
        # These drafts begin with the reason: "I was a nonresident alien for 2025", "My spouse and I choose under section 6013(h)".
        if not said and not self.draft.switch and not self.choosing and not reason_given(self.draft):
            if reason := self.ask("change_reason", X, "explanation", options=self.reasons()):
                words, told = [reason, *words], [Ref(question=f"{ME}.change_reason")]
        if self.new_status() and _NEW_STATUS.casefold() not in " ".join(words).casefold():
            words = [_NEW_STATUS, *words]
        text = self.explanation = "\n".join(words)
        if (blank := self.sheets[X].blanks.get("explanation")) is not None and blank.question:
            return
        source = CellSource(kind="answer" if told else "calculation", inputs=[
            *told, *(changed or [Ref(form=self.main, line=line) for line in ("11a", "15", "24", "33")])])
        page = None
        if _printable(text) and not _fits(self.year, X, "explanation", text):
            self.statement("explanation", "Form 1040-X, Part II: Explanation of Changes", *text.split("\n"))
            text, page = _SEE_PAGE, "explanation"
        self.put(X, "explanation", text, source, page=page)

    def new_status(self) -> bool:
        before, now = (self.draft.result.inputs[each]["filing_status"] for each in ("original", "corrected"))
        return before != now

    def reasons(self) -> list[str]:
        """Sentences to pick from for Part II, where what changed suggests one."""
        out = [_NEW_STATUS] if self.new_status() else []
        if self.is_now(NR, "1k") and not self.was(NR, "1k"):
            articles = [text for line, text in self.entries[OI].items() if line.endswith(".article")]
            out.append(_NO_TREATY.format(articles=" and ".join(articles), treaty=self.treaty_with()))
        return out + [text for lines, text in _REASONS.items()
                      if any((self.is_now(self.main, n) or 0) > (self.was(self.main, n) or 0) for n in lines.split())]

    def f1040x(self, key: str) -> None:
        """The words of the front, and Part I. The paper procedure has neither: "Don't enter any other information on page 1.
        Also don't complete Part I on page 2" (i1040x p. 2)."""
        if self.choice is not None and self.status == JOINT:
            self.number_of_spouse(key)
        if self.draft.op != "form_1040x":
            self.leave_empty(key, "amended_year", "filing_status.*")
            return
        entry = "filing_status.spouse_or_qualifying_person_name"
        self.couple(key, entry, entry)
        if self.widowed:
            # "Write or type 'Deceased,' the deceased taxpayer's name, and the date of death across the top of Form 1040-X,
            # page 1" (i1040x p. 5)
            self.sheets[key].top = f"Deceased: {{{SPOUSE}.full}}, {_spelled(self.died_on) if self.died_on else '{}'}"
            top = CellAt(sheet=key, line="top")
            if (died := self.questions.get(f"{ME}.spouse_died_on")) is not None:
                died.at.append(top)
                if died.state == "by_hand":
                    self.pen["paper_question"].at.append(top)
        claimed = any(box.checked for line, box in self.filed.forms[R].boxes.items() if line.startswith("dependent"))
        if (claimed or self.facts.dependents) and self.ask("dependents_changed", key, "25", "27"):
            for line in [*self.sheets[R].cells, *self.sheets[R].blanks]:
                if line.startswith("dependent") or line == "mfs_hoh_lived_apart":
                    self.repeat(line)
            self.hand("dependent_counts", key, *(f"{row}{column}" for row in ("25", "27")
                                                 for column in (".original", ".net_change", "")))

    def repeat(self, line: str) -> None:
        """An entry of Form 1040 again on Form 1040-X, or what it waits for."""
        behind, front = self.sheets[R], self.sheets[X]
        if line in behind.cells:
            front.cells[line] = behind.cells[line]
            return
        blank = front.blanks[line] = behind.blanks[line]
        if entry := self.questions.get(blank.question or "") or self.pen.get(blank.by_hand or ""):
            entry.at.append(CellAt(sheet=X, line=line))

    # Schedule OI and Form 8843
    def citizenships(self, key: str, line: str) -> None:
        """The first is known of the filer: no nonresident part is worked out without it. That of a spouse may not be."""
        me = self.who.name
        country = self.who.country or self.ask("citizenship", key, line)
        if not country:
            return
        rows = self.ask("other_citizenships", key, line, country=country)
        names = dict.fromkeys([country, *(row["country"] for row in rows or ())])
        told = [f"{me}.citizenship", *([f"{me}.other_citizenships"] if rows else [])]
        self.put(key, line, ", ".join(names), _told(*told))

    def days_present(self, key: str, item: str, none: str) -> None:
        """The days of three years. ``none`` is how the form wants a year without one."""
        years = {year: nonresident._days(self.who.facts, year) for year in (self.year - 2, self.year - 1, self.year)}
        missing = {year for year, days in years.items() if days is None}
        if missing:
            rows = self.ask("days_present", key, *(f"{item}.{year}" for year in sorted(missing)), years=sorted(missing),
                            fits=lambda rows: missing <= {row["year"] for row in rows})
            years |= {row["year"]: row["days"] for row in rows or () if row["year"] in missing}
        for year, days in years.items():
            if days is not None:
                source = _told(f"{self.who.name}.days_present") if year in missing else self.source(key, f"{item}.{year}")
                self.put(key, f"{item}.{year}", str(days or none), source)
        self.who.here = years[self.year]

    def sched_oi(self, key: str) -> None:
        """"Answer all questions" (i1040nr p. 44). What the questionnaire knows, the calculator has filled in."""
        cells = self.sheets[key].cells
        self.citizenships(key, "a")
        self.write_answer("tax_residence", key, "b")
        if self.who.green:  # it was applied for, and there is one: nothing to ask, and no rule for somebody who gave it up
            self.tick(key, "c.yes", _told(f"{ME}.green_card_since"))
            self.tick(key, "d2.yes", _told(f"{ME}.green_card_since"))
        else:
            self.yes_no("green_card_applied", key, "c")
        gave_up = [self.yes_no("us_citizen_before", key, "d1"),
                   not self.who.green and self.yes_no("green_card_before", key, "d2")]
        if True in gave_up:
            self.note("expatriation_rules")
        self.visa_on_last_day(key)
        self.visa_changes(key)
        self.visits(key)
        self.days_present(key, "h", "-0-")
        if not {"i.yes", "i.no"} & cells.keys():
            self.last_return(key)
        self.tick(key, "j.no", self.scope("not_a_trust"))
        if "k.yes" in cells:
            self.tick(key, "k.alt_method.no", self.scope("work_only_in_us"))
        rows = [line.partition(".")[0] for line in cells if re.fullmatch(r"treaty_\d\.article", line)]
        # Column (c) goes by the article, and wages and a scholarship can stand under the same one, each in its own row.
        waiting = {f"{row}.months_claimed": cells[f"{row}.article"].value for row in rows
                   if f"{row}.months_claimed" not in cells}
        if waiting:
            articles = list(dict.fromkeys(waiting.values()))
            said = self.ask("treaty_months_claimed", key, *waiting, articles=articles,
                            fits=lambda said: {*articles} <= {row["article"] for row in said})
            months = {row["article"]: str(row["months"]) for row in said or ()}
            for line, article in waiting.items() if months else ():
                self.put(key, line, months[article], _told(f"{ME}.treaty_months_claimed"))
        # A treaty is for "a resident of that country within the meaning of the tax treaty" (i1040nr p. 45, Item L; Form
        # W-8BEN, line 9). With another country in item B the return contradicts itself, and only the person can say why.
        treaty = rows or self.says(f"{ME}.treaty_investment_rates") == "claim" or "india_standard_deduction" in self.pen
        lives = self.questions[f"{ME}.tax_residence"].value
        if treaty and lives and normalize_treaty_country(lives) != normalize_treaty_country(self.who.country):
            self.note("treaty_residence_differs", treaty=self.who.country, residence=lives)
        if rows:
            self.yes_no("treaty_taxed_abroad", key, "l2")
            if self.yes_no("treaty_competent_authority", key, "l3"):
                self.hand("competent_authority_letter")

    def visa_on_last_day(self, key: str) -> None:
        """Item E: the type of visa; for the visa waiver program "VWP" and the country; for no status at all a phrase."""
        held = self.sheets[key].cells.pop("e", None)
        if self.who.held(self.last_day, self.last_day)[-1:] == [(self.who.green, _GREEN_CARD)]:
            self.put(key, "e", _GREEN_CARD.capitalize(), _told(f"{ME}.green_card_since"))
        elif held is None or held.value.casefold() == "other":
            self.write_answer("visa_on_last_day", key, "e")
        elif held.value.upper() == "VWP":
            self.put(key, "e", f"VWP {self.who.country}", _told(f"{ME}.visa_periods", f"{ME}.citizenship"))
        else:
            self.put(key, "e", _visa(held.value), held.source)

    def visa_changes(self, key: str) -> None:
        """Item F, and a page for changes that its line does not hold."""
        lines, cells, changes = ("f.yes", "f.no", "f.details"), self.sheets[key].cells, self.who.changes()
        if not self.who.periods or any(status.casefold() == "other" for *_, status in self.who.periods):
            for line in lines:
                cells.pop(line, None)
            rows = self.ask("visa_changes", key, *lines)
            if rows is None:
                return
            changes = [(row["before"], row["after"], row["on"]) for row in rows]
            self.tick(key, "f.yes" if changes else "f.no", _told(f"{ME}.visa_changes"))
        elif changes and (self.who.green or "f.no" in cells):  # the calculator counts the visas of this year and before
            cells.pop("f.no", None)
            self.tick(key, "f.yes", _told(f"{ME}.visa_periods", *([f"{ME}.green_card_since"] if self.who.green else [])))
        if changes:
            said = []
            for was, now, day in changes:
                if _visa(was) != _visa(now):
                    was, now = _visa(was), _visa(now)
                said.append(f"{was} to {now} on {self.short(day)}")
            page, whole = None, [f"Changed status from {each}" for each in said]
            text = next((each for each in ("; ".join(whole), "; ".join(said))
                         if _fits(self.year, OI, "f.details", each)), None)
            if text is None and _printable("".join(said)):
                self.statement("status_changes", "Schedule OI (Form 1040-NR), Item F: Changes of Visa Type or Status",
                               *whole, count=len(said))
                text, page = _SEE_PAGE, "status_changes"
            self.put(key, "f.details", text or "; ".join(whole), cells["f.yes"].source, page=page)

    def visits(self, key: str) -> None:
        """Item G. Who was here on January 1 enters that day, and who was here on December 31 no departure (p. 45)."""
        cells = self.sheets[key].cells
        if nonresident._days(self.facts, self.year) == 0:
            return
        stays, source = [stay for stay in self.who.stays if stay[0] <= self.last_day and stay[1] >= self.first_day], None
        if not stays:
            lives = normalize_treaty_country(self.questions[f"{ME}.tax_residence"].value or self.who.country)
            if lives in ("canada", "mexico") and self.ask("regular_commuter", key, f"g.{lives}", country=lives):
                self.tick(key, f"g.{lives}", _told(f"{ME}.regular_commuter"))
                return
            rows = self.ask("visits", key, "g.visit_1.entered", "g.visit_1.departed", fits=lambda rows: all(
                row["entered"] <= self.last_day and row.get("departed", self.last_day) >= self.first_day for row in rows))
            stays = sorted((row["entered"], row.get("departed", self.last_day)) for row in rows or ())
            source = _told(f"{ME}.visits")
        dates = [(self.short(max(came, self.first_day)), self.short(left) if left < self.last_day else "") for came, left in stays]
        for i, visit in enumerate(dates[:8], 1):
            for part, day in zip(("entered", "departed"), visit):
                if day and (line := f"g.visit_{i}.{part}") not in cells:
                    self.put(key, line, day, source or self.source(key, line))
        if more := dates[8:]:
            self.statement(
                "visits", f"Schedule OI (Form 1040-NR), Item G: More Dates of Entry and Departure in {self.year}",
                "\n".join(f"Date entered: {came}    Date departed: {left}" if left else f"Date entered: {came}"
                          for came, left in more), count=len(more))

    def last_return(self, key: str) -> None:
        """Item I: the latest earlier year with a return. A joint return with a nonresident spouse is a Form 1040; which form
        a dual-status year ended with is not known."""
        said = self.profile.prior_filings.return_forms if self.profile and self.profile.prior_filings else {}
        year, source = self.year - 1, _told(f"{ME}.filed_forms")
        while answered(said.get(year)) and said[year].value == "not_filed":
            year -= 1
        form = {"1040": "1040", "1040-NR": "1040-NR", "1040_with_6013_election": "1040"}.get(
            said[year].value if answered(said.get(year)) else "")
        if form is None:
            rows = self.ask("last_return", key, "i.yes", "i.no", "i.details",
                            fits=lambda rows: all(row["year"] < self.year for row in rows))
            if rows is None:
                return
            source = _told(f"{ME}.last_return")
            year, form = (rows[0]["year"], rows[0]["form"]) if rows else (0, None)
        self.tick(key, "i.yes" if form else "i.no", source)
        if form:
            self.put(key, "i.details", f"{year}, Form {form}", source)

    def forms_8843(self) -> None:
        """"File Form 8843" goes for whoever leaves out days of presence (its p. 3), also for one whom a choice of the couple makes a
        resident for the year. On a joint return each of the two has their own."""
        if self.choice is None:
            people = [ME] if self.facts.residency.status != "resident" else []
        else:
            people = [person for person in ([ME, SPOUSE] if self.status == JOINT else [ME])
                      if self.choice.own[person].status != "resident"]
        for person in people:
            if nonresident._exempt_kinds(self.people[person].facts):
                self.add(key := f"{S8843}_2" if S8843 in self.sheets else S8843)
                if self.choice is not None:
                    self.about[key] = {"": person}

    def f8843(self, key: str) -> None:
        """With a Form 1040-NR that is the return lines 1a to 4a are on its Schedule OI. Behind a Form 1040 they are filled
        in here, although the statement has them too."""
        kinds, held = nonresident._exempt_kinds(self.who.facts), self.who.in_the_year()
        if self.main == NR:
            self.put(key, "1a", "Information provided on Form 1040-NR", self.scope("on_schedule_oi"), "information_on_1040nr")
        else:
            self.general_information(key)
        self.days_excluded(key)
        exempt = [record["year"] for record in self.who.facts.residency.result["exempt_years"]["records"] if record["exempt"]]
        family = any(nonresident.as_family(status) for status in held)  # whose school it is: that of the one they came with
        # "Complete Parts I and II of Form 8843", a teacher or trainee, and "Parts I and III", a student (p. 4).
        for kind, part in (("teacher_trainee", "5 6 7.* 8.*"), ("student", "9 10 11.* 12.* 13.* 14")):
            if kind not in kinds:
                self.leave_empty(key, *part.split())
        if "teacher_trainee" in kinds:
            teaches = any(re.search("SCHOLAR|RESEARCHER|PROFESSOR|TEACHER", status) for status in held if status[:1] == "J")
            self.address(key, "5" if teaches else "6", "teaching_institution" if teaches else "program_director", family)
            self.visa_types(key, "7", "JQ")
            self.over(key, "8", sum(self.year - 6 <= year < self.year for year in exempt) >= 2)
        if "student" in kinds:
            if not all(status[:1] == "Q" for status in held):  # with a "Q" visa "only lines 10 through 14" (p. 4)
                self.address(key, "9", "school", family)
            self.address(key, "10", "program_director", family)
            self.visa_types(key, "11", "FJMQ")
            self.over(key, "12", len(exempt) > 5)
            steps = self.yes_no("green_card_steps", key, "13")
            if steps:
                self.write_answer("green_card_steps_explained", key, "14")
            elif steps is False and self.who.green and self.who.green >= self.first_day:
                self.note("green_card_without_steps", since=self.who.green)

    def general_information(self, key: str) -> None:
        """Form 8843, lines 1a to 4a (p. 3): the visa of the most recent entry, and the status of the last day, with the
        change if it "has changed while in the United States" since then."""
        entry = self.who.entered_last() or ""
        if came_with := [status for _, status in self.who.held(entry, entry)]:
            self.put(key, "1a", f"{_visa(came_with[-1])}, {_full(entry)}", self.source(key, "1a"))
        elif rows := self.ask("last_entry", key, "1a", fits=lambda rows: rows[0]["entered"] <= self.last_day):
            entry = rows[0]["entered"]
            self.put(key, "1a", f"{rows[0]['visa']}, {_full(entry)}", _told(f"{self.who.name}.last_entry"))
        now = self.who.held(self.last_day, self.last_day)
        if now and now[-1][1].casefold() != "other":
            words = _visa(now[-1][1])
            real = [(was, to, day) for was, to, day in self.who.changes() if day <= self.last_day and _visa(was) != _visa(to)]
            if real and _visa(real[-1][1]) == words and real[-1][2] > entry:
                words += f", changed from {_visa(real[-1][0])} on {_full(real[-1][2])}"
            self.put(key, "1b", words[0].upper() + words[1:], self.source(key, "1b"))
        else:
            self.write_answer("visa_on_last_day", key, "1b")
        self.citizenships(key, "2")
        self.write_answer("passport_country", key, "3a")
        self.hand("passport_number", key, "3b")
        self.days_present(key, "4a", "0")

    def days_excluded(self, key: str) -> None:
        """Line 4b: the days of this year that the residency test leaves out. With the stays known they are counted. A total
        alone cannot always be split between two statuses, and then the person is asked."""
        if self.who.here is None:
            self.ask("days_present", key, "4b")
            return
        years = ExemptYearsResult.model_validate(self.who.facts.residency.result["exempt_years"])
        periods = residency._normalize_periods(self.who.given["visa_periods"])
        green, end = self.who.given.get("lpr_start"), date(self.year, 12, 31).toordinal()
        since = set(range(date.fromisoformat(green).toordinal(), end + 1)) if green else set()  # these count, on any visa
        exempt = residency._exempt_ordinals(periods, self.year, years) - since
        covered = residency._union_ordinals(periods, self.year) | since
        stays = residency._normalize_stays(self.who.given.get("stays"))
        if present := residency._present_by_year(stays, {self.year: self.who.here}):
            least = most = len(present[self.year] & exempt)
        else:
            outside = max(0, self.who.here - len(covered))  # days in no status that is known
            least, most = max(0, self.who.here - outside - len(covered - exempt)), min(self.who.here, len(exempt))
        if least != most:
            runs = [[day for _, day in run] for _, run in groupby(enumerate(sorted(exempt)), lambda each: each[1] - each[0])]
            spans = [[date.fromordinal(day).isoformat() for day in (run[0], run[-1])] for run in runs]
            said = self.ask("days_excluded", key, "4b", spans=spans, between=[least, most],
                            fits=lambda days: least <= days <= most)
            if said is not None:
                self.put(key, "4b", str(said), _told(f"{self.who.name}.days_excluded"))
            return
        source, asked = self.source(key, "4b"), self.questions.get(f"{self.who.name}.days_present")
        if asked is not None and self.year in asked.params["years"]:
            source.inputs.append(Ref(question=asked.key))
        self.put(key, "4b", str(least), source)

    def address(self, key: str, line: str, question: str, family: bool) -> None:
        """An F-2 or J-2 has the school of the husband or wife they came with, and the couple is asked for it once."""
        person = self.who.name
        if family and (other := next((p for p in self.people.values() if p is not self.who), None)) and any(
                not nonresident.as_family(status) and status[:1] in {mine[:1] for mine in self.who.in_the_year()}
                for status in other.in_the_year()):
            person, family = other.name, False
        if rows := self.ask(question, key, line, person=person, family=family):
            self.put(key, line, ", ".join(rows[0].values()), _told(f"{person}.{question}"))

    def over(self, key: str, item: str, yes: bool) -> None:
        """Lines 8 and 12 count the exempt years. With a "Yes" the days count, unless the person proves certain facts."""
        self.tick(key, f"{item}.{'yes' if yes else 'no'}")
        if yes:
            self.hand("exempt_years_statement", lines=[item], **({"people": [self.who.name]} if self.choice else {}))

    def visa_types(self, key: str, item: str, letters: str) -> None:
        """Lines 7 and 11: the visa of each of the six years before, where a year with two has the first."""
        for year in range(self.year - 6, self.year):
            types = [status[0] for _, status in self.who.held(f"{year}-01-01", f"{year}-12-31")
                     if re.match(f"[{letters}]-", status)]
            if types:
                self.put(key, f"{item}.{year}", types[0], self.source(key, f"{item}.{year}"))
        changed = [f"{_visa(now)}, acquired on {_spelled(day)} (before: {_visa(was)})" for was, now, day in self.who.changes()
                   if f"{self.year - 6}-01-01" <= day < self.first_day and _visa(was) != _visa(now)]
        if changed:
            whose = [("name", "Name", Blank(field=f"{self.who.name}.full"))] if self.choice else []
            self.statement("visa_types", f"Form 8843, Line {item}: Changes of Visa Type", *whose, *changed, line=item,
                           people=[self.who.name] if self.choice else None)

    # pages of our own
    def first_year_choice(self) -> None:
        """Of a year with two residencies."""
        period = dual_status_wages._elected(self.facts).qualifying_period
        self.first_year_page(
            [("address", "Address", Blank(field="address.line"))], period.start, period.end_of_31_days, period.continuous_presence_end,
            period.absence_days_treated_as_presence, dual_status_wages._days_next_year(self.facts))

    def first_year_choice_of(self, person: str) -> None:
        """Of one of a couple with the choice of section 6013. Each makes it alone, with a page of their own."""
        found, self.who = self.choice.first_year[person], self.people[person]
        self.first_year_page(
            self.named(person), found.start.isoformat(), found.end_of_31_days.isoformat(), found.present_until.isoformat(),
            [day.isoformat() for day in found.absences_counted], found.days_next_year if found.counted_to else None, people=[person])
        self.who = self.people[ME]

    def first_year_page(self, head: list[tuple[str, str, Blank]], start: str, end_of_31_days: str, until: str, absences: list[str],
                        days: int | None, people: list[str] | None = None) -> None:
        """What Pub. 519 (2025) p. 11 lists, and "a signed declaration that the election is being made" (the regulation).
        ``days``: those of the next year so far, None before it has begun."""
        after, start = self.year + 1, _spelled(start)
        counted: Any = ("days", f"Number of days of presence in the United States during {after}", None)
        if days is not None:
            counted_to = min(max(left for _, left in self.who.stays), f"{after}-12-31")
            through = f" (through {_spelled(counted_to)})" if counted_to < f"{after}-12-31" else ""
            # Days pass, and the count goes on with them. The days it leaves out change only with a trip.
            left_out = date.fromisoformat(counted_to).toordinal() - date(self.year, 12, 31).toordinal() - days
            counted = _Running(f"{counted[1]}: {days}{through}.", left_out)
        away = "; ".join(map(_spelled, absences)) or "none"
        self.statement(
            "first_year_choice", f"First-Year Choice Statement for {self.year}", *head,
            "I declare that I am making the first-year choice under section 7701(b)(4) of the Internal Revenue Code for "
            f"{self.year}.",
            f"I was not a resident of the United States in {self.year - 1}.",
            f"I am a resident of the United States under the substantial presence test in {after}.",
            counted,
            f"31-day period of presence during {self.year}: {start} through {_spelled(end_of_31_days)}.",
            f"Period of continuous presence during {self.year}: {start} through {_spelled(until)}.",
            f"Dates of absence from the United States during {self.year} that I am treating as days of presence: {away}.",
            signed=True, people=people, year=self.year)

    def named(self, person: str) -> list[tuple[str, str, Any]]:
        """"The name, address, and TIN of each spouse" (Pub. 519 (2025) p. 13)."""
        number: Any = Blank(field=f"{person}.tax_id")
        if person == SPOUSE and self.without_number:
            number = "applied for with the attached Form W-7"
        return [(f"{person}_name", "Name", Blank(field=f"{person}.full")), (f"{person}_number", "SSN or ITIN", number),
                (f"{person}_address", "Address", Blank(field="address.line" if person == ME else "spouse_address"))]

    def joint_choice(self) -> None:
        """A declaration that the election is being made and that its requirements are met, with name, address and number of each,
        signed by both: 26 CFR 1.6013-6(a)(4)(ii), for (h) by 1.6013-7(a)(3); Pub. 519 (2025) pp. 12 and 13."""
        section, names, last = self.choice.section, self.choice.names, f"December 31, {self.year}"
        own = {person: "citizen" if self.choice.own[person].citizen else "resident alien" for person in (ME, SPOUSE)}
        if section == "g":
            other = SPOUSE if names == [ME] else ME
            status = [
                ("nonresident", f"On {last}, this spouse was a nonresident alien", Blank(field=f"{names[0]}.full")),
                ("resident", f"On {last}, this spouse was a {own[other]} of the United States", Blank(field=f"{other}.full")),
                "The requirements of 26 CFR 1.6013-6(a)(1) are met."]
        else:
            first = f"January 1, {self.year}"
            status = [f"On {first}, each of us was a nonresident alien." if len(names) == 2 else
                      ("nonresident", f"On {first}, this spouse was a nonresident alien", Blank(field=f"{names[0]}.full")),
                      f"On {last}, " + (f"both of us were {own[ME]}s" if own[ME] == own[SPOUSE] else
                                        "one of us was a citizen and the other a resident alien") + " of the United States.",
                      "We both qualify to make this choice, and neither of us has made it before."]
        self.statement(
            "joint_choice", f"Statement of the Choice under Section 6013({section}) for {self.year}",
            *self.named(ME), *self.named(SPOUSE), f"We were married to each other on {last}.", *status,
            f"We make the election under section 6013({section}) of the Internal Revenue Code and choose to be treated as U.S. residents "
            f"for the entire tax year {self.year}.",
            signed=True, section=section, year=self.year)

    def deductions_by_period(self) -> None:
        """Form 1040 prints that line 12e is Schedule A's total. In a year with two residencies the calculator adds the
        deductions of the statement to it, and the two papers differ unless something says why. "Any statement must have your
        name, address, and TIN on it" (Pub. 519 (2025) p. 48)."""
        start = self.resident_from()
        parts = [(form, self.is_now(key, line := printed(key, "total", self.year)), line, who) for key, form, who in (
            ("sched_a", "Schedule A (Form 1040)", "resident"), ("sched_a_nr", "Schedule A (Form 1040-NR)", "nonresident"))]
        self.statement(
            "deductions_by_period", "Form 1040, Line 12e: Itemized Deductions in a Dual-Status Year",
            ("address", "Address", Blank(field="address.line")),
            f"I was a nonresident alien from January 1 through {_spelled(_day_before(start))}, and a resident alien from "
            f"{_spelled(start)}, through December 31, {self.year}.",
            f"Form 1040, line 12e, has the itemized deductions of both parts of the year: ${self.is_now(R, '12e'):,}.",
            *(f"{form}, line {line}, for the time as a {who} alien: ${amount:,}"
              for form, amount, line, who in parts if amount))

    def treaty_wages(self) -> None:
        """i1040nr p. 18: "a statement ... containing all information that would have otherwise been required on a Form
        8233", by that form's lines. What the treaty asks of the person was confirmed with the claim. For a student the
        instructions want the words of Pub. 519, App. A, which speak of a year to come; a return is about one that is over."""
        code, exempt, country = "treaty_wages", nonresident._exempt_wages(self.facts), normalize_treaty_country(self.who.country)
        treaty, student = load_treaty(country), nonresident._by_student_article(self.facts)
        limit = treaty.student.compensation_limit if student else treaty.employment_de_minimis.amount
        paid = nonresident._student_wages(self.facts) if student else None
        payers = [d.payer for d in self.facts.documents if d.kind == "W-2" and (paid is None or paid.get(d.id))]
        # "Enter the specific article of the treaty ... (for example, 'Article 14, paragraph 2'" (Instructions for Form 8233
        # (Rev. December 2025), p. 5, Line 12b): the paragraph with the limit. Schedule OI wants "the number" (i1040nr p. 46).
        name, article = self.treaty_with(), _article(
            treaty.student.compensation_limit_ref if student else treaty.employment_de_minimis.amount_text.partition(":")[0])
        held = [kind if start < self.first_day else f"{kind} since {_spelled(start)}"
                for start, end, kind in self.who.kinds() if start <= self.last_day and end >= self.first_day]
        entered, began = self.who.given.get("first_us_entry"), min(
            (start for start, _, status in self.who.periods if nonresident.as_student(status.upper())), default=None)
        if not student:
            entered = self.who.entered_last()
        elif not entered or entered != began:  # an earlier visit is not the arrival that the treaty means
            entered = self.ask("arrived_to_study_on", code, "entered", fits=lambda day: day <= self.last_day)
        lines: list[Any] = [
            f"I claim that ${exempt.from_w2:,} of the wages in box 1 of my Form W-2 is exempt from U.S. income tax under an "
            "income tax treaty, and I have left this amount out of Form 1040-NR, line 1a. Here is the information that Form "
            "8233 asks for. The numbers in parentheses are the lines of Form 8233.",
            ("foreign_tax_id", "Foreign tax identification number, if any (3)", None),
            ("address", "Permanent residence address (4)", Blank(field="home_address")),
            ("us_address", "Address in the United States (5)", Blank(field="address.us_line")),
            ("status", f"U.S. visa type and nonimmigrant status in {self.year} (6, 9a)", "; ".join(held)),
            ("status_expires", 'Date on which the current status expires, or "DS" for duration of status (9b)', None)]
        if country not in ("canada", "mexico"):  # their citizens leave line 7 out
            issued_by = self.ask("passport_country", code, "passport_country")
            lines += [("passport_country", "Country issuing passport (7a)", issued_by),
                      ("passport_number", "Passport number (7b)", None)]
        compensation = calc.irs_round(nonresident._treaty_wages(self.facts))
        lines += [
            ("entered", "Date of entry into the United States (8)", _spelled(entered) if entered else None),
            ("services", "Personal services that I performed (11a)", self.ask("services_described", code, "services")),
            ("employer", "Employer", "; ".join(payers) if all(payers) else None),
            f"Compensation for these services in {self.year} (11b): ${compensation:,}",
            f"Tax treaty (12a): income tax treaty between the United States and {name}",
            f"Treaty article (12b): {article}",
            f"Compensation that is exempt under this treaty (12c): ${exempt.total:,}",
            ("residence", "Country of residence (12d)", self.ask("tax_residence", code, "residence"))]
        if country == "korea":
            school = self.ask("school", code, "school", family=False)
            before = self.ask("treaty_claimed_before", code, "claimed_before")
            lines += [
                ("school", "School", school[0]["name"] if school else None),
                ("claimed_before", "Exemption claimed under this treaty, as a teacher, researcher or student, for income "
                                   "received before the date of my arrival", {True: "Yes", False: "No"}.get(before))]
        facts = "\n".join(f"{i}. {text.format(treaty=name, limit=limit, year=self.year)}"
                          for i, text in enumerate(_TREATY_FACTS[country], 1))
        self.statement(code, "Statement of Income Tax Treaty Exemption for Wages (Form 1040-NR, Lines 1a and 1k)",
                       *lines, f"Facts that justify the exemption (14):\n{facts}", country=self.who.country, article=article,
                       limit=limit if exempt.total == limit else None)

    def treaty_rates(self) -> None:
        """i1040nr p. 46: who "failed to submit adequate documentation to a withholding agent" attaches what Form W-8BEN
        would have said. A payer that sent a Form 1099, or withheld more than the treaty's rate, had none."""
        facts = self.facts if self.main == NR else dual_status_wages._nonresident_part(self.facts)
        payers: dict[str, list[str | None]] = {}
        for row in nonresident._rows(facts):  # not gains: no treaty has a lower rate for them, or the calculator refuses
            withheld = money(row.document, "7a") or Decimal(0)
            if row.document.kind != "1042-S" or withheld - row.amount * nonresident._rate(facts, row.kind).rate >= 1:
                payers.setdefault(row.kind, []).append(row.document.payer)
        if not payers:
            return
        incomes = []
        for kind, names in payers.items():
            found = nonresident._rate(facts, kind)
            claim = f"article {_article(found.article)}, rate of {(found.rate * 100).normalize():f}%"
            incomes.append((kind, f"{_INCOME_WORDS[kind]}, {claim} (10), paid by", "; ".join(names) if all(names) else None))
        born, when = self.says(f"{ME}.birth_date"), "I am"
        if self.main == R:  # "treaty provisions apply only to the part of the year you were a nonresident" (Pub. 519 p. 45)
            when = (f"From January 1 through {_spelled(_day_before(self.resident_from()))}, when I received this income, "
                    "I was a nonresident alien and")
        self.statement(
            "treaty_rates", "Statement of Income Tax Treaty Rates (Form 1040-NR, Schedule NEC)",
            "I claim the rates of an income tax treaty for the income below. Here is the information that Form W-8BEN asks "
            "for. The numbers in parentheses are the lines of Form W-8BEN.",
            f"Country of citizenship (2): {self.who.country}",
            ("address", "Permanent residence address (3)", Blank(field="home_address")),
            ("mailing_address", "Mailing address, if different (4)", Blank(field="address.line")),
            ("foreign_tax_id", "Foreign tax identifying number, if any (6a)", None),
            ("birth_date", "Date of birth (8)", _spelled(str(born)) if born else None),
            f"{when} a resident of {self.who.country} within the meaning of the income tax treaty between the United States and "
            f"{self.treaty_with()} (9).", *incomes, country=self.who.country)
