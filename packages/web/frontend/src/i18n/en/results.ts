// The results page of the checkup and the amendment draft page: what stands between the engine's codes.
export const results = {
  "results.go": "Go to “{place}”",
  "results.go.lines": "The lines of the return you filed",
  "results.more": "{list}, and {count} more",
  "results.paper": "{kind} from {payer}",
  "results.box": "{document}, box {box}",
  "results.load_failed": "The results could not be loaded",

  // The three answers at the top, and the separate money
  "results.answer.form": "Does the form fit your answers?",
  "results.answer.difference": "Is there a difference, and which way?",
  "results.answer.open": "TaxFill cannot say yet. It has no two totals to compare.",
  "results.answer.start_one": "It starts at one line: {lines}.",
  "results.answer.start": "It starts at {count} lines: {lines}.",
  "results.answer.first_sent": "The lines below compare the return as you first sent it.",
  "results.answer.documents": "Your documents also differ here: {checks}.",
  "results.answer.arithmetic": "Some sums on the return do not add up. They are listed below.",
  "results.answer.unable": "What could not be checked?",
  "results.answer.unable_one": "One thing could not be checked:",
  "results.answer.unable_count": "{count} things could not be checked:",
  "results.answer.unable_first": "{count} things could not be checked. The first ones:",
  "results.answer.unable_none": "Nothing is on this list. TaxFill can only name what it knows how to look at.",
  "results.answer.see_unable": "See the whole list",
  "results.answer.fica": "Separate money, not part of the income tax above",
  "results.answer.fica_found":
    "{amount} of Social Security and Medicare tax was held back that you may not have had to pay.",
  "results.answer.fica_found_open":
    "Social Security and Medicare tax was held back that you may not have had to pay. The total is still open.",
  "results.answer.fica_possible":
    "Social Security and Medicare tax may have been held back for a time when it was not due. More figures are needed.",
  "results.answer.fica_see": "See Social Security and Medicare tax",

  // What was typed on another page and waits there
  "results.unsaved": "Something you typed on another page is not saved yet, so it does not count here.",

  "results.checked.count": "{what}: {count} checked",
  "results.form.filed": "You sent",
  "results.form.expected": "To expect by your answers",
  "results.form.other_rules": "The two forms have different rules, so many lines can change.",
  "results.form.brief.joint_statement_unknown":
    "You used {form} as a joint return, and one of you was not a US citizen or tax resident all year. That takes a statement signed by both of you (section 6013). Did your return have it?",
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
  "results.money.penalty": "Penalty included in this",
  "results.money.against_adjusted": "This is compared with the changed figures, not with the return as first filed.",

  "results.lines.none": "No line differs among those that were compared.",
  "results.lines.arithmetic": "By the form’s own instructions, the filed lines give {expected} here.",
  "results.lines.origin": "The amount comes from: {source}.",
  "about.student_loan_interest": "student loan interest",
  "about.excess_social_security":
    "Social Security tax above the yearly limit, held back by several employers together",
  "about.additional_medicare_tax": "the extra Medicare tax on high pay (Additional Medicare Tax)",
  "about.net_investment_income_tax": "the extra tax on investment income (Net investment income tax)",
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
  "results.fica.settled": "Tax was held back without need, and by your entries the employer has paid it back",
  "results.fica.route_done": "What is left to do",
  "results.fica.total": "Total, separate from income tax",

  "results.unable.confirm": "Not confirmed yet, so left out of the comparison: {lines}.",
  "results.unable.unread": "Could not be read from the PDF, so left out of the comparison: {lines}.",
  "results.unable.status_box": "the filing status",

  "results.amend.title": "If you think about changing the return",
  "results.amend.action": "Go to the draft page",

  // The amendment draft
  "amendment.back": "Back to the results",
  "amendment.none": "TaxFill cannot make this draft",
  "amendment.lines_not_given": "These lines of {form} are needed: {lines}. Look them up on your copy. Where one is blank there, say so.",
  "amendment.lines_not_confirmed": "Please compare these lines of {form} with your copy and confirm them: {lines}.",
  "amendment.busy": "Working out the draft…",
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
} as const;
