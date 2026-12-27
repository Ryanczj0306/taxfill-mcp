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
  "form.short.sched_3a": "Schedule 3-A",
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
  "form.short.f8995": "Form 8995",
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
  "form.sched_3a": "Schedule 3-A, the part of some credits that is a federal public benefit",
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
  "form.f8995": "Form 8995, Qualified business income deduction",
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
    "It is not settled whether you were a tax resident, so TaxFill cannot say which form to expect. The page “Tax residency” shows what is missing.",
  "formcheck.joint_statement_unknown":
    "You used {filed} as a joint return, and at least one of you was not a US citizen or tax resident for all of the year. Such a couple can file together only with a statement signed by both (section 6013), and then the income of both from the whole world belongs on the return. Did this return, or one of an earlier year, have that statement? The answer decides which form to expect.",
  "formcheck.joint_choice_not_covered":
    "You and your spouse chose to have both treated as tax residents (section 6013). Something about your tax residency is still open, so TaxFill does not say yet which form to expect.",
  "formcheck.condition.joint_return_without_statement":
    "This is a joint return, and at least one of you was not a US citizen or tax resident for all of the year. Such a couple can file together only with a statement signed by both (section 6013), and then the income of both from the whole world belongs on the return. You said that there was no such statement. The choice can still be made later, on an amended joint return (Form 1040-X) with that statement. Whether you make it is for the two of you to decide.",
  "formcheck.condition.joint_return_of_two_nonresidents":
    "This is a joint return, and at the end of the year neither of you was a US citizen or a tax resident. A joint return was generally not open to you then, with or without a statement. Married nonresidents file separately, on Form 1040-NR. TaxFill does not draft that change; a tax professional can.",
  "formcheck.condition.first_year_choice_not_recorded":
    "Form 1040 can also fit, but only if this return made the First-Year Choice: tax residency for the last part of the year, with a signed statement and without the standard deduction. Look for that statement in your copy, and answer the question about it.",
  "formcheck.condition.first_year_choice_too_early":
    "A return with the First-Year Choice may be sent only after the day test for the following year is met. By your days that was on {test_met_on}, and this return was sent earlier. When these steps are not followed, the choice generally does not count, and you stay a nonresident for the whole year.",
  "formcheck.condition.no_standard_deduction_nonresident":
    "A nonresident has no standard deduction, except some students and trainees from India under the tax treaty. Form 1040 usually includes it, so this alone can change the tax a lot.",
  "formcheck.condition.other_filing_status":
    "The return uses the filing status “{filed_status}”, and the figures here use “{expected_status}”.",
  "formcheck.condition.first_year_choice_day_unknown":
    "This return made the First-Year Choice. That choice counts only if the return was sent on or after the day on which the day test for the following year was met. One of these two days is not known here yet: that day, or the day the return was sent.",
  "formcheck.condition.first_year_choice_not_open":
    "This return made the First-Year Choice, and by the days entered here you did not meet its conditions. Then you stay a nonresident for the whole year. Check the days first.",
  "formcheck.condition.education_credit_not_open":
    "The return takes an education credit of {education_credit}. A nonresident cannot take it.",
  "formcheck.condition.married_filed_single":
    "The return says “Single”. That is only for people who were not married on December 31, and by your answers you were. A married person files jointly or separately, or in some cases as head of household.",
  "formcheck.condition.head_of_household_nonresident":
    "The return uses the filing status “Head of household”. Someone who was a nonresident at any time in the year cannot use it.",
  "formcheck.condition.first_year_choice_not_made":
    "You said that this return did not make the First-Year Choice. Form 1040 would have fit only with it.",
  "formcheck.choice_closed.days_in_a_row":
    "For the First-Year Choice you needed at least {needed} days in a row in the US. By your entries, it was {days} at most.",
  "formcheck.choice_closed.days_to_year_end":
    "For the First-Year Choice you needed {needed} of the {window} days from the start of that stay to the end of the year. By your entries it was {days}, with up to 5 days away counted as days in the US.",
  "formcheck.choice_closed.next_year_test_not_met":
    "For the First-Year Choice you also had to meet the day test for the following year. By your entries, you did not.",
  "formcheck.left_before_year_end":
    "Your time in the US seems to end on {last_day}. Your tax residency may have ended then too, and such a year is worked out in two parts. TaxFill does not do that, so it cannot say which form to expect. A tax professional can help.",

  // Documents against the return
  "doccheck.name.wages": "Pay",
  "doccheck.name.interest": "Interest",
  "doccheck.name.tax_exempt_interest": "Tax-exempt interest",
  "doccheck.name.dividends": "Dividends",
  "doccheck.name.qualified_dividends": "Qualified dividends",
  "doccheck.name.withheld_w2": "Tax withheld on Forms W-2",
  "doccheck.name.withheld_1099": "Tax withheld on Forms 1099",
  "doccheck.name.withheld_other": "Tax withheld on other forms",
  "doccheck.name.other": "Another amount",
  "doccheck.matches": "The documents entered here and the return show the same amount.",
  "doccheck.return_lower": "The return shows {difference} less than the documents.",
  "doccheck.return_higher": "The return shows {difference} more than the documents.",
  "doccheck.line_not_read": "Not compared, because this is not entered from your return: {lines}.",
  "doccheck.document_box_missing":
    "Not compared, because box {box} of {document_id} is empty here. Fill it in from the paper.",
  "dochint.one_document_left_out":
    "The difference is as large as one paper: {documents}. It may have been left out of the return.",
  "dochint.one_document_twice": "The difference is as large as one paper: {documents}. It may have been counted twice.",
  "dochint.other_box_used": "The return has the amount of box {boxes}. A neighbouring box may have been copied.",
  "dochint.foreign_pay_on_return":
    "The difference is the pay of {amount} for work outside the US that you entered as an answer. A joint return by choice has it on this line too.",
  "dochint.no_document_entered":
    "The return has an amount, but no document for it is entered here. Add the paper if you have it.",

  // Why a line differs
  "diff.other": "This line differs. Code: {code}",
  "diff.follows": "This line differs only because another line does. See the line it starts from.",
  "diff.follows.unchecked":
    "This line depends on a line that differs. TaxFill did not work this step again with the filed amounts, so there may be another reason too.",
  "diff.follows.too": "A part of the difference comes from another line. See the line it starts from.",
  "diff.documents_differ": "The amount is not what your documents add up to: {documents}, box {boxes}.",
  // An entry about a bank abroad has names and no numbers
  "diff.documents_differ.named": "The amount is not what your documents add up to: {documents}.",
  "diff.rounding": "A difference of a dollar or so from rounding. The IRS accepts rounding to whole dollars.",
  "diff.answers_differ":
    "The amount here comes from your answers: {questions}. The return has another amount. Check which one is what happened.",
  "diff.not_in_facts":
    "Nothing you entered here explains this amount. It may come from a paper or an event that is not entered yet.",
  "diff.foreign_pay_left_out":
    "Pay of {amount} for work outside the US is not on the return. With the joint return by choice, the pay of both of you counts from all countries. The amount is from your answers: {questions}.",
  "diff.not_taxed_here":
    "This income is on your documents ({documents}, box {boxes}), but by your answers a nonresident pays no US tax on it. So the line stays blank here.",
  "diff.belongs_on_form":
    "This income is on your documents ({documents}, box {boxes}), but on this return it belongs on {form}, line {lines}.",
  "diff.person_not_counted":
    "The return counts more people here than your answers do. Not counted, because of the answer to: {questions}.",
  "diff.arithmetic": "By the form’s own instructions, the filed lines give {expected} here ({relation}).",
  "diff.not_carried": "Line {line} of {form} should be copied here. It shows {expected}.",
  "diff.state_tax_limit":
    "This line is the smaller of the state and local tax you paid and the limit for that deduction. For this return the limit is {limit}.",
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
  "diff.itemized_over_state_tax_limit":
    "The return itemizes more state and local tax than counts. The limit here is {limit}. With it, itemized deductions come to {itemized}, and the standard deduction is larger: {expected}.",
  "diff.itemized_over_state_tax_limit.half":
    "Someone married who files without the spouse gets half the limit, also as Head of household.",
  "diff.standard_deduction_differs": "The standard deduction for this filing status comes to {expected}.",
  "diff.no_standard_deduction_split_year":
    "In a split year there is no standard deduction. Only itemized deductions count, such as state income tax. IRS Publication 519, chapter 6, says so.",
  "diff.no_standard_deduction_nonresident":
    "A nonresident has no standard deduction, except some students and trainees from India under the tax treaty. Only itemized deductions count.",
  "diff.credit_not_claimed":
    "By your answers this credit may be open to you, and the return does not take it. Whether to claim it is your decision.",
  "diff.amount_differs":
    "The step behind this line gives another amount. The steps below show how TaxFill got its figure.",
  "diff.age_or_blindness.hint": "Check the boxes on line 12d of the return, and the birth date entered here.",
  "diff.additional_child_credit_differs":
    "The return shows {on_return} for the additional child tax credit, the part that is paid out even without tax. By your answers it is {expected}. Children counted: {children}.",
  "diff.child_credit_higher":
    "The return shows {on_return} for children and other dependents. By your answers it is {expected}. Children: {children}, {child_amount} each. Other dependents: {others}, {other_amount} each. Limits for income and tax can lower the sum.",
  "diff.child_credit_lower":
    "The return shows {on_return} for children and other dependents. By your answers it is {expected}. Children: {children}, {child_amount} each. Other dependents: {others}, {other_amount} each. Limits for income and tax can lower the sum.",
  "diff.education_credit_not_open":
    "The return takes an education credit of {amount}. Nobody can take it who was a nonresident for some part of the year.",
  "diff.itemized_deduction_larger":
    "The return takes the standard deduction of {standard}. By your answers and documents, itemized deductions come to more: {expected}.",
  "diff.standard_deduction_larger":
    "The return itemizes {itemized}. The standard deduction for this filing status is larger: {expected}.",
  "diff.line_left_out": "An amount of {amount} seems to be left out: line {line} of {form}.",
  "diff.net_investment_income_tax_missing":
    "With an income above {threshold}, there is an extra tax on investment income. It comes to {amount}, and the return seems to leave it out.",
  "diff.preferential_rates_not_used":
    "The return seems to tax this income like pay: {kinds}. Lower rates apply to it, and the tax then comes to {expected}.",
  "diff.senior_deduction_not_used":
    "People aged 65 or older have an extra deduction of up to {each} each. By your answers it comes to {amount}, and the return seems to leave it out.",
  "diff.state_tax_limit_old":
    "The return stops the deduction for state and local tax at {old}, the limit of earlier years. For this return it is {limit}.",
  "diff.state_tax_limit_reduced":
    "The limit for state and local tax is {full}, and a high income lowers it. Your income of {income} is {over} above {threshold}. {percent}% of that is {cut}, so the limit here is {limit}. It never falls below {lowest}.",
  "diff.state_tax_limit_reduced.half": "Someone married who files without the spouse gets half of the reduced limit, also as Head of household.",
  "diff.treaty_amount_differs":
    "By your answers, the treaty leaves {expected} of your pay untaxed. The return has another amount.",
  "diff.treaty_amount_not_claimed":
    "The return leaves {amount} untaxed because of a tax treaty. The figures here do not use the treaty, because it is not claimed in your answers.",
  "diff.treaty_amount_not_covered":
    "The return leaves {amount} untaxed because of a tax treaty. TaxFill does not work out this claim, so its figures tax the amount. That does not mean that the claim is wrong.",
  "diff.treaty_exemption_not_on_return":
    "By your answers you claim that a treaty leaves {amount} untaxed. The return does not have it. Whether to claim it is your decision.",
  "diff.share_cost_as_printed":
    "The return seems to use the cost that the broker printed, {printed} ({documents}). By your papers and answers it is {cost}, because {pay} of the value of these shares was taxed as pay. Without that part it is taxed once more as a gain.",
  "diff.share_cost_as_printed.added":
    "The return seems to use the cost that the broker printed, {printed} ({documents}). By your papers and answers it is {cost}. That has what was taxed as pay, and {added} of loss that moved in from another sale (wash sale).",
  "diff.wash_sale_not_on_return":
    "By your papers and answers, {amount} of the losses on shares does not count now, because other shares of the same company came around the sales (wash sale). The return seems to have {printed} of it ({documents}).",
  "diff.share_pay_not_on_return":
    "Pay of {amount} in shares ({documents}) is on no W-2, and the return leaves it out. It belongs on Schedule 1, line 8k.",
  "diff.seems": "This is what the amounts suggest: a line behind this one is not entered.",
  "diff.child_credit_used": "The return seems to use {used} for a child.",
  "diff.state_tax_on_exempt_wages":
    "The state tax on the return, {state_tax}, also covers the pay that the treaty leaves untaxed. TaxFill counts only the part for the pay that is taxed: {expected}. The official instructions do not say how to divide it. This is one reading of them, and so your own position.",
  "diff.not_state_tax":
    "The state tax on the return includes {amount} that is not state income tax: {kinds}. It is in box {boxes} of {documents} and cannot be deducted.",
  "diff.wa_cares_deducted":
    "The state tax on the return includes {amount} for WA Cares. The IRS publications do not say whether that counts as state tax, so TaxFill leaves it out. Deducting it is your own position.",
  "diff.new_york_insurance_deducted":
    "The state tax on the return includes {amount} for New York’s disability or family leave insurance. It counts for certain only if the insurer is the state’s own, the New York State Insurance Fund (NYSIF). The W-2 does not say who the insurer is, so TaxFill leaves it out. If it is NYSIF, add “; NYSIF” at the end of box 14 here, and this difference goes away. With a private insurer, the IRS does not allow the disability part. It has not said whether the family leave part counts.",
  "diff.treaty_rate_not_claimed":
    "The return uses a lower tax rate from a treaty. The figures here use {usual}%, because that rate is not claimed in your answers.",
  "diff.treaty_rate_not_covered":
    "The return uses a lower tax rate from a treaty. TaxFill has no rate on file for this claim, so its figures use {usual}%. That does not mean that the claim is wrong.",
  "diff.treaty_standard_deduction_not_claimed":
    "The return takes the standard deduction that the tax treaty with India gives some students and trainees. The figures here leave it out, because it is not claimed in your answers.",
  "diff.treaty_standard_deduction_not_used":
    "By your answers, you claim the standard deduction of {expected} under the tax treaty with India. The return deducts {itemized} instead.",

  // Social Security and Medicare tax
  "fica.withheld_while_exempt":
    "On {document_id}, Social Security and Medicare tax was withheld for a time when, by your visa history, you did not have to pay it.",
  "fica.nothing_withheld":
    "{document_id} shows no Social Security or Medicare tax withheld (boxes 4 and 6). That fits the time when, by your visa history, you did not have to pay it.",
  "fica.split_needed":
    "For {document_id}, only this time was free of these taxes: {periods}. The W-2 has one figure for the whole year. Enter from the pay stubs how much was withheld in that time.",
  "fica.split_over_boxes":
    "The amounts you entered for part of the year are more than the whole year on {document_id}. Check the pay stubs.",
  "fica.resident_not_exempt":
    "Tax was withheld on {document_id}, and by your days you were already a tax resident while you worked there. The student rule covers only nonresidents.",
  "fica.family_not_exempt":
    "Tax was withheld on {document_id}. Family members on F-2, J-2, M-2 or Q-3 owe these taxes on their pay, so that was to be expected.",
  "fica.status_not_exempt":
    "Tax was withheld on {document_id}, and by your visa history the work there was not under a student or exchange status. The student rule does not cover it.",
  "fica.document_box_missing": "Not checked: box {box} of {document_id} is empty here. Fill it in from the paper.",
  "fica.condition.work_fits_the_visa":
    "This holds only for work that your visa allowed, such as campus work, CPT or OPT.",
  "fica.condition.other_exemptions_not_checked":
    "Other rules can also make pay free of these taxes, for example for students who work at their own school. TaxFill did not check them.",
  "fica.condition.additional_medicare_on_return":
    "Part of the Medicare tax is the extra tax on high pay. It is settled on the return with Form 8959, so it is left out here.",
  "fica.condition.excess_social_security_on_return":
    "The return already takes back Social Security tax above the yearly limit. The same money cannot come back twice.",
  "fica.condition.repaid_more_than_withheld":
    "By your entries, the employer paid back more than was withheld. Check both amounts.",
  "fica.route.ask_employer_first":
    "Ask the employer to pay it back and to send a corrected W-2 (Form W-2c). Write down the date and the answer.",
  "fica.route.form_843_with_form_8316":
    "If the employer does not pay all of it back, send Form 843 with Form 8316 to the IRS. It is a claim of its own and does not go with Form 1040-X.",
  "fica.route.keep_the_letter":
    "Keep the employer’s letter or pay record about the repayment. If you do not have a corrected W-2 (Form W-2c) yet, you can ask the employer for one.",
  "fica.nothing_withheld_while_due":
    "{document_id} shows no Social Security or Medicare tax withheld, but by your entries it was due: {because}. Ask the employer about it.",
  "fica.nothing_withheld_while_exempt":
    "By the amounts you entered, nothing was withheld in the time you did not have to pay. What {document_id} shows belongs to the rest of the year, when it was due: {because}.",
  "fica.nothing_withheld_student":
    "{document_id} shows no Social Security or Medicare tax withheld. If you were enrolled and worked for your own school, that is normal. Otherwise ask the employer, because these taxes are normally due: {because}.",
  "fica.nothing_withheld_at_school":
    "{document_id} shows no Social Security or Medicare tax withheld. You also have a Form 1098-T from that school. Someone who is enrolled there and works for it normally does not pay these taxes.",
  "fica.not_checked.no_form_w2": "No W-2 of your own is entered, so there was nothing to look at.",
  "fica.not_checked.no_such_visa":
    "These taxes are normally due on your pay. One exception is work for a school where you are enrolled.",
  "fica.not_checked.residency_not_settled":
    "On your visa it depends on your tax residency, and that is not settled yet.",
  "fica.not_checked.work_visa": "This does not concern you. On {statuses}, these taxes are normally due on your pay.",

  // Dates
  "deadline.return_due": "Day the return was due",
  "deadline.return_due.passed":
    "This day is over. If the return was sent later without an extension, or not at all, penalties and interest can be added. A late return can still be sent.",
  "deadline.return_due.unsure":
    "This day is over. A return sent later was on time only if one of the points below applies to you and it was sent by the day given there. Otherwise penalties and interest can be added.",
  "deadline.return_due.ahead": "A return sent by this day, including that day, is on time.",
  "deadline.interest_from": "Interest on unpaid tax runs from",
  "deadline.interest_from.passed":
    "If tax for the year is still unpaid, interest is running, also with an extension. Paying sooner costs less.",
  "deadline.interest_from.unsure":
    "If tax for the year is still unpaid, interest may already be running, also with an extension. It starts later if one of the points below applies to you.",
  "deadline.interest_from.ahead":
    "Interest runs on tax that is paid after this day, also with an extension.",
  "deadline.interest_from.disaster": "In places where the IRS gave more time because of a disaster, it can start later.",
  "deadline.extended_due": "Last day with an extension",
  "deadline.extended_due.passed": "This day is over. An extension gave more time to file, but not more time to pay.",
  "deadline.extended_due.unsure":
    "This day is over. A return sent later was on time only if one of the points below applies to you and it was sent by the day given there. An extension gives more time to file, but not more time to pay.",
  "deadline.extended_due.ahead":
    "If you asked for the extension on time, a return sent by this day, including that day, is on time. It gives more time to file, but not more time to pay.",
  "deadline.refund_claim": "Last day to claim a refund, counted from {counted_from}",
  "deadline.refund_claim.passed":
    "The three years from filing are over, so a claim under this rule comes too late. If you paid tax later, the two-year rule may still leave time for that payment. In special cases, such as serious illness or a disaster, there can be more time.",
  "deadline.refund_claim.unsure":
    "This day is over. A claim is still in time only if one of the points below applies to you and the day given there is not over. If you paid tax later, the two-year rule may still leave time for that payment. In special cases, such as serious illness or a disaster, there can be more time.",
  "deadline.refund_claim.ahead":
    "An amended return that asks for money back has to be sent by this day at the latest, including that day: three years from filing. A return filed early counts as filed on the due date. In special cases, such as serious illness or a disaster, there can be more time. Sending it does not mean that the IRS will agree.",
  "deadline.refund_claim_joint":
    "Last day for a joint return in place of the separate one, counted from {counted_from}",
  "deadline.refund_claim_joint.passed":
    "This day is over. In general, a joint return can no longer take the place of a separate one, and neither an extension nor a later payment gives more time.",
  "deadline.refund_claim_joint.unsure":
    "This day is over. A joint return in place of the separate one may still be in time if the point below holds and the day given there is not over. Neither an extension nor a later payment gives more time. Ask a tax professional before you rely on it.",
  "deadline.refund_claim_joint.ahead":
    "A joint return in place of the separate one, and the refund it asks for, has to be sent by this day at the latest, including that day: three years after the return was due. Neither an extension nor a later payment gives more time. If the IRS has sent one of you a notice of deficiency, ask a tax professional: it can end earlier.",
  "deadline.refund_claim_prepaid": "Earlier day for tax that was withheld or prepaid",
  "deadline.refund_claim_prepaid.passed":
    "This day is over. By the general rules, tax withheld from pay or prepaid can no longer come back. A claim may still reach tax that you paid later.",
  "deadline.refund_claim_prepaid.unsure":
    "This day is over. Tax withheld from pay or prepaid can still come back only if one of the points below applies to you and the day given there is not over. A claim may still reach tax that you paid later.",
  "deadline.refund_claim_prepaid.ahead":
    "For a return that was sent late: to reach tax withheld from pay or prepaid, a claim has to be sent by this day at the latest, including that day.",
  "deadline.refund_claim_1099": "Earlier day for tax withheld on a Form 1099",
  "deadline.refund_claim_1099.passed":
    "This day is over. By the general rules, tax withheld on a Form 1099 (line 25b) can no longer come back. For other tax, the other days in this list count.",
  "deadline.refund_claim_1099.unsure":
    "This day is over. Tax withheld on a Form 1099 (line 25b) can still come back only if one of the points below applies to you and the day given there is not over.",
  "deadline.refund_claim_1099.ahead":
    "Tax withheld on a Form 1099 (line 25b), for example by a bank or a broker, counts as paid on April 15, also where the return was due in June. To reach it, a claim has to be sent by this day at the latest, including that day.",
  "deadline.refund_claim_payment": "Last day to claim back a payment made on {counted_from}",
  "deadline.refund_claim_payment.passed":
    "The two years from this payment are over, so it can no longer be claimed back under this rule.",
  "deadline.refund_claim_payment.ahead":
    "A claim for this payment has to be sent by this day at the latest, including that day: two years after it was paid. At most {amount_limit} can be claimed back under this rule.",
  "deadline.fica_claim": "Last day to claim Social Security and Medicare tax back",
  "deadline.fica_claim.passed":
    "This day is over, so a claim to the IRS with Form 843 comes too late under the general rule. You can still ask the employer.",
  "deadline.fica_claim.ahead":
    "Ask the employer first, and leave time for Form 843. It has to be sent by this day at the latest, including that day. This day does not depend on your tax return.",
  "deadline.filed_on_time": "Last day to send the return",
  "deadline.filed_on_time.passed": "You sent it on {filed_on}, in time.",
  "deadline.filed_on_time.ahead": "You sent it on {filed_on}, in time.",
  "deadline.later.nonresident":
    "You were a nonresident for tax and had no wages that US income tax has to be withheld from.",
  "deadline.later.wages": "You had no wages that US income tax has to be withheld from.",
  "deadline.later.other_form":
    "The June date for nonresidents without wages that US income tax has to be withheld from also holds when Form 1040 was sent instead of Form 1040-NR. No official text says whether it does.",
  "deadline.later.extension": "You had asked for more time to file (Form 4868) by the day the return was due.",
  "deadline.later.abroad":
    "When the return was due, you were a US citizen or tax resident and lived and worked outside the United States and Puerto Rico.",
  "deadline.later.abroad_residency":
    "You were a US citizen or tax resident, so living abroad gave you two more months.",
  "deadline.later.abroad_left":
    "You still counted as a US tax resident when the return was due. No official text says whether that holds for somebody who had left the US for good by then.",
  "deadline.later.abroad_letter":
    "You were a US citizen or tax resident, lived and worked abroad, had asked for more time with Form 4868, and before that time was over asked the IRS by letter for two more months. The IRS answers such a letter only when it says no.",
  "deadline.later.form_2350":
    "You were a US citizen or tax resident abroad, and the IRS approved your Form 2350, which gives more time. How much later the day is depends on that approval.",
  "deadline.later.disaster":
    "The IRS gave the place where you live more time because of a disaster. How much later the day is depends on its notice.",
  "deadline.later.disaster_payment": "The notice about the disaster also gives more time to pay the tax.",
  "deadline.later.weekend":
    "The next working day may still count, because this day falls on a weekend or a holiday. The IRS says so only for a first return that is sent at the very end of the three years. It says nothing about an amended return, so do not rely on the later day.",
  "deadline.later.joint_day":
    "The day moves when it falls on a weekend or a holiday, and for nonresidents without wages that US income tax has to be withheld from it is counted from June 15. The law says both in general, but no official text says so for a joint return in place of a separate one.",
  "deadline.later.together": "More than one of these is true.",

  // The money
  "total.no_difference": "No difference in the federal totals.",
  "total.in_your_favour": "{difference} in your favor. This is a comparison, not a refund that is on its way.",
  "total.in_the_irs_favour": "{difference} in favor of the IRS: too little tax, or too large a refund.",
  "total.note.already_changed_by_irs":
    "The IRS has already changed your return, and its total tax and total payments match these figures.",
  "total.note.already_amended":
    "You have already amended this return (Form 1040-X), and its new totals match these figures.",
  "total.note.bill_includes_refund":
    "The amount on the letter or on Form 1040-X also settles the earlier refund of {refund}. So it is not simply total tax less total payments. TaxFill compares the total tax and the total payments.",
  "total.note.bill_includes_payments":
    "The amount on the letter or on Form 1040-X also counts the {paid} you paid with the return. So it is not simply total tax less total payments. TaxFill compares the total tax and the total payments.",
  "total.note.bill_not_explained":
    "The amount you entered as owed or overpaid after the change does not follow from the other figures here. It can include interest or a penalty. Check it, the total tax and the total payments against the letter or the form.",
  "total.note.refund_not_arrived":
    "The refund of {amount} has not arrived yet. The amount that is still open does not count it as received.",
  "total.note.claim_time_passed": "By the general rules, the time to claim this back has passed.",
  "total.note.claim_limited":
    "By the general rules, at most {limit} of this can still be claimed back. The time for the rest has passed.",
  "total.note.claim_may_be_late":
    "By the earliest day, the time for this claim, or for part of it, is already over. Under “Dates” in the results you can see what would give you more time.",
  "total.note.payment_may_hold_interest":
    "You paid about {amount} more than the tax. That may have been interest or a penalty. Until you say how much, it is not counted as money due back.",
  "total.note.interest_not_answered":
    "You paid {amount} after filing, and it is counted as tax here. If part of it was interest or a penalty, more tax is still open.",
  "total.note.extension_payment_added":
    "The {amount} you paid with the extension is counted here. It was missing from the total payments you entered.",
  "total.note.bill_includes_interest":
    "The letter asks for {amount} more than the tax. That is interest or a penalty, and it is not part of these figures.",
  "total.note.separate_beside_joint":
    "This is only a comparison: the new figures are for a separate return of yours alone, set beside the joint return you both sent. Ask a tax professional before you pay anything by it.",
  "total.note.spouse_return_left_out":
    "This is only a comparison: the new figures are for both of you, set beside the return you sent alone. What your spouse paid or got back with a return of their own is not counted.",
  "total.note.treaty_claim_left_out":
    "Your return uses a tax treaty, and these figures do not. So the difference can come from the treaty alone. It does not show that you owe anything.",
  "total.note.extension_payment_counted_once":
    "The {amount} you paid with the extension is counted once here, although it is also entered as a payment with the return or later. If you did pay it twice, your account on irs.gov shows both.",
  "total.note.other_rate_used": "Your return seems to have {on_return} of interest from abroad. By the yearly average exchange rate of the IRS it is {expected}. So it seems to use another rate. The IRS accepts any published rate that is used the same way every time. Nothing has to be changed for that, and the figures here keep the amount of your return.",
  "total.note.irs_sent_too_much":
    "The IRS sent you {amount} more than your return asked for. Pay it back. The IRS usually asks for interest only from the day it demands the money.",
  "total.note.only_a_reading":
    "The whole difference comes from a question about state tax that neither the official instructions nor your papers settle. So it does not show that you owe anything.",
  "total.connection.received": "You already received {amount}.",
  "total.connection.used_for_debt": "{amount} of your refund went to another debt.",
  "total.connection.on_its_way": "Your refund of {amount} has not arrived yet.",
  "total.connection.paid": "You already paid {amount}.",
  "total.connection.refund_less": "The new figures give a refund of {refund}, so {amount} goes back to the IRS.",
  "total.connection.refund_more": "The new figures give a refund of {refund}, so {amount} would come to you.",
  "total.connection.owed_less": "By the new figures you owe {owed}, so {amount} would come back to you.",
  "total.connection.owed_more": "By the new figures you owe {owed}, so {amount} is still to be paid.",
  "total.connection.nothing_moves": "That is what the new figures ask for, so no money moves.",
  "total.connection.new_refund": "The new figures give a refund of {refund}.",
  "total.connection.lowers_what_is_owed": "The correction lowers what you owe from {before} to {after}.",
  "total.connection.raises_what_is_owed": "The correction raises what you owe from {before} to {after}.",

  "total.connection.irs_bill_not_owed":
    "The IRS asks for {bill}. By these figures, you do not owe {amount} of that. But it asks until you answer: call the number on the letter, or answer it by the day it names.",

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
  "unable.document_kind_not_compared.named":
    "{document_id} was not compared with the return. TaxFill has no rule for “{document_kind}” here.",
  "unable.document_kind_not_compared.waits":
    "{document_id} was not compared with the return, because TaxFill could not work out the return again yet.",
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
    "You entered {filed_on}, just after {due}. If that is the day the IRS accepted an electronic return, look up the day it was sent: the sending day decides whether it was on time.",
  "unable.extension_unknown":
    "It is not known whether you had an extension. The dates here count without one. With one, the return may have been on time, and some days for a refund are later.",
  "unable.abroad_unknown":
    "It is not known whether you lived and worked outside the United States when the return was due. US citizens and tax residents then had two more months to send it, and could ask for still more.",
  "unable.abroad_not_counted":
    "You said that you lived and worked outside the United States when the return was due. The two more months for that are for US citizens and tax residents. By your answers you were a nonresident, so the dates here stay the same.",
  "unable.disaster_unknown":
    "It is not known whether the IRS gave the place where you live more time because of a disaster, or until when. With more time, the return may have been on time, and other days here can be later too.",
  "unable.due_date_depends_on_wages":
    "For a nonresident, the day the return was due depends on whether you had wages that US income tax has to be withheld from. Lines 1a and 25a are not known.",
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

  "unable.spouse_return_unknown":
    "It is not known whether your spouse also sent a return for this year. The new figures are for both of you, so what your spouse paid or got back with that return counts too.",
  "unable.document_line_not_read": "{check}: not compared, because this is not entered from your return: {lines}.",
  "unable.first_year_choice_late":
    "Your return was sent on {filed_on}, after its last day ({due}). Whether the First-Year Choice still counts then is a question for a tax professional.",
  "unable.first_year_choice_may_be_late":
    "By what is known here, your return was sent on {filed_on}, after its last day ({due}). It was on time only if you had more time, for example with an extension. If it was late, whether the First-Year Choice still counts is a question for a tax professional.",
  "unable.scholarship_above_tuition":
    "On {document_id}, your scholarship was {amount} more than your tuition. What paid for living costs is usually taxable, and TaxFill cannot see it on your return.",

  // What an amendment draft still needs
  "amend.other": "Something is missing for the draft. Code: {code}",
  "amend.filed_return_not_read": "The return as filed is not entered yet.",
  "amend.not_recomputed": "TaxFill has no new figures to put beside the filed ones. The results list what is missing.",
  "amend.return_not_covered": "TaxFill does not work out this return, so it has no new figures for a draft. The results say why.",
  "amend.nothing_to_correct": "There is no difference to amend in what was compared.",
  "amend.already_changed":
    "The return was already changed, and its new totals are the ones worked out here. By these totals, nothing is left to amend.",
  "amend.dual_status_not_covered":
    "TaxFill does not draft an amendment for a split year. A tax professional can prepare it.",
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
    "By your answers, the joint return was not open to the two of you as it was filed, or it generally does not count that way. The results page says why, under “The form you used”. TaxFill does not draft that change. Ask a tax professional.",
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
  "amend.payment_interest_unknown":
    "Say how much of what you paid after filing was interest or a penalty. It is about {amount}. The draft may count only the tax.",
  "amend.spouse_return_left_out":
    "Your spouse sent a return of their own. Changing to a joint return takes the figures of both returns, and TaxFill has only yours. A tax professional can prepare it.",
  "amend.treaty_claim_left_out":
    "Your return claims a tax treaty, and the new figures do not. An amendment made from them would give that claim up, so TaxFill does not draft one. A tax professional can look at the claim.",
  "amend.extension_payment_differs":
    "Your return shows {on_return} paid with the extension, and by your answers it was {expected}. The IRS may already have counted that payment, so TaxFill makes no draft for it. Your account on irs.gov shows it. On Form 1040-X it belongs on line 16.",
  "amend.only_a_reading":
    "The whole difference comes from a question about state tax that neither the official instructions nor your papers settle. So TaxFill makes no draft for it.",

  // Lines on the page
  "line.place": "{form}, line {line}",
  "line.place_row": "{form}, line {line}, row {row}",
  "line.with_column": "{name}: {column}",
  "line.unnamed": "Line {line} of {form}",
  "place.boxes": "box {boxes} of {document_id}",
  "place.boxes.named": "“{boxes}” on {document_id}",
  "place.boxes_and_answers": "box {boxes} of {document_id} and your answer “{questions}”",
  "place.answers": "the answers {questions}",

  // The pages of the checkup
  "checkup.part.identity": "Tax residency",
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
  "history.extended": "Did you ask for more time to file, with Form 4868 or with a payment marked for an extension?",
  "history.abroad": "Were you living and working outside the United States on {due}?",
  "history.abroad_help":
    "This means that your home and your main place of work were both outside the United States and Puerto Rico, or that you were on military duty there. A trip does not count. US citizens and tax residents then had two more months to send the return, with a statement attached that explains this, and could ask for still more time. For a joint return it is enough if this is true for one of you.",
  "history.abroad_not_counted":
    "The two more months are only for US citizens and tax residents. By your answers you were a nonresident, so this answer does not change any date.",
  "history.disaster": "Did the IRS give people where you live more time for the {year} return, because of a disaster?",
  "history.disaster_help":
    "After a storm, a flood or a fire, the IRS gives some places more time. Its notices name the places, the returns and the new day. Answer yes if one of them covers the place where you live, or where your tax preparer or your papers are, and the last day you had for this return ({last}).",
  "history.disaster_until": "The new day in that notice",
  "history.disaster_until_help":
    "The last day to send the return, as the notice gives it. Leave this blank if you do not know it.",
  "history.joint_statement": "Did this joint return, or one of an earlier year, have the signed statement?",
  "history.joint_statement_help":
    "A couple in which one spouse is not a US citizen or tax resident can file together only with a statement that both sign. It says that both choose to be treated as US residents (section 6013). It goes only with the joint return of the first year. If you sent it then and did not end the choice, the answer is yes.",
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
  "history.irs_changed_help":
    "You would have had a letter, for example notice CP11 or CP12. A CP2000 only proposes a change, so answer no until it is settled.",
  "history.amended_before": "Did you already amend this return (Form 1040-X)?",
  "history.adjusted": "The figures after that change",
  "history.adjusted.total_tax": "Total tax after the change",
  "history.adjusted.total_payments": "Total payments after the change",
  "history.adjusted.overpaid": "Overpaid after the change",
  "history.adjusted.owed": "Owed after the change",
  "history.adjusted.total_tax_help": "On Form 1040-X: line 11, column C.",
  "history.adjusted.total_payments_help":
    "On Form 1040-X: lines 12 to 15, column C, plus the part of line 16 that was paid with the request for more time to file. Leave out the rest of line 16: what you paid with the return or later is asked above.",
  "history.adjusted.overpaid_help": "As printed, for example on line 21 of Form 1040-X.",
  "history.adjusted.owed_help":
    "As printed, for example on line 20 of Form 1040-X. It can include a refund you got before; TaxFill takes that into account.",
  "history.adjusted.columns": "All lines after that change, only for a draft of a further amendment",
  "history.adjusted.columns_help":
    "Copy them from column C of the Form 1040-X you sent, or from the letter from the IRS.",
  "history.spouse_filed": "Did your spouse send a return for {year}?",
  "history.fica_parts": "Withheld in the time you did not have to pay, from the pay stubs",
  "history.fica_parts_when": "Withheld in the time you did not have to pay ({time}), from the pay stubs",
  "history.fica_parts.social_security": "Social Security tax withheld",
  "history.fica_parts.medicare": "Medicare tax withheld",
  "history.fica_repaid": "Already paid back by the employer",
  "history.not_answered": "Not answered",
  "questions.intro": "Your documents do not answer everything. New questions can come up as you answer.",
  "questions.elsewhere": "These are answered on another page",
  "questions.none": "There are no open questions at the moment.",
  "questions.optional": "You do not have to answer this one. It is a choice the law offers.",
  "questions.answered": "Answered",
  "questions.contradicts": "This answer does not fit another answer or a document. Look at it again.",
  "questions.not_readable": "The saved answer cannot be read. Please answer again.",
  "lots.on_papers": "These shares are on your papers already and are counted. Do not enter them again. If more shares came on one of these days, enter only the rest:",
  "lots.lot": "{day}: {shares} shares",
  "lots.none": "No other shares came",
  "lots.none_taken": "No, none of them",
  "lots.no_more": "No others came",
  "lots.some": "Yes, on these days",
  "lots.row": "Day {n}",
  "lots.day": "Day the shares came",
  "lots.shares": "Number of shares that day",
  "lots.shares_taken": "How many took over a loss",
  "lots.add": "Add another day",
  "lots.outside": "Enter a day from {first} to {last}.",
  "lots.twice": "This day is entered already. Add the shares together.",
  "lots.zero": "0 is not possible here. Leave out that day instead.",
  "lots.bad_shares": "Enter a number of shares, such as 40 or 12.5.",
  "questions.treaty": "The treaty with your country",
  "questions.place.questionnaire": "Go to this question",
  "questions.place.documents": "Go to the documents",
  "questions.your_choice": "This is your choice. Nothing is selected in advance.",
  "questions.your_choice_help":
    "Read both sides. If you are not sure, answer “I don’t know” and ask a tax professional.",
  "results.open.title": "What is still missing",
  "results.open.body": "TaxFill shows a figure only when it has everything the figure depends on.",
  "results.not_covered.title": "TaxFill cannot work out this return",
  "results.not_covered.body":
    "Your situation has something this version does not cover. The checks that do not need a new calculation are still shown.",
  "results.summary.none_found": "No differences found in what was checked",
  "results.summary.none_found.body": "This says nothing about what is not entered here.",
  "results.summary.differences_found": "There are differences",
  "results.summary.differences_found.body":
    "A difference does not have to be a mistake on the return. An entry here can be wrong too.",
  "results.summary.already_changed": "After the change, your return has the same totals as these figures",
  "results.summary.already_changed.body": "This says nothing about what is not entered here.",
  "results.summary.not_finished": "Not everything could be compared yet",
  "results.summary.not_finished.body":
    "Nothing has stood out so far, but parts are missing. A difference could still be there.",
  "results.summary.balance_unpaid": "The tax is not fully paid yet",
  "results.summary.balance_unpaid.body":
    "The totals of your return are the ones worked out here. What is missing is the payment.",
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
  "results.money.total_payments": "Tax withheld or prepaid",
  "results.money.refund": "Refund",
  "results.money.owed": "To pay",
  "results.money.even": "Nothing to pay and no refund",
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
    "These taxes, also called FICA, are separate from income tax. They never come back through a tax return, and are not in the amounts above.",
  "results.fica.found": "Tax was withheld that you may not have had to pay",
  "results.fica.possible": "There may be something here, but more figures are needed",
  "results.fica.none_found": "No tax withheld by mistake was found on the W-2s that were checked",
  "results.fica.amount": "Still open",
  "results.fica.at_most": "At most {amount}",
  "results.fica.exempt": "Exempt time by your visa history",
  "results.fica.route": "What to do, in this order",
  "results.fica.not_checked": "There was nothing to check here",
  "results.dates.title": "Dates",
  "results.dates.rule": "These are the general rules. They do not say that a refund will be paid.",
  "results.dates.passed": "This day has passed",
  "results.dates.unsure": "This day has passed, but see below",
  "results.dates.later": "This day is later if one of these is true for you:",
  "results.unable.title": "What could not be checked",
  "results.unable.intro": "These parts are open. A difference could still be there.",
  "amendment.title": "Draft of the amended return",
  "amendment.intro": "A draft to read first. It shows what an amended return (Form 1040-X) would say with these figures. The forms to print come after it.",
  "amendment.decision":
    "Whether to amend is your decision. Ask a tax professional if the amount or your status is in doubt.",
  "amendment.decision.refund":
    "Whether to claim money back is your decision. There is a last day for it: see “Dates” on the results page. If a claim is too high without a good reason, the IRS can add a penalty of 20% of the part it turns down. Ask a tax professional if the amount or your status is in doubt.",
  "amendment.decision.owed":
    "IRS Publication 17 says that a return should be amended once you find that it left out income or claimed something it could not. Ask a tax professional if you are unsure.",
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
  "amendment.role.withholding": "Tax withheld",
  "amendment.role.estimated": "Estimated tax paid",
  "amendment.role.refundable_credits": "Other payments and refundable credits",
  "amendment.role.total_payments": "Total payments",
  "amendment.role.overpaid": "Overpaid",
  "amendment.role.owed": "Amount you owe",
  "amendment.settlement.corrected_total_payments": "Tax withheld or prepaid, new amount",
  "amendment.settlement.paid_with_original": "Paid with the original return",
  "amendment.settlement.paid_after_filing": "Paid after filing",
  "amendment.settlement.total_paid": "All tax paid",
  "amendment.settlement.original_overpayment": "Overpaid on the original return",
  "amendment.settlement.net_payments_kept": "Tax the IRS has kept",
  "amendment.settlement.corrected_total_tax": "Total tax, new amount",
  "amendment.settlement.further_refund": "Refund to claim",
  "amendment.settlement.tax_to_pay_now": "Tax to pay now",
  "amendment.refund": "A refund of {amount} would be claimed",
  "amendment.refund.late": "These figures give a refund of {amount}",
  "amendment.refund.further": "A further refund of {amount} would be claimed",
  "amendment.refund.late.further": "These figures give a further refund of {amount}",
  "amendment.owed": "{amount} would have to be paid, plus interest",
  "amendment.owed.later": "{amount} would go back to the IRS once your refund has arrived",
  "amendment.note.refund_not_arrived":
    "The refund of {amount} has not arrived yet. The draft counts it as paid out, because an amended return is worked out that way.",
  "amendment.even": "No money would move",
  "amendment.fica": "Social Security and Medicare tax is separate too. It is not part of this draft.",
  "not_compared.persons_choice":
    "What you kept for next year (line 36) was your own choice, so it is taken over as it is.",
  "not_compared.penalty_not_figured":
    "The penalty on your return (line 38) is taken over as it is. TaxFill does not work out penalties.",
  "next.enter_return": "Enter the return you sent: read it from the PDF, or type in the main lines.",
  "next.answer_questions": "Answer the questions that are still open. They can change the figures.",
  "next.enter_trips":
    "Enter the dates you were in the US in {year}. They tell from which day the First-Year Choice could count.",
  "next.confirm_lines": "Fill in or confirm the lines of your return that are still open. Have your copy at hand.",
  "next.add_history":
    "Add what is still open about your return: payments, refunds, letters from the IRS, or whether you had more time to file.",
  "next.check_entries":
    "Compare the amounts here with your papers. A difference can also come from a typing mistake here.",
  "next.read_draft": "Read what an amended return would say. The draft is only for you and is not sent anywhere.",
  "next.pay_balance":
    "Pay the {amount} that is still open, for example at irs.gov/payments. The IRS adds interest, so paying sooner costs less.",
  "next.wait_for_refund": "Wait for your refund of {amount}. You can follow it at irs.gov/refunds.",
  "next.ask_employer":
    "Ask your employer about the Social Security and Medicare tax. The part about it on this page says why.",
  "next.fica_claim":
    "Look at the claim to the IRS for the Social Security and Medicare tax your employer did not pay back: Form 843 with Form 8316.",
  "next.ask_professional": "Ask a tax professional about the part that TaxFill does not work out for you.",
  "next.answer_irs":
    "Answer the letter from the IRS by the day it names, or call the number on it. It asks for {bill}, and by these figures you do not owe {amount} of that.",
  "next.settle_treaty":
    "First settle whether you can claim the treaty. Ask your school’s international office or a tax professional.",
  "next.check_residency": "First check your answers about visas and days in the US. They alone decide which form fits.",
  "next.check_scholarship":
    "Look for a Form 1042-S from your school, and ask the school if you have none. Your scholarship was {amount} more than your tuition.",
  "next.check_extension_payment":
    "Look at your account on irs.gov. By your answers you paid {expected} with the extension, and your return shows {on_return} for it (Schedule 3, line 10).",
  "next.check_payments":
    "Compare your payments with your account on irs.gov. By your entries, you paid {amount} more than your return asks for.",
  "next.check_repayment":
    "Look again at what your employer paid back. By your entries, it is more Social Security and Medicare tax than was withheld.",
  "next.file_fbar": "File the FBAR (FinCEN Form 114) online, apart from the return: the highest values of your accounts outside the US add up to more than $10,000. It is due on April 15 after the year. Part III of Schedule B belongs to the return too.",
  "next.file_fbar.extended": "File the FBAR (FinCEN Form 114) online, apart from the return: the highest values of your accounts outside the US add up to more than $10,000. April 15 has passed, and you have until October 15 without asking for it. Part III of Schedule B belongs to the return too.",
  "next.file_fbar.late": "The highest values of your accounts outside the US add up to more than $10,000, so an FBAR (FinCEN Form 114) was due, and its last day, October 15 after the year, has passed. If you have not sent it, send it online as soon as you can and choose on the form why it is late. If the IRS or FinCEN has written to you about it, talk to a tax professional first. Part III of Schedule B belongs to the return too.",
  "next.check_fbar":
    "Find out whether your accounts outside the US came to more than $10,000 together at any time in the year. If they did, the FBAR (FinCEN Form 114) is due online, apart from the return.",
  "next.keep_papers": "Nothing to do now. Keep your W-2 and a copy of the return for at least three years.",
  "formcheck.condition.joint_choice_closed":
    "This is a joint return, and at least one of you was not a US citizen or tax resident for all of the year. Such a couple can file together only by a choice (section 6013), and by your answers TaxFill cannot count on it. {joint_reasons}",
  "formcheck.condition.joint_choice_not_settled":
    "This is a joint return, and at least one of you was not a US citizen or tax resident for all of the year. Such a couple can file together only by a choice (section 6013). {joint_reasons}",

  // Interest from banks abroad
  "credits.credit": "{day}: {amount}",
  "credits.row": "Entry {n}",
  "credits.day": "Day of the interest",
  "credits.amount": "Interest that day, before tax ({currency})",
  "credits.zero": "0 is not possible here. Leave out days without interest.",
  "credits.sum": "Together: {sum} {currency}. The entry has {total} {currency} for the year. Both have to be the same.",
  "credits.sum_same": "Together: {sum} {currency}, the same as the {total} {currency} of the entry.",
  "diff.same_number_in_dollars": "The return has the same number in dollars ({amount}) as the interest entered here in {currency}: {documents}. Was the interest typed here in dollars, or was it not converted on the return? If it was typed here in dollars, change the entry first. If it was not converted on the return, the new amount takes its place.",
  "diff.half_of_joint_account": "The return is short by {amount}, which is half of the interest from an account in both names: {documents}. TaxFill counts all of it, to be on the safe side. Local law decides whose interest it is, so half can be enough. Please ask a tax professional before you change this line.",
  "diff.foreign_interest_left_out": "Interest of {amount} from a bank abroad is not on the return: {documents}. A US tax resident declares interest from the whole world, also small amounts.",
  "diff.other_interest_left_out": "Interest of {amount} from a US form is not on the return: {documents}.",
  "amend.abroad_before_unknown": "Say whether interest from accounts abroad was left out in earlier years too, or whether the IRS wrote to you about it.",
  "amend.abroad_before_not_covered": "TaxFill makes no draft here. When interest from abroad was missing in more than one year, or the IRS has written about it, there are several procedures, and which one fits is a question for a tax professional. Ask before you send anything.",
  "amend.interest_in_full_unknown": "Say whether your return had the interest of every bank and every US form. The amount on line 2b can come from another exchange rate, or from interest that is missing or was copied wrongly.",
  "amend.form_8938_unknown": "Say whether Form 8938 was with your return. Your accounts abroad held so much that it was due.",
  "amend.form_8938_left_out": "TaxFill makes no draft here. Your accounts abroad held so much that Form 8938 was due with the return as well. By your answer it was not with the return, or you do not know. TaxFill does not make that form. The time in which the IRS can go back to this year ends only three years after it has the form. A tax professional can say how to hand in both. Ask before you send anything.",
  "history.abroad_before": "Did you have accounts abroad in earlier years too, as a US tax resident, with their interest left off your returns? Or did the IRS write to you about it?",
  "history.abroad_before_help": "Your earlier returns show it: Form 1040, line 2b, and Schedule B.",
  "history.abroad_before_short": "Interest from abroad left out in earlier years, or a letter about it",
  "history.abroad_before.no": "No, neither",
  "history.abroad_before.yes": "Yes",
  "history.abroad_before.not_sure": "I do not know",
  "history.interest_in_full": "Did the return you sent have the interest of every bank and every US form that is entered here?",
  "history.interest_in_full_help": "The interest on line 2b is a little different from the figure here. That can come from another exchange rate, or from interest that is missing or was copied wrongly. Compare the interest on each US form: if the return used another amount, answer No as well. If Schedule B was with your return, it lists each bank.",
  "history.asked_now": "Answer the new question",
  "history.interest_in_full_short": "The return had the interest of every bank and form",
  "history.form_8938_sent": "Was Form 8938 with the return you sent?",
  "history.form_8938_sent_help": "It lists accounts and other assets abroad, under the title “Statement of Specified Foreign Financial Assets”. The FBAR is another report and is not meant here.",
  "history.form_8938_sent_short": "Form 8938 was with the return",
  "history.form_8938_sent.yes": "Yes",
  "history.form_8938_sent.no": "No",
  "history.form_8938_sent.not_sure": "I do not know",
} as const;
