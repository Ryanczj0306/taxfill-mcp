// Reading a filed return, comparing it, and the pages around both. Params: docs/dev/WEB_CONTRACT.md, "Text".
export const returnCheck = {
  // Forms: the short name for sentences, and what each one is
  "form.short.f1040": "Form 1040",
  "form.short.f1040x": "Form 1040-X",
  "form.short.f1040nr": "Form 1040-NR",
  "form.short.sched_1": "Schedule 1",
  "form.short.sched_1a": "Schedule 1-A",
  "form.short.sched_2": "Schedule 2",
  "form.short.sched_3": "Schedule 3",
  "form.short.sched_a": "Schedule A",
  "form.short.sched_a_nr": "Schedule A (Form 1040-NR)",
  "form.short.sched_b": "Schedule B",
  "form.short.sched_d": "Schedule D",
  "form.short.sched_nec": "Schedule NEC",
  "form.short.sched_oi": "Schedule OI",
  "form.short.sched_8812": "Schedule 8812",
  "form.short.f8949": "Form 8949",
  "form.short.f8959": "Form 8959",
  "form.short.f8960": "Form 8960",
  "form.short.f2441": "Form 2441",
  "form.short.f8863": "Form 8863",
  "form.short.f8843": "Form 8843",
  "form.f1040": "Form 1040, the tax return of citizens and tax residents",
  "form.f1040x": "Form 1040-X, the form that changes a return already filed",
  "form.f1040nr": "Form 1040-NR, the tax return of nonresidents",
  "form.sched_1": "Schedule 1, other income and adjustments",
  "form.sched_1a": "Schedule 1-A, deductions for tips, overtime, car loans and people 65 or older",
  "form.sched_2": "Schedule 2, additional taxes",
  "form.sched_3": "Schedule 3, additional credits and payments",
  "form.sched_a": "Schedule A, itemized deductions",
  "form.sched_a_nr": "Schedule A (Form 1040-NR), itemized deductions of nonresidents",
  "form.sched_b": "Schedule B, interest and dividends",
  "form.sched_d": "Schedule D, gains and losses from selling investments",
  "form.sched_nec": "Schedule NEC, a nonresident’s income not tied to US work or business",
  "form.sched_oi": "Schedule OI, other information about a nonresident",
  "form.sched_8812": "Schedule 8812, credits for children and other dependents",
  "form.f8949": "Form 8949, the list of investments sold",
  "form.f8959": "Form 8959, Additional Medicare Tax on higher pay",
  "form.f8960": "Form 8960, Net investment income tax",
  "form.f2441": "Form 2441, credit for child and dependent care",
  "form.f8863": "Form 8863, education credits",
  "form.f8843": "Form 8843, days in the US that do not count",
  "form.other": "Another form",

  // Reading the return: why it could not be used
  "read.other": "The PDF was read with one more remark. Code: {code}",
  "read.file_missing": "The file could not be opened. Choose it again.",
  "read.not_a_pdf": "This file is not a PDF. Choose the PDF of your return, or type in the main lines.",
  "read.damaged": "This PDF is damaged and cannot be read. Download it again, or type in the main lines.",
  "read.encrypted": "This PDF is locked with a password. Save a copy without the password, or type in the main lines.",
  "read.too_big":
    "This file is larger than {limit_mb} MB. Save only the pages of the federal return, or type in the main lines.",
  "read.too_many_pages":
    "This PDF has more than {limit} pages. Save only the pages of the federal return, or type in the main lines.",
  "read.too_complex": "This PDF is built in a way TaxFill does not read. Type in the main lines instead.",
  "read.too_slow":
    "Reading took too long, so TaxFill stopped. Try a PDF with only the federal return, or type in the main lines.",
  "read.too_much_memory":
    "This PDF needs too much memory to read. Try one with only the federal return, or type in the main lines.",
  "read.reader_failed":
    "TaxFill could not read this PDF. That is a fault in TaxFill, not in your return. Type in the main lines instead.",
  "read.year_not_supported": "TaxFill does not read returns for {year}.",
  "read.needs_adobe":
    "This file only opens in Adobe Reader. Open it there and print it to a new PDF, or type in the main lines.",
  "read.scanned":
    "These pages are pictures, such as a scan or a photo, so there is no text to read. Use the PDF from the tax program, or type in the main lines.",
  "read.transcript":
    "This is an IRS transcript, a summary the IRS prints, and not the return itself. Type in the main lines from it, or use the PDF of the return.",
  "read.draft": "{form} on page {page} is marked as a draft or a sample. Use the return as it was sent.",
  "read.other_year": "This return is for {year}. Choose the return for the year you are checking.",
  "read.amended_return":
    "This is an amended return (Form 1040-X). Start with the original return. Tell TaxFill about the change under “What happened afterwards”.",
  "read.form_not_supported":
    "TaxFill does not read {form}. For the federal return it reads Form 1040 and Form 1040-NR.",
  "read.layout_unknown":
    "TaxFill knows this form but not this way of printing it, so it did not guess. Type in the main lines instead.",
  "read.blank_needed":
    "To read this print, TaxFill needs the official blank forms from the IRS: {forms}. It downloads them only if you agree. Nothing about you is sent.",
  "read.not_a_return": "No federal return was found in this PDF. Choose the file with Form 1040 or Form 1040-NR.",
  "read.two_returns":
    "There is more than one return here: {forms}. Use a file with only one. For a split year, choose the one that names the final tax.",
  "read.empty_form": "The form is there, but nothing is filled in. Use the return as it was sent.",
  "read.unknown_form": "TaxFill does not know this form. Choose Form 1040 or Form 1040-NR.",
  "read.unknown_line": "There is no line {line} for an amount on this form. Look at the line number again.",
  "read.not_an_amount":
    "Line {line} is not an amount that can be read. Enter only digits, with a minus sign for a loss.",
  "read.amount_too_large": "The amount on line {line} is larger than TaxFill accepts. Check for an extra digit.",
  "read.unknown_filing_status": "Choose the filing status that is ticked on the return.",
  "read.nothing_entered": "Enter at least one line of the return.",

  // Reading the return: remarks
  "read.main_form_missing":
    "The first two pages, Form 1040 or 1040-NR, are not here. Without them there are no totals to compare.",
  "read.page_missing": "Page {page} of {form} is missing. Its lines are not known, which is not the same as blank.",
  "read.several_copies": "There are {count} copies of {form}. TaxFill does not add them up. Check them yourself.",
  "read.needs_confirmation":
    "TaxFill worked out by position which amount belongs to which line on {form} (pages {pages}). Compare every line with your copy before you confirm it.",
  "read.lines_unread": "Lines on {form} that could not be read: {count}. Each is marked below. Look at your copy and enter it.",
  "read.filing_status_missing": "The filing status could not be read. Choose the one ticked on the return.",
  "read.filing_status_several": "More than one filing status seems to be ticked. Choose the one on your copy.",
  "read.form_not_read": "TaxFill does not read this page: {form}. It is left out of the comparison.",
  "read.other_year_pages": "Pages {pages} are for {year}, so they were left out.",
  "read.pages_not_recognised":
    "TaxFill did not recognize pages {pages}. If one of them is part of the federal return, enter its lines yourself.",
  "read.pages_not_read": "Pages {pages} of {form} could not be read. Enter their lines yourself.",
  "read.typed_over_form":
    "On page {page} there is text on top of {form} that is not part of the form’s own fields. Compare that page with your copy.",
  "read.linked_fields":
    "On {form}, {count} fields share one value although they are different lines. Check these lines.",
  "read.cents": "{form} has {count} amounts with cents. They are rounded to whole dollars for the comparison.",
  "read.not_calendar_year":
    "This return is not for January 1 to December 31. TaxFill compares only full calendar years.",
  "read.attachments_not_read": "The PDF has other files attached. TaxFill did not open them.",
  "read.scripts_not_run": "The PDF contains a small program. TaxFill did not run it.",

  // Import errors of the server
  "stage.filed": "Filed return entered",
  "code.filed_damaged": "The saved copy of your filed return cannot be read. Remove it and enter the return again.",
  "code.unknown_form": "TaxFill does not know this form. Choose Form 1040 or Form 1040-NR.",
  "code.unknown_line": "There is no line {line} for an amount on this form. Look at the line number again.",
  "code.not_an_amount":
    "Line {line} is not an amount that can be read. Enter only digits, with a minus sign for a loss.",
  "code.amount_too_large": "The amount on line {line} is larger than TaxFill accepts. Check for an extra digit.",
  "code.unknown_filing_status": "Choose the filing status that is ticked on the return.",
  "code.nothing_entered": "Enter at least one line of the return.",
  "code.answer_not_readable": "This answer cannot be read. Please enter it again.",
  "code.pdf_not_readable": "This PDF could not be read. Try the PDF from the tax program, or type in the main lines.",
  "code.pdf_encrypted":
    "This PDF is locked with a password. Save a copy without the password, or type in the main lines.",
  "code.pdf_too_large": "This file is too large. Save only the pages of the federal return, or type in the main lines.",
  "code.pdf_no_text":
    "These pages are pictures, such as a scan or a photo, so there is no text to read. Type in the main lines instead.",
  "code.wrong_year": "This return is for another year. Choose the return for the year you are checking.",
  "code.form_not_supported": "TaxFill does not read this form. It reads Form 1040 and Form 1040-NR for 2025.",
  "code.two_returns": "There is more than one return in this file. Use a file with only one.",
  "code.blank_needed":
    "To read this print, TaxFill first needs official blank forms from the IRS. It downloads them only if you agree.",
  "code.blank_unavailable":
    "The official blank forms could not be downloaded. Check the internet connection and try again, or type in the main lines.",
  "code.reader_timeout":
    "Reading took too long, so TaxFill stopped. Try a PDF with only the federal return, or type in the main lines.",
  "code.too_busy": "TaxFill is still busy with other files. Try again in a moment.",

  // The form that was used
  "formcheck.same_form": "You used {filed}. By your answers, that is the form to expect.",
  "formcheck.other_form": "You used {filed}. By your answers, {expected} would be expected.",
  "formcheck.dual_status_statement":
    "By your answers the year is split in two, which needs two forms together. You used {filed}. TaxFill compares the lines of Form 1040 only, not those of the Form 1040-NR that goes behind it.",
  "formcheck.filed_form_unknown": "It is not known which form you filed. Enter your return first.",
  "formcheck.residency_not_settled":
    "It is not settled whether you were a tax resident, so TaxFill cannot say which form to expect. The Identity page shows what is missing.",
  "formcheck.joint_statement_unknown":
    "You used {filed} as a joint return, and one of you was not a US citizen or tax resident for all of the year. Such a couple can file together only with a statement signed by both (section 6013), and then the income of both from the whole world belongs on the return. Did your return have that statement? The answer decides which form to expect.",
  "formcheck.joint_choice_not_covered":
    "You and your spouse chose to have both treated as tax residents (section 6013). TaxFill does not cover a return with that choice yet, so it does not say which form to expect.",
  "formcheck.condition.joint_return_without_statement":
    "This is a joint return, and one of you was not a US citizen or tax resident for all of the year. Such a couple can file together only with a statement signed by both (section 6013), and then the income of both from the whole world belongs on the return. You said that there was no such statement. The choice can also be made later, on an amended joint return (Form 1040-X).",
  "formcheck.condition.joint_return_of_two_nonresidents":
    "This is a joint return, and at the end of the year neither of you was a US citizen or a tax resident. A joint return was generally not open to you then, with or without a statement. Married nonresidents file separately, on Form 1040-NR. TaxFill does not draft that change; a tax professional can.",
  "formcheck.condition.first_year_choice_not_recorded":
    "Form 1040 can also fit, but only with the First-Year Choice: tax residency for the last part of the year, with a signed statement and without the standard deduction. Look for that statement in your copy.",
  "formcheck.condition.first_year_choice_too_early":
    "A return with the First-Year Choice may be sent only after the day test for the following year is met. By your days that was on {test_met_on}, and this return was sent earlier. When these steps are not followed, the choice generally does not count, and you stay a nonresident for the whole year.",
  "formcheck.condition.no_standard_deduction_nonresident":
    "A nonresident has no standard deduction, except some students and trainees from India under the tax treaty. Form 1040 usually includes it, so this alone can change the tax a lot.",
  "formcheck.condition.other_filing_status":
    "The return uses the filing status “{filed_status}”, and the figures here use “{expected_status}”. That alone changes many lines.",

  // Documents against the return
  "doccheck.name.wages": "Pay",
  "doccheck.name.interest": "Interest",
  "doccheck.name.tax_exempt_interest": "Tax-exempt interest",
  "doccheck.name.dividends": "Dividends",
  "doccheck.name.qualified_dividends": "Qualified dividends",
  "doccheck.name.withheld_w2": "Tax held back, on Forms W-2",
  "doccheck.name.withheld_1099": "Tax held back, on Forms 1099",
  "doccheck.name.withheld_other": "Tax held back, on other forms",
  "doccheck.name.other": "Another amount",
  "doccheck.matches": "The documents entered here and the return show the same amount.",
  "doccheck.return_lower": "The return shows {difference} less than the documents.",
  "doccheck.return_higher": "The return shows {difference} more than the documents.",
  "doccheck.line_not_read": "Not compared, because line {lines} of the return is not known here.",
  "doccheck.document_box_missing":
    "Not compared, because box {box} of {document_id} is empty here. Fill it in from the paper.",
  "dochint.one_document_left_out":
    "The difference is as large as one paper: {documents}. It may have been left out of the return.",
  "dochint.one_document_twice": "The difference is as large as one paper: {documents}. It may have been counted twice.",
  "dochint.other_box_used": "The return has the amount of box {boxes}. A neighbouring box may have been copied.",
  "dochint.no_document_entered":
    "The return has an amount, but no document for it is entered here. Add the paper if you have it.",

  // Why a line differs
  "diff.other": "This line differs. Code: {code}",
  "diff.follows": "This line differs only because another line does. See the line it starts from.",
  "diff.follows.unchecked":
    "This line depends on a line that differs. TaxFill did not work this step again with the filed amounts, so there may be another reason too.",
  "diff.documents_differ": "The amount is not what your documents add up to: {documents}, box {boxes}.",
  "diff.rounding": "A difference of a dollar or so from rounding. The IRS accepts rounding to whole dollars.",
  "diff.answers_differ":
    "The amount here comes from your answers: {questions}. The return has another amount. Check which one is what happened.",
  "diff.not_in_facts":
    "Nothing you entered here explains this amount. It may come from a paper or an event that is not entered yet.",
  "diff.not_taxed_here":
    "This income is on your documents ({documents}, box {boxes}), but by your answers a nonresident pays no US tax on it. So the line stays blank here.",
  "diff.belongs_on_form":
    "This income is on your documents ({documents}, box {boxes}), but on this return it belongs on {form}, line {lines}.",
  "diff.person_not_counted":
    "The return counts more people here than your answers do. Not counted, because of the answer to: {questions}.",
  "diff.arithmetic": "By the form’s own instructions, the filed lines give {expected} here ({relation}).",
  "diff.not_carried": "Line {line} of {form} should be copied here. It shows {expected}.",
  "diff.state_tax_limit":
    "This line is the smaller of line 5d and the yearly limit for state and local tax. For this return the limit is {limit}. The limit went up for 2025, so an older one may have been used.",
  "diff.schedule_not_on_return":
    "By your documents and answers, this line should have an amount from {form}. That form was not with the return you entered.",
  "diff.schedule_not_given":
    "This line comes from {form}, which is not entered here. If it was part of the return, add it.",
  "diff.lines_not_given":
    "The lines behind this one are not entered: {lines}. TaxFill took them as blank to look at the sum. Fill them in to be sure.",
  "diff.filing_status_differs": "The return uses the filing status “{filed}”. The figures here use “{expected}”.",
  "diff.tax_from_rate_schedule":
    "The tax seems to be worked out with the rates directly. For this income the form asks for the Tax Table, which gives {expected}.",
  "diff.tax_lookup_differs": "For the taxable income on the return, the tax comes to {expected}.",
  "diff.age_or_blindness":
    "The standard deduction seems to count age 65 or blindness differently. By your answers it is {expected}.",
  "diff.itemized_on_return": "The return itemizes deductions. The figures here use the standard deduction.",
  "diff.standard_deduction_differs": "The standard deduction for this filing status comes to {expected}.",
  "diff.no_standard_deduction_split_year":
    "In a split year there is no standard deduction. Only itemized deductions count, such as state income tax. IRS Publication 519, chapter 6, says so.",
  "diff.no_standard_deduction_nonresident":
    "A nonresident has no standard deduction, except some students and trainees from India under the tax treaty. Only itemized deductions count.",
  "diff.credit_not_claimed":
    "By your answers this credit may be open to you, and the return does not take it. Whether to claim it is your decision.",
  "diff.penalty_not_figured":
    "The return has a penalty on this line. TaxFill does not work out penalties, so it does not compare this one.",
  "diff.persons_choice": "This amount was your own choice on the return. TaxFill has nothing to compare it with.",
  "diff.amount_differs":
    "The step behind this line gives another amount. The steps below show how TaxFill got its figure.",
  "diff.age_or_blindness.hint": "Check the boxes on line 12d of the return, and the birth date entered here.",

  // Social Security and Medicare tax
  "fica.withheld_while_exempt":
    "On {document_id}, Social Security and Medicare tax was held back for a time when, by your visa history, you did not have to pay it.",
  "fica.nothing_withheld":
    "{document_id} shows no Social Security or Medicare tax held back (boxes 4 and 6). That fits the time when, by your visa history, you did not have to pay it.",
  "fica.split_needed":
    "For {document_id}, only this time was free of these taxes: {periods}. The W-2 has one figure for the whole year. Enter from the pay stubs how much was held back in that time.",
  "fica.split_over_boxes":
    "The amounts you entered for part of the year are more than the whole year on {document_id}. Check the pay stubs.",
  "fica.resident_not_exempt":
    "Tax was held back on {document_id}, and by your days you were already a tax resident while you worked there. The student rule covers only nonresidents.",
  "fica.family_not_exempt":
    "Tax was held back on {document_id}. Family members on F-2, J-2, M-2 or Q-3 owe these taxes on their pay, so that was to be expected.",
  "fica.status_not_exempt":
    "Tax was held back on {document_id}, and by your visa history the work there was not under a student or exchange status. The student rule does not cover it.",
  "fica.document_box_missing": "Not checked: box {box} of {document_id} is empty here. Fill it in from the paper.",
  "fica.condition.work_fits_the_visa":
    "This holds only for work that your visa allowed, such as campus work, CPT or OPT.",
  "fica.condition.other_exemptions_not_checked":
    "Other rules can also make pay free of these taxes, for example for students who work at their own school. TaxFill did not check them.",
  "fica.condition.additional_medicare_on_return":
    "Part of the Medicare tax is the extra tax on high pay. It is settled on the return with Form 8959, so it is left out here.",
  "fica.condition.excess_social_security_on_return":
    "The return already takes back Social Security tax above the yearly limit. The same money cannot come back twice.",
  "fica.route.ask_employer_first":
    "Ask the employer to pay it back and to send a corrected W-2 (Form W-2c). Write down the date and the answer.",
  "fica.route.form_843_with_form_8316":
    "If the employer does not pay all of it back, send Form 843 with Form 8316 to the IRS. It is a claim of its own and does not go with Form 1040-X.",
  "fica.route.keep_the_letter":
    "Keep the employer’s letter or pay record about the repayment. If you do not have a corrected W-2 (Form W-2c) yet, you can ask the employer for one.",

  // Dates
  "deadline.return_due": "Day the return was due",
  "deadline.return_due.passed":
    "This day is over. If the return was sent later without an extension, or not at all, penalties and interest can be added. A late return can still be sent.",
  "deadline.return_due.ahead": "A return filed until this day is on time.",
  "deadline.interest_from": "Interest on unpaid tax runs from",
  "deadline.interest_from.passed":
    "If tax for the year is still unpaid, interest has been running since this day, also with an extension. Paying sooner costs less.",
  "deadline.interest_from.ahead": "Tax that is paid after this day costs interest, also with an extension.",
  "deadline.extended_due": "Last day with an extension",
  "deadline.extended_due.passed": "This day is over. An extension gave more time to file, but not more time to pay.",
  "deadline.extended_due.ahead":
    "This holds only if you asked for an extension on time. It gives more time to file, but not more time to pay.",
  "deadline.refund_claim": "Last day to claim a refund, counted from {counted_from}",
  "deadline.refund_claim.passed":
    "The three years from filing are over, so a claim under this rule comes too late. If you paid tax later, the two-year rule may still leave time for that payment.",
  "deadline.refund_claim.ahead":
    "An amended return that asks for money back has to be sent by this day, three years from filing. A return filed early counts as filed on the due date. Sending it does not mean that the IRS will agree.",
  "deadline.refund_claim_prepaid": "Earlier day for tax that was held back or prepaid",
  "deadline.refund_claim_prepaid.passed":
    "This day is over. The return was filed late, so tax held back from pay or prepaid can no longer come back. A claim can still reach tax that you paid later.",
  "deadline.refund_claim_prepaid.ahead":
    "The return was filed late. To reach tax held back from pay or prepaid, a claim has to be sent by this day.",
  "deadline.refund_claim_payment": "Last day to claim back a payment made on {counted_from}",
  "deadline.refund_claim_payment.passed":
    "The two years from this payment are over, so it can no longer be claimed back under this rule.",
  "deadline.refund_claim_payment.ahead":
    "Two years from this payment. At most {amount_limit} can be claimed back under this rule.",
  "deadline.fica_claim": "Last day to claim Social Security and Medicare tax back",
  "deadline.fica_claim.passed":
    "This day is over, so a claim to the IRS with Form 843 comes too late under the general rule. You can still ask the employer.",
  "deadline.fica_claim.ahead":
    "Ask the employer first, and leave time for Form 843. This day does not depend on your tax return.",

  // The money
  "total.no_difference": "No difference in the federal totals.",
  "total.in_your_favour": "{difference} in your favor. This is a comparison, not a refund that is on its way.",
  "total.in_the_irs_favour": "{difference} in favor of the IRS: too little tax, or too large a refund.",
  "total.note.already_changed_by_irs":
    "The IRS has already changed your return, and its total tax and total payments match these figures.",
  "total.note.already_amended":
    "You have already amended this return (Form 1040-X), and its new totals match these figures.",
  "total.note.bill_includes_refund":
    "The amount on the letter or on Form 1040-X also settles the earlier refund of {refund}. So it is not simply total tax less total payments. TaxFill compares those two totals.",
  "total.note.bill_includes_payments":
    "The amount on the letter or on Form 1040-X also counts the {paid} you paid with the return. So it is not simply total tax less total payments. TaxFill compares those two totals.",
  "total.note.bill_not_explained":
    "The amount you entered as owed or overpaid after the change does not follow from the other figures here. It can include interest or a penalty. Check it, and the two totals, against the letter or the form.",
  "total.note.refund_not_arrived":
    "The refund of {amount} has not arrived yet. The amount that is still open does not count it as received.",
  "total.note.claim_time_passed": "By the general rules, the time to claim this back has passed.",
  "total.note.claim_limited":
    "By the general rules, at most {limit} of this can still be claimed back. The time for the rest has passed.",

  // What could not be checked
  "unable.other": "One more thing could not be checked. Code: {code}",
  "unable.filed_return_not_read":
    "The return you filed is not entered yet, or could not be read. There is nothing to compare with.",
  "unable.main_form_missing":
    "The first two pages of the return, Form 1040 or 1040-NR, are not entered. The totals are on them.",
  "unable.year_differs": "The return you entered is for another year than this checkup.",
  "unable.not_recomputed":
    "TaxFill did not work out the return, so lines were not compared one by one. The list of what is missing says why.",
  "unable.other_form_not_compared":
    "The filed form and the expected form are different, so only the totals are compared, not each line.",
  "unable.form_not_given":
    "{form} is not entered, so its lines were not compared. If it was part of the return, add it.",
  "unable.statement_not_compared":
    "In a split year, Form 1040-NR goes behind the return as a statement. TaxFill does not compare it, so there is nothing to add here.",
  "unable.form_not_recomputed":
    "{form} is on the filed return, but the figures here do not need it. Its lines were not compared.",
  "unable.several_copies": "The return has more than one copy of {form}. Only one can be compared.",
  "unable.documents_incomplete":
    "Your documents are not all entered, or a question about them is open. An amount can look different only because of that.",
  "unable.document_kind_not_compared":
    "{document_id} was not compared with the return. TaxFill has no rule for Form {document_kind} here.",
  "unable.income_code_not_compared":
    "{document_id} was not compared, because of its income code {income_code}. Look for it on the return yourself.",
  "unable.statutory_wages_not_compared":
    "{document_id} is marked “Statutory employee” (box 13). That pay goes on Schedule C, so it was not compared with line 1a.",
  "unable.nonresident_interest_not_compared":
    "The interest on {document_id} was not compared. A nonresident usually leaves bank interest off the return.",
  "unable.dual_status_amounts_not_compared":
    "The year is split in two, so interest and dividends were not compared with the documents. Part of them can belong to the other form.",
  "unable.document_owner_not_compared":
    "{document_id} belongs to your spouse, and this is a separate return, so it was not compared.",
  "unable.filing_status_unknown": "The filing status on the return is not known. Choose the one that is ticked.",
  "unable.fica_not_settled":
    "Whether Social Security and Medicare tax was due could not be checked, because your tax residency is not settled.",
  "unable.fica_spouse_not_checked":
    "Social Security and Medicare tax on {document_id} was not checked. TaxFill checks only your own W-2s.",
  "unable.filed_date_unknown": "The date you filed is missing. The last day to claim a refund depends on it.",
  "unable.filed_date_impossible":
    "The filing date does not fit this year. It has to be after December 31 of the tax year, and not in the future.",
  "unable.filed_just_after_due":
    "You entered {filed_on}, just after the due date ({due}). If that is the day the IRS accepted an electronic return, look up the day it was sent: the sending day decides whether it was on time.",
  "unable.extension_unknown":
    "It is not known whether you had an extension. For a return filed late, it can move the last day for a refund.",
  "unable.due_date_depends_on_wages":
    "The due date of Form 1040-NR depends on whether you had pay with tax held back. Lines 1a and 25a are not known.",
  "unable.special_claim_periods_not_considered":
    "In special cases, such as serious illness, a disaster or foreign tax, there can be more time for a refund claim. TaxFill did not look at those.",
  "unable.totals_not_read": "Line {lines} of the return is not known, so the refund or amount owed is missing here.",
  "unable.payment_with_return_unknown":
    "It is not known what you paid with the return. Without it, what is still open cannot be worked out.",
  "unable.refund_received_unknown":
    "It is not known how much refund arrived. Without it, what is still open cannot be worked out.",
  "unable.refund_difference_unexplained":
    "The refund that arrived is not the one on the return, and the reason is not known. A letter from the IRS or the Treasury can explain it.",
  "unable.refund_offset_unclear":
    "Part of your refund went to another debt, and the return was changed too, so TaxFill cannot tell how much was taken. The letter from the Treasury shows it. If you add that part to the refund you entered, TaxFill can work out what is still open.",
  "unable.payment_date_impossible":
    "The payment date {paid_on} does not fit. A payment with the return or later is made after December 31 of the tax year, and not in the future. Its last day for a claim is not shown.",
  "unable.adjusted_figures_missing":
    "The return was changed after filing, but the new figures are not entered. They are in the letter from the IRS, or on your amended return.",
  "unable.later_changes_unknown":
    "It is not known whether the IRS changed the return, or whether you already amended it. Your account on irs.gov shows it.",

  // What an amendment draft still needs
  "amend.other": "Something is missing for the draft. Code: {code}",
  "amend.filed_return_not_read": "The return as filed is not entered yet.",
  "amend.not_recomputed": "TaxFill has no new figures to put beside the filed ones. The results list what is missing.",
  "amend.nothing_to_correct": "There is no difference to amend in what was compared.",
  "amend.already_changed":
    "The return was already changed, and its new totals are the ones worked out here. By these totals, nothing is left to amend.",
  "amend.dual_status_not_covered":
    "TaxFill does not draft an amendment for a split year. A tax professional can prepare it.",
  "amend.residency_result_missing":
    "The change from one form to the other rests on your tax residency, and that result is missing here. Finish the Identity page.",
  "amend.filing_status_unknown": "The filing status on the filed return is not known. Choose the one that is ticked.",
  "amend.line_not_given": "Line {line} of {form} is needed. Look it up on your copy. If it is blank there, say so.",
  "amend.line_not_confirmed": "Please compare line {line} of {form} with your copy and confirm it.",
  "amend.original_arithmetic":
    "Line {line} of {form} does not fit the other lines as entered here. If it was filed that way, the IRS has probably changed it. Check the entry and any letter first.",
  "amend.amended_before_unknown": "Say whether you already sent an amended return (Form 1040-X) for this year.",
  "amend.irs_change_unknown": "Say whether the IRS changed your return. The amendment starts from the changed figures.",
  "amend.adjusted_columns_missing":
    "The return was changed after filing. Enter the figures after that change. The amendment starts from them.",
  "amend.adjusted_return_not_covered":
    "TaxFill does not draft a second change to a Form 1040-NR, or a change of form after the IRS changed the return.",
  "amend.joint_to_separate_not_covered":
    "TaxFill does not draft a change from a joint return to separate ones. After the due date the law usually does not allow it.",
  "amend.joint_return_not_open":
    "By your answers, the joint return was generally not open to the two of you as it was filed. The results page says why, under “The form you used”. TaxFill does not draft that change. Ask a tax professional.",
  "amend.spouse_return_unknown":
    "A change to a joint return also needs to know whether your spouse filed a return for this year.",
  "amend.payment_with_return_unknown": "Say what you paid with the return and afterwards. Enter 0 if nothing.",
  "amend.refund_received_unknown": "Say how much refund arrived. Enter 0 if none has.",
  "amend.refund_difference_unexplained": "The refund that arrived is not the one on the return. Say why, if you know.",
  "amend.refund_offset_unclear":
    "Part of your refund went to another debt, and the return was changed too, so it is not clear how much was taken. The letter from the Treasury shows it. Add that part to the refund you entered.",
  "amend.applied_overpayment_over":
    "You left part of the refund for the next year (line 36), and by the new figures there is less of it. TaxFill does not work that case out.",
  "amend.engine_refused": "TaxFill could not make a draft from these figures. The comparison itself is not affected.",

  // Lines on the page
  "line.place": "{form}, line {line}",
  "line.place_row": "{form}, line {line}, row {row}",
  "line.with_column": "{name}: {column}",
  "line.unnamed": "Line {line} of {form}",
  "place.boxes": "box {boxes} of {document_id}",
  "place.answers": "the answers {questions}",

  // The pages of the checkup
  "checkup.title": "{year} checkup",
  "checkup.part.identity": "Identity",
  "checkup.part.documents": "Documents",
  "checkup.part.filed": "The return you filed",
  "checkup.part.questions": "A few more questions",
  "checkup.part.results": "Results",
  "checkup.federal_only": "Federal income tax only. State tax is separate and not part of these figures.",
  "checkup.draft": "These figures are drafts for you to check. They are not advice, and nothing is sent to the IRS.",
  "filed.intro":
    "TaxFill compares the return you sent to the IRS with your documents. Your copy is often a PDF from the tax program or from the person who prepared it.",
  "filed.import.title": "Read it from a PDF",
  "filed.import.body":
    "Choose the PDF of your {year} federal return, up to 20 MB. It is read on this computer and not kept.",
  "filed.import.action": "Choose a PDF",
  "filed.import.busy": "Reading the PDF…",
  "filed.typed.title": "Type in the main lines",
  "filed.typed.action": "Type in the lines",
  "filed.blanks.title": "Official blank forms are needed",
  "filed.blanks.body":
    "To place the amounts on the lines, TaxFill compares your PDF with the empty forms from irs.gov. The download tells the IRS only which blank forms are fetched, and nothing about you.",
  "filed.blanks.action": "Download from irs.gov",
  "filed.lines.title": "Compare these lines with your copy",
  "filed.lines.intro": "A line counts only after you have confirmed it. Change what is different.",
  "filed.lines.confirm": "Same as on my copy",
  "filed.lines.confirm_label": "Line {line} is the same as on my copy",
  "filed.lines.unread": "Could not read this line. Look at your copy.",
  "filed.lines.blank": "Blank on the return",
  "filed.lines.open": "{count} entries are not confirmed yet. They are left out of the comparison.",
  "filed.lines.whole_dollars":
    "Copy each amount as it stands. Put a minus sign before a loss or an amount in brackets.",
  "filed.form": "Which form did you send?",
  "filed.form_help": "The name is at the top left of the first page.",
  "filed.status": "Which filing status is ticked?",
  "filed.replace.title": "Replace the return entered here?",
  "filed.replace.body": "The lines and confirmations you entered before are removed.",
  "filed.delete": "Remove the filed return",
  "history.title": "What happened afterwards",
  "history.intro":
    "Only you know this. If you are not sure, your account on irs.gov shows payments, refunds and changes.",
  "history.filed_on": "When did you send the return?",
  "history.filed_on_help":
    "For an electronic return, the day it was sent: the confirmation from the tax program shows it as the electronic postmark. It can be some days before the IRS accepted it. For paper, the day you mailed it.",
  "history.extended": "Did you ask for more time to file (Form 4868)?",
  "history.joint_statement": "Did your joint return have the signed statement?",
  "history.joint_statement_help":
    "A couple in which one spouse is not a US citizen or tax resident can file together only with a statement that both sign. It says that both choose to be treated as US residents (section 6013).",
  "history.paid": "Did you pay the IRS with the return or later?",
  "history.paid_none": "No payment",
  "history.payment.date": "Date paid",
  "history.payment.amount": "Amount",
  "history.payment.kind": "When was it paid?",
  "history.payment.with_return": "With the return",
  "history.payment.after_filing": "After the return",
  "history.payment.add": "Add a payment",
  "history.refund": "How much refund arrived?",
  "history.refund_help": "Enter 0 if none has arrived. Leave out interest that the IRS added.",
  "history.refund_difference": "Why is it not the amount on the return?",
  "history.refund_difference.treasury_offset": "Part of it was used to pay another debt",
  "history.refund_difference.treasury_offset.hint":
    "For example a student loan or state tax. The Treasury sends a letter about it.",
  "history.refund_difference.not_yet_issued": "It has not been paid yet",
  "history.refund_difference.other": "Another reason, or I do not know",
  "history.irs_changed": "Did the IRS change your return?",
  "history.irs_changed_help": "You would have had a letter, for example notice CP11, CP12 or CP2000.",
  "history.amended_before": "Did you already amend this return (Form 1040-X)?",
  "history.adjusted": "The figures after that change",
  "history.adjusted.total_tax": "Total tax after the change",
  "history.adjusted.total_payments": "Total payments after the change",
  "history.adjusted.overpaid": "Overpaid after the change",
  "history.adjusted.owed": "Owed after the change",
  "history.adjusted.total_tax_help": "On Form 1040-X: line 11, column C.",
  "history.adjusted.total_payments_help":
    "On Form 1040-X: lines 12 to 15, column C, added together. Leave out what you paid with the return or later: that is asked above.",
  "history.adjusted.overpaid_help": "As printed, for example on line 21 of Form 1040-X.",
  "history.adjusted.owed_help":
    "As printed, for example on line 20 of Form 1040-X. It can include a refund you got before; TaxFill takes that into account.",
  "history.adjusted.columns": "All lines after that change, only for a draft of a further amendment",
  "history.adjusted.columns_help":
    "Copy them from column C of the Form 1040-X you sent, or from the letter from the IRS.",
  "history.spouse_filed": "Did your spouse send a return for {year}?",
  "history.fica_parts": "Held back in the time you did not have to pay, from the pay stubs",
  "history.fica_parts_when": "Held back in the time you did not have to pay ({time}), from the pay stubs",
  "history.fica_parts.social_security": "Social Security tax held back",
  "history.fica_parts.medicare": "Medicare tax held back",
  "history.fica_repaid": "Already paid back by the employer",
  "history.not_answered": "Not answered",
  "questions.intro": "Your documents do not answer everything. New questions can come up as you answer.",
  "questions.elsewhere": "These are answered on another page",
  "questions.none": "There are no open questions at the moment.",
  "questions.optional": "You do not have to answer this one. It is a choice the law offers.",
  "questions.answered": "Answered",
  "questions.contradicts": "This answer does not fit another answer or a document. Look at it again.",
  "questions.not_readable": "The saved answer cannot be read. Please answer again.",
  "questions.treaty": "The treaty with your country",
  "questions.place.questionnaire": "Go to this question",
  "questions.place.documents": "Go to the documents",
  "questions.your_choice": "This is your choice. Nothing is selected in advance.",
  "questions.your_choice_help":
    "Read both sides. If you are not sure, answer “I don’t know” and ask a tax professional.",
  "results.open.title": "There are no figures yet",
  "results.open.body":
    "TaxFill shows a figure only when it has everything the figure depends on. This is still missing:",
  "results.not_covered.title": "TaxFill cannot work out this return",
  "results.not_covered.body":
    "Your situation has something this version does not cover. The checks that do not need a new calculation are still shown.",
  "results.summary.none_found": "No differences found in what was checked",
  "results.summary.none_found.body":
    "This says nothing about what is not entered here. Look at what was checked, and at what could not be.",
  "results.summary.differences_found": "There are differences",
  "results.summary.differences_found.body":
    "A difference does not have to be a mistake on the return. An entry here can be wrong too. Start with your documents.",
  "results.summary.already_changed": "After the change, your return has the same totals as these figures",
  "results.summary.already_changed.body":
    "This says nothing about what is not entered here. Look at what was checked, and at what could not be.",
  "results.summary.not_finished": "Not everything could be compared yet",
  "results.summary.not_finished.body":
    "Nothing has stood out so far, but parts are missing. A difference could still be there.",
  "results.checked.title": "What was checked",
  "results.checked.form": "The form you used, against your answers about visas and days",
  "results.checked.documents": "Amounts on your documents, against the return",
  "results.checked.arithmetic": "The sums on the return itself",
  "results.checked.lines": "The lines you confirmed, against a new calculation",
  "results.checked.fica": "Social Security and Medicare tax on your W-2s",
  "results.form.title": "The form you used",
  "results.documents.title": "Your documents and the return",
  "results.arithmetic.title": "Sums on the return",
  "results.arithmetic.body": "Line {line} of {form} shows {filed}. The lines it is made of give {expected}.",
  "results.money.title": "The money",
  "results.money.as_filed": "As filed",
  "results.money.irs_adjusted": "Changed by the IRS or amended",
  "results.money.recomputed": "Worked out again",
  "results.money.paid": "Already paid",
  "results.money.refunded": "Refund received",
  "results.money.total_tax": "Total tax",
  "results.money.total_payments": "Tax held back or prepaid",
  "results.money.refund": "Refund",
  "results.money.owed": "To pay",
  "results.money.even": "Nothing to pay and no refund",
  "results.money.still_open": "Still open after what was paid and refunded",
  "results.money.still_open_unknown":
    "What is still open is not known, because some answers about payments or changes are missing.",
  "results.money.assumed_blank": "Lines taken as blank: {lines}",
  "results.money.no_interest": "Interest and penalties are not included.",
  "results.lines.title": "Lines that differ",
  "results.lines.root": "Where the difference starts",
  "results.lines.followers": "{count} more lines differ only because of this",
  "results.lines.filed": "As filed",
  "results.lines.computed": "Worked out again",
  "results.lines.difference": "Difference",
  "results.lines.reason": "Why",
  "results.lines.sources": "Documents and answers behind it",
  "results.lines.steps": "How it was worked out",
  "results.lines.blank": "blank",
  "results.fica.title": "Social Security and Medicare tax",
  "results.fica.intro":
    "These taxes, also called FICA, are separate from income tax. They never come back through Form 1040, 1040-NR or 1040-X, and are not in the totals above.",
  "results.fica.found": "Tax was held back that you may not have had to pay",
  "results.fica.possible": "There may be something here, but more figures are needed",
  "results.fica.none_found": "No tax held back by mistake was found on the W-2s that were checked",
  "results.fica.not_checked":
    "Nothing was checked here. This check is only for people who were on an F, J, M or Q visa in that year and whose W-2 shows these taxes. Tax residency has to be settled first.",
  "results.fica.amount": "Held back during the exempt time",
  "results.fica.at_most": "At most {amount}",
  "results.fica.exempt": "Exempt time by your visa history",
  "results.fica.route": "What to do, in this order",
  "results.dates.title": "Dates",
  "results.dates.rule": "These are the general rules. They do not say that a refund will be paid.",
  "results.dates.passed": "This day has passed",
  "results.unable.title": "What could not be checked",
  "results.unable.intro": "These parts are open. A difference could still be there.",
  "amendment.title": "Draft of an amendment",
  "amendment.intro":
    "This is a draft to read, not a form to send. It shows what an amended return (Form 1040-X) would say with these figures.",
  "amendment.decision":
    "TaxFill does not decide whether you should amend. Before you send anything, check the documents, and ask a tax professional if the amount or your status is in doubt.",
  "amendment.decision.refund":
    "Whether to claim money back is your decision. There is a last day for it: see “Dates” on the results page. Before you send anything, check the documents, and ask a tax professional if the amount or your status is in doubt.",
  "amendment.decision.owed":
    "IRS Publication 17 says that a return should be amended once you find that it left out income or claimed something it could not. Interest runs from the due date, so paying sooner costs less. Check the documents first, and ask a tax professional if you are unsure.",
  "amendment.action": "Show the draft",
  "amendment.missing": "Still missing for the draft",
  "amendment.column.original": "A. As filed or last changed",
  "amendment.column.change": "B. Change",
  "amendment.column.corrected": "C. New amount",
  "amendment.nr":
    "On paper, page 1 of Form 1040-X then has only your name, address and Social Security number or ITIN, and no amounts. The amounts go on a whole new {form} behind it, with “Amended” written across the top. They are:",
  "amendment.switch": "Here the form itself changes, from {filed} to {expected}.",

  // Form 1040-NR: the figures side by side, and what is settled
  "amendment.role.agi": "Adjusted gross income",
  "amendment.role.deductions": "Deductions",
  "amendment.role.taxable_income": "Taxable income",
  "amendment.role.tax": "Tax",
  "amendment.role.credits": "Credits that lower the tax",
  "amendment.role.nec_tax": "Tax on other US income (Schedule NEC)",
  "amendment.role.other_taxes": "Other taxes",
  "amendment.role.total_tax": "Total tax",
  "amendment.role.withholding": "Tax held back",
  "amendment.role.estimated": "Estimated tax paid",
  "amendment.role.refundable_credits": "Other payments and refundable credits",
  "amendment.role.total_payments": "Total payments",
  "amendment.role.overpaid": "Overpaid",
  "amendment.role.owed": "Amount you owe",
  "amendment.settlement.corrected_total_payments": "Tax held back or prepaid, new amount",
  "amendment.settlement.paid_with_original": "Paid with the original return",
  "amendment.settlement.paid_after_filing": "Paid after filing",
  "amendment.settlement.total_paid": "All tax paid",
  "amendment.settlement.original_overpayment": "Overpaid on the original return",
  "amendment.settlement.net_payments_kept": "Tax the IRS has kept",
  "amendment.settlement.corrected_total_tax": "Total tax, new amount",
  "amendment.settlement.further_refund": "Further refund to claim",
  "amendment.settlement.tax_to_pay_now": "Tax to pay now",
  "amendment.refund": "A further refund of {amount} would be claimed",
  "amendment.refund.late": "These figures give a further refund of {amount}",
  "amendment.owed": "{amount} would have to be paid, plus interest",
  "amendment.owed.later": "{amount} would go back to the IRS once your refund has arrived",
  "amendment.note.refund_not_arrived":
    "The refund of {amount} has not arrived yet. The draft counts it as paid out, because an amended return is worked out that way.",
  "amendment.even": "No money would move",
  "amendment.state": "Your state return is separate. If the federal return changes, it often has to be amended too.",
  "amendment.fica": "Social Security and Medicare tax is separate too. It is not part of this draft.",
} as const;
