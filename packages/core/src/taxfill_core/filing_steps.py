"""What a person does with a printed packet: sign, put together, pay, mail, keep, and the last days. Codes, no sentences.

    filing_steps(packet, stamp=reviewed.stamp, outcome=computed.outcome, state="NY", foreign=False, paid_online=False,
                 deposit=True, today=today)

:mod:`taxfill_core.file_and_pay` tells AI clients the same in English. Its addresses and dates, and those in ``knowledge/``,
are used here; the days are those of the checkup's calendar. Every other rule is the official text its step
cites. Where a text leaves something open, the step says what to look up. TaxFill never files, and a packet that is no
return to file (``compare``, ``estimate``) has the one step that says so. The estimate of a year that nobody can file yet has
what comes next as well: the last payment that still counts for that year, when much will be owed; the papers of that year,
the final forms, a new look at the return, and the day it is due. One that is still stamped has what to finish first and the
last days: nobody should sign or mail a draft. The report about accounts abroad is no part of the return and waits for none of
this, so ``beside`` has it in every case but a comparison.

Read 2026-12-22, for returns of 2025: Instructions for Form 1040 pp. 7-9, 39, 62-67, 82-83, 86 and 126; for Form 1040-NR
pp. 4, 12-14, 22-23; for Form 1040-X (Rev. December 2025) pp. 2-5 and 10-12; Form 1040-V; Pub. 17 p. 11; Pub. 54 p. 6; Pub.
519 pp. 48-51; Pub. 1167 (Rev. 10-2026) pp. 18-19 and 28; and the irs.gov pages named below. Three things differ from what
file_and_pay prints:

* EFTPS is not named: "As of Nov. 12, 2026, EFTPS is no longer available for individuals" (irs.gov/payments/eftps...).
* An address goes by the year of mailing, not by the tax year (Instructions for Form 1040, pp. 8 and 83).
* "Do not staple" is official for the payment, its voucher and the top right corner of Forms 1040 and 1040-NR only.

Read 2026-12-24, for when the papers of 2026 come: General Instructions for Forms W-2 and W-3 (2026) p. 7; Instructions for
Form 1042-S (2026) p. 3; Pub. 1099 (2026) pp. 2 and 29-32. For the tax of 2026 paid ahead: Form 1040-ES (2026) pp. 1 and 4-7;
Form 1040-ES (NR) (2026) pp. 1 and 3-5; Pub. 505 (2026) pp. 21-22; and three irs.gov pages about Direct Pay and the account.

Read 2026-12-26, for the joint return by choice: Pub. 519 (2025) pp. 11-14; 26 CFR 1.6013-6, 1.6013-7 and 301.7701(b)-4(c)(3)(v);
Form 4868 (2025) p. 1; Instructions for Form W-7 (Rev. December 2024) pp. 5-6.

Read 2026-12-27, for accounts abroad: the irs.gov page about the FBAR; FinCEN's line item instructions pp. 4 and 8 and its notice
of the due date; Form 8938 (Rev. November 2021) and (Rev. December 2026), p. 1 each, and their instructions, When To File.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from itertools import chain
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from taxfill_core import share_pages
from taxfill_core.calc import _roll_7503
from taxfill_core.checkup import (
    _I1040,
    _I1040NR,
    _P519,
    CheckupFacts,
    Deadline,
    FilingHistory,
    Later,
    _Calendar,
    _days_of,
    _Filed,
    _given,
    _pack,
    days_of,
)
from taxfill_core.compute.engine import law, money
from taxfill_core.compute.joint_compare import WithTheExtension
from taxfill_core.compute.models import STATUS_OF_BOX, ByChoice, FactDocument, Outcome
from taxfill_core.compute.years import ESTIMATE_YEARS
from taxfill_core.dual_status import RETURN_LABEL, STATEMENT_LABEL
from taxfill_core.file_and_pay import (
    _AMENDED_FAQ_CITATION,
    _F1040X_AUSTIN_INTERNATIONAL,
    _F1040X_BY_STATE,
    _F1040X_INSTRUCTIONS_URL,
    _FS_2026_02_CITATION,
    _IRS_STATE_SITES_CITATION,
    _PAY_BY_CHECK_CITATION,
    _deadline_citation,
    _dual_status_row,
    _expand_state,
    _pack_address_entry,
)
from taxfill_core.knowledge import Citation
from taxfill_core.packet_models import STAMP_REASONS, Packet, Sheet, StampReason
from taxfill_core.read_return import FiledForm, FiledLine, FiledReturn

__all__ = ["STEP_CODES", "STEP_VALUES", "FilingSteps", "Step", "choice_too_late", "filing_steps", "pay_ahead_by", "return_due"]

# Each code with its parameters, all of them always there. Dates are ISO strings, amounts whole dollars.
STEP_CODES: dict[str, tuple[str, ...]] = {
    # sign
    "print_one_side": (),                           # each page on its own sheet, US Letter, at the size it has
    "sign_by_hand": ("form", "page", "people"),     # in ink, with the date and the occupation; it covers all that is behind
    "write_by_hand": ("places",),                   # all that is left for the pen: [{code, params, needed, at: [{sheet, line}]}]
    "stays_empty": ("form", "first", "last"),       # lines that are empty on purpose, because the return says it already
    "cannot_sign": ("who",),                        # how the other spouse, or the parent of a minor, signs instead
    "leave_unsigned": ("forms",),                   # forms with a signature line that stays empty inside a return
    "updated_return_signature": ("form",),          # the Form 1040 behind a Form 1040-X with figures: no second signature
    "sign_statement": ("statement", "people"),      # a statement of the packet that needs a signature of its own
    "ip_pin": ("year",),                            # the number the IRS gave for the calendar year of filing, if it did
    # put together
    "mark_top": ("form", "words"),                  # tick "Other" at the top and write the words; only when not printed
    # The order. by_hand: what the person adds, [{code, params, before}], before: the sheet that comes next, or None.
    "stack": ("sheets", "by_hand", "statements"),
    # To the front of form, [{form, copy}] each: those of the entered ones that belong there, the entered ones that change
    # nothing on an amended return, and one that nobody can enter here.
    # TaxFill does not make this form. url: the revision for the year; highest and year_end: the dollars of all accounts together,
    # year_end None while the balances of December 31 are not all known.
    "form_8938": ("year", "url", "instructions", "sequence", "highest", "year_end", "at_least"),
    "attach_income_forms": ("form", "front", "not_needed", "if_any"),
    "enclose_payment": (),                          # check and voucher loose in the envelope
    "no_staples_in_corner": ("forms",),             # top right: "Do not write or staple in this space"
    "leave_out": ("what",),
    # pay
    "pay_online": ("amount", "ways", "url"),        # needed when the balance is paid online, else the other way to pay
    "pay_by_check": ("amount", "payee", "note"),    # note: what to write on it beside name, address, phone and tax ID
    "voucher": ("year", "url"),                     # Form 1040-V
    "no_us_bank": ("url",),                         # a check has to be drawn on a U.S. bank; a wire from abroad
    "cannot_pay_all": ("url",),                     # file anyway, and ask for a payment plan
    # Interest from since, a penalty for paying after pay_by and one for sending the return after file_by, in percent a month:
    # the IRS works them out and sends a bill. extended: the later file_by, where nobody said whether there was an extension;
    # abroad: that of both penalties for a citizen or resident who lived abroad. later and disaster: as for the last days.
    "late_charges": ("since", "pay_by", "file_by", "extended", "abroad", "later", "disaster", "filing_percent", "payment_percent",
                     "most_percent", "minimum", "minimum_after_days"),
    "amended_charges": ("since", "later", "disaster", "payment_percent", "most_percent", "days"),    # a penalty only days after a bill
    "refund_deposit": (),                           # the numbers of an own account in the U.S.
    "refund_no_account": ("days", "weeks"),         # a letter asks for an account; without an answer a check, weeks later
    "refund_by_check": (),                          # a paper Form 1040-X cannot ask for a deposit
    "nothing_to_pay": (),
    # mail
    # A return with a First-Year Choice of a couple, before the test for the next year is met. day: the first one, None: not
    # known; people: who makes the choice. Until then Form 4868, with the tax as a nonresident all year where it is known.
    "wait_to_send": ("day", "people"),
    "ask_for_more_time": ("by", "until", "tax", "paid", "to_pay", "url"),
    "wait_for_first_refund": (),                    # until the first return is processed
    "mail_to": ("address", "with_payment", "post_only", "mailed_in"),   # mailed_in: the year it holds for; None: not said
    "look_up_address": ("why", "url"),              # territory: beside mail_to; the others: instead of it
    "notice_address": (),                           # an answer to an IRS notice goes to the address in the notice
    "with_form_w7": ("address",),                   # an ITIN application goes along: another address for all of it. needed: it does
    "envelope": ("amended",),                       # postage and sender; amended: one envelope for each year
    "proof_of_mailing": ("foreign",),
    "private_delivery": ("center", "url"),          # the listed services, to the center's street address; not with a check
    "state_return": ("amended", "url"),             # separate, to the state
    "efile_possible": ("form",),                    # with other software; TaxFill never files
    "efile_lots": ("url",),                         # totals of many lots sent so: the list follows on paper with Form 8453
    "paper_only": ("why",),
    "efile_not_settled": ("form",),                 # with the statement of a couple's choice: no text says whether it can be sent so
    "amend_later_years": ("year",),                 # a choice made late: the returns already sent for the years after year too
    "not_for_filing": ("goal",),                    # for a comparison or an estimate
    # after it, for the estimate of a year that nobody can file yet
    # An offer until its day has passed: it can lower the penalty for too little tax paid during the year. There is none when
    # the tax less what was withheld is under minimum, or when percent of this year's tax was paid on time, or
    # last_year_percent of last year's, which is high_income_percent after an income above high_income. form: the name printed
    # on the voucher.
    "pay_estimated_tax": ("amount", "by", "year", "minimum", "percent", "last_year_percent", "high_income",
                          "high_income_percent", "ways", "url", "form", "voucher_url"),
    "wait_for_documents": ("documents",),           # those that a pay stub stands in for: [{form, payer, by, passed}], by: the last day to send it
    "wait_for_final_forms": ("forms",),             # those with a figure that rests on a draft: the form or its instructions
    "look_again": (),                               # enter the papers, and answer again what is about the day of filing
    "finish_first": ("reasons",),                   # with nothing but the days, while the pages are stamped
    # beside the return
    # FinCEN Form 114, which each person sends alone. date and until: the usual day and the later one that nobody has to ask for;
    # time: which of them is ahead. accounts: [{person, total, accounts: [{bank, country, amount}]}], the highest balance of each
    # in dollars, to copy, with until, the last day of a deposit, or None; empty while the accounts are not entered. each: both
    # spouses may have to send one. child: there are dependents, and an account of a child has a report of its own.
    "fbar": ("year", "date", "until", "time", "each", "child", "amended", "accounts", "url"),
    # Of an estimate, while the accounts are not above $10,000 by the last rate that is known. total: the dollars by that rate.
    "fbar_look_again": ("year", "total", "url"),
    # keep
    "keep_copy": ("what", "years", "years_from_payment"),
    "follow_refund": ("weeks", "most_months", "url"),           # most_months: with tax withheld on Form 1042-S; else None
    "follow_amendment": ("weeks", "usual_weeks", "most_weeks", "url"),
    "after_the_choice": ("section", "year"),        # (g) goes on after year, with the box and the name; (h) was once, for year
    # A First-Year Choice counts only with a return in time. sure: with every day that nobody has answered about, too.
    # extended: the last day if Form 4868 was sent, while nobody has said whether it was; else None.
    "first_year_choice_late": ("due", "sure", "extended"),
    # The last days, those of checkup.Deadline. passed: over in every reading; unsure: over, but not if one of later holds,
    # [{why, until}] with why of LATER_CODES and only those that are still ahead.
    "return_due": ("date", "passed", "unsure", "later", "no_wages"),    # no_wages: June, no wages that tax is withheld from
    "extended_due": ("date", "passed", "unsure", "later", "ask_by"),
    # Two months more to file and pay, with a statement that says why; extended: with Form 4868, asked for by then.
    "abroad_extension": ("date", "extended"),
    # if_on_time: the first return's day is not known. weekend: the three years end on one, and the next working day counts.
    "refund_claim": ("date", "passed", "unsure", "later", "counted_from", "if_on_time", "weekend"),
    # A joint return in place of a separate one: three years from the day the return was due, whenever it was sent.
    "refund_claim_joint": ("date", "passed", "unsure", "later", "counted_from"),
    "refund_claim_prepaid": ("date", "passed", "unsure", "later"),      # tax withheld or paid ahead comes back until then only
    "refund_claim_1099": ("date", "passed", "unsure", "later"),         # and tax withheld on Forms 1099, of a return due in June
    "refund_claim_payment": ("date", "passed", "unsure", "later", "counted_from", "amount"),
    # Form 1040-NR after this day, or after an IRS letter that none was filed: no deductions, no credit but the tax withheld.
    "deductions_last_day": ("date", "passed"),
    # The same day, for a corrected Form 1040-NR in place of a Form 1040. No official text says whether it also binds somebody
    # who had filed a Form 1040 in time: a day to be safe, not one that is over for certain.
    "deductions_day_corrected": ("date", "passed"),
    # One of the two can end a choice under (g) for the year until the return is due; extended: the regulation counts more time too.
    "revoke_choice_by": ("year", "date", "extended"),
    "joint_choice_by": ("date", "passed"),          # the choice of a couple on an amended return
}
# Parameters whose values are codes that need words too, by name or by "<code>.<name>". Forms and sheets go by the key of
# their pack, a statement by its own code; ``words`` is English, to be written on the paper as it stands.
STEP_VALUES: dict[str, tuple[str, ...]] = {
    "people": ("taxpayer", "spouse"),
    "who": ("spouse", "child"),
    "leave_out.what": ("correspondence", "first_return", "state_return", "form_3520", "fbar"),
    "keep_copy.what": ("return", "documents", "mailing_receipt", "payment_proof"),
    "ways": ("irs_account", "direct_pay", "card_or_wallet", "cash"),
    "look_up_address.why": ("state", "later_year", "territory"),
    "paper_only.why": ("dual_status", "too_old", "form_w7"),
    "section": ("g", "h"),
    "goal": ("compare", "estimate"),
    "time": ("open", "extended", "late"),
    "reasons": STAMP_REASONS[2:],  # the first two are the goals above
}


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(description="One of STEP_CODES.")
    params: dict[str, Any] = Field(default_factory=dict)
    citations: list[Citation] = Field(default_factory=list)
    needed: bool = Field(default=True, description="False: only in the case it names, or good to know.")


class FilingSteps(BaseModel):
    """In the order in which they are done. A section can be empty."""

    model_config = ConfigDict(extra="forbid")

    sign: list[Step] = Field(default_factory=list)
    assemble: list[Step] = Field(default_factory=list)
    pay: list[Step] = Field(default_factory=list)
    mail: list[Step] = Field(default_factory=list)
    beside: list[Step] = Field(default_factory=list)
    keep: list[Step] = Field(default_factory=list)
    dates: list[Step] = Field(default_factory=list)


def _step(code: str, *citations: Citation, needed: bool = True, **params: Any) -> Step:
    assert set(params) == set(STEP_CODES[code]), (code, sorted(params))
    return Step(code=code, params=params, citations=list(citations), needed=needed)


# ── the sources ──────────────────────────────────────────────────────────────
def _i1040(where: str) -> Citation:
    return Citation(source=f"Instructions for Form 1040 (2025), {where}", url=_I1040)


def _i1040nr(where: str) -> Citation:
    return Citation(source=f"Instructions for Form 1040-NR (2025), {where}", url=_I1040NR)


def _i1040x(where: str) -> Citation:
    return Citation(source=f"Instructions for Form 1040-X (Rev. December 2025), {where}", url=_F1040X_INSTRUCTIONS_URL)


def _p519(where: str) -> Citation:
    return Citation(source=f"IRS Pub. 519 (2025), {where}", url=_P519)


def _irs(source: str, page: str) -> Citation:
    return Citation(source=source, url=f"https://www.irs.gov/{page}")


_CITE_PRINT = _irs(
    'IRS Pub. 1167 (Rev. 10-2026), 6.2.6, p. 28: "Both sides of the paper may be used for multi-page forms, but it is '
    'unacceptable to intermingle forms"; 3.3.8, p. 19, on the back of a form of one page; 3.2.4 and 3.3.5, pp. 18-19: 8.5 '
    'by 11 inches, as large as the official form', "pub/irs-pdf/p1167.pdf")
_CITE_ANY_SIGNATURE = _irs(
    'Internal Revenue Manual 21.5.3.4.4 (10-01-2025): "If Form 1040-X isn\'t signed, however a Form 1040 matching the '
    'correct amount column of Form 1040-X is attached and signed, accept the signature"', "irm/part21/irm_21-005-003r")
_CITE_301 = _irs("IRS Topic no. 301, When, how and where to file (read 2026-12-22): both spouses sign, or one for the "
                 "other; W-2, and any income document with federal income tax withheld, to the front", "taxtopics/tc301")
_CITE_W2 = _irs('Form W-2 (2025), Copy B: "To Be Filed With Employee\'s FEDERAL Tax Return"', "pub/irs-prior/fw2--2025.pdf")
_CITE_1042S = _irs('Form 1042-S (2025), Copy C: "Attach to any Federal tax return you file"',
                   "pub/irs-prior/f1042s--2025.pdf")
_CITE_CORNER = _irs('Form 1040 (2025), p. 1, top right: "Do not write or staple in this space"',
                    "pub/irs-prior/f1040--2025.pdf")
_CITE_1040V = _irs(
    'Form 1040-V (2025), p. 1: payable to "United States Treasury"; name, address, daytime phone number, SSN or ITIN (the '
    'first one of a joint return), year and form; "Don\'t staple or otherwise attach your payment or Form 1040-V to your '
    'return or to each other"', "pub/irs-prior/f1040v--2025.pdf")
_CITE_AMEND = _irs(
    'IRS, File an amended return (updated 2026-11-02): "Mail a check or money order payable to United States Treasury with '
    'Form 1040-V"; "Don\'t attach your state tax return to your amended return"', "filing/file-an-amended-return")
_CITE_PAYMENTS = _irs("IRS, Payments (updated 2026-10-13); EFTPS is closed to individuals (its page, updated 2026-12-18)",
                      "payments")
_FORM_8453 = "https://www.irs.gov/forms-pubs/about-form-8453"
_CITE_LOTS = _irs(
    'Instructions for Form 8949 (2025), E-file, p. 5: "If you e-file your return but choose not to report each transaction on a '
    'separate row on the electronic return, you must attach Form 8949 to Form 8453 ... and mail the forms to the IRS"; "one or more '
    'statements ... instead of attaching Form 8949, if the statements are in a format similar"', "pub/irs-prior/i8949--2025.pdf")
_CITE_WIRE = _irs("IRS, Foreign electronic payments (updated 2026-05-22): a wire from a foreign bank",
                  "individuals/international-taxpayers/foreign-electronic-payments-tax-type-codes")
_CITE_LATE = _irs("IRS, Failure to file penalty (read 2026-12-22): 5% a month of the tax not paid on time, at most 25%; "
                  "more than 60 days late at least $525, or all of that tax if it is less (returns due after 2025)",
                  "payments/failure-to-file-penalty")
_P17 = "pub/irs-prior/p17--2025.pdf"
_CITE_ON_TIME = _irs(
    'IRS Pub. 17 (2025), ch. 1, Filing paper returns on time, p. 11: "mailed in an envelope that is properly addressed, has '
    'enough postage, and is postmarked by the due date"; registered and certified mail as evidence of delivery', _P17)
_CITE_ABROAD = _irs(
    "IRS Pub. 54 (Rev. December 2025), ch. 1, Automatic 2-month extension, p. 6: U.S. citizens and resident aliens who live "
    "and work outside the United States and Puerto Rico on the regular due date; a statement goes with the return; interest "
    "runs on", "pub/irs-pdf/p54.pdf")
_CITE_EFILE = _irs('IRS Pub. 1345, ch. 2, p. 6: e-file "is limited to tax returns with prescribed due dates in the current '
                   'year and two previous years", with a short pause at the end of the year', "pub/irs-pdf/p1345.pdf")
_CITE_FOREIGN_POSTMARK = _irs("Rev. Rul. 2002-23, I.R.B. 2002-18, p. 811: postmarked abroad by the last day is on time",
                              "pub/irs-irbs/irb02-18.pdf")
_CITE_WAIT = _irs('IRS Tax Tip 2023-47: "Taxpayers expecting a refund should not file an amended return before their '
                  'original return has processed"', "newsroom/mistakes-happen-heres-when-to-file-an-amended-return")
_CITE_FBAR = _irs("Report of Foreign Bank and Financial Accounts (FBAR): FinCEN Form 114 is filed online with FinCEN, not with the tax return",
                  "businesses/small-businesses-self-employed/report-of-foreign-bank-and-financial-accounts-fbar")
_CITE_FBAR_DAYS = _irs(
    'IRS, Report of Foreign Bank and Financial Accounts: "due April 15 following the calendar year reported"; "an automatic extension '
    'to October 15"; "you should file late FBARs as soon as possible to keep potential penalties to a minimum"',
    "businesses/small-businesses-self-employed/report-of-foreign-bank-and-financial-accounts-fbar")
_CITE_FBAR_KEEP = Citation(
    source='FinCEN, FBAR Line Item Filing Instructions, p. 8: "The records must be retained for a period of 5 years"',
    url="https://www.fincen.gov/report-foreign-bank-and-financial-accounts")
_FBAR_SITE = "https://bsaefiling.fincen.gov/"
# "the most current revision of Form 8938 for tax years beginning in 2026", as the instructions of December 2026 say.
_FORM_8938 = {2025: ("Rev. November 2021", "irs-prior/f8938--2021.pdf", "irs-prior/i8938--2021.pdf"),
              2026: ("Rev. December 2026", "irs-pdf/f8938.pdf", "irs-pdf/i8938.pdf")}
_CITE_3520 = _irs(
    'Instructions for Form 3520 (Rev. December 2025), When and Where To File, p. 3: to P.O. Box 409101, Ogden, UT 84409, for '
    'a calendar year by April 15', "pub/irs-pdf/i3520.pdf")
_CITE_SEPARATE = _irs('IRS Tax Tip 2018-118: "They should mail each tax year\'s Form 1040-X in separate envelopes"',
                      "newsroom/what-taxpayers-should-know-about-amending-a-tax-return")
_CITE_CENTERS = _irs("IRS, Submission processing center street addresses for private delivery service (updated 2026-10-29)",
                     "filing/submission-processing-center-street-addresses-for-private-delivery-service-pds")
_CITE_W2_COMES = _irs(
    'General Instructions for Forms W-2 and W-3 (2026), p. 7: "Generally, you must furnish Copies B, C, and 2 of Form W-2 to '
    'your employees by February 1, 2027"', "pub/irs-prior/iw2w3--2026.pdf")

# By the name that is printed on the voucher.
_CITE_1040ES = {form: _irs(
    f'Form {form} (2026), p. 1: who must pay, and the 110%; {due}: the last payment, "Jan. 15, 2027"; {penalty}: "The penalty '
    f'is imposed on each underpayment for the number of days it remains unpaid"; {ways}: the ways to pay',
    f"pub/irs-prior/{file}--2026.pdf") for form, file, due, penalty, ways in (
        ("1040-ES", "f1040es", "p. 4", "p. 5", "pp. 5-7"), ("1040-ES (NR)", "f1040esn", "p. 3", "p. 4", "pp. 4-5"))}
_CITE_ESTIMATED = _irs(
    'IRS, Types of payments available to individuals through Direct Pay (updated 2026-10-25): "Estimated tax", 1040-ES, in '
    'January for the "Current calendar year or previous year"',
    "payments/types-of-payments-available-to-individuals-through-direct-pay")
_CITE_DIRECT_PAY = _irs(
    'IRS, Pay from your bank account (updated 2026-11-18): "If you’ve never filed taxes or it’s been over 6 years since you '
    'filed, you can pay another way"', "payments/direct-pay-with-bank-account")
_CITE_DRAFTS = _irs('IRS, Draft tax forms (updated 2026-08-08): "Do not file draft forms and do not rely on information in '
                    'draft instructions or publications"', "draft-tax-forms")
_W7 = "pub/irs-pdf/iw7.pdf"
_CITE_W7 = _irs('Instructions for Form W-7 (Rev. December 2024), pp. 5-6: "Attach Form W-7 to the front of your tax return"; "If you mail '
                'your application, don\'t use the mailing address in the instructions for your tax return"', _W7)
_CITE_W7_PAPER = _irs('Instructions for Form W-7 (Rev. December 2024), pp. 5-6: "You can\'t electronically file (e-file) a return using an '
                      'ITIN in the calendar year the ITIN is assigned"', _W7)
_CITE_4868 = _irs("Form 4868 (2025), p. 1: by the regular due date, with a proper estimate of the tax", "pub/irs-prior/f4868--2025.pdf")
_CITE_CHOICE = {section: Citation(source=f"26 CFR 1.6013-{part}", url=f"https://www.ecfr.gov/current/title-26/section-1.6013-{part}")
                for section, part in (("g", 6), ("h", 7))}
_CITE_570 = _irs("IRS Pub. 570 (2025), Tax Guide for Individuals With Income From U.S. Territories, ch. 3, Where to file",
                 "pub/irs-pdf/p570.pdf")

_MILITARY = {"AA", "AE", "AP"}
_TERRITORIES = {"AS", "GU", "MP", "PR", "VI"}
# Withholding on each paper of income, and the letter printed on the recipient's copy.
_WITHHELD = {"W-2": ("2",), "1042-S": ("7a",), **dict.fromkeys(("1099-INT", "1099-DIV", "1099-B", "1099-MISC"), ("4",))}
_COPIES = {**dict.fromkeys(_WITHHELD, "B"), "W-2c": "B", "1042-S": "C"}


# ── the packet ───────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class _Case:
    packet: Packet
    lead: Sheet  # what is signed and lies on top: Form 1040-X, or the return itself
    main: Sheet
    statement: Sheet | None  # the second main form of a dual-status year
    outcome: Outcome
    state: str
    foreign: bool
    paid_online: bool
    deposit: bool
    extended: bool | None
    today: date
    calendar: _Calendar
    days: dict[str, Deadline]  # the days beside a claim
    claims: list[Deadline]
    extension: WithTheExtension | None

    @property
    def amended(self) -> bool:
        return self.lead is not self.main

    @property
    def with_columns(self) -> bool:
        """A Form 1040-X with figures, which a Form 1040 in place of a Form 1040 has."""
        return self.amended and any(cell.kind == "amount" for cell in self.lead.cells.values())

    @property
    def nonresident(self) -> bool:
        return self.main.pack == "f1040nr"

    @property
    def late(self) -> bool:
        """After the day the return was due, by what is known."""
        return self.today > self.days["return_due"].date

    @property
    def by_check(self) -> bool:
        return self.outcome.kind == "owed" and not self.paid_online

    @property
    def choice(self) -> ByChoice | None:
        return self.packet.facts.by_choice if self.packet.facts is not None else None

    @property
    def choosing(self) -> bool:
        """The couple makes its choice on this return."""
        return any(paper.code == "joint_choice" for paper in self.packet.statements)

    @property
    def with_form_w7(self) -> bool:
        return any(entry.code == "form_w7" for entry in self.packet.by_hand)

    @property
    def documents(self) -> list[FactDocument]:
        return self.packet.facts.documents if self.packet.facts is not None else []


def _unsent(main: Sheet, statement: Sheet | None, year: int) -> FiledReturn:
    """The packet's own return for the calendar, which reads lines 1a, 25a and 25b: wages, and tax withheld from them and on
    Forms 1099. A dual-status year can have them on either of its two forms."""
    sheets = [sheet for sheet in (main, statement) if sheet is not None]
    lines = {line: sum(int(s.cells[line].value) for s in sheets if line in s.cells) for line in ("1a", "25a", "25b")}
    box = next((name.partition(".")[2] for name in main.cells if name.startswith("filing_status.")), None)
    box = {status: name for name, status in STATUS_OF_BOX.items()}.get(box, box)  # Form 1040-NR prints the long names
    return FiledReturn(ok=True, form="1040-NR" if main.pack == "f1040nr" else "1040", year=year, filing_status=box, forms={
        main.pack: FiledForm(lines={line: FiledLine(raw=str(amount), amount=amount, how="typed") for line, amount in lines.items()})})


def filing_steps(packet: Packet, *, stamp: Sequence[StampReason], outcome: Outcome, state: str | None, foreign: bool,
                 paid_online: bool, deposit: bool, facts: CheckupFacts | None = None, history: FilingHistory | None = None,
                 extension: WithTheExtension | None = None, today: date) -> FilingSteps:
    """``stamp``: ``Reviewed.stamp``, why the pages are stamped; empty when they are not.
    ``outcome``: what this packet brings or costs, so for an amended return the draft's ``bottom_line`` and not the
    outcome of the return behind it. ``state``: two letters or the name; ``foreign``: the person lives abroad now.
    ``paid_online``: the balance is, or will be. ``facts`` and ``history``: what ``checkup`` was given, for the days of an
    amended return; without ``facts``, those of the packet. Of a first return today is the day of sending. ``extension``:
    what ``compare_choice`` says that Form 4868 of a couple takes who wait for a First-Year Choice.

    A packet without a return is a ValueError."""
    if packet.goal in ("compare", "estimate") and packet.year not in ESTIMATE_YEARS:
        return FilingSteps(mail=[_step("not_for_filing", goal=packet.goal)])
    by_role = {sheet.role: sheet for sheet in packet.sheets}
    main, history = _returned(by_role), _with_extension(packet, history)
    calendar, days = _calendar(packet, facts, history, today)
    claims = [d for d in days if d.code.startswith("refund_claim")]
    if "amended_return" in by_role and calendar.filed_on is None:   # the last day if the first return was sent in time
        in_time = calendar.first.counted
        _, others = _calendar(packet, facts, history.model_copy(update={"filed_on": in_time}), max(today, in_time))
        claims = [d for d in others if d.code.startswith("refund_claim")]
    case = _Case(packet=packet, lead=by_role.get("amended_return", main), main=main, statement=by_role.get("statement"),
                 outcome=outcome, state=(state or "").strip(), foreign=foreign, paid_online=paid_online, deposit=deposit,
                 extended=history.extended, today=today, calendar=calendar, days={d.code: d for d in days if d not in claims},
                 claims=claims, extension=extension)
    if packet.year in ESTIMATE_YEARS:
        return FilingSteps(mail=list(_until_it_can_be_filed(case)), beside=list(_beside(case)), dates=[next(_dates(case))])  # the day the return is due
    if stamp:
        return FilingSteps(mail=[_step("finish_first", reasons=list(stamp)), *_wait(case)], beside=list(_beside(case)),
                           dates=list(_dates(case)))
    return FilingSteps(sign=list(_sign(case)), assemble=list(_assemble(case)), pay=list(_pay(case)), mail=list(_mail(case)),
                       beside=list(_beside(case)), keep=list(_keep(case)), dates=list(_dates(case)))


def return_due(packet: Packet, today: date) -> Deadline:
    """The day by which the return and its tax are due, of an estimate too."""
    return next(d for d in _calendar(packet, None, _with_extension(packet, None), today)[1] if d.code == "return_due")


def _with_extension(packet: Packet, history: FilingHistory | None) -> FilingHistory:
    """For a first return, what the calculator was told about Form 4868."""
    history = history or FilingHistory()
    if packet.goal == "amend" or history.extended is not None or packet.facts is None:
        return history
    said, paid = (packet.facts.answers.get(f"taxpayer.{name}") for name in ("extension", "extension_paid"))
    told = True if paid else False if str(said).strip().casefold() == "none" else None
    return history.model_copy(update={"extended": told})


def _returned(by_role: dict[str, Sheet]) -> Sheet:
    if "return" not in by_role:
        raise ValueError("a packet without a return")
    return by_role["return"]


def _calendar(packet: Packet, facts: CheckupFacts | None, history: FilingHistory, today: date) -> tuple[_Calendar, list[Deadline]]:
    by_role = {sheet.role: sheet for sheet in packet.sheets}
    given = facts or (_given(packet.facts) if packet.facts is not None else CheckupFacts(year=packet.year))
    unsent = "amended_return" not in by_role
    filed = None if unsent else packet.filed
    if filed is None:
        filed = _unsent(_returned(by_role), by_role.get("statement"), packet.year)
    return days_of(filed, given, history, today, packet.computed, unsent=unsent)


# ── an estimate ──────────────────────────────────────────────────────────────
def _until_it_can_be_filed(c: _Case) -> Iterator[Step]:
    yield _step("not_for_filing", goal=c.packet.goal)
    yield from _paid_ahead(c)
    yield from _wait(c)
    if missing := [d for d in c.documents if d.projected]:
        by = _roll_7503(date(c.packet.year + 1, 1, 31))
        yield _step("wait_for_documents", _CITE_W2_COMES, documents=[
            {"form": d.kind, "payer": d.payer, "by": by.isoformat(), "passed": c.today > by} for d in missing])
    if forms := next((note.params["forms"] for note in c.packet.notes if note.code == "drafts_used"), []):
        yield _step("wait_for_final_forms", _CITE_DRAFTS, forms=forms)
    yield _step("look_again")


def pay_ahead_by(packet: Packet, outcome: Outcome, today: date) -> date | None:
    """The last day to pay estimated tax for the year of an estimate. None once it has passed, and when the calculator sees no
    penalty to lower. It is the same day for everybody: a nonresident without wages that tax is withheld from pays in three
    parts and not in four, and the last one is due on January 15 as well (Form 1040-ES (NR) (2026), p. 3)."""
    by = law(packet.year).tax.estimated_tax_penalty.installment_due_dates[-1]
    possible = outcome.kind == "owed" and any(note.code == "underpayment_penalty_not_figured" for note in packet.notes)
    return by if possible and today <= by else None


def _paid_ahead(c: _Case) -> Iterator[Step]:
    if (by := pay_ahead_by(c.packet, c.outcome, c.today)) is None:
        return
    rule = law(c.packet.year).tax.estimated_tax_safe_harbor
    separate = c.packet.facts is not None and c.packet.facts.filing_status == "married_filing_separately"
    form = "1040-ES (NR)" if c.nonresident else "1040-ES"
    yield _step("pay_estimated_tax", _CITE_1040ES[form], _CITE_ESTIMATED, _CITE_DIRECT_PAY, needed=False,
                amount=c.outcome.amount, by=by.isoformat(), year=c.packet.year, minimum=rule.underpayment_de_minimis,
                percent=int(rule.current_year_pct * 100), last_year_percent=int(rule.prior_year_pct * 100),
                high_income=rule.high_income_agi_threshold_mfs if separate else rule.high_income_agi_threshold,
                high_income_percent=int(rule.high_income_prior_year_pct * 100), ways=["irs_account", "direct_pay"],
                url=_CITE_PAYMENTS.url, form=form, voucher_url=_CITE_1040ES[form].url)


# ── sign ─────────────────────────────────────────────────────────────────────
def _sign(c: _Case) -> Iterator[Step]:
    quote, year = '"You must handwrite your signature on your return if you file it on paper"', c.packet.year
    rule = _i1040x(f"Sign Your Return, p. 11: {quote}") if c.amended else _i1040(f"Sign Your Return, pp. 65-66: {quote}")
    yield _step("print_one_side", _CITE_PRINT)
    if places := _places(c.packet):
        yield _step("write_by_hand", rule, places=places)
    yield _step("sign_by_hand", rule, *([_i1040nr("Sign Your Return, p. 23")] if c.lead.pack == "f1040nr" else []),
                form=c.lead.pack, page=_pack(c.lead.pack, year).signature.page, people=c.packet.signers)
    if c.nonresident and any(sheet.pack == "f8843" for sheet in c.packet.sheets):
        yield _step("stays_empty", Citation(source=f"Form 8843 ({year}), p. 3", url=_pack("f8843", year).source_url),
                    needed=False, form="f8843", first="1b", last="4a")
    if len(c.packet.signers) == 2:
        yield _step("cannot_sign", _CITE_301, needed=False, who="spouse")
    elif _is_minor(c):
        child = _i1040x("Signing your minor child's return, p. 5") if c.amended else _i1040("Child's Return, p. 66")
        yield _step("cannot_sign", child, needed=False, who="child")
    if c.with_columns and c.main.pack == "f1040":
        yield _step("updated_return_signature", rule, _CITE_ANY_SIGNATURE, needed=False, form=c.main.pack)
    unsigned = {}
    if c.statement is not None:
        unsigned[c.statement.pack] = [_i1040nr("What and Where To File for a Dual-Status Year, p. 13"),
                                      _p519("ch. 6, Statement, p. 48")]
    for key in (s.pack for s in c.packet.sheets):
        pack = _pack(key, year)
        if pack.signature and pack.signature.standalone_only:
            printed = f'p. {pack.signature.page}: "Sign here only if you are filing this form by itself"'
            unsigned[key] = [Citation(source=f"Form {pack.form} ({year}), {printed}", url=pack.source_url)]
    if unsigned:
        yield _step("leave_unsigned", *chain.from_iterable(unsigned.values()), forms=list(unsigned))
    for paper in c.packet.statements:
        if paper.signed:
            yield _step("sign_statement", *paper.citations, statement=paper.code,
                        people=paper.people or c.packet.signers)
    yield _step("ip_pin", rule if c.amended else _i1040("Identity Protection PIN, p. 66"), needed=False, year=c.today.year)


def _places(packet: Packet) -> list[dict[str, Any]]:
    """What the person writes into the sheets and the statements themselves, but for the signature. An answer that they give
    with the pen is a place of its own, with the question's key."""
    asked = {question.key: question for question in packet.questions}
    out = []
    for entry in packet.by_hand:
        if entry.code == "paper_question":
            out += [{"code": entry.code, "params": {"questions": [key]}, "needed": entry.needed, "at": asked[key].at}
                    for key in entry.params["questions"]]
        elif entry.at and entry.code != "signature":
            out.append({"code": entry.code, "params": entry.params, "needed": entry.needed, "at": entry.at})
    return [{**place, "at": [at.model_dump() for at in place["at"]]} for place in out]


def _is_minor(c: _Case) -> bool:
    born = c.packet.facts.answers.get("taxpayer.birth_date") if c.packet.facts is not None else None
    return born is not None and (c.today.year - born.year, c.today.month, c.today.day) < (18, born.month, born.day)


# ── put together ─────────────────────────────────────────────────────────────
def _assemble(c: _Case) -> Iterator[Step]:
    for sheet, words, cite in _marks(c):
        texts = [str(cell.value).casefold() for cell in sheet.cells.values() if cell.kind == "text"]
        if not any(words.casefold() in text for text in texts):
            yield _step("mark_top", cite, form=sheet.pack, words=words)
    order = _i1040x("Assembling Your Return, pp. 11-12") if c.amended else _i1040("Assemble Your Return, p. 67")
    yield _step("stack", order, sheets=[s.key for s in c.packet.sheets], statements=[s.code for s in c.packet.statements],
                by_hand=[{"code": entry.code, "params": entry.params,
                          "before": c.lead.key if entry.code == "form_w7" else _next_sheet(c, entry.params.get("sequence"))}
                         for entry in c.packet.by_hand if not entry.at])
    yield from _form_8938(c)
    yield _income_forms(c, order)
    if c.by_check:
        yield _step("enclose_payment", _CITE_1040V, *([order] if c.amended else []))
    yield _step("no_staples_in_corner", _CITE_CORNER, forms=[s.pack for s in (c.main, c.statement) if s is not None])
    gifts = any(note.code == "form_3520_due" for note in c.packet.notes)
    fbar = any(note.code == "fbar_due" for note in c.packet.notes)
    yield _step("leave_out", order, *([_CITE_AMEND] if c.amended else []), *([_CITE_3520] if gifts else []), *([_CITE_FBAR] if fbar else []),
                what=[*(["first_return", "state_return"] if c.amended else []), *(["form_3520"] if gifts else []), *(["fbar"] if fbar else []), "correspondence"])


def _form_8938(c: _Case) -> Iterator[Step]:
    entry = next((entry for entry in c.packet.by_hand if entry.code == "form_8938"), None)
    if entry is None or c.packet.computed is None:
        return
    found = next(note.params for note in c.packet.computed.notes if note.code == "form_8938_due")
    revision, form, instructions = _FORM_8938[c.packet.year]
    yield _step("form_8938", _irs(f'Instructions for Form 8938 ({revision}), When To File: "Attach Form 8938 to your annual return"',
                                  f"pub/{instructions}"),
                year=c.packet.year, url=f"https://www.irs.gov/pub/{form}", instructions=f"https://www.irs.gov/pub/{instructions}",
                sequence=entry.params["sequence"], highest=found["highest"], year_end=found["year_end"], at_least=found["at_least"])


def _next_sheet(c: _Case, sequence: str | None) -> str | None:
    """The sheet before which a form with this Attachment Sequence No. goes. Those of a dual-status year's statement are
    behind it, so the statement itself can be that sheet."""
    def number(sheet: Sheet) -> int:
        return int(re.match(r"\d*", sheet.sequence or "")[0] or 0)

    behind = c.packet.sheets[c.packet.sheets.index(c.main) + 1:] if sequence else []
    return next((s.key for s in behind if s is c.statement or number(s) > int(sequence)), None)


def _marks(c: _Case) -> Iterator[tuple[Sheet, str, Citation]]:
    if c.statement is not None:
        cite = _p519('ch. 6, Forms To File, p. 48: "Check the “Other” checkbox on top of the return and write “Dual Status '
                     'Return” on the entry line", and on the statement “Dual Status Stmt”')
        yield c.main, RETURN_LABEL, cite
        yield c.statement, STATEMENT_LABEL, cite
    if c.amended and c.with_columns and c.choosing:
        yield c.main, "Amended", _p519("ch. 1, Amended return, pp. 12 and 13: \"enter 'Amended' across the top of the corrected return\"")
    # No amount on Form 1040-X: the paper procedure for a Form 1040-NR, or for the right form in place of the wrong one.
    if c.amended and not c.with_columns:
        yield c.main, "Amended", _p519(
            'ch. 7, Amended Returns and Claims for Refund, p. 51: "check the “Other” checkbox on top of the corrected '
            'return and write “Amended” on the entry line"; Instructions for Form 1040-X, p. 2')


def _income_forms(c: _Case, order: Citation) -> Step:
    # A resident attaches a Form 1042-S for its tax only (p. 39), a nonresident every one (p. 22); to Form 1040-X goes what
    # supports a change.
    every = c.nonresident or c.statement is not None
    if c.amended:
        behind = _papers_behind_changes(c.packet)
        front = {d.kind for d in c.documents if d.id in behind}
    else:
        front = {d.kind for d in c.documents if d.kind == "W-2" or d.kind == "1042-S" and every
                 or any(money(d, box) for box in _WITHHELD.get(d.kind, ()))}
    rest = {d.kind for d in c.documents if d.kind in ("W-2", "1042-S")} - front if c.amended else set()
    if c.amended:
        cites = [order]
    elif every:
        cites = [_i1040nr("Lines 25e through 25g, p. 22, and Assemble Your Return, p. 23"), _CITE_301]
    else:
        cites = [_i1040("Lines 25a through 25c, p. 39, and Assemble Your Return, p. 67"), _CITE_301]
    copies = [[{"form": name, "copy": _COPIES[name]} for name in _COPIES if name in kinds] for kinds in (front, rest, {"W-2c"})]
    return _step("attach_income_forms", *cites, _CITE_W2, *([_CITE_1042S] if "1042-S" in front else []), form=c.lead.pack,
                 needed=bool(front), front=copies[0], not_needed=copies[1], if_any=copies[2])


def _papers_behind_changes(packet: Packet) -> set[str]:
    """"Attach ... a copy of any Form W-2 ... that supports changes made on this return" (Instructions for Form 1040-X, p. 11):
    the Forms W-2 and 1042-S with a box that a changed line of the return rests on. From a changed line the way goes back
    through what it is made of, and ends at a line that is as it was filed. Nothing while the first return is not known."""
    if packet.filed is None or packet.facts is None or packet.computed is None:
        return set()
    papers, found = {d.id for d in packet.facts.documents if d.kind in ("W-2", "1042-S")}, set()
    pay = share_pages.pay_papers(packet.facts, packet.computed)
    was, forms = _Filed(packet.filed, packet.year), packet.computed.forms
    main, first = ("f1040nr" if form == "1040-NR" else "f1040" for form in (packet.computed.form, packet.filed.form))

    def filed(form: str, line: str) -> int | None:
        return was.get(first if form == main else form, line)

    todo = [(main, name) for name, line in forms[main].items() if filed(main, name) not in (None, line.amount)]
    seen = set(todo)
    while todo:
        form, name = todo.pop()
        for ref in forms[form][name].source.inputs:
            if ref.document_id in papers:
                found.add(ref.document_id)
            if name.endswith((".e", ".g")):  # the cost of shares from an employer holds pay: "<Form 1099-B>.adjusted_cost"
                found |= pay.get(ref.document_id or (ref.question or "").partition(".")[0], set())
            node = (ref.form, ref.line)
            if ref.form in forms and ref.line in forms[ref.form] and node not in seen:
                seen.add(node)
                if filed(*node) != forms[ref.form][ref.line].amount:
                    todo.append(node)
    return found


# ── pay ──────────────────────────────────────────────────────────────────────
def _pay(c: _Case) -> Iterator[Step]:
    if c.outcome.kind == "owed":
        yield from _balance(c)
    elif c.outcome.kind == "even":
        line = _i1040x("Lines 20 and 22, p. 10") if c.amended else _i1040("Line 37, p. 63")
        yield _step("nothing_to_pay", line, needed=False)
    elif c.amended:
        line = _i1040x('Line 22, p. 10: "A refund on a paper-filed amended return can\'t be deposited directly to your '
                       'bank account"')
        yield _step("refund_by_check", line, _CITE_AMEND, needed=False)
    elif c.deposit:
        yield _step("refund_deposit", _i1040("Lines 35a through 35d, pp. 62-63"))
    else:
        yield _step("refund_no_account", _FS_2026_02_CITATION, _i1040("Lines 35a through 35d, p. 62"), days=30, weeks=6)


def _balance(c: _Case) -> Iterator[Step]:
    amount, year, late = c.outcome.amount, c.packet.year, {"payment_percent": 0.5, "most_percent": 25}
    yield _step("pay_online", _CITE_PAYMENTS, _i1040x("Line 20, p. 10") if c.amended else _i1040("Pay Online, p. 64"),
                needed=c.paid_online, amount=amount, ways=list(STEP_VALUES["ways"]), url=_CITE_PAYMENTS.url)
    if c.by_check:
        # For Form 1040-X the IRS names the payee both ways: "U.S. Treasury" on its page about checks, the full name here.
        cites = [_CITE_AMEND, _PAY_BY_CHECK_CITATION] if c.amended else [_CITE_1040V]
        yield _step("pay_by_check", *cites, amount=amount, payee=law(year).payment_options.check.payee,
                    note=f"{year} Form {_pack(c.lead.pack, year).form}")
        yield _step("voucher", cites[0], year=year, url=f"https://www.irs.gov/pub/irs-prior/f1040v--{year}.pdf")
    yield _step("cannot_pay_all", _i1040("What if You Can't Pay?, p. 64"), needed=False, url="https://www.irs.gov/opa")
    if c.foreign or c.nonresident:
        yield _step("no_us_bank", _i1040nr("Line 37, p. 23"), _CITE_WIRE, needed=False, url=_CITE_WIRE.url)
    interest = c.days["interest_from"]
    late |= {"since": interest.date.isoformat(), "later": _named(interest.later), "disaster": "disaster" in interest.params}
    if c.amended:
        yield _step("amended_charges", _i1040x("Interest and Penalties, p. 3"), *interest.citations,
                    needed=c.today > interest.date, days=21, **late)
    else:
        days, abroad = c.calendar.first, _abroad(c)
        yield _step("late_charges", _i1040("Interest and Penalties, p. 86"), _CITE_LATE, *interest.citations,
                    *([_CITE_ABROAD] if abroad else []), needed=c.today > days.free, pay_by=max(days.due, days.free).isoformat(),
                    file_by=days.last.isoformat(), extended=days.extended.isoformat() if c.extended is None else None,
                    abroad=abroad and abroad.isoformat(), filing_percent=5, minimum=525, minimum_after_days=60, **late)


# ── beside the return ────────────────────────────────────────────────────────
def fbar_time(year: int, today: date) -> str:
    """"open" up to April 15, "extended" up to October 15, which nobody has to ask for, and "late" after it."""
    return "open" if today <= date(year + 1, 4, 15) else "extended" if today <= date(year + 1, 10, 15) else "late"


def _beside(c: _Case) -> Iterator[Step]:
    """A person's own report, also on a joint return: "Each United States person" (31 CFR 1010.350(a))."""
    notes, year = c.packet.notes, c.packet.year
    if near := next((note.params for note in notes if note.code == "fbar_not_due" and note.params["provisional"]), None):
        yield _step("fbar_look_again", _CITE_FBAR_DAYS, year=year, total=near["total"], url=_FBAR_SITE)
    if not any(note.code == "fbar_due" for note in notes):
        return
    papers = {d.id: d for d in c.documents}
    lists = [{"person": note.params["person"], "total": note.params["total"], "accounts": [
        {"bank": papers[a["document_id"]].payer.strip(), "country": papers[a["document_id"]].boxes["country"], "amount": a["amount"],
         "until": a["until"]}
        for a in note.params["accounts"]]} for note in notes if note.code == "fbar_accounts"]
    due, until = date(year + 1, 4, 15), date(year + 1, 10, 15)
    both = c.packet.facts is not None and c.packet.facts.filing_status == "married_filing_jointly"
    alone = any(note.code == "fbar_without_accounts_of" for note in notes)  # the other one is no resident for this report
    yield _step("fbar", _CITE_FBAR_DAYS, _CITE_FBAR_KEEP, year=year, date=due.isoformat(), until=until.isoformat(),
                time=fbar_time(year, c.today),
                each=both and not alone and len(lists) != 1,
                child=any(note.code == "fbar_of_a_child" for note in notes), amended=c.amended, accounts=lists, url=_FBAR_SITE)


# ── mail ─────────────────────────────────────────────────────────────────────
def _wait(c: _Case) -> Iterator[Step]:
    """"You cannot file Form 1040 or 1040-SR or the statement until you meet the substantial presence test for 2026. If you have not
    met the test for 2026 as of April 15, 2026, you can request an extension of time": Pub. 519 (2025) p. 11."""
    if c.choice is None or c.choice.met:
        return
    rule = _p519("ch. 1, Making the first-year choice, p. 11")
    yield _step("wait_to_send", rule, day=c.choice.day and c.choice.day.isoformat(), people=list(c.choice.first_year))
    due = c.calendar.first
    if not c.amended and c.extended is not True and c.today <= due.due:
        known = c.extension.model_dump() if c.extension is not None else dict.fromkeys(("tax", "paid", "to_pay"))
        yield _step("ask_for_more_time", rule, _CITE_4868, by=due.due.isoformat(), until=due.extended.isoformat(),
                    url="https://www.irs.gov/extensions", **known)


def _mail(c: _Case) -> Iterator[Step]:
    year, amend = c.packet.year, [_CITE_AMEND] if c.amended else []
    if c.amended and c.outcome.kind == "refund":
        yield _step("wait_for_first_refund", _CITE_WAIT, needed=False)
    itin, cite = _pack_address_entry(law(year), "itin_w7_with_return")
    if c.with_form_w7:
        yield _step("with_form_w7", _CITE_W7, cite, address=_lines(itin))
    else:
        yield from _address(c)
    if c.choosing and c.amended and c.today.year > year + 1:
        yield _step("amend_later_years", _p519("ch. 1, Amended return, pp. 12 and 13"), _CITE_CHOICE["g"], needed=False, year=year)
    if c.amended or c.late:
        notice = _i1040x("Where To File, p. 12") if c.amended else _i1040("Past Due Returns, p. 83")
        yield _step("notice_address", notice, needed=False)
    if itin and cite and not c.with_form_w7:
        yield _step("with_form_w7", cite, needed=False, address=_lines(itin))
    alone = [_CITE_SEPARATE] if c.amended else []
    yield _step("envelope", _i1040("Where Do You File?, p. 126"), *alone, amended=c.amended)
    postmark = [_CITE_FOREIGN_POSTMARK] if c.foreign else []
    yield _step("proof_of_mailing", _CITE_ON_TIME, *postmark, needed=False, foreign=c.foreign)
    sites = _IRS_STATE_SITES_CITATION
    yield _step("state_return", *amend, sites, needed=False, amended=c.amended, url=sites.url)
    electronic = _AMENDED_FAQ_CITATION if c.amended else _CITE_EFILE
    if c.statement is not None:
        yield _step("paper_only", _p519("ch. 6, Forms To File, p. 48"), needed=False, why="dual_status")
    elif year < c.today.year - 3:  # "the current or two prior tax periods"; in 2028 the oldest is 2025
        yield _step("paper_only", electronic, needed=False, why="too_old")
    elif c.with_form_w7:
        yield _step("paper_only", _CITE_W7_PAPER, needed=False, why="form_w7")
    elif c.choosing:
        yield _step("efile_not_settled", _p519("ch. 1, pp. 12 and 13: a statement signed by both goes with the return"), needed=False,
                    form=c.lead.pack)
    else:
        yield _step("efile_possible", electronic, needed=False, form=c.lead.pack)
        if any("f8949" in entry.params["forms"] for entry in c.packet.by_hand if entry.code == "list_of_lots"):
            yield _step("efile_lots", _CITE_LOTS, needed=False, url=_FORM_8453)


def _address(c: _Case) -> Iterator[Step]:
    address, cites, mailed_in = _where(c)
    if address is None:
        later = mailed_in is None and not c.amended
        yield _step("look_up_address", *cites, why="later_year" if later else "state", url=(
            f"https://www.irs.gov/{'Form1040NR' if c.nonresident else 'Form1040'}" if later else
            "https://www.irs.gov/filing/where-to-file-paper-tax-returns-with-or-without-a-payment"))
    else:
        yield _step("mail_to", *cites, address=_lines(address), with_payment=c.by_check, post_only="P.O. Box" in address,
                    mailed_in=mailed_in)
        if not c.by_check:  # no such service can deliver to a P.O. box, and it "may delay payment processing"
            services = _i1040x("Where To File, p. 12") if c.amended else _i1040("Private Delivery Services, p. 9")
            yield _step("private_delivery", services, _CITE_CENTERS, needed=False, url=_CITE_CENTERS.url,
                        center=re.search(r"([^,]+), [A-Z]{2} \d{5}", address)[1].strip())
    if c.state.upper() in _TERRITORIES:
        yield _step("look_up_address", _CITE_570, needed=False, why="territory", url=_CITE_570.url)


def _where(c: _Case) -> tuple[str | None, list[Citation], int | None]:
    """The address by form, place, and payment or none; its source; the year of mailing it holds for. No address: the tables
    in hand do not say it."""
    place, name = c.state.upper(), _expand_state(c.state).casefold()
    own = c.nonresident or c.statement is not None  # one address, wherever the person lives
    # One row of either table is for all of these, and for Form 4563, which has no pack.
    abroad = c.foreign or place in _MILITARY | _TERRITORIES or any(s.pack == "f2555" for s in c.packet.sheets)
    if c.amended:
        rows = {state.casefold(): row for state, row in _F1040X_BY_STATE.items()}
        address = _F1040X_AUSTIN_INTERNATIONAL if own or abroad else rows.get(name)
        return address, [_i1040x("Where To File, p. 12")], None
    # Not the tax year's own table: "if you are filing a 2022 return in 2026 use the address at the end of these
    # instructions" (Instructions for Form 1040, p. 83).
    try:
        table = law(max(c.today.year - 1, c.packet.year))
    except FileNotFoundError:
        table = None
    if table is None or table.provisional or not table.mailing_addresses or not table.deadlines:
        return None, [_i1040nr("Where To File, p. 12") if c.nonresident else _i1040("Past Due Returns, p. 83")], None
    where = table.mailing_addresses
    cites = [*([_deadline_citation(table.deadlines, True)] if own else []), where.citation]
    try:
        row = where.f1040nr if own else _dual_status_row(where) if abroad else where.f1040_for_state(name)
    except KeyError:
        return None, cites, table.tax_year + 1
    return row.with_payment if c.by_check else row.no_payment, cites, table.tax_year + 1


def _lines(address: str) -> list[str]:
    return re.split(r", (?![A-Z]{2} \d{5})", address)


# ── keep ─────────────────────────────────────────────────────────────────────
def _keep(c: _Case) -> Iterator[Step]:
    limit = law(c.packet.year).deadlines.refund_statute_of_limitations
    yield _step("keep_copy", _i1040("How Long Should Records Be Kept?, pp. 82-83"),
                what=["return", "documents", "mailing_receipt", *(["payment_proof"] if c.outcome.kind == "owed" else [])],
                years=limit.years_from_filing, years_from_payment=limit.years_from_payment)
    if (choice := c.choice) is not None:
        yield _step("after_the_choice", _p519("ch. 1, pp. 12-14"), _CITE_CHOICE[choice.section], needed=False,
                    section=choice.section, year=c.packet.year)
    if c.amended:
        yield _step("follow_amendment", _i1040x("Tracking Your Amended Return, p. 5"), needed=False, weeks=3,
                    usual_weeks=[8, 12], most_weeks=16, url="https://www.irs.gov/filing/wheres-my-amended-return")
    elif c.outcome.kind == "refund":
        held = any(c.main.cells[line].value for line in ("25e", "25f", "25g") if line in c.main.cells)
        slow = [_i1040nr("Lines 35a Through 35e, p. 23")] if held else []
        yield _step("follow_refund", _i1040("Refund, p. 62"), *slow, needed=False, weeks=4, most_months=6 if held else None,
                    url="https://www.irs.gov/refunds")


# ── the last days ────────────────────────────────────────────────────────────
def choice_too_late(packet: Packet, today: date) -> Step | None:
    """What the steps say of a First-Year Choice that comes too late, or may, before there are any."""
    return _late_choice(packet, _calendar(packet, None, _with_extension(packet, None), today)[0])


def _late_choice(packet: Packet, calendar: _Calendar) -> Step | None:
    """For a new return with a First-Year Choice statement, once its last day is over: "If you do not follow the procedures
    discussed here for making the first-year choice, you will be treated as a nonresident alien for all of" the year (Pub. 519
    (2025) p. 11). Whether it still counts is not decided here."""
    if packet.goal != "file" or not calendar.late or all(paper.code != "first_year_choice" for paper in packet.statements):
        return None
    return _step("first_year_choice_late", _p519("ch. 1, Making the first-year choice, p. 11"),
                 due=calendar.first.last.isoformat(), sure=calendar.late_for_sure,
                 extended=calendar.first.extended.isoformat() if calendar.history.extended is None and not calendar.late_for_sure else None)


def _dates(c: _Case) -> Iterator[Step]:
    if (late := _late_choice(c.packet, c.calendar)) is not None:
        yield late
    if c.amended:
        if c.choosing and (last := c.calendar.choice()) is not None:
            yield _step("joint_choice_by", _CITE_CHOICE["g"], _p519("ch. 1, Amended return, pp. 12 and 13"), needed=False,
                        date=last.isoformat(), passed=c.today > last)
        if c.outcome.kind == "refund":
            yield from _claims(c)
        if c.nonresident and c.packet.filed is not None and c.packet.filed.form == "1040":
            yield _deductions_day(c, "deductions_day_corrected", needed=False)
        return
    due, asked = c.days["return_due"], c.days["extended_due"]
    yield _day(c, due, no_wages=c.calendar.known.june)
    if c.choice is not None and c.choice.in_force and not c.late:
        yield _step("revoke_choice_by", _p519("ch. 1, Ending the Choice, p. 14"), Citation(
            source="26 CFR 1.6013-6(b)(1)", url=_CITE_CHOICE["g"].url), needed=False, year=c.packet.year,
                    date=due.date.isoformat(), extended=asked.date.isoformat())
    # Without an answer it is an offer until the return is due, to somebody who would lose by being late. After that it stands
    # among what would make that day later.
    loses = c.outcome.kind == "owed" or any(paper.code == "first_year_choice" for paper in c.packet.statements)
    if c.extended or c.extended is None and not c.late and loses:
        cite = (_p519("ch. 7, Extensions of time to file, p. 50") if c.nonresident else
                _i1040("What if You Can't File on Time?, p. 8"))
        yield _day(c, asked, cite, needed=bool(c.extended), ask_by=c.calendar.first.due.isoformat())
    if (abroad := _abroad(c)) and not c.extended and c.today <= abroad:
        yield _step("abroad_extension", _CITE_ABROAD, needed=False, date=abroad.isoformat(), extended=asked.date.isoformat())
    if c.nonresident:
        yield _deductions_day(c, "deductions_last_day")
    if c.outcome.kind == "refund":
        yield from _claims(c)


def _abroad(c: _Case) -> date | None:
    """The last day with the two months of somebody who lives abroad. None: they are not for this person."""
    if not c.foreign or c.calendar.two_months == "no":
        return None
    return _days_of(c.calendar.known._replace(abroad=True), c.packet.year).due


def _deductions_day(c: _Case, code: str, *, needed: bool = True) -> Step:
    # Sixteen months to the calendar day, a Sunday or not: no official text moves this one to a Monday.
    when = date(c.packet.year + 2, c.calendar.first.counted.month + 4, 15)
    return _step(code, _p519("ch. 7, When to file for deductions and credits, p. 50"), needed=needed, date=when.isoformat(),
                 passed=c.today > when)


def _claims(c: _Case) -> Iterator[Step]:
    more = {"refund_claim": {"if_on_time": c.amended and c.calendar.filed_on is None, "weekend": False}}
    for d in c.claims:
        extra = {"amount": d.amount_limit} if d.code == "refund_claim_payment" else more.get(d.code, {})
        yield _day(c, d, needed=d.code != "refund_claim_payment", **extra | d.params)


def _day(c: _Case, d: Deadline, *citations: Citation, needed: bool = True, **params: Any) -> Step:
    return _step(d.code, *citations, *d.citations, needed=needed, date=d.date.isoformat(), passed=d.passed, unsure=d.unsure,
                 later=_named(item for item in d.later if item.until is None or item.until >= c.today), **params)


def _named(later: Iterable[Later]) -> list[dict[str, str | None]]:
    return [{"why": item.why, "until": item.until and item.until.isoformat()} for item in later]
