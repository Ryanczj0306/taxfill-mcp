// The joint return of a couple of whom one was no resident all year (section 6013): what it means, whether it is open, and the
// figures with it and without it. No text here says that one way is better.
export const jointChoice = {
  "joint.title": "A joint return by choice",
  "joint.open":
    "You can choose to file one joint return for {year}, although at least one of you was not a US tax resident for the whole year. It is a choice under section 6013 of the tax law, and only the two of you can make it.",
  "joint.statement_open":
    "You sent a joint return for {year}, although at least one of you was not a US tax resident for the whole year. First TaxFill needs to know whether the statement that both of you sign went with it. If it did, you have already made this choice.",
  "joint.way.g": "At the end of {year}, one of you counts as a US citizen or tax resident, and the other does not (section 6013(g)).",
  "joint.way.h":
    "At the end of {year}, both of you count as US citizens or tax residents, but on January 1 at least one of you did not (section 6013(h)).",
  "joint.ways": "There is more than one way to it:",
  "joint.first.taxpayer": "You first make the First-Year Choice.",
  "joint.first.spouse": "Your spouse first makes the First-Year Choice.",
  "joint.first.both": "Each of you first makes the First-Year Choice.",
  "joint.wait.day":
    "A return with the First-Year Choice can be sent on {day} at the earliest, if the stay in the US goes on without a break until then.",
  "joint.wait.open":
    "A return with the First-Year Choice can be sent only after the day test for {next} is met. That day is not known yet.",
  "joint.wait.extension":
    "Until then, Form 4868 keeps the time if it is sent by the due date. Pay the tax that it shows with it: with more time, the First-Year Choice can depend on that payment.",
  "joint.wait.not_before":
    "Do not send Form 1040-NR first if you want this way: a First-Year Choice that is not made with a return sent in time generally does not count.",
  "joint.means": "What it means",
  "joint.means.income": "The income of both of you counts, from all countries and for the whole year, also from before a move to the US.",
  "joint.means.liable": "Both of you answer for all of the tax on the return, also for the part that comes from the other.",
  "joint.means.treaty": "Neither of you can claim under a tax treaty to be a resident of another country.",
  "joint.means.g":
    "The choice under section 6013(g) goes on in later years until it ends. Once it has ended, neither of you can make it again.",
  "joint.means.h":
    "The choice under section 6013(h) is for {year} alone. Each of you can make it only once in a lifetime, by the rules of the IRS also with another spouse.",
  "joint.means.statement": "Both of you sign a statement that goes with the return.",
  "joint.means.final": "After the due date, a joint return generally cannot be changed into separate returns.",
  "joint.means.payroll": "It does not change Social Security and Medicare tax.",
  "joint.in_force.title": "Your earlier choice still holds",
  "joint.in_force":
    "By your answers, you chose in an earlier year to have both of you treated as tax residents (section 6013(g)). That holds for all of {year} too, whether you file together or each alone.",
  "joint.in_force.ends":
    "It goes on until one of you revokes it in time, or until it ends by a death, a legal separation or a decision of the IRS. After that, neither of you can make it again.",
  "joint.not_open.title": "Why there is no joint return by choice here",
  "joint.not_open":
    "A couple of whom at least one was not a tax resident for the whole year can file together only by a choice of both (section 6013).",
  "joint.not_settled.title": "Whether you can file together is still open",
  "joint.not_settled":
    "If at least one of you was not a tax resident for the whole year, a joint return takes a choice of both (section 6013). Whether that choice is open depends on answers that are still missing.",
  "joint.not_settled.earlier":
    "An earlier joint return had the choice to treat both of you as tax residents (section 6013). First TaxFill needs to know whether that choice still holds.",
  "joint.reason.nobody_a_resident":
    "At the end of {year}, neither of you was a US citizen or tax resident. For this choice, at least one of you has to be.",
  "joint.reason.spouse_died":
    "Your spouse has died. A choice can still be possible, but TaxFill does not work it out. A tax professional can help.",
  "joint.reason.choice_ended":
    "One of you made this choice before, and it has ended. By the rules of the IRS it cannot be made again, also not with another spouse.",
  "joint.reason.choice_used":
    "This choice can be made only once in a lifetime, and one of you has made it before. By the rules of the IRS that holds with another spouse too.",
  "joint.reason.choice_rests":
    "Your earlier choice is suspended for {year}, because neither of you was a US citizen or tax resident. It holds again in a later year in which one of you is, unless it has ended by then.",
  "joint.reason.first_year_choice_closed":
    "It would take a First-Year Choice for {year}. That is only for someone who was not a tax resident the year before, and by your answers that does not fit.",
  "joint.reason.first_year_choice_not_made":
    "It takes a First-Year Choice, and the return you sent did not make it. Generally it then does not count, and the person stays a nonresident for the whole year. An exception needs clear and convincing evidence of steps that were taken in time. Ask a tax professional.",
  "joint.reason.sent_before_the_day":
    "It takes a First-Year Choice, and the return was sent before the day test for {next} was met. Generally it then does not count, and the person stays a nonresident for the whole year. An exception needs clear and convincing evidence of steps that were taken in time. Ask a tax professional.",
  "joint.reason.too_late_after_separate":
    "You already sent a separate return for {year}. A joint return in its place is possible only within three years from the day the separate return was due, without the time that Form 4868 adds. That time is generally over. After a disaster the IRS can give people in the area more time. If that can be you, ask a tax professional.",
  "joint.family_alone.taxpayer":
    "One point about you is not settled. Your days on a family visa are left out of the day test. The rules leave them out for the family of a student or visitor on a visa of that kind, and by your answers your spouse was not one on all of those days. If they count, your tax residency can be different, and so can this choice. Ask a tax professional.",
  "joint.family_alone.spouse":
    "One point about your spouse is not settled. The days on a family visa are left out of the day test. The rules leave them out for the family of a student or visitor on a visa of that kind, and by your answers you were not one on all of those days. If they count, your spouse’s tax residency can be different, and so can this choice. Ask a tax professional.",
  "joint.answers": "Your answers",
  "joint.answers.taxpayer": "You",
  "joint.answers.spouse": "Your spouse",
  "joint.answers.none": "Not answered yet",
  "joint.undecided":
    "Nothing is chosen, and everything stays as it is. For the joint return by choice, a yes from both of you is still missing.",
  "joint.declined": "At least one of you does not choose it, so there is no joint return by choice.",
  "joint.chosen": "You both choose it.",
  "joint.made":
    "The two of you made this choice with the return that you sent: by your answers, the statement that both signed went with it.",
  "joint.answer": "Go to the question",
  "joint.change": "Look at the answers again",
  "joint.figures": "See the figures with it and without it",
  "joint.compare": "The figures beside each other",
  "joint.compare.body":
    "The same answers and documents, worked out each way. Where two returns are needed, the amounts are those of both together. The figures are only one side of it: read above what the choice means.",
  "joint.way.joint_by_choice": "Joint return by choice",
  "joint.way.separate_by_choice": "Each alone, choice still in force",
  "joint.way.without_choice": "Without the choice",
  "joint.way.without_choice.in_force": "If you ended the choice for {year}",
  "joint.row": "Amount",
  "joint.row.income": "Total income",
  "joint.row.adjusted": "Adjusted gross income (AGI)",
  "joint.row.deductions": "Total deductions",
  "joint.row.taxable": "Taxable income",
  "joint.row.total_tax": "Total tax",
  "joint.row.payments": "Total payments",
  "joint.row.back": "Result",
  "joint.row.still": "After the refund you got and what you paid",
  "joint.refund": "{amount} back",
  "joint.owed": "{amount} to pay",
  "joint.even": "Nothing left to pay",
  "joint.no_figure": "No figure yet",
  "joint.returns": "Who files what",
  "joint.returns.both": "Both of you together: {form}, “{status}”",
  "joint.returns.taxpayer": "You: {form}, “{status}”",
  "joint.returns.spouse": "Your spouse: {form}, “{status}”",
  "joint.returns.no_income": "Your spouse: no return is worked out, because nothing here is taxed on one",
  "joint.missing": "Why there is no figure for “{way}”",
  "joint.extension.title": "More time with Form 4868",
  "joint.extension":
    "The tax on Form 4868 is the one without the First-Year Choice: {tax}. Total payments you expect to report: {paid}. To pay with Form 4868 by the due date: {to_pay}.",
  "joint.notes": "What the figures rest on",
  "joint.load_failed": "The comparison could not be loaded",
} as const;
