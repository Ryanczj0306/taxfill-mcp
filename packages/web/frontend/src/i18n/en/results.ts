// The results page of the checkup and the amendment draft page: what stands between the engine's codes.
export const results = {
  "results.go": "Go to “{place}”",
  "results.go.lines": "The lines of the return you filed",
  "results.more": "{list}, and {count} more",
  "results.paper.deposit": "{kind} from {payer}, until {day}",
  "results.paper": "{kind} from {payer}",
  // A row of Schedule B with a paper behind it
  "results.payer.interest": "Interest from {payer} (line 1)",
  "results.payer.dividend": "Dividends from {payer} (line 5)",
  "results.payer.abroad": "{payer} ({country})",
  "results.paper.sale": "{kind} from {payer} ({sale})",
  "results.paper.sale_alone": "{kind} ({sale})",
  "results.sale.gone": "sold {date}",
  "results.sale.came": "received {date}",
  "results.sale.price": "for {price}",
  "results.box": "{document}, box {box}",
  "results.box.named": "{document}, “{box}”",
  "results.load_failed": "The results could not be loaded",

  // What was typed on another page and waits there
  "results.unsaved": "Something you typed on another page is not saved yet, so it does not count here.",

  "results.checked.count": "{what}: {count} checked",
  "results.form.filed": "You sent",
  "results.form.expected": "To expect by your answers",
  "results.form.other_rules": "The two forms have different rules, so many lines can change.",
  "results.form.brief.joint_return_without_statement":
    "A joint return by the two of you takes a statement signed by both (section 6013). You said that there was none.",
  "results.form.brief.joint_return_of_two_nonresidents":
    "A joint return was generally not open to you: at the end of the year neither of you was a US citizen or a tax resident.",
  "results.form.brief.first_year_choice_not_recorded":
    "Form 1040 can also fit, but only with the First-Year Choice: a signed statement, and no standard deduction.",
  "results.form.brief.first_year_choice_too_early":
    "This return was sent before {test_met_on}, too early for the First-Year Choice.",
  "results.form.brief.no_standard_deduction_nonresident":
    "A nonresident generally has no standard deduction, a fixed tax-free amount.",
  "results.form.brief.other_filing_status":
    "The return uses the filing status “{filed_status}”, and the figures here use “{expected_status}”.",
  "results.form.brief.education_credit_not_open":
    "The return takes an education credit of {education_credit}, and a nonresident cannot take it.",
  "results.form.brief.first_year_choice_day_unknown":
    "This return made the First-Year Choice. Whether it counts depends on a date that is not entered yet.",
  "results.form.brief.first_year_choice_not_open":
    "This return made the First-Year Choice, but by your days the conditions were not met.",
  "results.form.brief.married_filed_single":
    "The return says “Single”, and by your answers you were married on December 31.",
  "results.form.brief.head_of_household_nonresident":
    "“Head of household” is not open to someone who was a nonresident at any time in the year.",
  "results.form.brief.first_year_choice_not_made":
    "You said that this return did not make the First-Year Choice. Without it, Form 1040 does not fit.",
  "results.form.joint_until":
    "A couple can generally still send that statement, together with an amended return, until {date}, including that day: three years from filing, or two years from paying the tax if that is later.",

  "results.documents.return": "On the return",
  "results.documents.papers": "On your documents",
  "results.documents.blank": "Empty here and counted as blank: {boxes}",
  "results.documents.none": "There was nothing to compare yet. Enter your documents and the lines of the return.",
  "results.confirm_first": "One of these lines was read by its position on the page. Compare it with your copy first.",

  "results.money.not_known": "Not known",
  "results.money.no_figure": "No figure yet",
  "results.money.settled": "Paid and received",
  "results.money.all_lines": "See every line of the new figures",
  "results.money.applied": "Kept for next year’s tax",
  "results.money.penalty_in_owed": "The amount to pay includes a penalty of {amount}.",
  "results.money.penalty_in_refund": "A penalty of {amount} is already taken off the refund.",
  "results.money.without_treaty": "Worked out again, without the treaty",
  "results.money.with_treaty": "Worked out again, with the treaty",
  "results.money.against_adjusted": "This is compared with the changed figures, not with the return as first filed.",
  "results.money.interest_paid": "Interest and penalties paid beside it",
  "results.money.offset": "Taken from the refund for another debt",

  "results.lines.none": "No line differs among those that were compared.",
  "results.lines.arithmetic": "By the form’s own instructions, the filed lines give {expected} here.",
  "results.lines.origin": "The amount comes from: {source}.",
  "results.lines.state_tax_sum": "That is {state_tax} × {wages} ÷ {state_wages} = {expected}.",
  "results.lines.not_used_yet": "Not used here, because the question about the treaty is still open. So it is 0 for now.",
  "results.lines.group": "{count} lines of {form}",
  "results.lines.together": "{form}, lines {lines}",
  "about.student_loan_interest": "student loan interest",
  "about.excess_social_security":
    "Social Security tax above the yearly limit, withheld by several employers together",
  "about.additional_medicare_tax": "the extra Medicare tax on high pay (Additional Medicare Tax)",
  "about.net_investment_income_tax": "the extra tax on investment income (Net investment income tax)",
  "about.business_income_deduction": "the deduction for business income and dividends of real estate funds (Form 8995)",
  "about.additional_child_tax_credit": "the additional child tax credit",
  "about.care_credit": "the credit for child and dependent care",
  "about.earned_income_credit": "the earned income credit (EIC)",
  "about.state_tax_deduction": "the deduction for state and local tax",
  "about.education_credit": "the education credit",
  "about.refundable_education_credit": "the part of the education credit that is paid out even without tax",
  "results.lines.follower_one": "1 more line differs only because of this",
  "results.lines.others": "More lines that only follow from the differences above",
  "results.lines.more": "and {count} more",
  "results.lines.see": "See where it starts: {line}",
  "results.lines.details": "Documents, steps and source",
  "results.lines.no_documents": "No document or answer stands directly behind this line.",
  "results.steps.result": "Worked out again: {amount}",
  "results.steps.blank": "By these figures the line stays blank.",
  "results.steps.printed": "This step is printed on the form itself.",
  "results.steps.floor": "{sum}, but not below 0",
  "results.steps.smaller": "the smallest of ({of})",
  "results.steps.row": "{line} row {row}",
  "results.steps.sum": "lines {from} to {to} added up",

  "results.notes.title": "Notes about the new figures",

  "results.fica.additional": "Extra Medicare tax on high pay, left out here",
  "results.fica.settled": "Tax was withheld without need, and by your entries the employer has paid it back",
  "results.fica.route_done": "What is left to do",
  "results.fica.withheld": "Withheld without need",
  "results.fica.because.resident_not_exempt": "you were already a tax resident then",
  "results.fica.because.family_not_exempt": "family members on F-2, J-2, M-2 or Q-3 owe it on their pay",
  "results.fica.because.status_not_exempt": "you were not on a student or exchange status then",
  "results.fica.together": "All of these together",

  "results.unable.confirm": "Not confirmed yet, so left out of the comparison: {lines}.",
  "results.unable.unread": "Could not be read from the PDF, so left out of the comparison: {lines}.",
  "results.unable.status_box": "the filing status",
  "results.unable.none": "Nothing is on this list. TaxFill can only name what it knows how to look at.",
  "results.first.filed": "As filed",
  "results.first.changed": "After the change",
  "results.first.recomputed": "Worked out again",
  "results.first.without_treaty": "Without the treaty",
  "results.first.with_treaty": "With the treaty",
  "results.first.status_answer": "The filing status rests on this answer of yours. Please look at it again:",
  "results.first.status_answers": "The filing status rests on these answers of yours. Please look at them again:",
  "results.first.paid": "paid",
  "results.first.refund": "refund",
  "results.first.owed": "to pay",
  "results.first.even": "nothing to pay, no refund",
  "results.first.none": "no figure yet",
  "results.first.also": "Also:",
  "results.first.more_one": "1 more difference",
  "results.first.more": "{count} more differences",
  "results.first.parts_missing": "For the income tax, parts are still missing.",
  "results.first.unable_one": "1 thing could not be checked",
  "results.first.unable": "{count} things could not be checked",
  "results.first.fica":
    "Separate from this, and still open: {amount} of Social Security and Medicare tax you may not have had to pay",
  "results.first.fica_open": "Separate from this: Social Security and Medicare tax you may not have had to pay",
  "results.first.also_first": "On the return as you first sent it:",
  "results.now.title": "Where it stands now",
  "results.now.settled": "By what is entered here, the income tax is settled.",
  "results.now.unknown": "Not known yet. It depends on what happened after you sent the return.",
  "results.now.owed": "By these figures, {amount} is still to be paid to the IRS.",
  "results.now.back": "By these figures, {amount} would come back to you.",
  "results.now.too_late": "By these figures, you paid {amount} too much.",
  "results.now.interest": "Interest is running on it.",
  "results.now.interest_unsure": "Interest may already be running on it.",
  "results.now.interest_from": "Interest runs on what is still unpaid after {date}.",
  "results.now.nothing": "By these figures, nothing is left to pay or to refund.",
  "results.now.paid_in_full":
    "Paid in full: the {paid} you paid covered {tax} of tax and the earlier refund of {refund}, which had to go back.",
  "results.now.bill_not_owed":
    "By these figures, you do not owe the {bill} that the IRS asks for. But it asks until you answer: call the number on the letter, or answer it by the day it names.",
  "results.now.waiting": "No new figures are shown here until you have answered that.",
  "results.now.both": "Without the treaty: {without}. With the treaty, if you qualify: {with}.",
  "results.now.part.owed": "{amount} still to pay",
  "results.now.part.back": "{amount} would come back to you",
  "results.now.part.even": "nothing left to pay or to refund",
  "results.now.interest_unpaid": "That is still unpaid, and interest is running.",
  "results.now.interest_unpaid_unsure": "That is still unpaid, and interest may already be running.",
  "results.now.may_change": "The questions still open can change this.",
  "results.now.amended":
    "The IRS says that an amended return can take up to 16 weeks. You can follow it at irs.gov/wmar.",
  "results.next.title": "What you can do now",
  "results.next.fill": "Fill in from your copy: {lines}.",
  "results.next.confirm": "Compare with your copy and confirm: {lines}.",
  "results.next.add_forms": "Add {forms} if it was part of your return.",
  "results.next.interest": "Answer one question about the interest: did your return have that of every bank and every US form? The answer tells whether line 2b differs only by the exchange rate, or needs a change.",
  "results.next.answer_irs":
    "Answer the letter from the IRS by the day it names, or call the number on it. It asks for {bill}, and by these figures you do not owe that.",
  "results.next.treaty_used":
    "Say whether you meet the conditions of the treaty that your return uses. If you are not sure, ask your school’s international office or a tax professional.",
  "results.next.scholarship_resident":
    "Compare line 8r of Schedule 1 with your copy. The part of your scholarship that paid for living costs belongs there. It was {amount} more than your tuition.",
  "results.next.pay_treaty":
    "Then pay what is still open: {without} without the treaty, {with} with it, for example at irs.gov/payments. Paying soon keeps the interest low.",
  "results.next.pay_without_treaty":
    "If you do not claim the treaty, pay the {amount} that is still open, for example at irs.gov/payments. Paying soon keeps the interest low.",
  "results.next.pay_back": "Pay back the {amount}, for example at irs.gov/payments.",
  "results.next.ask_back": "Ask {employer} to pay back the {amount} withheld (Social Security and Medicare tax).",
  "results.next.ask_why": "Ask {employer} why no Social Security and Medicare tax was withheld.",
  "results.next.draft": "Go to the draft",
  "results.next.fica": "See this part",
  "results.next.compare": "See the differences",
  "results.next.wait_amended":
    "Wait for your refund of {amount}. If it comes from an amended return, it can take up to 16 weeks. You can follow it at irs.gov/wmar.",
  "results.next.pay_by":
    "Pay the {amount} by {date}, including that day, for example at irs.gov/payments. The IRS adds interest to what is paid later.",
  "results.next.pay_soon":
    "Pay the {amount} that is still open, for example at irs.gov/payments. Interest may already be running, so paying sooner can cost less.",
  "results.detail.title": "Details",
  "results.detail.none": "Nothing to compare yet",
  "results.detail.lines_one": "1 line differs",
  "results.detail.lines": "{count} lines differ. Differences start on {roots} of them, the others follow.",
  "results.detail.lines_none": "No line differs",
  "results.detail.apart_one": "1 amount differs",
  "results.detail.apart": "{count} amounts differ",
  "results.detail.same": "Amounts compared and equal: {count}",
  "results.detail.sums": "Sums that do not add up: {count}",
  "results.detail.notes": "Notes: {count}",
  "results.detail.goes_with": "Goes with the return: {forms}. Was it all in what you sent?",
  "results.detail.form_same": "{filed}, as expected by your answers",
  "results.detail.form_other": "{filed}, and by your answers {expected} would be expected",
  "results.detail.form_look": "There is something to look at",
  "results.detail.form_open": "Not settled yet",
  "results.detail.fica_due": "None was withheld, although by your entries it was due",
  "results.detail.fica_student": "None was withheld. For someone who studies at the school they work for, that is normal.",
  "results.detail.on_time": "Sent on {filed_on}, in time. The last day was {date}.",
  "results.line": "{name} ({line})",
  "results.line.number": "line {line}",

  // The amendment draft
  "amendment.none": "TaxFill cannot make this draft",
  "amendment.failed": "The draft could not be made",
  "amendment.columns": "Form 1040-X, lines 1 to 15",
  "amendment.lines": "Form 1040-X, lines 16 to 23: what was paid, and what is left",
  "amendment.comparison": "The filed figures beside the new ones",
  "amendment.no_line": "No such line",
  "amendment.nr.corrected": "New amount",
  "amendment.nr.change": "Change",
  "amendment.settlement.title": "How the money works out",
  "amendment.new_form": "All amounts on the new {form}",
  "amendment.explanation": "Draft text for “Explanation of Changes”",
  "amendment.explanation_help": "It is in English because the form is. Read it and put it into your own words.",
  "amendment.explanation_help.explained": "TaxFill writes this in Part II of Form 1040-X. It is in English because the form is. Read it, and on the page with the forms change what does not fit.",
  "amendment.status": "The filing status changes too, from “{filed}” to “{expected}”.",
  "amendment.open.title": "{count} lines are not settled yet",
  "amendment.open.title_one": "One line is not settled yet",
  "amendment.open.ask": "Are they all blank on your return? {lines}.",
  "amendment.open.ask_one": "Is it blank on your return? {lines}.",
  "amendment.open.need":
    "The draft needs these lines: {lines}. They cannot all be blank, because the return would not add up then.",
  "amendment.open.look": "The draft needs you to compare these lines with your copy: {lines}.",
  "amendment.open.blank": "All blank",
  "amendment.open.blank_one": "It is blank",
  "amendment.open.fill": "No, fill them in",
  "amendment.open.go": "Go to these lines",
  "amendment.open.failed": "The lines could not be saved",
  "amendment.still_open.first_year_choice_not_recorded":
    "One question is still open: did your return make the First-Year Choice? If it did, this draft does not apply.",
  "amendment.still_open.first_year_choice_day_unknown":
    "One date is still missing, and it decides whether the First-Year Choice counts. If it does not, this draft does not apply.",
  "amendment.still_open.treaty_not_claimed":
    "One question is still open: whether you claim the tax treaty. This draft does not use it, and a claim would change the amounts.",
  "amendment.steps": "If you decide to amend, in this order",
  "amendment.step.check": "Check the new figures against your papers and your copy of the return.",
  "amendment.step.fill": "Open the forms: TaxFill fills in Form 1040-X with these amounts. Explain the change in your own words, look at every place, print it, and sign it.",
  "amendment.step.fill_new": "Open the forms: TaxFill fills in page 1 of Form 1040-X, without amounts, and a whole new {form} with the amounts below. Explain the change in your own words, look at every place, print it, and sign it.",
  "amendment.step.fill.explained": "Open the forms: TaxFill fills in Form 1040-X with these amounts and writes the reason in Part II. Read it and change what does not fit, look at every place, print it, and sign it.",
  "amendment.step.fill_new.explained": "Open the forms: TaxFill fills in page 1 of Form 1040-X, without amounts, and a whole new {form} with the amounts below. It also writes the reason in Part II. Read it and change what does not fit, look at every place, print it, and sign it.",
  "amendment.to_forms": "Next: the forms for amending",
  "amendment.step.both_sign": "On a joint return, both of you sign.",
  "amendment.step.attach":
    "Attach a completed {form} with the new figures, every form or schedule that is new or changes, and the papers behind the change.",
  "amendment.step.these": "By these figures, that is: {forms}.",
  "amendment.paper": "a copy of Form {kind}",
  "amendment.step.pay":
    "Pay the {amount} with it, or before at irs.gov/payments. The IRS works out the interest and tells you the amount.",
  "amendment.step.wait": "Then wait: the IRS says it can take up to 16 weeks. You can follow it at irs.gov/wmar.",
  "amendment.step.state":
    "Look at your state return too. If the federal figures change, it often has to be changed as well.",
  "amendment.step.state_named":
    "Look at your state return too ({states}). If the federal figures change, it often has to be changed as well.",
  "amendment.step.attach_new": "Attach every form or schedule that belongs to it, and the papers behind the change.",
  "amendment.step.pay_by":
    "Pay the {amount} by {date}, including that day, for example at irs.gov/payments. The IRS adds interest to what is paid later.",
  "amendment.nothing": "By these figures, there is nothing to amend",
  "amendment.attached": "The amounts on {form}",
  "amendment.owed.ahead": "{amount} would have to be paid",
  "head.unpaid": "Tax of {amount} is still unpaid. Interest is running.",
  "head.unpaid_unsure": "Tax of {amount} is still unpaid. Interest may already be running.",
  "head.unpaid_ahead": "Tax of {amount} is still to be paid.",
  "head.no_return": "Your return is not entered yet, so there is nothing to compare.",
  "head.left": "You seem to have left the US on {last_day}. TaxFill does not work out a year like this.",
  "head.outside": "TaxFill cannot work out this return.",
  "head.questions": "There are no new figures yet. Still open: {questions}.",
  // Why a question matters, where the words under "Why do we ask?" say more or less than fits here
  "head.why.visa_periods": "It decides whether you were a tax resident, and so which form fits.",
  "head.why.presence": "It decides whether you were a tax resident, and so which form fits.",
  "head.why.blind": "It sets the size of the standard deduction.",
  "head.why.foreign_trust": "If there was one, other forms are due, and TaxFill cannot work out the return.",
  "head.missing": "There are no new figures yet. {reason}",
  "head.lines_open":
    "Nothing differs so far. Some lines of your return still wait for your look, and a difference could be there.",
  "head.parts_open": "Nothing differs so far, but a part of the return could not be compared.",
  "head.joint_statement_unknown":
    "Did this joint return, or one of an earlier year, have the statement signed by both of you? Without that answer there are no new figures, because it decides which form fits.",
  "head.joint_choice_not_covered":
    "You both chose to be treated as tax residents. Something about your tax residency is still open, so there are no new figures yet.",
  "head.other_form": "You sent {filed}. By your answers, {expected} would be expected.",
  "head.joint_return_of_two_nonresidents":
    "You filed jointly. By your answers, a joint return was generally not open to the two of you.",
  "head.joint_return_without_statement":
    "Your joint return needed a statement signed by both of you, and you said there was none.",
  "head.first_year_choice_not_recorded":
    "Form 1040 fits only if this return made the First-Year Choice. That is still open.",
  "head.first_year_choice_day_unknown":
    "The lines compared agree. Whether the First-Year Choice counts depends on a date that is still missing.",
  "head.first_year_choice_day_needed":
    "Whether the First-Year Choice counts depends on a date that is still missing. Without it there is nothing to compare your return with.",
  "head.married_filed_single": "Your return says “Single”. By your answers, you were married on December 31.",
  "head.filing_status_differs":
    "Your return uses the filing status “{filed}”. By your answers it would be “{expected}”.",
  "head.amounts": "{line}: {was} on your return, {now} worked out again.",
  "head.documents_differ": "{line}: {was} on your return, {now} on your documents.",
  "head.one_document_left_out": "Your return seems to leave out one paper: {documents}.",
  "head.one_document_twice": "Your return seems to count one paper twice: {documents}.",
  "head.other_box_used":
    "{line}: your return seems to use box {boxes} of your paper. It shows {was}, and {now} is expected.",
  "head.no_document_entered": "{line}: your return has {was}, and no paper for it is entered here.",
  "head.not_in_facts": "{line}: your return has {was}, and nothing entered here explains it.",
  "head.foreign_pay_left_out": "{line}: pay of {amount} for work abroad is not on your return.",
  "head.answers_differ": "{line}: {was} on your return, {now} by your answers.",
  "head.rounding": "{line}: {was} and {now}, a difference from rounding.",
  "head.not_taxed_here": "Your return taxes income that a nonresident pays no US tax on, by your answers: {documents}.",
  "head.belongs_on_form":
    "The income on your {documents} belongs on another line of this return: {form}, line {lines}.",
  "head.person_not_counted":
    "Your return counts more children or dependents than your answers do. {line}: {was} on your return, {now} by your answers.",
  "head.state_tax_limit":
    "Your return has {was} for state and local tax. By the limit for this deduction, it is {now}.",
  "head.state_tax_limit_old":
    "Your return uses an old limit for state and local tax: {old}. For this return the limit is {limit}.",
  "head.state_tax_limit_reduced":
    "A high income lowers the limit for state and local tax. It is {now} here, and your return has {was}.",
  "head.no_standard_deduction_split_year":
    "Your return takes the standard deduction. In a year split into a nonresident and a resident part, there is none.",
  "head.no_standard_deduction_nonresident":
    "Your return deducts {was}. A nonresident generally has no standard deduction.",
  "head.arithmetic": "{line}: your return has {was}, but its own lines give {expected}.",
  "head.not_carried": "{line}: your return has {was}, but {form} shows {expected}.",
  "head.left_out": "Your return seems to leave this out: {what}, {amount}.",
  "head.schedule_not_given":
    "{line}: {was} on your return, {now} worked out again. {form}, where it comes from, is not entered.",
  "head.lines_not_given": "{line}: {was} on your return, {now} worked out again. Lines behind it are not entered yet.",
  "head.tax_from_rate_schedule":
    "The tax on your return ({was}) does not come from the IRS Tax Table. The table gives {expected}.",
  "head.tax_lookup_differs": "For the taxable income on your return, the tax is {expected}. The return has {was}.",
  "head.age_or_blindness":
    "The standard deduction seems to count age 65 or blindness differently: {was} on your return, {expected} by your answers.",
  "head.itemized_on_return": "Your return itemizes deductions of {was}. The figures here use {now}.",
  "head.itemized_over_state_tax_limit":
    "Your return itemizes {was}. By the limit of {limit} for state and local tax, that comes to {itemized}, and the standard deduction is larger: {now}.",
  "head.standard_deduction_larger": "Your return itemizes {itemized}. The standard deduction is larger: {expected}.",
  "head.itemized_deduction_larger":
    "Your return takes the standard deduction of {standard}. Itemized deductions come to more: {expected}.",
  "head.standard_deduction_differs":
    "The standard deduction on your return is {was}. For this filing status it is {expected}.",
  "head.credit_not_claimed": "Your return does not take a credit that may be open to you: {line}, {now}.",
  "head.preferential_rates_not_used":
    "Your return seems to tax some income at the rates for pay. Lower rates apply: {kinds}.",
  "head.senior_deduction_not_used":
    "Your return seems to leave out the extra deduction for people aged 65 or older: {amount}.",
  "head.net_investment_income_tax_missing":
    "Your return seems to leave out the extra tax on investment income: {amount}.",
  "head.child_credit_differs":
    "Credit for children and other dependents: {on_return} on your return, {expected} by your answers.",
  "head.child_credit_used": "Your return seems to use {used} for a child. For {year} it is {child_amount}.",
  "head.additional_child_credit_differs":
    "Additional child tax credit: {on_return} on your return, {expected} by your answers.",
  "head.education_credit_not_open":
    "Your return takes an education credit of {amount}. As a nonresident for all or part of the year, you cannot take it.",
  "head.treaty_amount_not_claimed":
    "Your return leaves {amount} untaxed because of a tax treaty. Do you meet the conditions? That is not answered here yet.",
  "head.treaty_amount_not_covered":
    "Your return leaves {amount} untaxed because of a tax treaty. TaxFill does not work out this claim.",
  "head.treaty_exemption_not_on_return":
    "By your answers, a treaty leaves {amount} untaxed. Your return does not use it.",
  "head.share_cost_as_printed":
    "Your return uses the broker’s cost of {printed} for shares from your employer. With the part that was taxed as pay, the cost is {cost}: {documents}.",
  "head.share_cost_as_printed_added":
    "Your return uses the broker’s cost of {printed} for shares from your employer. With the part that was taxed as pay and a loss of {added} from another sale (wash sale), the cost is {cost}: {documents}.",
  "head.wash_sale_not_on_return":
    "Of the losses on shares, {amount} does not count now because of wash sales. Your return seems to have {printed} of it: {documents}.",
  "head.other_interest_left_out": "Your return leaves out {amount} of interest from a US form: {documents}.",
  "head.same_number_in_dollars": "Your return has the same number in dollars ({amount}) as the interest entered here in {currency}: {documents}. Was the interest typed here in dollars, or was it not converted on the return? If it was typed here in dollars, change the entry first.",
  "head.half_of_joint_account": "Your return has half of the interest from an account in both names: {documents}. TaxFill counts all of it, which adds {amount}. Half can be enough, because local law decides whose interest it is. Please ask a tax professional before you change it.",
  "head.foreign_interest_left_out": "Your return leaves out {amount} of interest from a bank abroad: {documents}.",
  "head.interest_open": "Interest on line 2b: {was} on your return, {now} worked out again. That can come from another exchange rate alone, or from interest that is missing or was copied wrongly. One more answer is needed to tell.",
  "head.interest_left_out": "Your return leaves out {amount} of interest: {abroad} from abroad, and {us} that is on US forms.",
  "head.share_pay_not_on_return": "Your return leaves out {amount} of pay in shares that is on no W-2: {documents}.",
  "head.treaty_amount_differs":
    "The amount untaxed because of the treaty is {expected} by your answers. Your return has another.",
  "head.state_tax_on_exempt_wages":
    "Your return deducts state tax of {state_tax}. TaxFill counts {expected} of it, the part for the pay that is taxed. How to divide it is not settled.",
  "head.not_state_tax": "Your return deducts {amount} as state income tax. It was for something else: {kinds}.",
  "head.wa_cares_deducted":
    "Your return deducts {amount} for WA Cares. TaxFill does not, because the IRS publications do not say whether it counts as state tax.",
  "head.new_york_insurance_deducted":
    "Your return deducts {amount} for New York’s disability or family leave insurance. TaxFill does not, because the W-2 does not say whether the insurer is the state’s own.",
  "head.treaty_rate_not_claimed":
    "Your return uses the treaty rate of {percent}% for {kind}. You have not said here yet whether you claim it, so these figures use {usual}%.",
  "head.treaty_rate_not_claimed_some":
    "Your return uses a lower tax rate from a treaty. You have not said here yet whether you claim it, so these figures use {usual}%.",
  "head.treaty_rate_not_claimed_answered":
    "Your return uses a lower tax rate from a treaty. By your answer here, you do not claim it, so these figures use {usual}%.",
  "head.treaty_rate_not_covered":
    "Your return uses a lower tax rate from a treaty. TaxFill has no rate on file for this claim, so its figures use {usual}%.",
  "head.treaty_standard_deduction_not_claimed":
    "Your return uses the standard deduction from the tax treaty with India. Do you meet the conditions? That is not answered here yet.",
  "head.treaty_standard_deduction_not_claimed_answered":
    "Your return uses the standard deduction from the tax treaty with India. By your answer here, you do not claim it.",
  "head.treaty_standard_deduction_not_used":
    "By your answers, the tax treaty with India lets you use the standard deduction of {expected}. Your return deducts {itemized}.",
  "head.not_deducted": "Your return does not deduct this: {what}.",
  "head.not_deducted.item": "{what} of {amount}",
  "head.deduction.medical": "medical costs",
  "head.deduction.taxes": "state and local taxes",
  "head.deduction.state_tax": "state and local income tax",
  "head.deduction.interest": "interest",
  "head.deduction.gifts": "gifts",
  "head.deduction.disaster": "losses from a disaster",
  "head.deduction.other": "other itemized deductions",
  "head.check": "{check}: {was} on your return, {now} on your documents.",
  "head.kind.qualified_dividends": "qualified dividends",
  "head.kind.long_term_gain": "gains on what you held for more than a year",
  "head.kind.voluntary_plan": "a voluntary or private insurance plan",
  "head.kind.flat_local_tax": "a flat local tax for having a job there",
  "head.kind.dividends": "dividends",
  "head.kind.interest": "interest",
  "head.kind.royalties": "royalties",
  "head.kind.capital_gains": "gains from sales",
  "head.changed_differs": "Your return was changed, and its new totals are still not the ones worked out here.",
  "head.treaty_amount_not_claimed_answered":
    "Your return leaves {amount} untaxed because of a tax treaty. By your answer here, you do not claim the treaty.",
  "head.left_out_answer":
    "Your return seems to leave out {amount}: {line}. It comes from your answer to “{questions}”.",
  "results.form.brief.joint_choice_closed":
    "A joint return by the two of you takes a choice (section 6013), and by your answers TaxFill cannot count on it.",
  "results.form.brief.joint_choice_not_settled":
    "A joint return by the two of you takes a First-Year Choice made in time. This return did not make it in time, so generally it does not count.",
  "results.form.by_choice":
    "The new figures treat both of you as tax residents for the whole year, by the choice under section 6013({by_choice}).",
  "head.joint_choice_closed": "You filed jointly. By your answers, TaxFill cannot count on the choice that such a joint return takes.",
  "head.joint_choice_not_settled":
    "You filed jointly. The First-Year Choice that such a joint return takes was not made in time, so generally it does not count.",
} as const;
