// The questions a return rests on, `q.<id>.<part>` as in interview.ts. An election or a treaty claim has a hint for
// each choice, equally long and never a recommendation.
export const returnQuestions = {
  // About you
  "q.blind.name": "Blindness",
  "q.blind.prompt": "Were you blind on December 31, {year}?",
  "q.blind.prompt.running": "Will you be blind on December 31, {year}?",
  "q.blind.prompt.spouse": "Was your spouse blind on December 31, {year}?",
  "q.blind.prompt.spouse.running": "Will your spouse be blind on December 31, {year}?",
  "q.blind.prompt.until_death": "Was your spouse blind on the day of death?",
  "q.blind.help":
    "For taxes this also covers very poor sight: 20/200 or less in the better eye with glasses, or a field of view of 20 degrees or less. A doctor’s statement is needed.",
  "q.blind.why":
    "It makes the standard deduction larger. The standard deduction is the part of income that is not taxed.",
  "q.claimed_as_dependent.name": "Whether someone can claim you",
  "q.claimed_as_dependent.prompt": "Can someone else, such as a parent, claim you as a dependent for {year}?",
  "q.claimed_as_dependent.prompt.spouse": "Can someone else claim your spouse as a dependent for {year}?",
  "q.claimed_as_dependent.help":
    "A dependent is someone another person supports. It matters whether they can, even if they did not do it. If you were under 19, or under 24 and a full-time student, a parent who files a US return can usually claim you when your home is with them and your own money paid no more than half of your costs. Time away at school counts as living with them. A scholarship does not count as your own money. Ask them if you are not sure.",
  "q.claimed_as_dependent.help.joint":
    "For a couple on a joint return this is usually no. It can be yes only if you two file just to get withheld tax back and neither of you would owe tax on a separate return, for example two students whom a parent supports.",
  "q.claimed_as_dependent.why":
    "The standard deduction can be smaller for someone who can be claimed, and some credits are not allowed.",
  "q.claimed_on_another_return.name": "Whether someone did claim you",
  "q.claimed_on_another_return.prompt": "Did someone actually list you as a dependent on a {year} return?",
  "q.claimed_on_another_return.prompt.spouse":
    "Did someone actually list your spouse as a dependent on a {year} return?",
  "q.claimed_on_another_return.help": "Ask the person who could have done it.",
  "q.claimed_on_another_return.why":
    "Some rules ask only whether someone could claim you. Others, such as education credits, ask whether someone did.",
  "q.claimant_has_to_file.name": "Whether that person has to file",
  "q.claimant_has_to_file.prompt":
    "Does the person who can claim you have to file a {year} return, or file one for more than getting withheld tax back?",
  "q.claimant_has_to_file.prompt.spouse":
    "Does the person who can claim your spouse have to file a {year} return, or file one for more than getting withheld tax back?",
  "q.claimant_has_to_file.help":
    "Answer no if that person does not have to file, and files nothing or files only to get back tax that was withheld or prepaid.",
  "q.claimant_has_to_file.why": "If the answer is no, you are not treated as a dependent for some credits.",
  "q.ssn_valid_for_work.name": "Social Security number for work",
  "q.ssn_valid_for_work.prompt":
    "Do you have a Social Security number that is valid for work, issued before the due date of the {year} return?",
  "q.ssn_valid_for_work.prompt.spouse":
    "Does your spouse have a Social Security number that is valid for work, issued before the due date of the {year} return?",
  "q.ssn_valid_for_work.prompt.dependent":
    "Does {name} have a Social Security number that is valid for work, issued before the due date of the {year} return?",
  "q.ssn_valid_for_work.help":
    "A card marked “Valid for work only with DHS authorization” counts while the work permission lasts. A card marked “Not valid for employment” does not. If the number is still on its way, answer yes only if it will be issued before the due date in April {next}. An extension moves that date. Do not enter the number itself.",
  "q.ssn_valid_for_work.why": "Several credits and deductions need such a number. An ITIN is not enough for them.",
  "q.has_ssn.name": "Social Security number of a dependent",
  "q.has_ssn.prompt": "Does {name} have a Social Security number?",
  "q.has_ssn.why": "The credit for a child is larger when the child has a number that is valid for work.",
  "q.full_time_student.name": "Full-time student",
  "q.full_time_student.prompt": "Were you a full-time student during some part of at least five months of {year}?",
  "q.full_time_student.prompt.spouse":
    "Was your spouse a full-time student during some part of at least five months of {year}?",
  "q.full_time_student.prompt.dependent":
    "Was {name} a full-time student during some part of at least five months of {year}?",
  "q.full_time_student.help":
    "The school decides what full time means. The months do not have to be in a row. A school that teaches only online, a correspondence school and on-the-job training do not count.",
  "q.full_time_student.why": "Some credits and special tax rules for young people depend on it.",
  "q.main_home_in_us.name": "Main home",
  "q.main_home_in_us.prompt": "Was your main home in the US for more than half of {year}?",
  "q.main_home_in_us.prompt.spouse": "Was your spouse’s main home in the US for more than half of {year}?",
  "q.main_home_in_us.help":
    "Count the 50 states and the District of Columbia. Puerto Rico and other territories do not count here.",
  "q.main_home_in_us.why":
    "Page 1 of the return asks for it, and the earned income credit (EIC), a credit for people who work and earn little, depends on it.",
  "q.citizen_or_work_authorized.name": "Permission to work in the US",
  "q.citizen_or_work_authorized.prompt":
    "On the day you file, will you be a US citizen, a US national, or someone who is allowed to work in the US?",
  "q.citizen_or_work_authorized.prompt.spouse":
    "On the day you file, will your spouse be a US citizen, a US national, or someone who is allowed to work in the US?",
  "q.citizen_or_work_authorized.help":
    "Allowed to work means having a Social Security number that is valid for work, or being able to get one, for example with a green card or a work visa. If the card says “valid for work only with DHS authorization”, it counts for as long as the permission runs, on OPT for example. If you file after the due date, answer for the due date.",
  "q.citizen_or_work_authorized.why": "Page 1 of the return asks this. The answer changes no amount here.",
  "q.citizen_or_qualified_alien.name": "Citizen, green card or protected status",
  "q.citizen_or_qualified_alien.prompt":
    "On the day you file, will you, or your spouse on a joint return, be a US citizen, a US national or a “qualified alien”?",
  "q.citizen_or_qualified_alien.help":
    "Qualified aliens are green card holders, people granted asylum, refugees, people let in on parole for at least a year, Cuban and Haitian entrants, people from Micronesia, the Marshall Islands or Palau who live in the US under the Compact of Free Association, and a few other groups. A visa for work or study, such as H-1B or F-1, is not enough. The instructions for Schedule 3-A have the full list.",
  "q.citizen_or_qualified_alien.why":
    "Some credits come to more than your income tax. The IRS pays the part above the tax only to these people.",
  "q.eic_child_of_another.name": "Counting as someone else’s child",
  "q.eic_child_of_another.prompt":
    "For the earned income credit (EIC), do you count as the child of someone else, such as a parent you live with?",
  "q.eic_child_of_another.help":
    "It is yes if you are younger than that person, lived with them in the US for more than half of {year}, and were under 19, or under 24 and a full-time student. Otherwise it is usually no.",
  "q.eic_child_of_another.why": "Someone who counts as another person’s child cannot take this credit.",
  "q.eic_other_has_to_file.name": "Whether that person files",
  "q.eic_other_has_to_file.prompt": "Does the person whose child you count as have to file a {year} tax return?",
  "q.eic_other_has_to_file.help":
    "Also answer yes if they file for another reason. Answer no if they need not file, and either do not file or file only to get back tax that was withheld or paid in advance.",
  "q.eic_other_has_to_file.why": "If that person need not file, you can still take the credit.",
  "q.eic_disallowed_before.name": "Earned income credit turned down before",
  "q.eic_disallowed_before.prompt": "Has the IRS ever reduced or turned down your earned income credit (EIC)?",
  "q.eic_disallowed_before.help":
    "Answer no if it was only a calculation error on the return, or if you have been allowed the credit again since then.",
  "q.eic_disallowed_before.why": "After that, the credit needs an extra form, Form 8862.",
  "q.credits_disallowed_before.name": "Child or education credits turned down before",
  "q.credits_disallowed_before.prompt":
    "Has the IRS ever reduced or turned down one of your credits for children, other dependents or college?",
  "q.credits_disallowed_before.help":
    "This means the Child tax credit, the Credit for other dependents and the American opportunity credit. Answer no if it was only a calculation error, or if you have been allowed the credit again since then.",
  "q.credits_disallowed_before.why": "After that, these credits need an extra form, Form 8862.",
  "q.filing_status.name": "Filing status",
  "q.filing_status.prompt": "Which filing status should the {year} figures use?",
  "q.filing_status.help":
    "Your family situation on December 31 decides which of these are open to you. When more than one is, the choice is yours.",
  "q.filing_status.why": "It sets the tax rates and the standard deduction.",
  "q.filing_status.option.single": "Single",
  "q.filing_status.option.single.hint": "Not married on December 31",
  "q.filing_status.option.married_filing_jointly": "Married filing jointly",
  "q.filing_status.option.married_filing_jointly.hint":
    "One return for both. Both sign, and both answer for the whole tax.",
  "q.filing_status.option.married_filing_separately": "Married filing separately",
  "q.filing_status.option.married_filing_separately.hint":
    "A return each. Each answers only for their own, and several credits are not allowed.",
  "q.filing_status.option.head_of_household": "Head of household",
  "q.filing_status.option.head_of_household.hint":
    "For someone treated as unmarried who pays more than half the cost of a home for a child or relative",
  "q.filing_status.option.qualifying_surviving_spouse": "Qualifying surviving spouse",
  "q.filing_status.option.qualifying_surviving_spouse.hint":
    "For the two years after a spouse’s death, with a dependent child at home",

  // The couple
  "q.resident_all_year.name": "Your spouse’s tax residency",
  "q.resident_all_year.prompt": "Was your spouse a US citizen or a US tax resident for all of {year}?",
  "q.resident_all_year.prompt.until_death":
    "Was your spouse a US citizen or a US tax resident from the start of {year} until the day of death?",
  "q.resident_all_year.help":
    "A tax resident is someone who files like a citizen: a green-card holder, or someone with enough days in the US. If your spouse came, left or changed status during the year, the answer may be no.",
  "q.resident_all_year.why":
    "A joint return with a spouse who was a nonresident for some of the year takes a choice that both of you make.",
  "q.married_at_year_end.name": "Married on December 31",
  "q.married_at_year_end.prompt": "Were you married on December 31, {year}?",
  "q.married_at_year_end.help":
    "Answer yes if you were married but lived apart, without a divorce or legal separation.",
  "q.married_at_year_end.why":
    "A married person can file as Head of household only in some cases, and other rules then apply.",
  "q.married_at_year_end.prompt.dependent": "Was {name} married on December 31, {year}?",
  "q.married_at_year_end.help.dependent":
    "Also answer yes if {name}’s husband or wife died in {year} and {name} files a joint return for that year.",
  "q.married_at_year_end.why.dependent":
    "A married child who cannot be your dependent does not count for the earned income credit (EIC) or for your filing status.",
  "q.spouse_itemizes.name": "How your spouse deducts",
  "q.spouse_itemizes.prompt": "Does your spouse itemize deductions on a separate {year} return?",
  "q.spouse_itemizes.help":
    "To itemize is to list costs one by one, such as state tax and gifts, in place of the standard deduction. Schedule A with your spouse’s return means yes, also with Form 1040-NR. A spouse who files no US return does not itemize.",
  "q.spouse_itemizes.why": "If a couple does not file jointly and one spouse itemizes, the other cannot take the standard deduction.",
  "q.community_property_state.name": "Community property state",
  "q.community_property_state.prompt": "While married in {year}, did you live in a community property state?",
  "q.community_property_state.help":
    "These are Arizona, California, Idaho, Louisiana, Nevada, New Mexico, Texas, Washington and Wisconsin.",
  "q.community_property_state.why":
    "In these states, each spouse can have to report half of the other’s pay on a separate return.",
  "q.spouse_no_income_not_filing.name": "A spouse without income",
  "q.spouse_no_income_not_filing.prompt": "Did your spouse have no income in {year}, and not file a {year} return?",
  "q.spouse_no_income_not_filing.help":
    "If your spouse was a nonresident all year, count only income from the United States. Pay for work in another country does not count.",
  "q.spouse_no_income_not_filing.why":
    "Your spouse’s age or blindness can then make your own standard deduction larger.",
  "q.separated_from_spouse.name": "Living apart",
  "q.separated_from_spouse.prompt":
    "Did you live apart from your spouse for all of the last six months of {year}, or were you legally separated and apart at the end of the year?",
  "q.separated_from_spouse.why": "Someone who files separately can take some credits only when living apart.",
  "q.apart_last_six_months.name": "The last six months of the year",
  "q.apart_last_six_months.prompt":
    "Was your spouse’s home somewhere else than yours for all of the last six months of {year}?",
  "q.apart_last_six_months.help":
    "Answer no if your spouse was only away for a time, for example for work, school, illness or a trip, and was going to come back.",
  "q.apart_last_six_months.why":
    "A married parent can count as unmarried for some rules when the spouse did not live in the home.",
  "q.paid_home_cost.name": "Cost of the home",
  "q.paid_home_cost.prompt": "Did you pay more than half the cost of keeping up your home in {year}?",
  "q.paid_home_cost.prompt.dependent":
    "Did you pay more than half the cost of {name}’s own main home for all of {year}?",
  "q.paid_home_cost.help":
    "Count rent or mortgage interest, property tax, insurance, repairs, utilities and food eaten at home. Money from public aid counts as paid by others. Clothing, school, medical care and vacations do not count.",
  "q.paid_home_cost.help.dependent":
    "This can also be a home for the elderly. Count rent or mortgage interest, property tax, insurance, repairs, utilities and food eaten there. If {name} died in {year}, count only the time until then.",
  "q.paid_home_cost.why":
    "It decides whether you can use the filing status Head of household or, after the death of a spouse, Qualifying surviving spouse. For somebody who lived apart from their spouse it also decides whether some rules count them as unmarried.",
  "q.spouse_died_on.name": "The day your spouse died",
  "q.spouse_died_on.prompt": "On which day did your spouse die?",
  "q.spouse_died_on.help":
    "In {year} your spouse would have reached an age that matters for this return, usually 65. It counts only if your spouse was still alive on the day before that birthday.",
  "q.spouse_died_on.why": "Some deductions and credits begin at a certain age.",
  "q.joint_return_was_open.name": "The year your spouse died",
  "q.joint_return_was_open.prompt": "Could you have filed a joint return with your spouse for the year of the death?",
  "q.joint_return_was_open.help":
    "It does not matter whether you did. The answer is usually yes if you were both US citizens or tax residents for all of that year up to the death, and you did not marry again in it.",
  "q.joint_return_was_open.why": "The filing status Qualifying surviving spouse needs it.",

  // People who depend on you
  "q.can_be_claimed.name": "Whether the person can be your dependent",
  "q.can_be_claimed.prompt": "Can you be the one who lists {name} as a dependent for {year}?",
  "q.can_be_claimed.help":
    "Rules decide this, not who lists {name} first. Citizenship, income and support do not matter here: where they count, they are asked separately.",
  "q.can_be_claimed.help.own_child":
    "Usually yes, because {name} lived with you for more than half of {year}. It does not decide anything that someone else listed {name}. Answer no only if you signed Form 8332 for the other parent, if the other parent comes first, or if you leave {name} to a relative in your home. The other parent comes first only when both of you list {name}, and {name} lived longer with them, or the same time and their income (AGI) is higher.",
  "q.can_be_claimed.help.other_child":
    "A parent comes first if {name} lived with that parent for more than half of {year} and the parent lists {name}. If no such parent lists {name}, you can, when your income (AGI) is higher than that parent’s. It also has to be higher than that of any other relative with whom {name} lived for so long. Answer no if one parent let the other parent list {name} with Form 8332. If there is nobody else like that, answer yes.",
  "q.can_be_claimed.help.elsewhere":
    "Answer yes if the parent with whom {name} lived signed Form 8332 for you. Also answer yes if {name} lived for most of the year with nobody who files a US return, and you paid for more than half of {name}’s support. Otherwise answer no.",
  "q.can_be_claimed.help.no_parent_elsewhere":
    "Usually no. Answer no if {name} lived for more than half of {year} with a parent, a grandparent, a brother or sister, or an aunt or uncle who files a return, and not only to get withheld tax back: {name} then counts as that person’s child. Form 8332 does not change this, because it counts only for a parent, not for a stepparent or a foster parent. Answer yes if there is no such person. It does not decide anything that someone else listed {name}.",
  "q.can_be_claimed.help.relative":
    "Usually yes. Answer no if {name} counts as the child of someone else who files a return, and not only to get withheld tax back. That is someone under 19, a full-time student under 24, or a disabled person, who lives with a parent, a grandparent, a brother or sister, or an aunt or uncle. Also answer no if {name} files a joint return with a spouse. It does not decide anything that someone else listed {name}.",
  "q.can_be_claimed.why": "Only one return can list the same person.",
  "q.can_be_claimed.prompt.own_child_unlisted": "Can you be the one for whom {name} counts as a child for {year}?",
  "q.can_be_claimed.prompt.other_child_unlisted": "Can you be the one for whom {name} counts as a child for {year}?",
  "q.can_be_claimed.help.own_child_unlisted":
    "Nobody can list {name} as a dependent, but {name} can still count for the earned income credit (EIC) and, in some cases, for your filing status. Usually yes, because {name} lived with you for more than half of {year}. It does not decide anything that someone else already counted {name}. Answer no only if the other parent comes first, or if you leave {name} to a relative in your home. The other parent comes first only when both of you count {name}, and {name} lived longer with them, or the same time and their income (AGI) is higher.",
  "q.can_be_claimed.help.other_child_unlisted":
    "Nobody can list {name} as a dependent, but {name} can still count for the earned income credit (EIC) and, in some cases, for your filing status. A parent comes first if {name} lived with that parent for more than half of {year} and the parent counts {name}. If no such parent counts {name}, you can, when your income (AGI) is higher than that parent’s. It also has to be higher than that of any other relative with whom {name} lived for so long. If there is nobody else like that, answer yes.",
  "q.can_be_claimed.why.own_child_unlisted": "The same child can count for only one person, or for one couple with a joint return.",
  "q.can_be_claimed.why.other_child_unlisted": "The same child can count for only one person, or for one couple with a joint return.",
  "q.relation.option.aunt_uncle_or_in_law": "Aunt, uncle, stepparent or in-law",
  "q.relation.option.aunt_uncle_or_in_law.hint": "In-laws are parents, children, brothers and sisters by marriage",
  "q.relation.option.distant_relative": "Cousin or another relative",
  "q.lived_all_year.name": "Living with you all year",
  "q.lived_all_year.prompt": "Did {name} live in your home for all of {year}?",
  "q.lived_all_year.help":
    "Time away at school, in hospital or on vacation counts as time at home. If {name} was born, adopted or died in {year}, or was placed with you in {year} as a foster child or for adoption, count only the time from then or until then. Anybody else who moved in or out during the year did not live there all year.",
  "q.lived_all_year.why":
    "A person who is not a close relative can be a dependent only after living with you for the whole year.",
  "q.lived_all_year.why.own_child":
    "The filing status Qualifying surviving spouse, with the tax rates of a couple, needs a child who lived with you all year.",
  "q.placed_by_agency.name": "How the foster child came to you",
  "q.placed_by_agency.prompt": "Was {name} placed with you by an agency or by a court?",
  "q.placed_by_agency.help":
    "A child whom the parents left in your care on their own does not count as a foster child for taxes.",
  "q.placed_by_agency.why": "Only a foster child who was placed with you counts like your own child.",
  "q.supports_self.name": "Who pays for the child",
  "q.supports_self.prompt": "Did {name} pay for more than half of their own support in {year}?",
  "q.supports_self.help":
    "Support is food, housing, clothing, school, medical care and the like. A scholarship does not count as money the child paid.",
  "q.supports_self.why": "Someone who pays most of their own way cannot be your dependent. They can still count for the earned income credit (EIC).",
  "q.joint_return.name": "A joint return with a spouse",
  "q.joint_return.prompt": "Does {name} file a joint return with a husband or wife for {year}?",
  "q.joint_return.help":
    "Answer no for someone who is not married. Also answer no if the couple files only to get withheld tax back, and neither of them would owe tax on a separate return.",
  "q.joint_return.why": "Someone who files a joint return is usually not a dependent.",
  "q.income_under_limit.name": "Own income under the limit",
  "q.income_under_limit.prompt": "Was {name}’s own income in {year} less than {limit}?",
  "q.income_under_limit.help":
    "Count all income that is not free of tax, such as pay, interest, rent and the taxable part of a pension. Social Security benefits often do not count.",
  "q.income_under_limit.why": "Apart from your own qualifying child, a dependent must have less income than this.",
  "q.paid_most_support.name": "Who pays for the person",
  "q.paid_most_support.prompt": "Did you pay for more than half of {name}’s support in {year}?",
  "q.paid_most_support.help":
    "Support is food, housing, clothing, medical care and the like. What {name} paid counts too, and so does help from others and from the state. If several of you share the support and nobody pays more than half, answer no: that is asked next.",
  "q.paid_most_support.why": "Apart from your own qualifying child, a dependent is someone whom you mostly support.",
  "q.multiple_support.name": "Support shared with others",
  "q.multiple_support.prompt": "Did several of you share {name}’s support in {year}, and do the others agree in writing that you list {name}?",
  "q.multiple_support.help":
    "Answer yes only if all of this is true: together you paid for more than half of the support, nobody paid for more than half alone, and you paid for more than 10%. Everybody else who paid for more than 10% and could list {name} too has to sign that they will not. This goes with the return on Form 2120.",
  "q.multiple_support.why":
    "{name} can then be your dependent, but cannot give you the filing status Head of household.",
  "q.released_to_other_parent.name": "Agreement with the other parent",
  "q.released_to_other_parent.prompt":
    "Do you let the other parent list {name} for {year}, with Form 8332 or a similar signed statement?",
  "q.released_to_other_parent.help":
    "This is for parents who are divorced or separated, or who lived apart for the last six months of the year.",
  "q.released_to_other_parent.why":
    "You then lose the child tax credit, but the child can still count for your filing status and for other credits.",
  "q.released_to_other_parent.prompt.not_a_parent":
    "Did one parent of {name} let the other parent list {name} for {year}, with Form 8332 or a similar signed statement?",
  "q.released_to_other_parent.why.not_a_parent":
    "The child tax credit then goes to the other parent, but {name} can still count for your filing status and for the earned income credit (EIC).",
  "q.who_comes_first.name": "Who comes first for the child",
  "q.who_comes_first.prompt": "Why can someone else list {name} for {year}?",
  "q.who_comes_first.help":
    "You did not sign Form 8332. Then a child who lived with you for more than half of the year can go to someone else only in these two cases.",
  "q.who_comes_first.why": "If neither case fits, {name} still counts for you, even if someone else listed {name}.",
  "q.who_comes_first.prompt.own_child_unlisted": "Why can {name} count for someone else for {year}?",
  "q.who_comes_first.help.own_child_unlisted":
    "A child who lived with you for more than half of the year can count for someone else only in these two cases.",
  "q.who_comes_first.why.own_child_unlisted":
    "If neither case fits, {name} still counts for you, even if someone else already counted {name}.",
  "q.who_comes_first.option.other_parent_first.hint.own_child_unlisted":
    "The other parent counts {name} too. {name} lived longer with them, or the same time and their income (AGI) is higher than yours",
  "q.who_comes_first.option.relative_first.hint.own_child_unlisted":
    "You do not count {name}. The relative lived with {name} for more than half of the year, and their income (AGI) is higher than yours",
  "q.who_comes_first.option.other_parent_first": "The other parent comes first",
  "q.who_comes_first.option.other_parent_first.hint":
    "The other parent lists {name} too. {name} lived longer with them, or the same time and their income (AGI) is higher than yours",
  "q.who_comes_first.option.relative_first": "I leave {name} to a relative",
  "q.who_comes_first.option.relative_first.hint":
    "You do not list {name}. The relative lived with {name} for more than half of the year, and their income (AGI) is higher than yours",
  "q.who_comes_first.option.neither": "Neither of these",
  "q.who_comes_first.prompt.not_a_parent": "Does a parent of {name}, or someone else, come before you for {year}?",
  "q.who_comes_first.help.not_a_parent":
    "Form 8332 gives the other parent only the child tax credit. The filing status Head of household and the earned income credit (EIC) can still be yours. But only one person can use the same child for them, and a stepparent comes after the parents, by birth or adoption.",
  "q.who_comes_first.why.not_a_parent":
    "If neither case fits, {name} can count for you. If one of them does, you get neither the filing status nor the credit through {name}.",
  "q.who_comes_first.option.other_parent_first.not_a_parent": "A parent comes first",
  "q.who_comes_first.option.other_parent_first.hint.not_a_parent":
    "{name} lived with a parent for more than half of the year. That parent uses {name} for Head of household, the EIC or the care credit, or does not but has the same income (AGI) as you or a higher one. It does not matter whether that parent would get any of these",
  "q.who_comes_first.option.relative_first.not_a_parent": "Someone else comes first",
  "q.who_comes_first.option.relative_first.hint.not_a_parent":
    "{name} also lived with another relative for more than half of the year, for example a grandparent, and their income (AGI) is higher than yours",
  "q.relation.name": "Relationship",
  "q.relation.prompt": "How is {name} related to you?",
  "q.relation.why": "Some credits are only for children and close relatives.",
  "q.relation.option.child": "Son or daughter, also adopted",
  "q.relation.option.stepchild": "Stepchild",
  "q.relation.option.foster_child": "Foster child",
  "q.relation.option.foster_child.hint": "Placed with you by an agency or a court",
  "q.relation.option.grandchild": "Grandchild",
  "q.relation.option.sibling": "Brother or sister, also half or step",
  "q.relation.option.niece_or_nephew": "Child of a brother or sister",
  "q.relation.option.parent": "Parent",
  "q.relation.option.grandparent": "Grandparent",
  "q.relation.option.other": "Not related",
  "q.lived_with_you.name": "Living with you",
  "q.lived_with_you.prompt": "Did {name} live with you for more than half of {year}?",
  "q.lived_with_you.help":
    "Time away at school, in hospital or on vacation counts as time at home. For someone who was born, adopted or died in {year}, or was placed with you in {year} as a foster child or for adoption, count only the time from then or until then: more than half of that time is enough.",
  "q.lived_with_you.why": "Most credits for a child need it.",
  "q.lived_with_you_in_us.name": "Living with you in the US",
  "q.lived_with_you_in_us.prompt": "Was the home where {name} lived with you in the US for more than half of {year}?",
  "q.lived_with_you_in_us.help":
    "Count the 50 states and the District of Columbia. For a child who was born, adopted or died in {year}, or was placed with you in {year} as a foster child or for adoption, count only the time from then or until then.",
  "q.lived_with_you_in_us.why": "The earned income credit (EIC) counts only children who lived with you in the US.",
  "q.permanently_disabled.name": "Permanent disability",
  "q.permanently_disabled.prompt": "Was {name} permanently and totally disabled in {year}?",
  "q.permanently_disabled.help":
    "It means being unable to do any substantial work, with a doctor’s view that this has lasted or will last at least a year, or can lead to death.",
  "q.permanently_disabled.why": "Age limits for a child do not apply then.",
  "q.has_itin_or_atin.name": "US tax ID",
  "q.has_itin_or_atin.prompt":
    "Do you have a US tax ID of any kind, or did you apply for one by the due date of the {year} return?",
  "q.has_itin_or_atin.prompt.spouse":
    "Does your spouse have a US tax ID of any kind, or was one applied for by the due date of the {year} return?",
  "q.has_itin_or_atin.prompt.dependent":
    "Does {name} have a US tax ID of any kind, or was one applied for by the due date of the {year} return?",
  "q.has_itin_or_atin.help":
    "A Social Security number counts here even if it is not valid for work. So does an ITIN, the tax ID for people who cannot get a Social Security number, and for a child being adopted an ATIN. Do not enter the number itself.",
  "q.has_itin_or_atin.help.with_form_w7":
    "A Social Security number counts here even if it is not valid for work, and so does an ITIN, the tax ID for people who cannot get a Social Security number. If your spouse has no number, Form W-7 can go in with the joint return. Sent by the due date of the return, including an extension, that counts as applied for in time. Do not enter the number itself.",
  "q.has_itin_or_atin.why": "Without a number, some credits are lost.",
  "q.home_country.name": "Country of your home",
  "q.home_country.prompt": "In which country is your home when you are not in the US for school or work?",
  "q.home_country.help":
    "It is the country where you lived before you came and that you still belong to for taxes, not the one of your passport.",
  "q.home_country.why": "A nonresident can list dependents only as a resident of some countries.",
  "q.home_country.option.canada": "Canada",
  "q.home_country.option.mexico": "Mexico",
  "q.home_country.option.korea": "South Korea",
  "q.home_country.option.india": "India",
  "q.home_country.option.other": "Another country",
  "q.unlisted_child.name": "A child who is not on your list",
  "q.unlisted_child.prompt":
    "Did a child live with you for more than half of {year} who is not on your list of dependents?",
  "q.unlisted_child.help": "For example a child who is claimed by the other parent.",
  "q.unlisted_child.why":
    "Such a child can still matter for your filing status and for the earned income credit (EIC).",

  // What else happened in the year
  "q.other_items.name": "Other income, costs and credits",
  "q.other_items.prompt": "Did any of these happen in {year}?",
  "q.other_items.prompt.joint": "Did any of these happen to you or your spouse in {year}?",
  "q.itemized_amounts.prompt.joint": "How much did you and your spouse together pay for each of these in {year}?",
  "q.estimated_tax_paid.prompt.joint": "How much federal estimated tax did you and your spouse together pay for {year}?",
  "q.overpayment_applied.prompt.joint":
    "How much of last year’s federal refunds did you and your spouse leave with the IRS for {year}?",
  "q.extension_paid.prompt.joint":
    "How much did you and your spouse pay the IRS when either of you asked for more time to file for {year}?",
  "q.other_items.help":
    "Tick only what your documents here do not already show. Leave it out when it is on a form you typed in.",
  "q.other_items.none": "None of these",
  "q.other_items.why":
    "Each of these can change a return. TaxFill works out some of them, and says so plainly when it cannot.",
  "q.loan_in_own_name.name": "Whose student loan it is",
  "q.loan_in_own_name.prompt": "Is the loan on {document} in your own name, so that you have to pay it back?",
  "q.loan_in_own_name.prompt.joint":
    "Is the loan on {document} in your or your spouse’s name, so that one of you has to pay it back?",
  "q.loan_in_own_name.help":
    "Answer yes too if you signed for it together with someone. Answer no if it is only the loan of your child or another person and you help to pay.",
  "q.loan_in_own_name.why": "Only someone who has to pay the loan back can deduct the interest.",
  "q.other_items.option.student_loan_interest.hint":
    "If no Form 1098-E came, enter the interest as one. The loan must be only for study costs at a college, taken out while in a degree program at least half-time, and not come from a relative or an employer.",
  "q.other_items.option.interest_or_dividends.hint": "Small interest from a US bank can also be entered as a Form 1099-INT when no form came. Interest from a bank abroad does not go here: enter it on the documents page as “Foreign bank interest”.",
  "q.other_items.option.self_employment": "Freelance, contract or gig work, or your own business",
  "q.other_items.option.household_work_without_w2": "Pay for work in someone’s home, without a W-2",
  "q.other_items.option.unreported_tips": "Tips you did not report to your employer",
  "q.other_items.option.interest_or_dividends": "Interest or dividends without a form here",
  "q.other_items.option.investment_sales": "Sold stocks, funds or other investments, without a form here",
  "q.other_items.option.digital_assets": "Sold, traded, received or spent crypto or other digital assets",
  "q.other_items.option.rental_or_royalty": "Rent or royalties",
  "q.other_items.option.property_sale": "Sold a home, land or other property, in the US or abroad",
  "q.other_items.option.gift_from_abroad":
    "Gifts or an inheritance of more than $100,000 in all from people outside the US",
  "q.other_items.option.registered_partner":
    "You had a registered domestic partner and lived in California, Nevada or Washington",
  "q.other_items.option.partnership_estate_or_trust":
    "Income from a partnership, S corporation, estate or trust (Schedule K-1)",
  "q.other_items.option.unemployment": "Unemployment benefits",
  "q.other_items.option.state_tax_refund": "A refund of state income tax",
  "q.other_items.option.social_security": "US Social Security benefits",
  "q.other_items.option.retirement_distribution": "Money taken out of a retirement account, IRA, pension or annuity",
  "q.other_items.option.disability_pension": "A disability pension",
  "q.other_items.option.taxable_scholarship": "A scholarship or stipend for living costs such as rent and food",
  "q.other_items.option.taxable_scholarship.hint": "The part for tuition and required books is usually not taxed.",
  "q.other_items.option.gambling_or_prizes": "Gambling winnings, prizes or awards",
  "q.other_items.option.alimony": "Alimony paid or received under an agreement from before 2019",
  "q.other_items.option.cancelled_debt": "A debt that was forgiven",
  "q.other_items.option.foreign_income": "Income from outside the US",
  "q.other_items.option.foreign_income.hint": "For example rent or pay from abroad. Interest from a bank abroad does not go here: enter it on the documents page.",
  "q.other_items.option.inmate_wages": "Pay for work while in prison",
  "q.other_items.option.clergy_or_church_wages": "Pay as clergy or from a church",
  "q.other_items.option.medicaid_waiver_payments": "Medicaid waiver payments for care at home",
  "q.other_items.option.other_income": "Any other income",
  "q.other_items.option.other_income.hint":
    "In 2026 also a gain you put off earlier with a qualified opportunity fund (Form 8997), even without a sale.",
  "q.other_items.option.capital_loss_carryover":
    "A loss from selling investments in an earlier year, carried to {year}",
  "q.other_items.option.overtime_pay": "Overtime pay",
  "q.other_items.option.tip_income": "Tips",
  "q.other_items.option.car_loan_interest": "Interest on a loan for a new car",
  "q.other_items.option.student_loan_interest": "Interest on a student loan",
  "q.other_items.option.educator_expenses": "Classroom costs you paid yourself as a teacher in a K-12 school",
  "q.other_items.option.ira_contribution": "Money put into a traditional IRA (a retirement account you open yourself)",
  "q.other_items.option.roth_ira_contribution": "Money put into a Roth IRA",
  "q.other_items.option.hsa_contribution": "Money you put into a health savings account (HSA) yourself",
  "q.other_items.option.military_or_performer_expenses":
    "Work costs as a reservist, performing artist or fee-basis official, or a military move",
  "q.other_items.option.casualty_or_disaster_loss": "A loss from a disaster",
  "q.other_items.option.education_costs": "Tuition for college, graduate school or courses",
  "q.other_items.option.adoption": "Costs of adopting a child",
  "q.other_items.option.home_energy": "Solar panels, insulation, heat pumps or similar for your home",
  "q.other_items.option.clean_vehicle": "Bought an electric or fuel-cell car, or a charger",
  "q.other_items.option.foreign_tax_paid": "Income tax paid to another country",
  "q.other_items.option.retirement_savings_distribution":
    "Money taken out of a retirement account in {year} or the two years before",
  "q.other_items.option.prior_year_amt_credit": "Alternative minimum tax paid in an earlier year (Form 8801)",
  "q.other_items.option.household_employee": "You paid someone to work in your home, such as a nanny",
  "q.other_items.option.early_retirement_withdrawal": "Money taken out of a retirement account before age 59½",
  "q.other_items.option.first_home_credit_repayment": "Repaying the 2008 first-time homebuyer credit",
  "q.other_items.option.incentive_stock_options": "Exercised incentive stock options (ISO)",
  "q.other_items.option.other_credit_or_tax": "Any other credit or tax",
  "q.itemized_refund_year.name": "The year of the state refund",
  "q.itemized_refund_year.prompt": "Did your federal return for the year of that state tax refund itemize deductions?",
  "q.itemized_refund_year.help":
    "The answer is yes if Schedule A was with that return. That is common on Form 1040-NR. If you took the standard deduction, the answer is no.",
  "q.itemized_refund_year.why": "A state tax refund counts as income only if you deducted that tax before.",
  "q.foreign_pay_for_us_work.name": "Pay from abroad for work in the US",
  "q.foreign_pay_for_us_work.prompt":
    "Was any of the income from outside the US pay for work you did while you were in the US?",
  "q.foreign_pay_for_us_work.help":
    "It counts where you were when you worked, not where the employer or the bank account is.",
  "q.foreign_pay_for_us_work.why":
    "A nonresident is usually not taxed here on income from abroad, but pay for work done in the US counts.",

  // Amounts behind an answer
  "q.estimated_tax_paid.name": "Federal tax you prepaid",
  "q.estimated_tax_paid.prompt": "How much federal estimated tax did you pay for {year}?",
  "q.estimated_tax_paid.help":
    "Add up all payments to the IRS for {year}, also the one in January {next}. Leave out state payments and tax withheld from pay. Enter 0 if there were none.",
  "q.estimated_tax_paid.why": "It is tax you already paid, and it counts for you on the return.",
  "q.overpayment_applied.name": "Last year’s refund kept for {year}",
  "q.overpayment_applied.prompt": "How much of last year’s federal refund did you leave with the IRS for {year}?",
  "q.overpayment_applied.help": "It is line 36 of last year’s Form 1040 or 1040-NR. Enter 0 if there was none.",
  "q.overpayment_applied.why": "It counts as tax already paid for {year}.",
  "q.extension_paid.name": "Paid with the extension",
  "q.extension_paid.prompt": "How much did you pay the IRS when you asked for more time to file for {year}?",
  "q.extension_paid.help": "Federal only, with Form 4868 or online. Enter 0 if you paid nothing. Do not list it again as a payment with the return.",
  "q.extension_paid.why": "It counts as tax already paid.",
  "q.itemized_amounts.name": "Costs you could itemize",
  "q.itemized_amounts.prompt": "How much did you pay for each of these in {year}?",
  "q.itemized_amounts.help":
    "Leave out costs that someone paid back to you. State tax on your W-2 is already counted. Leave a line empty if there was none.",
  "q.itemized_amounts.none": "None of these",
  "q.itemized_amounts.why":
    "Together they can come to more than the standard deduction. TaxFill compares the two. From 2026 on, gifts of money can also count on top of the standard deduction.",
  "q.itemized_amounts.option.state_local_tax": "State and local income tax not on a W-2 here",
  "q.itemized_amounts.option.state_local_tax.hint":
    "For example what you paid in {year} with last year’s state return, and state estimated payments. Leave out penalties, interest and sales tax. Do not take off a state tax refund.",
  "q.itemized_amounts.option.real_estate_tax": "Property tax on a home or land in the US",
  "q.itemized_amounts.option.personal_property_tax": "Yearly tax on the value of a car or other property",
  "q.itemized_amounts.option.mortgage_interest": "Interest on a home mortgage",
  "q.itemized_amounts.option.charity": "Gifts to US charities",
  "q.itemized_amounts.option.charity.hint":
    "Leave out money for one person, also through an online collection, for a political party, or for an organization abroad. Take off what you got in return. From $250 on, you need a letter from the charity.",
  "q.itemized_amounts.option.medical": "Medical and dental costs you paid yourself",
  "q.itemized_amounts.option.other": "Another deductible cost",
  "q.mortgage_fully_deductible.name": "What the mortgage was for",
  "q.mortgage_fully_deductible.prompt":
    "Was the whole mortgage used to buy, build or improve the home, and within the limit?",
  "q.mortgage_fully_deductible.help":
    "The limit is $750,000 of debt in total, or $375,000 if you are married and file separately. For a loan from before December 16, 2017 it is higher. If you are married and file as Head of household, use $375,000 as well, because the law gives half to every married person without a joint return. The instructions for Schedule A and IRS Publication 936 name the half only for Married filing separately. Going by those words alone, your limit would be $750,000, and all of the interest could count up to there.",
  "q.mortgage_fully_deductible.why":
    "If not, only part of the interest counts, and TaxFill does not work out that part.",
  "q.mortgage_insurance_premiums.name": "Mortgage insurance",
  "q.mortgage_insurance_premiums.prompt": "How much did you pay in {year} for mortgage insurance (PMI or MIP)?",
  "q.mortgage_insurance_premiums.help":
    "It protects the lender, and is common after a small down payment. Box 5 of Form 1098 shows it. The insurance must have started after 2006. If you paid for several years at once, enter only the part for {year}. The fee of a VA or USDA loan is an exception and counts in full in its first year. Home insurance does not count. Enter 0 if there was none.",
  "q.mortgage_insurance_premiums.why":
    "From 2026 on it counts among the itemized deductions, like the mortgage interest.",
  "q.charity_not_cash.name": "Gifts of things",
  "q.charity_not_cash.prompt": "How much of the gifts you entered was not money, such as clothes or shares?",
  "q.charity_not_cash.help": "Enter what the things were worth when you gave them. Enter 0 if all of it was money.",
  "q.charity_not_cash.why": "Gifts of things go on their own line, and need an extra form above $500.",
  "q.charity_not_public.name": "Gifts to funds and foundations",
  "q.charity_not_public.prompt":
    "How much of the money went to a donor-advised fund, a supporting organization or a private foundation?",
  "q.charity_not_public.help":
    "A donor-advised fund is an account from which you give to charities later. Count gifts to a veterans’ post, a lodge or a cemetery here too. Enter 0 if all of it went to churches, schools, hospitals, food banks or other charities that the public supports.",
  "q.charity_not_public.why": "Gifts to these can count only when you itemize deductions.",

  // Pay and new deductions
  "q.qualified_tips.name": "Tips that count",
  "q.qualified_tips.prompt": "How much of your {year} pay was tips that customers chose to give?",
  "q.qualified_tips.prompt.spouse": "How much of your spouse’s {year} pay was tips that customers chose to give?",
  "q.qualified_tips.help":
    "Count only tips in a job that usually gets tips, and only what the W-2 shows as tips: box 7, and from 2026 on box 12 with code TP. Leave out a service charge the business adds to the bill. Enter 0 if there were none.",
  "q.qualified_tips.why": "Part of these tips can be deducted on Schedule 1-A.",
  "q.qualified_overtime.name": "The extra part of overtime pay",
  "q.qualified_overtime.prompt":
    "How much extra did you get for the hours above 40 in a week in {year}, on top of your normal hourly rate?",
  "q.qualified_overtime.prompt.spouse":
    "How much extra did your spouse get for the hours above 40 in a week in {year}, on top of the normal hourly rate?",
  "q.qualified_overtime.help":
    "Count only the extra half of time-and-a-half, not the whole overtime pay: if you got $30 an hour in place of $20, count $10. With double time, count half of the extra part. Leave out extra pay that only state law or company rules give, such as for more than 8 hours in a day, or for weekends and holidays. Your employer can tell you whether the federal overtime rule covers you. Enter 0 if there was none.",
  "q.qualified_overtime.why": "Part of it can be deducted on Schedule 1-A.",
  "q.car_loan_interest.name": "Interest on a car loan",
  "q.car_loan_interest.prompt":
    "How much interest did you pay in {year} on a loan for a new car that was assembled in the US?",
  "q.car_loan_interest.help":
    "The loan must have started after 2024, and the car must be for personal use. A lease does not count. From 2026 on, the lender sends Form 1098-VLI with the interest if it was $600 or more. Enter 0 if there was none. The car itself must secure the loan, as with a usual car loan. A personal loan or a credit card does not count.",
  "q.car_loan_interest.why":
    "Part of it can be deducted on Schedule 1-A. The form also asks for the vehicle number (VIN).",
  "q.traditional_ira.name": "Money put into a traditional IRA",
  "q.traditional_ira.prompt": "How much did you put into a traditional IRA for {year}?",
  "q.traditional_ira.prompt.spouse": "How much did your spouse put into a traditional IRA for {year}?",
  "q.traditional_ira.why": "Some of it can lower the taxed income. TaxFill does not work that out yet.",
  "q.roth_ira.name": "Money put into a Roth IRA",
  "q.roth_ira.prompt": "How much did you put into a Roth IRA for {year}?",
  "q.roth_ira.prompt.spouse": "How much did your spouse put into a Roth IRA for {year}?",
  "q.roth_ira.why":
    "It does not lower the taxed income, but it can bring a credit. TaxFill does not work that out yet.",
  "q.hsa.name": "Money put into an HSA",
  "q.hsa.prompt": "How much did you put into a health savings account (HSA) yourself for {year}?",
  "q.hsa.prompt.spouse": "How much did your spouse put into a health savings account (HSA) for {year}?",
  "q.hsa.why": "It needs Form 8889, which TaxFill does not work out yet.",

  // Interest, dividends and sales
  "q.interest_adjustments.name": "Special cases of interest",
  "q.interest_adjustments.prompt": "Does any of your interest need an adjustment?",
  "q.interest_adjustments.help":
    "For example: some of it belongs to someone else, you bought a bond between interest dates or for more than its face value, or a buyer pays you interest on a home you sold. For ordinary bank interest the answer is no.",
  "q.interest_adjustments.why": "These amounts are entered in a special way that TaxFill does not cover.",
  "q.dividend_adjustments.name": "Special cases of dividends",
  "q.dividend_adjustments.prompt": "Does any of your dividends need an adjustment?",
  "q.dividend_adjustments.help":
    "For example: some of it belongs to someone else, you held shares for about 60 days or less around the dividend, or box 2b, 2c or 2d of Form 1099-DIV has an amount. Also dividends on shares from an employer that had not vested yet, when the W-2 has them already. If you simply held shares or funds for longer and those boxes are empty, the answer is no.",
  "q.dividend_adjustments.why": "The tax on the dividends can then be different, and TaxFill cannot tell by how much.",
  "q.nondividend_over_basis.name": "Payments above what the shares cost",
  "q.nondividend_over_basis.prompt":
    "Have the payments in box 3 of Form 1099-DIV, over the years, come to more than the shares cost you?",
  "q.nondividend_over_basis.help":
    "Box 3 gives back part of what you paid. It is not taxed until all of the cost has come back.",
  "q.nondividend_over_basis.why": "What goes above the cost is taxed like a sale, and TaxFill does not cover that.",
  "q.sales_adjustments.name": "Special cases of sales",
  "q.sales_adjustments.prompt": "Is there anything special about the investments you sold?",
  "q.sales_adjustments.help":
    "Answer yes if the cost on Form 1099-B is wrong for something you bought yourself, or is missing and you do not know what you paid. Also if you sold something that is on no Form 1099-B, got more for it than box 1d shows, or sold something you were given or inherited, or collectibles, or if you traded futures, options on an index or foreign currency contracts (boxes 8 to 11 of Form 1099-B). For ordinary shares and funds whose cost is as you paid it, the answer is no. It is also no for shares from an employer: their cost is asked for on its own.",
  "q.sales_adjustments.why":
    "In these cases the gain on the form is often too high or is taxed by other rules, and it has to be worked out by hand.",
  "q.sold_employer_stock.name": "Shares from the employer",
  "q.sold_employer_stock.prompt":
    "Did you sell shares of a company whose shares you also got from an employer, such as RSUs, an ESPP or stock options? Shares you bought yourself count too.",
  "q.sold_employer_stock.prompt.joint":
    "Did you or your spouse sell shares of a company whose shares either of you also got from an employer, such as RSUs, an ESPP or stock options? Shares you bought yourselves count too.",
  "q.sold_employer_stock.help":
    "An employer from earlier counts, and so does the parent company of an employer. The parent can have another name: people who work for Google get shares of Alphabet. After a no, the figures that the broker printed are used.",
  "q.sold_employer_stock.why": "Part of their value was taxed as pay. It belongs in the cost, and Form 1099-B leaves it out.",
  "q.share_source.name": "How you got the shares",
  "q.share_source.prompt": "How did you get the shares on {document}?",
  "q.share_source.help": "The first page of your stock plan account or your award letter says it. An employer from earlier or that of your spouse counts too, and so does a parent company.",
  "q.share_source.why": "It decides which part of their value was taxed as pay, and in which year.",
  "q.share_source.option.own_money": "I bought them myself on the market, and no employer gives me shares of this company",
  "q.share_source.option.own_money_beside_plan": "I bought them myself on the market, and I also get shares of this company from an employer",
  "q.share_source.option.rsu": "They vested (RSU)",
  "q.share_source.option.restricted_stock": "The company gave me shares that it could still take back (restricted stock award)",
  "q.share_source.option.espp": "I bought them at a discount through my pay (ESPP)",
  "q.share_source.option.option": "I used a stock option of the ordinary kind (NSO or NQSO)",
  "q.share_source.option.incentive_option": "I used an incentive stock option (ISO)",
  "q.share_source.option.other": "In another way, or in several of these ways",
  "q.adjusted_cost.name": "Adjusted cost",
  "q.adjusted_cost.prompt": "What is the adjusted cost of the shares on {document}?",
  "q.adjusted_cost.help":
    "Look at the broker’s extra pages after Form 1099-B, called “Supplemental Information”, “Stock Plan” or “Adjusted Cost Basis”. Enter the total for this sale. If you cannot find it, choose “I don’t know”. A loss that moved into these shares from a sale before {year} (wash sale) belongs in this cost too. Add it if the broker’s number does not have it. If the number holds a loss from a sale in {year}, enter it as it is. TaxFill asks about that loss where it counts.",
  "q.adjusted_cost.why": "Box 1e leaves out what was already taxed as pay. Without that part, the same money would be taxed twice.",
  "q.share_value.name": "Value of one share",
  "q.share_value.prompt": "What was one share worth on the day you got the shares on {document}?",
  "q.share_value.help":
    "The confirmation of that day shows it as “Fair market value” or “Market value per share”. It is not the price you sold for. With a section 83(b) election, take the day the shares were given to you.",
  "q.share_value.why": "This value was taxed as pay, so it is the cost of the shares.",
  "q.share_value.refused": "Enter an amount above 0. If you do not know it, choose “I don’t know”.",
  "q.share_count.name": "Number of shares sold",
  "q.share_count.prompt": "How many shares were sold on {document}?",
  "q.share_count.help": "Box 1a usually says it.",
  "q.share_count.why": "The papers give the value of one share. The cost is that value times the number.",
  "q.share_count.refused": "Enter a number above 0. If you do not know it, choose “I don’t know”.",
  "q.share_split.name": "Stock split",
  "q.share_split.prompt": "One share on the day you got the shares on {document}: how many was it when you sold?",
  "q.share_split.help":
    "Without a stock split, enter 1, not 0. After a split of 4 for 1, enter 4. In the monthly statements the number of shares then jumps without a purchase.",
  "q.share_split.why":
    "The papers of that day count the shares before the split. Left out, a split makes the cost several times too high and the tax too low.",
  "q.share_split.refused": "0 is not possible here. Without a stock split, enter 1.",
  "q.share_price_paid.name": "What you paid for the shares",
  "q.share_price_paid.prompt": "How much did you pay for the shares sold on {document}?",
  "q.share_price_paid.help": "The total for the shares in this sale. For an option it is the exercise price times the number of shares. Leave out what was kept back for taxes. Enter 0 if you paid nothing.",
  "q.share_price_paid.why": "What you paid was never taxed as pay. Only the rest of the value can be on a W-2.",
  "q.taxed_as_pay.name": "Pay in shares on a W-2",
  "q.taxed_as_pay.prompt": "How much pay from the shares on {document} is in box 1 of a W-2?",
  "q.taxed_as_pay.prompt.paystub": "How much pay from the shares on {document} is in the gross pay on your pay stub?",
  "q.taxed_as_pay.prompt.paystub_with_amount": "How much pay from the shares on {document} is in the gross pay on your pay stub?",
  "q.taxed_as_pay.help":
    "Look at box 14 of the W-2, or at the last pay statement of the year, for “RSU”, “ESPP”, “ISO” or “DISQ”. For RSUs and ordinary options it is the W-2 of the year you got the shares, for an ESPP or an ISO that of the year you sold them. Enter only what belongs to the shares sold here, and 0 if no W-2 has it.",
  "q.taxed_as_pay.help.paystub": "The W-2 for {from_year} is not there yet. Look at the last pay stub, at the amounts for the year so far, for “RSU”, “ESPP”, “ISO” or “DISQ”. Enter only what belongs to the shares sold here, and 0 if the stub does not have it.",
  "q.taxed_as_pay.help.paystub_with_amount": "By your other entries, {limit} counts as pay for {from_year}. The W-2 for that year is not there yet. Look at the last pay stub, at the amounts for the year so far, for “RSU”, “ESPP”, “ISO” or “DISQ”. The amount there can cover more shares. Enter only what belongs to the shares sold here, and 0 if the stub does not have it.",
  "q.taxed_as_pay.help.with_amount": "By your other entries, {limit} counts as pay for {from_year}. Look for it on the W-2 for {from_year}, or on the last pay statement of that year: box 14 with “RSU”, “ESPP”, “ISO” or “DISQ”, or box 12 with code V. The amount there can cover more shares. Enter only what belongs to the shares sold here, and 0 if no W-2 has it.",
  "q.taxed_as_pay.why": "Only what is taxed as pay counts as a cost. If nobody taxed the amount you enter, your tax comes out too low.",
  "q.plan_under_423.name": "Kind of purchase plan",
  "q.plan_under_423.prompt": "Were the shares on {document} bought through a plan under section 423?",
  "q.plan_under_423.help":
    "The description of the plan says “Section 423” or “qualified plan”. For such a plan there is usually a Form 3922 for the year of the purchase.",
  "q.plan_under_423.why": "With such a plan the discount is taxed in the year of the sale, otherwise in the year of the purchase.",
  "q.section_83b_copy.name": "Section 83(b) election",
  "q.section_83b_copy.prompt": "Did you send the IRS a section 83(b) election for the shares on {document}?",
  "q.section_83b_copy.help": "It is Form 15620 or a letter, sent within 30 days after the company gave you the shares.",
  "q.section_83b_copy.why":
    "With it, the value on the day the shares were given counted as pay, and not the value on the day they vested. So the cost is another.",
  "q.section_83b_copy.option.no": "No",
  "q.section_83b_copy.option.with_copy": "Yes, and I have a copy",
  "q.section_83b_copy.option.without_copy": "Yes, but I have no copy",
  "q.grant_work_abroad.name": "Work outside the US",
  "q.grant_work_abroad.prompt":
    "Between the day the company promised you the shares on {document} and the day you got them, did you work outside the US?",
  "q.grant_work_abroad.help": "Work before you came to the US counts too. A vacation does not.",
  "q.grant_work_abroad.why":
    "Part of the pay can then belong to work that the US does not tax. Whether that part counts as a cost is not clear.",
  "q.small_company_shares.name": "Shares of a small company",
  "q.small_company_shares.prompt": "Were the shares on {document} qualified small business stock (QSBS)?",
  "q.small_company_shares.help":
    "The company itself gave or sold them to you when all it owned was worth no more than $50 million. The company can tell you. For shares of a company that was large and listed by then, the answer is no.",
  "q.small_company_shares.why": "You held these shares for more than five years. Part of the gain, or all of it, can then be free of tax.",
  "q.loss_in_a_lot.name": "A loss within the total",
  "q.loss_in_a_lot.prompt": "{document} adds up several sales. Was any of them for less than the adjusted cost of its shares?",
  "q.loss_in_a_lot.help": "The broker’s extra pages list every sale with its adjusted cost.",
  "q.loss_in_a_lot.why":
    "A loss does not count now if you got other shares of the same company around that day. In a total this cannot be seen.",
  "q.replacement_shares.name": "Other shares around the sale",
  "q.replacement_shares.prompt": "From {first} to {last}, did you get or buy other shares of this company? That is from 30 days before the sale on {document} to 30 days after it.",
  "q.replacement_shares.help": "Enter each day with its number of shares. RSUs often vest every month or every three months, so look at the calendar. Count vestings, purchases through a plan, options you used or were given, dividends paid in shares, other brokers, IRAs and your spouse. Shares that came together with the ones you sold count too, if you kept them. Leave out the shares sold here, and those that were sold before this day. One answer covers every sale of this company on that day. For a new grant of RSUs, or the start of a purchase period, the rules do not say clearly whether it counts; TaxFill does not count it.",
  "q.replacement_shares.why": "A loss does not count now for as many shares as came in that time (wash sale). It moves into the cost of the new shares, those that came first before the others. So the days matter.",
  "q.replacement_in_ira.name": "Shares bought in an IRA",
  "q.replacement_in_ira.prompt": "Were any of the shares that came around the sale on {document} bought in an IRA, yours or your spouse’s?",
  "q.replacement_in_ira.why": "The loss is then gone and moves into no other cost.",
  "q.split_in_the_year.name": "Stock split around the sales",
  "q.split_in_the_year.prompt": "Did the company of the shares on {document} split its shares between {first} and {last}?",
  "q.split_in_the_year.help": "In the monthly statements the number of shares then jumps without a purchase. If it did not, answer no. One answer covers every sale of this company.",
  "q.split_in_the_year.why": "A loss moves into new shares, one share for one. After a split, one share of then is not one share of now.",
  "q.split_day.name": "Day of the stock split",
  "q.split_day.prompt": "On which day did the company of the shares on {document} split its shares?",
  "q.split_day.help": "Enter the first day on which you had the new number of shares. The monthly statement or the news of the company shows it. If there was more than one split between {first} and {last}, choose “I don’t know”.",
  "q.split_day.why": "The split matters only if it came between a sale at a loss and the new shares.",
  "q.wash_sale_in_cost.name": "Loss already in the broker’s cost",
  "q.wash_sale_in_cost.prompt": "How much of the loss from another sale is in the adjusted cost you entered for {document}, or in box 1e if you entered none?",
  "q.wash_sale_in_cost.help":
    "You sold shares of this company at a loss, and these came within 30 days before or after that sale. The broker may have added the loss to their cost already (wash sale): to box 1e, and often to the adjusted cost too. Box 1g of the other sale can still be empty, above all for shares from an employer. The loss can also have come through other shares that you sold in between. If you bought the shares yourself, compare box 1e with what the confirmation of the purchase says you paid. If they came from an employer, compare the adjusted cost you entered, and not box 1e, with what the shares were worth on the day you got them. Enter how much higher the cost is, and 0 if it is the same. Leave out a loss from a sale before {year}.",
  "q.wash_sale_in_cost.why": "TaxFill works that loss out again and adds it to the cost itself. Counted twice, it would make the tax too low.",
  "q.earlier_wash_sale.name": "Loss from a sale in an earlier year",
  "q.earlier_wash_sale.prompt": "How much of the cost on {document} is a loss from a sale before {year} (wash sale)?",
  "q.earlier_wash_sale.help":
    "The cost of these shares is higher than what you paid and what was taxed as pay. If you sold shares of this company at a loss shortly before or after you got these, the broker may have added that loss here. A sale in any year before {year} counts. Box 1g of the Form 1099-B for the year of that sale shows it. The discount of a purchase plan is not part of it: some brokers print the value of the shares on that day in box 1e. Leave out a loss from a sale in {year} too. TaxFill works that out itself. Enter 0 if there was no such sale.",
  "q.earlier_wash_sale.why": "That loss did not count in the year of the sale. It is part of the cost now, and without it the tax is too high.",
  "q.last_year_loss_in_every_share.name": "Loss of an earlier year in every share",
  "q.last_year_loss_in_every_share.prompt": "Did all of the shares on {document} take over the loss from the sale before {year}?",
  "q.last_year_loss_in_every_share.help": "As many shares take over a loss as were sold at a loss. Compare the number on Form 8949 for the year of that sale, in the row with code W, with the number of shares here. The broker’s list may also show the shares with that loss in a row of their own.",
  "q.last_year_loss_in_every_share.why": "If only some of them did, those shares can have a loss while the others have a gain.",
  "q.taken_last_year.name": "New shares that took over a loss of the year before",
  "q.taken_last_year.prompt": "Did shares of the company on {document} that came from {first} to {last} take over a loss from a sale in the year before {year} (wash sale)?",
  "q.taken_last_year.help":
    "That is so if you or your spouse sold shares of this company at a loss in the year before {year}, and these came within 30 days before or after that sale. Form 8949 of that year then has code W. As many new shares took over a loss as were sold at a loss, those that came first before the others. Enter the days on which these shares came, and how many of each day took over a loss. Leave out shares that you sold before the end of that year. If there was no such sale, choose no. One answer covers every sale of this company.",
  "q.taken_last_year.why": "One share can take over only one loss. A loss of {year} then goes to the new shares that came after them.",
  "q.same_company.name": "Same company",
  "q.same_company.prompt": "The shares on {document} are of {company}. Is that the same company as {others}?",
  "q.same_company.help":
    "Forms often shorten a name or write it in another way. But two companies can also begin alike, such as American Airlines and American Express. If it is the same as one of those named, answer yes.",
  "q.same_company.why": "New shares change what a loss counts for only if they are of the same company.",
  "q.incentive_shares_kept.name": "ISO shares you kept",
  "q.incentive_shares_kept.prompt":
    "On December 31, {year}, did you still own shares that you got in {year} with an incentive stock option (ISO)?",
  "q.incentive_shares_kept.prompt.joint":
    "On December 31, {year}, did you or your spouse still own shares that you got in {year} with an incentive stock option (ISO)?",
  "q.incentive_shares_kept.why": "Shares you kept can bring another tax, the alternative minimum tax.",
  "q.stay_over_a_year.name": "Planned length of the stay",
  "q.stay_over_a_year.prompt": "When you came to the US, did you intend to stay for more than a year?",
  "q.stay_over_a_year.why":
    "You sold shares in your first year here. Whether the gain is taxed in the US depends on where your main place of work was, and that depends on this plan.",
  "q.capital_loss_carryover_short.name": "Short-term loss from earlier years",
  "q.capital_loss_carryover_short.prompt":
    "How much short-term loss from selling investments did you carry from last year to {year}?",
  "q.capital_loss_carryover_short.prompt.joint":
    "How much short-term loss from selling investments did you and your spouse together carry from last year to {year}?",
  "q.capital_loss_carryover_long.prompt.joint":
    "How much long-term loss from selling investments did you and your spouse together carry from last year to {year}?",
  "q.capital_loss_carryover_short.help":
    "Short-term means held for one year or less. The amount comes from the Capital Loss Carryover Worksheet, worked out from last year’s Schedule D. Enter it without a minus sign, or 0.",
  "q.capital_loss_carryover_short.why": "It lowers this year’s gains.",
  "q.capital_loss_carryover_long.name": "Long-term loss from earlier years",
  "q.capital_loss_carryover_long.prompt":
    "How much long-term loss from selling investments did you carry from last year to {year}?",
  "q.capital_loss_carryover_long.help":
    "Long-term means held for more than one year. The amount comes from the same worksheet. Enter it without a minus sign, or 0.",
  "q.capital_loss_carryover_long.why": "It lowers this year’s gains.",
  "q.foreign_account_income.name": "Income from accounts abroad",
  "q.foreign_account_income.prompt":
    "Did an account outside the US bring you income in {year} that is not on a form you entered?",
  "q.foreign_account_income.prompt.joint":
    "Did an account outside the US bring you or your spouse income in {year} that is not on a form you entered?",
  "q.foreign_accounts_over_10000.prompt.joint":
    "Did either of you, taken alone, ever hold more than $10,000 in all accounts outside the US together during {year}?",
  "q.foreign_trust.prompt.joint":
    "In {year}, did you or your spouse get money from a trust outside the US, set one up, or put money into one?",
  "q.foreign_account_income.help": "Even small bank interest counts. A US tax resident is taxed on income from the whole world. Interest that went straight into a renewed deposit counts too, and so does a deposit for more than one year that has not paid yet.",
  "q.foreign_account_income.why": "Banks abroad usually send no US form, so this income is easy to miss.",
  "q.foreign_accounts_over_10000.name": "More than $10,000 abroad",
  "q.foreign_accounts_over_10000.prompt":
    "Did all your accounts outside the US together ever hold more than $10,000 during {year}?",
  "q.foreign_accounts_over_10000.prompt.only_taxpayer":
    "Did your own accounts outside the US, with those you share, ever hold more than $10,000 together during {year}?",
  "q.foreign_accounts_over_10000.prompt.only_spouse":
    "Did the accounts of your spouse outside the US, with those you share, ever hold more than $10,000 together during {year}?",
  "q.foreign_accounts_over_10000.help":
    "Add the highest balance of each account in the year, changed into US dollars. Include accounts you can only sign for. If you are a tax resident only by the First-Year Choice, count only accounts held in the part of the year that the choice covers.",
  "q.foreign_accounts_over_10000.help.only_taxpayer":
    "Add the highest balance of each account in the year, changed into US dollars. Include accounts you can only sign for. Leave out accounts that belong to your spouse alone: your spouse would be a resident only by the joint return by choice, and that does not count for this report. If you are a tax resident only by the First-Year Choice, count only accounts held in the part of the year that the choice covers.",
  "q.foreign_accounts_over_10000.help.only_spouse":
    "Add the highest balance of each account in the year, changed into US dollars. Include accounts your spouse can only sign for. Leave out accounts that belong to you alone: you would be a resident only by the joint return by choice, and that does not count for this report. If your spouse is a tax resident only by the First-Year Choice, count only accounts held in the part of the year that the choice covers.",
  "q.foreign_accounts_over_10000.why":
    "If so, a separate report called FBAR (FinCEN Form 114) is due. It is not a tax and does not go to the IRS with the return.",
  "q.foreign_trust.name": "Foreign trust",
  "q.foreign_trust.prompt":
    "In {year}, did you get money from a trust outside the US, set one up, or put money into one?",
  "q.foreign_trust.why": "Schedule B asks about it, and it can bring extra forms that TaxFill does not cover.",
  "q.foreign_tax_credit.name": "Credit for foreign tax",
  "q.foreign_tax_credit.prompt": "Do you want to take the credit for the foreign tax on your Forms 1099?",
  "q.foreign_tax_credit.help":
    "Funds and shares often pay a little tax to other countries for you. For small amounts, up to $300, or $600 on a joint return, the credit can be taken without an extra form. Both choices are allowed.",
  "q.foreign_tax_credit.why": "It is your choice, and it has effects either way. TaxFill does not choose for you.",
  "q.foreign_tax_credit.option.claim": "Take the credit",
  "q.foreign_tax_credit.option.claim.hint":
    "It lowers the US tax by the foreign tax, but not below zero. In this short way, anything above that is lost and cannot be used in another year.",
  "q.foreign_tax_credit.option.do_not_claim": "Do not take it",
  "q.foreign_tax_credit.option.do_not_claim.hint":
    "The US tax stays as it is, and there is nothing more to show or keep.",
  "q.foreign_income_all_on_us_forms.name": "Where the foreign income is shown",
  "q.foreign_income_all_on_us_forms.prompt":
    "Was all your income from abroad in {year} interest or dividends, and all of it shown on US forms such as 1099-DIV?",
  "q.foreign_income_all_on_us_forms.why": "Only then can the credit be taken without Form 1116.",
  "q.foreign_shares_held_16_days.name": "How long the shares were held",
  "q.foreign_shares_held_16_days.prompt":
    "Did you hold each share or fund that paid foreign tax for at least 16 days around the dividend, without having to pass the money on to someone else?",
  "q.foreign_shares_held_16_days.why": "Foreign tax on shares held for a shorter time does not count for the credit.",
  "q.foreign_tax_creditable.name": "What the foreign tax was",
  "q.foreign_tax_creditable.prompt":
    "Was the foreign tax legally owed, and is it one you cannot get back or lower under a treaty?",
  "q.foreign_tax_creditable.help":
    "Answer no if the other country would refund part of it, or if the country is under US sanctions. The tax a US fund lists in box 7 of Form 1099-DIV usually counts.",
  "q.foreign_tax_creditable.why": "Only a tax that was really owed counts for the credit.",

  // Under 24
  "q.earned_over_half_support.name": "Paying your own way",
  "q.earned_over_half_support.prompt":
    "Did your own pay from work cover more than half of your living costs in {year}?",
  "q.earned_over_half_support.help":
    "Count rent, food, tuition, health care and similar. A scholarship does not count as support.",
  "q.earned_over_half_support.why":
    "For some people under 24, interest and dividends above a limit are taxed at the parents’ rate.",
  "q.parent_alive.name": "Parents",
  "q.parent_alive.prompt": "Was at least one of your parents alive on December 31, {year}?",
  "q.parent_alive.why": "The rule about the parents’ tax rate applies only then.",

  // School
  "q.education_expenses.name": "Tuition and fees",
  "q.education_expenses.prompt":
    "How much was paid to the school for your tuition and required fees in {year}, by you or by anyone else, after scholarships?",
  "q.education_expenses.prompt.spouse":
    "How much was paid to the school for your spouse’s tuition and required fees in {year}, by anyone, after scholarships?",
  "q.education_expenses.prompt.dependent":
    "How much was paid to the school for {name}’s tuition and required fees in {year}, by anyone, after scholarships?",
  "q.education_expenses.help":
    "Count what parents or others paid for the student, and what was paid with a loan. Count books and materials only if they had to be bought from the school. Take off scholarships and other tax-free help. Leave out room, food, travel and insurance. Form 1098-T is a start, but it can differ from what was paid. Enter 0 if nothing is left.",
  "q.education_expenses.why": "Part of it can come back as an education credit.",
  "q.education_books.name": "Books and materials",
  "q.education_books.prompt":
    "How much was paid in {year} for books and materials that your courses needed, bought elsewhere than from the school?",
  "q.education_books.prompt.spouse":
    "How much was paid in {year} for books and materials that your spouse’s courses needed, bought elsewhere than from the school?",
  "q.education_books.prompt.dependent":
    "How much was paid in {year} for books and materials that {name}’s courses needed, bought elsewhere than from the school?",
  "q.education_books.help": "A computer counts only if the courses needed it. Enter 0 if there was nothing.",
  "q.education_books.why": "The American opportunity credit counts them wherever they were bought.",
  "q.eligible_school.name": "Kind of school",
  "q.eligible_school.prompt":
    "Is your school a college, university or vocational school whose students can get US federal student aid?",
  "q.eligible_school.prompt.spouse":
    "Is your spouse’s school a college, university or vocational school whose students can get US federal student aid?",
  "q.eligible_school.prompt.dependent":
    "Is {name}’s school a college, university or vocational school whose students can get US federal student aid?",
  "q.eligible_school.help":
    "What counts is the school, not whether the student may get the aid. Nearly every accredited US college is one, and some schools abroad. Companies that sell courses usually are not. A Form 1098-T from the school is a good sign.",
  "q.eligible_school.why": "Only the costs of such a school bring an education credit.",
  "q.aotc_claimed_four_years.name": "Years the college credit was used",
  "q.aotc_claimed_four_years.prompt":
    "Has the American opportunity credit already been used for you in four earlier years?",
  "q.aotc_claimed_four_years.prompt.spouse":
    "Has the American opportunity credit already been used for your spouse in four earlier years?",
  "q.aotc_claimed_four_years.prompt.dependent":
    "Has the American opportunity credit already been used for {name} in four earlier years?",
  "q.aotc_claimed_four_years.help":
    "Look at Form 8863 in earlier returns. Count years on anyone’s return, for example a parent’s.",
  "q.aotc_claimed_four_years.why": "This credit is for four years at most for each student.",
  "q.half_time_toward_degree.name": "Studying for a degree",
  "q.half_time_toward_degree.prompt":
    "Were you studying for a degree or certificate at least half-time, for at least one term that began in {year}, or that begins by March {next} and was paid for in {year}?",
  "q.half_time_toward_degree.prompt.spouse":
    "Was your spouse studying for a degree or certificate at least half-time, for at least one term that began in {year}, or that begins by March {next} and was paid for in {year}?",
  "q.half_time_toward_degree.prompt.dependent":
    "Was {name} studying for a degree or certificate at least half-time, for at least one term that began in {year}, or that begins by March {next} and was paid for in {year}?",
  "q.half_time_toward_degree.help": "Box 8 of Form 1098-T is ticked for at least half-time.",
  "q.half_time_toward_degree.why":
    "The American opportunity credit needs it. The other credit, the Lifetime learning credit, does not.",
  "q.finished_four_years.name": "First four years of college",
  "q.finished_four_years.prompt": "Had you finished the first four years of college before {year} began?",
  "q.finished_four_years.prompt.spouse":
    "Had your spouse finished the first four years of college before {year} began?",
  "q.finished_four_years.prompt.dependent": "Had {name} finished the first four years of college before {year} began?",
  "q.finished_four_years.help":
    "For a master’s or doctoral student the answer is usually yes, also when the bachelor’s degree is from another country.",
  "q.finished_four_years.why": "The American opportunity credit is only for the first four years.",
  "q.drug_felony.name": "Drug conviction",
  "q.drug_felony.prompt":
    "Were you convicted of a felony for having or selling illegal drugs before the end of {year}?",
  "q.drug_felony.prompt.spouse":
    "Was your spouse convicted of a felony for having or selling illegal drugs before the end of {year}?",
  "q.drug_felony.prompt.dependent":
    "Was {name} convicted of a felony for having or selling illegal drugs before the end of {year}?",
  "q.drug_felony.why":
    "Form 8863 asks it of every student. The American opportunity credit is not allowed after such a conviction.",

  // Care
  "q.care_expenses.name": "What the care cost",
  "q.care_expenses.prompt": "How much did you pay for the care of {name} in {year}?",
  "q.care_expenses.help":
    "Count care that let you work or look for work: day care, a nanny, after-school care, day camp. Leave out school from kindergarten on, overnight camps, and time after a child turned 13 unless the child cannot care for themselves. Leave out what your employer paid. Enter 0 if there was none.",
  "q.care_expenses.why": "Part of it can come back as a credit on Form 2441.",
  "q.care_paid_to_family.name": "Care by family",
  "q.care_paid_to_family.prompt":
    "How much of what you paid for the care of {name} went to your spouse, the child’s other parent, your own child under 19, or someone you can list as a dependent?",
  "q.care_paid_to_family.help":
    "Enter 0 if you paid none of these people. A grandparent who is not your dependent does not belong here.",
  "q.care_paid_to_family.why": "Money paid to these people does not count toward the credit.",
  "q.unable_to_care_for_self.name": "Unable to care for themselves",
  "q.unable_to_care_for_self.prompt": "Were you unable to care for yourself for some of {year}?",
  "q.unable_to_care_for_self.prompt.spouse": "Was your spouse unable to care for themselves for some of {year}?",
  "q.unable_to_care_for_self.prompt.dependent": "Was {name} unable to care for themselves for some of {year}?",
  "q.unable_to_care_for_self.help":
    "It means needing help to dress, wash or eat, or needing someone there all the time to stay safe. Being a small child is not enough.",
  "q.unable_to_care_for_self.why": "The credit for care counts people of 13 and older only in this case.",
  "q.care_benefits_carried_in.name": "Care benefits from last year",
  "q.care_benefits_carried_in.prompt": "How much money from last year’s dependent care account did you use in {year}?",
  "q.care_benefits_carried_in.help": "Some employers allow a few extra months to use it. Enter 0 if there was none.",
  "q.care_benefits_carried_in.why": "Form 2441 asks for it on line 13.",
  "q.care_benefits_not_used.name": "Care benefits not used",
  "q.care_benefits_not_used.prompt":
    "How much of the {year} dependent care account did you lose or carry over to {next}?",
  "q.care_benefits_not_used.help": "The account’s statement shows it. Enter 0 if you used all of it.",
  "q.care_benefits_not_used.why": "Form 2441 takes it off on line 14, so that it is not taxed.",

  // Nonresidents
  "q.worked_outside_us.name": "Work outside the US",
  "q.worked_outside_us.prompt": "Was any of the pay on your {year} forms for work you did while outside the US?",
  "q.worked_outside_us.help": "For example remote work during a trip home. Paid vacation is not work.",
  "q.worked_outside_us.why": "A nonresident is usually not taxed on it, and TaxFill does not split the pay.",
  "q.wages_while_student.name": "Pay earned as a student",
  "q.wages_while_student.prompt": "How much of your {year} pay did you earn while you were a student or trainee?",
  "q.wages_while_student.help":
    "Use pay stubs for the time before you stopped being a student. If your country’s treaty covers students, how work on OPT after graduation counts is not settled; which side you put it on is your own position. Enter 0 if there was none.",
  "q.wages_while_student.why": "A treaty for students covers only that pay.",
  "q.student_wages_on_w2.name": "Student pay on one W-2",
  "q.student_wages_on_w2.prompt": "How much of box 1 of {document} did you earn while you were a student or trainee?",
  "q.student_wages_on_w2.help":
    "Look at the pay stubs from this employer. Do not split it by days if the stubs show the amounts. Enter 0 if there was none.",
  "q.student_wages_on_w2.why": "The form lists the exempt pay from each employer.",
  "q.student_arrival_in_time.name": "When this stay as a student began",
  "q.student_arrival_in_time.prompt": "Did you come to the US for this stay as a student in {from_year} or later?",
  "q.student_arrival_in_time.help":
    "Count from the arrival that began this stay as a student. Short trips abroad do not start it again.",
  "q.student_arrival_in_time.why": "Your country’s treaty covers a student only for a limited number of years.",
  "q.treaty_exemption.name": "Treaty exemption for pay or scholarships",
  "q.treaty_exemption.prompt":
    "Do you want to claim the tax treaty between the US and your country for your pay or scholarship?",
  "q.treaty_exemption.help":
    "Some treaties leave part of a student’s or scholar’s pay, or a scholarship, untaxed. Whether you meet the conditions is for you to judge. Whether work on OPT after graduation counts as a student’s work is not settled by the treaty or by the IRS publications. As long as you do not claim it, the figures are worked out without the treaty.",
  "q.treaty_exemption.why": "A treaty is used only when you claim it on the return. TaxFill does not choose for you.",
  "q.treaty_exemption.option.claim": "Claim the treaty",
  "q.treaty_exemption.option.claim.hint":
    "The exempt part is left out of taxed income and named on Schedule OI, which goes with Form 1040-NR. It lowers the tax. You state that you meet the conditions, and may be asked to show it later.",
  // Pub. 519 (2025), chapter 9, p. 66: "Enter “Exempt income,” the name of the treaty country, and the treaty article".
  "q.treaty_exemption.option.claim.hint.resident":
    "The pay stays in full on line 1a of Form 1040, and the exempt part is taken off on Schedule 1, line 8z, as “Exempt income” with the country and the article. It lowers the tax. You state that you meet the conditions, and may be asked to show it later.",
  "q.treaty_exemption.option.do_not_claim": "Do not claim it",
  "q.treaty_exemption.option.do_not_claim.hint":
    "All of it is taxed in the usual way. There is nothing to show. Within the time limit, a claim can still be made later by amending the return.",
  // When a treaty usually applies, for the countries and people the question can be about. China: Art. 19 and 20 of the
  // treaty. Korea: Art. 20 and 21(1), as Pub. 901 (Rev. September 2024) has them, pp. 26 and 35. India: Art. 22, and
  // Pub. 901, p. 26. Canada: Art. XV(2)(a), and Pub. 901, p. 6.
  "treaty_when.CN.student":
    "For a student or trainee, usually all of these: you were a tax resident of China just before you came; you are here only to study or train; your studies or training are not finished. It covers up to $5,000 of pay a year, and scholarships from a government, a school or another tax-exempt organization. Hong Kong does not count as China here: the treaty does not cover it.",
  "treaty_when.KR.student":
    "For a student or trainee, usually all of these: you were a tax resident of South Korea when you arrived; you are here mainly to study or train; this is one of your first five tax years here, counting the one you arrived in. It covers up to $2,000 of pay a year, and scholarships from a government, a school or a nonprofit organization.",
  "treaty_when.CA.pay":
    "Usually both of these: you are still a tax resident of Canada, as the treaty means the word; all your pay for work in the US came to no more than $10,000 in the year.",
  "treaty_when.CN.teacher":
    "For teaching or research, usually all of these: you were a tax resident of China just before you came; you are here mainly to teach, lecture or do research at a university, a school or a research institute; all such stays together are no longer than three years. Research mainly for someone’s private benefit does not count. Hong Kong does not count as China here: the treaty does not cover it.",
  "treaty_when.IN.teacher":
    "For teaching or research, usually all of these: you were a tax resident of India just before you came; you came for no more than two years, to teach or do research at a university, college or other recognized school; the two years are not over. If the stay becomes longer than two years, the exemption is lost for all of it. Research mainly for someone’s private benefit does not count.",
  "treaty_when.KR.teacher":
    "For teaching or research, usually all of these: you were a tax resident of South Korea when you arrived; a US school, university or government office invited you for no more than two years; you are here mainly to teach or do research; the two years are not over. Research mainly for someone’s private benefit does not count.",
  "q.treaty_standard_deduction.name": "Standard deduction under the India treaty",
  "q.treaty_standard_deduction.prompt":
    "Do you want to claim the standard deduction under Article 21(2) of the India treaty?",
  "q.treaty_standard_deduction.help":
    "Nonresidents usually cannot take the standard deduction. This treaty lets students and business apprentices from India take it. You need to have been a resident of India just before you came. Whether work on OPT after graduation still counts is not settled by the treaty or by the IRS publications.",
  "q.treaty_standard_deduction.why":
    "You can have this or itemized deductions, not both. TaxFill does not choose for you.",
  "q.treaty_standard_deduction.option.claim": "Claim the standard deduction",
  "q.treaty_standard_deduction.option.claim.hint":
    "A fixed amount of income is not taxed. State tax and gifts cannot be deducted as well. You state that you meet the conditions of the treaty.",
  "q.treaty_standard_deduction.option.claim.hint.from_2026":
    "A fixed amount of income is not taxed. State tax cannot be deducted as well. Gifts of money can, up to $1,000. You state that you meet the conditions of the treaty.",
  "q.treaty_standard_deduction.option.do_not_claim": "Do not claim it",
  "q.treaty_standard_deduction.option.do_not_claim.hint":
    "You deduct what a nonresident can list, such as state income tax and gifts to US charities.",
  "q.treaty_investment_rates.name": "Treaty rate on investment income",
  "q.treaty_investment_rates.prompt":
    "Do you want to claim your country’s treaty rate on dividends, interest or royalties?",
  "q.treaty_investment_rates.help":
    "Without a treaty the rate for a nonresident is 30%. Many treaties have a lower one. It is for residents of that country, as the treaty means the word. The treaty with China does not cover residents of Hong Kong. Someone who has moved to the US may no longer be one.",
  "q.treaty_investment_rates.why": "A treaty is used only when you claim it. TaxFill does not choose for you.",
  "q.treaty_investment_rates.option.claim": "Claim the treaty rate",
  "q.treaty_investment_rates.option.claim.hint":
    "The lower rate is used where the treaty has one. You state that you meet the conditions, and may be asked to show it later.",
  "q.treaty_investment_rates.option.do_not_claim": "Do not claim it",
  "q.treaty_investment_rates.option.do_not_claim.hint": "The usual rate of 30% is used. There is nothing to show.",
  "q.dividends_from_us_companies.name": "Who paid the dividends",
  "q.dividends_from_us_companies.prompt": "Were all your {year} dividends paid by US companies or US funds?",
  "q.dividends_from_us_companies.help":
    "Shares of a foreign company bought in the US, often marked ADR, are not a US company. The broker’s statement shows the country.",
  "q.dividends_from_us_companies.why":
    "A nonresident is taxed on dividends from the US. Other dividends follow rules TaxFill does not cover.",
  "q.interest_from_bank_deposits.name": "Where the interest came from",
  "q.interest_from_bank_deposits.prompt":
    "Was all your {year} interest from money in a bank, credit union or similar account?",
  "q.interest_from_bank_deposits.help": "Answer no if some came from bonds, from lending money, or from a tax refund.",
  "q.interest_from_bank_deposits.why":
    "A nonresident pays no US tax on bank interest that is not tied to a US business.",
  "q.foreign_status_certified.name": "Form W-8BEN",
  "q.foreign_status_certified.prompt":
    "Had you given Form W-8BEN to everyone who paid you interest on US Treasury securities?",
  "q.foreign_status_certified.help":
    "It tells a bank or broker that you are not a US tax resident. With a Form W-9 on file, or none at all, the answer is no.",
  "q.foreign_status_certified.why": "This interest is untaxed for a nonresident only with that form on file.",
  "q.royalty_type.name": "Kind of royalty",
  "q.royalty_type.prompt": "What were the royalties on your {year} forms paid for?",
  "q.royalty_type.help": "Choose “Something else” if there was more than one kind, or if it was used outside the US.",
  "q.royalty_type.why": "Each kind has its own line on Schedule NEC, and often its own treaty rate.",
  "q.royalty_type.option.industrial": "Patents, trademarks or know-how",
  "q.royalty_type.option.film_tv": "Films or television",
  "q.royalty_type.option.copyright": "Books, music, software and other copyrights",
  "q.royalty_type.option.other": "Something else",
  "q.tax_home_in_us.name": "Where you worked and lived",
  "q.tax_home_in_us.prompt": "Was the US your main place of work or study in {year}, or your home if you did not work?",
  "q.tax_home_in_us.help":
    "This is your “tax home”. For most students and workers who were here all year, the answer is yes.",
  "q.tax_home_in_us.why":
    "Whether a nonresident is taxed on gains from shares depends on it, together with the days in the US.",
  "q.first_year_choice.name": "First-Year Choice",
  "q.first_year_choice.prompt": "Do you want to make the First-Year Choice for {year}?",
  "q.first_year_choice.help":
    "Someone who becomes a tax resident in {next} can sometimes choose to count as one for the last part of {year} too. That needs 31 days in a row in the US in {year}, and at least 75% of the days from then to December 31. The choice is made on the {year} return, which may be sent only after the day test for {next} is met. If that is after the due date, an extension (Form 4868) is needed in time. When these steps are not followed, the choice generally does not count.",
  "q.first_year_choice.why": "It is your choice, and it is hard to undo. TaxFill does not choose for you.",
  // In a checkup the return is already sent: the question is what it says. Pub. 519 (2025), p. 11.
  "q.first_year_choice.prompt.sent": "Did the return you sent make the First-Year Choice, with the signed statement?",
  "q.first_year_choice.help.sent":
    "Someone who becomes a tax resident in {next} can sometimes choose to count as one for the last part of {year} too. The choice is a signed statement that goes with the {year} Form 1040, and that return can be sent only after the day test for {next} is met. If you never heard of it, the answer is probably no. Without a yes here, the figures are those of a nonresident for the whole year.",
  "q.first_year_choice.why.sent": "It decides whether {year} is worked out in two parts, or as a nonresident’s for the whole year.",
  "q.first_year_choice.option.make": "Make the choice",
  "q.first_year_choice.option.make.hint":
    "From the first resident day you are taxed as a resident: lower rates for most dividends and gains, and more kinds of deductions. But income from the whole world counts from then on, and {year} has no standard deduction. The return goes by paper with a signed statement.",
  "q.first_year_choice.option.do_not_make": "Do not make it",
  "q.first_year_choice.option.do_not_make.hint":
    "You stay a nonresident for all of {year}: only income from the US is taxed. But fewer kinds of deductions count, usually without the standard deduction too, and dividends are usually taxed at 30% or a treaty rate.",
  "q.first_year_choice_last_year.name": "First-Year Choice last year",
  "q.first_year_choice_last_year.prompt":
    "On last year’s return, did you choose to be treated as a tax resident for the last part of that year?",
  "q.first_year_choice_last_year.help":
    "This is called the First-Year Choice. That return had a signed statement about it. If you never heard of it, the answer is probably no.",
  "q.first_year_choice_last_year.why": "If you made it, you were already a tax resident on January 1, {year}.",
  "q.any_job.name": "A job in {year}",
  "q.any_job.prompt": "Did you have a job with an employer in {year}?",
  "q.any_job.help":
    "Count every job with a paycheck, also one that has ended, and one whose Form W-2 never came. Work for yourself is no job here.",
  "q.any_job.help.from_2026": "Count every job with a paycheck, also one that has ended. The Form W-2 for {year} comes early in {next}. Until then the latest pay stub is enough.",
  "q.any_job.why": "No pay is entered here. Most returns start from the pay of a job, and for a nonresident the last day to file depends on it too.",
  "q.any_w2.name": "Form W-2 for {year}",
  "q.any_w2.prompt": "Did you get a Form W-2 for {year}?",
  "q.any_w2.help":
    "An employer sends it in January for the pay of the year before. Pay that a tax treaty makes exempt, and many scholarships, come on Form 1042-S instead.",
  "q.any_w2.why": "TaxFill works out a return from the pay on Forms W-2. Without one there are no figures.",

  // The year split in two
  "q.nonresident_period_wages.name": "Pay before you became a tax resident",
  "q.nonresident_period_wages.prompt":
    "How much of your {year} pay in box 1 did you earn before you became a tax resident?",
  "q.nonresident_period_wages.help": "Use the pay stubs. Do not split it by days. Enter 0 if all of it came after.",
  "q.nonresident_period_wages.why": "The two parts of the year are taxed by different rules.",
  "q.nonresident_period_withholding.name": "Federal tax withheld before you became a tax resident",
  "q.nonresident_period_withholding.prompt": "How much federal income tax was withheld from that pay?",
  "q.nonresident_period_withholding.help":
    "It is the part of box 2 from before you became a tax resident. The last pay stub before that day shows it. Enter 0 if there was none.",
  "q.nonresident_period_withholding.why": "The return shows it separately for the two parts of the year.",
  "q.nonresident_period_state_tax.name": "State tax withheld before you became a tax resident",
  "q.nonresident_period_state_tax.prompt": "How much state and local income tax was withheld from that pay?",
  "q.nonresident_period_state_tax.help":
    "It is the part of the state and local tax boxes from before you became a tax resident. Enter 0 if there was none.",
  "q.nonresident_period_state_tax.why": "It can be deducted, in the part of the year it belongs to.",
  "q.nonresident_period_interest.name": "Interest before you became a tax resident",
  "q.nonresident_period_interest.prompt": "How much of your {year} interest was paid before you became a tax resident?",
  "q.nonresident_period_interest.help": "Use the monthly bank statements. Enter 0 if all of it came after.",
  "q.nonresident_period_interest.why": "Bank interest from that time is usually not taxed. Later interest is.",
  "q.nonresident_period_dividends.name": "Dividends before you became a tax resident",
  "q.nonresident_period_dividends.prompt":
    "How much of your {year} dividends in box 1a was paid before you became a tax resident?",
  "q.nonresident_period_dividends.help":
    "The broker’s statement has the date of each payment. Enter 0 if all of it came after.",
  "q.nonresident_period_dividends.why": "The two parts are taxed at different rates.",
  "q.nonresident_period_qualified_dividends.name": "Qualified dividends before you became a tax resident",
  "q.nonresident_period_qualified_dividends.prompt": "How much of box 1b was paid before you became a tax resident?",
  "q.nonresident_period_qualified_dividends.help":
    "Qualified dividends (box 1b) are the part of box 1a with a lower rate for residents. Enter 0 if there were none.",
  "q.nonresident_period_qualified_dividends.why": "The lower rate applies only to the time as a resident.",
  "q.nonresident_period_other_withholding.name":
    "Tax withheld from interest and dividends before you became a tax resident",
  "q.nonresident_period_other_withholding.prompt":
    "How much federal tax was withheld from the interest and dividends you got before you became a tax resident?",
  "q.nonresident_period_other_withholding.help":
    "It is the part of box 4 on Forms 1099 from that time. Enter 0 if there was none.",
  "q.nonresident_period_other_withholding.why": "The return shows it separately for the two parts of the year.",

  // Two papers that look alike
  "q.same_document.name": "Two papers that look alike",
  "q.same_document.prompt": "{document} and {other} look alike. Are they the same paper?",
  "q.same_document.help":
    "Compare the two papers themselves. Two jobs, or two accounts at one bank, can have equal amounts. A Form 1042-S and a Form 1099 can also show the same money twice.",
  "q.same_document.why": "If one paper is entered twice, its income and tax are counted twice.",
  "q.same_document.option.different": "Two different papers",
  "q.same_document.option.different.hint": "Both are counted.",
  "q.same_document.option.same": "The same one, entered twice",
  "q.same_document.option.same.hint": "You then remove one of them.",
  "q.taught_or_researched.name": "Teaching or research",
  "q.taught_or_researched.prompt": "Did you teach or do research at a university or a similar school in {year}?",
  "q.taught_or_researched.why":
    "Some tax treaties leave such pay untaxed for a limited time. TaxFill does not work that out, but tells you when it may matter.",

  // A pay stub in place of the W-2 that is still to come
  "q.same_job.name": "One job or two",
  "q.same_job.prompt": "Are {document} and {other} about the same job?",
  "q.same_job.help":
    "One employer can have two names: one on the pay stubs and its legal name on the W-2. Say no if these are two jobs.",
  "q.same_job.why": "The same pay on two papers must count only once.",
  "q.job_goes_on.name": "Whether the job goes on",
  "q.job_goes_on.prompt": "{document}: do you stay in this job until December 31, {year}?",
  "q.job_goes_on.help": "Say no if the job has ended, or if you know that it will end before that day.",
  "q.job_goes_on.why": "Until the W-2 comes, TaxFill adds the pay still to come in {year} to the pay so far.",
  "q.job_last_day.name": "Last day in the job",
  "q.job_last_day.prompt": "{document}: what is your last day in this job?",
  "q.job_last_day.help": "Enter the last day of work, not the day of the last pay.",
  "q.job_last_day.why": "TaxFill counts pay only up to the pay day for these last days of work.",
  "q.pay_frequency.name": "How often you are paid",
  "q.pay_frequency.prompt": "{document}: how often are you paid?",
  "q.pay_frequency.help": "The pay period on the pay stub shows it: 7 days, 14 days, half a month or a whole month.",
  "q.pay_frequency.why": "It tells how many pay days are still to come in {year}.",
  "q.pay_frequency.option.weekly": "Every week",
  "q.pay_frequency.option.biweekly": "Every two weeks",
  "q.pay_frequency.option.biweekly.hint": "Always on the same day of the week, 26 times in most years.",
  "q.pay_frequency.option.semimonthly": "Twice a month, on the 15th and the last day",
  "q.pay_frequency.option.semimonthly_other": "Twice a month, on two other days",
  "q.pay_frequency.option.semimonthly_other.hint": "For example on the 1st and the 15th, or on the 5th and the 20th.",
  "q.pay_frequency.option.monthly": "Once a month",
  "q.pay_frequency.option.other": "In another way, or not on regular days",
  "q.usual_gross_pay.name": "Pay on the coming pay days",
  "q.usual_gross_pay.prompt": "{document}: how much gross pay do you expect on each pay day still to come in {year}?",
  "q.usual_gross_pay.help":
    "Gross pay is the pay before tax and other deductions. Leave out a bonus that comes only once. Enter 0 if you get no more pay this year, for example on unpaid leave.",
  "q.usual_gross_pay.why":
    "The pay on this pay stub is not close to your average for the year. That can come from a bonus, unpaid leave or a job that began during the year.",
  "q.last_pay_day.name": "Last pay day of the year",
  "q.last_pay_day.prompt": "{document}: on which day do you get your last pay in {year}?",
  "q.last_pay_day.help":
    "One of your pay days falls close to New Year. If the pay comes on December 31 or before, enter that day. If it comes in January, enter the pay day before it. Your employer’s payroll calendar shows the days.",
  "q.last_pay_day.why": "Pay counts for the year in which you get it, not for the year in which you worked for it.",

  // The joint return by choice (section 6013)
  "q.joint_choice.name": "The joint return by choice",
  "q.joint_choice.prompt": "Do you choose one joint return with your spouse, with both of you as tax residents for all of {year}?",
  "q.joint_choice.prompt.spouse":
    "Does your spouse choose the same: one joint return, with both of you as tax residents for all of {year}?",
  "q.joint_choice.help": "Each of you decides alone. The choice exists only if both make it and both sign.",
  "q.joint_choice.help.spouse":
    "This is your spouse’s own decision. Ask before you answer. The choice exists only if both make it and both sign.",
  "q.joint_choice.why": "It decides whether there is one joint return, or whether each of you files alone.",
  "q.joint_choice.option.choose": "Choose it",
  "q.joint_choice.option.choose.hint":
    "One return for the whole year: the income of both from all countries counts, both answer for all of the tax, and the rules of a joint return apply.",
  "q.joint_choice.option.do_not_choose": "Do not choose it",
  "q.joint_choice.option.do_not_choose.hint":
    "No joint return: each of you files alone where a return is due, answers only for the tax on it, and is taxed by your own residency.",
  "q.joint_choice.unknown":
    "Saved as “I don’t know”. Nothing is chosen, and everything stays as it is. The choice needs a yes from both of you.",
  "q.earlier_joint_choice.name": "An earlier choice of this kind",
  "q.earlier_joint_choice.prompt": "Has either of you ever filed a joint return with the choice to be treated as a US tax resident?",
  "q.earlier_joint_choice.help":
    "That return had a statement signed by both spouses (section 6013). A joint return with an earlier husband or wife counts too. If neither of you ever heard of it, the answer is probably no.",
  "q.earlier_joint_choice.why":
    "One kind of this choice goes on until it ends. By the rules of the IRS, neither kind can be made a second time.",
  "q.earlier_joint_choice.option.none": "No, neither of us",
  "q.earlier_joint_choice.option.g_in_force": "Yes, and it still holds",
  "q.earlier_joint_choice.option.g_in_force.hint":
    "One of you was a nonresident at the end of that year, and nobody has ended the choice since",
  "q.earlier_joint_choice.option.g_ended": "Yes, but it has ended",
  "q.earlier_joint_choice.option.g_ended.hint":
    "One spouse was a nonresident at the end of that year, and the choice was revoked, or ended by a death, a legal separation or the IRS",
  "q.earlier_joint_choice.option.h_used": "Yes, for the year in which both had become residents",
  "q.earlier_joint_choice.option.h_used.hint":
    "Both spouses were US citizens or tax residents at the end of that year. The choice was for that one year",
  "q.earlier_joint_choice.option.g_ended_and_h_used": "Both of the last two",
  "q.treaty_residence_abroad.name": "Residence in another country under a treaty",
  "q.treaty_residence_abroad.prompt":
    "Does one of you claim under a tax treaty to be a resident of another country for {year}, and not of the US?",
  "q.treaty_residence_abroad.help":
    "That claim is made on Form 8833. A treaty rule for one kind of income, such as a student’s pay, is something else.",
  "q.treaty_residence_abroad.why": "With the choice of a joint return, neither of you can make that claim.",
  "q.foreign_pay.name": "Pay for work abroad",
  "q.foreign_pay.prompt": "How much were you paid in {year} for work outside the US that is on no Form W-2?",
  "q.foreign_pay.prompt.spouse": "How much was your spouse paid in {year} for work outside the US that is on no Form W-2?",
  "q.foreign_pay.help":
    "All of it from January 1 to December 31, also from before a move to the US, before tax and in US dollars. Enter 0 if there was none.",
  "q.foreign_pay.why": "On a joint return by choice, the pay of both of you from all countries counts for the whole year.",
  "q.foreign_pay_taxed.name": "Tax abroad on that pay",
  "q.foreign_pay_taxed.prompt": "Did another country tax your pay for work outside the US, or will it?",
  "q.foreign_pay_taxed.prompt.spouse": "Did another country tax your spouse’s pay for work outside the US, or will it?",
  "q.foreign_pay_taxed.help": "Tax that the employer there withheld counts too.",
  "q.foreign_pay_taxed.why": "Relief for tax paid abroad takes Form 1116 or Form 2555, and TaxFill does not work those out.",
  "q.other_foreign_income.name": "Other income from abroad",
  "q.other_foreign_income.prompt": "Did you have other income from outside the US in {year} that is on no document here?",
  "q.other_foreign_income.prompt.spouse": "Did your spouse have other income from outside the US in {year} that is on no document here?",
  "q.other_foreign_income.help": "For example rent, a sale of shares or a home, a pension or a business, at any time from January 1 to December 31. Interest from a bank abroad goes on the documents page, not here.",
  "q.other_foreign_income.why": "On a joint return by choice, the income of both of you from all countries counts for the whole year.",
  "q.investment_tax_together.name": "The second choice, for investment income",
  "q.investment_tax_together.prompt": "Do you both also choose to be taken together as residents for the Net investment income tax?",
  "q.investment_tax_together.help":
    "The joint return by choice does not reach this tax. A second choice on Form 8960 does. With it, the investment income of both counts together, with a limit of $250,000. Without it, each of you is counted alone, with $125,000, and nobody is counted for a time as a nonresident. If the choice of the joint return goes on in later years, so does this one.",
  "q.investment_tax_together.why": "By your amounts it changes the tax. It is your choice, and TaxFill does not make it for you.",
  "q.investment_tax_together_before.name": "The second choice in an earlier year",
  "q.investment_tax_together_before.prompt":
    "When you chose the joint return in an earlier year, did you both also choose to be taken together as residents for the Net investment income tax?",
  "q.investment_tax_together_before.help":
    "Look at Form 8960 of the earlier returns. With this choice, the box “Section 6013(g) election” at the top is checked. If there was no Form 8960, the answer is no.",
  "q.investment_tax_together_before.why":
    "That choice goes on as long as the first one holds, and it changes the tax.",
  "q.investment_tax_owed_before.name": "This tax in an earlier year",
  "q.investment_tax_owed_before.prompt":
    "Before {year}, did the one of you who is a US citizen or tax resident already come under the Net investment income tax in any year?",
  "q.investment_tax_owed_before.help":
    "Count that person alone, from 2014 on. Look at Schedule 2 and Form 8960 of the earlier returns. The tax applies to someone with investment income and a high total income: over $200,000 when single, over $125,000 when married and counted alone.",
  "q.investment_tax_owed_before.why":
    "There is a second choice, to be taken together for this tax. By the rules it can be made only for the first year in which that person comes under it.",
  "q.country_of_citizenship.name": "Country of citizenship",
  "q.country_of_citizenship.prompt": "Which country is your spouse a citizen of?",
  "q.country_of_citizenship.why": "The figures for a return of your spouse alone can depend on it.",
  "q.mortgage_within_separate_limit.name": "The mortgage on a separate return",
  "q.mortgage_within_separate_limit.prompt": "Would all of the mortgage interest still count if the limit were only half as high?",
  "q.mortgage_within_separate_limit.help":
    "A married person who files alone has half of the limit: $375,000 of debt instead of $750,000. For a loan from before December 16, 2017 the limits are higher.",
  "q.mortgage_within_separate_limit.why": "The figures without a joint return depend on it.",
  "q.first_year_choice.prompt.spouse": "Does your spouse want to make the First-Year Choice for {year}?",
  "q.first_year_choice.help.spouse":
    "Someone who becomes a tax resident in {next} can sometimes choose to count as one from a day in {year} on. That needs 31 days in a row in the US in {year}, and at least 75% of the days from then to December 31. The {year} return may be sent only after the day test for {next} is met. If that is after the due date, an extension (Form 4868) is needed in time.",
  "q.first_year_choice.why.spouse":
    "It decides which joint return is open to the two of you. It is your spouse’s choice, and it is hard to undo.",
  "q.first_year_choice.option.make.hint.spouse":
    "Your spouse counts as a tax resident at the end of {year}, signs a statement of their own, and the return has to wait for the day test for {next}.",
  "q.first_year_choice.option.do_not_make.hint.spouse":
    "Your spouse stays a nonresident at the end of {year}, and signs no statement about a first year. A joint return then rests on you being a resident.",
  "q.first_year_choice.help.joint_choice":
    "You both choose the joint return. It needs at least one of you to count as a tax resident at the end of {year}, and the First-Year Choice does that. It needs 31 days in a row in the US in {year}, and at least 75% of the days from then to December 31. The {year} return may be sent only after the day test for {next} is met. If that is after the due date, an extension (Form 4868) is needed in time.",
  "q.first_year_choice.why.joint_choice":
    "It decides which joint return is open to the two of you. It is a choice of its own, and it is hard to undo.",
  "q.first_year_choice.option.make.hint.joint_choice":
    "You count as a tax resident at the end of {year} and sign a statement of your own. The year is not split: on the joint return both of you are residents all year. The return has to wait for the day test for {next}.",
  "q.first_year_choice.option.do_not_make.hint.joint_choice":
    "You stay a nonresident at the end of {year} and sign no statement about a first year. A joint return then rests on your spouse being a resident. Without one, each of you files alone.",
  "q.first_year_choice.option.make.hint.joint_choice.spouse":
    "Your spouse counts as a tax resident at the end of {year} and signs a statement of their own. The year is not split: on the joint return both of you are residents all year. The return has to wait for the day test for {next}.",
  "q.first_year_choice.option.do_not_make.hint.joint_choice.spouse":
    "Your spouse stays a nonresident at the end of {year} and signs no statement about a first year. A joint return then rests on you being a resident. Without one, each of you files alone.",
  "q.first_year_choice_last_year.prompt.spouse":
    "On last year’s return, did your spouse choose to be treated as a tax resident for the last part of that year?",
  "q.first_year_choice_last_year.why.spouse": "If so, your spouse was already a tax resident on January 1, {year}.",

  // Interest from banks abroad
  "q.foreign_account_products.name": "What is in the accounts abroad",
  "q.foreign_account_products.prompt": "What was in your accounts outside the US in {year}?",
  "q.foreign_account_products.prompt.joint": "What was in the accounts outside the US that you or your spouse had in {year}?",
  "q.foreign_account_products.help": "Open each product in the app first. If its page shows a net asset value (NAV), units, a 7-day yield or a risk level, it is not a deposit, even inside the app of your bank.",
  "q.foreign_account_products.why": "Bank interest is taxed as it was credited. Funds and similar products have other rules, and as interest the figure would be wrong.",
  "q.foreign_account_products.option.bank_interest": "Only accounts and deposits that pay interest at least once a year",
  "q.foreign_account_products.option.bank_interest.hint": "Current and savings accounts, deposits for one year or less, also those that renew themselves, longer ones that pay every month or year, and money in a payment app that earns nothing.",
  "q.foreign_account_products.option.long_deposit": "Also a deposit for more than one year that pays only at the end",
  "q.foreign_account_products.option.long_deposit.hint": "Enter it on the documents page as “Long deposit abroad”. A part of its interest counts every year, although the app shows none yet.",
  "q.foreign_account_products.option.recurring_deposit": "Also a deposit with a payment every month",
  "q.foreign_account_products.option.recurring_deposit.hint": "For more than one year in all. In India it is called a recurring deposit (RD).",
  "q.foreign_account_products.option.something_else": "Also something else",
  "q.foreign_account_products.option.something_else.hint": "A wealth management product, Yu’e Bao or Lingqiantong, a fund, a structured deposit, shares, bonds, insurance, a trust, or PPF, EPF or NPS in India.",
  "q.foreign_account_products.option.not_sure": "I am not sure",
  "q.foreign_accounts_all_entered.name": "All accounts abroad are entered",
  "q.foreign_accounts_all_entered.prompt": "Are all accounts that you had outside the US in {year} entered here, each with its highest balance?",
  "q.foreign_accounts_all_entered.prompt.joint": "Are all accounts that you or your spouse had outside the US in {year} entered here, each with its highest balance?",
  "q.foreign_accounts_all_entered.help": "An account that paid nothing counts too, with 0 as interest. So does one that you closed, one that you share, one that you can only sign for, and one in somebody else’s name with your money in it.",
  "q.foreign_accounts_all_entered.why": "An account that is missing can have interest that belongs on the return. And only with all accounts can TaxFill say whether the reports about them are due: the FBAR (FinCEN Form 114) and Form 8938.",
  "q.foreign_interest_left_out.name": "Interest abroad not entered yet",
  "q.foreign_interest_left_out.prompt": "Was there interest or other income from your accounts abroad in {year} that you have not entered yet?",
  "q.foreign_interest_left_out.prompt.joint": "Was there interest or other income from the accounts abroad that you or your spouse had in {year} that is not entered yet?",
  "q.foreign_interest_left_out.help": "Interest that a long deposit has not paid yet counts too. Look once more for a deposit for more than one year, a deposit that renewed itself, or a fund.",
  "q.foreign_interest_left_out.why": "Not all accounts are entered, or hardly any interest is entered for the money in them. If interest is missing, the tax here is too low.",
  "q.foreign_interest_checked.name": "Large interest abroad",
  "q.foreign_interest_checked.prompt": "{document}: the interest is more than a tenth of the highest balance. Did you check both amounts?",
  "q.foreign_interest_checked.help": "Typical slips are a wrong decimal point, the amount of the deposit in place of its interest, or another currency.",
  "q.foreign_interest_checked.why": "Few bank accounts pay that much in one year.",
  "q.foreign_interest_checked.prompt.deposit": "{document}: by this entry the deposit runs from {first} to {last} and pays {percent}% a year. Is that so?",
  "q.foreign_interest_checked.help.deposit": "Compare the amount paid in, both days and the interest with the receipt. The interest is the amount for the whole term, not the rate and not the interest of one year.",
  "q.foreign_interest_checked.why.deposit": "For a deposit in this currency that rate would be unusual, or the term is longer than six years.",
  "q.interest_credits.name": "Days of the interest abroad",
  "q.interest_credits.prompt": "{document}: on which days of {year} was the interest credited, and how much each time?",
  "q.interest_credits.help": "The list of entries in the app of your bank shows each day. Enter the interest before tax. Together the days have to give the interest that you entered for the whole year.",
  "q.interest_credits.why": "You were a tax resident for only a part of the year. Interest from abroad is taxed here only from the first day of that part on.",
  "q.deposit_ended_early.name": "Deposit ended early",
  "q.deposit_ended_early.prompt": "{document}: did you take the money out before the last day of the deposit, or a part of it?",
  "q.deposit_ended_early.why": "The bank then pays less interest than it said at the beginning, and the yearly parts change with it.",
  "q.deposit_earlier_years.name": "Earlier years of the deposit",
  "q.deposit_earlier_years.prompt": "{document}: this deposit began in an earlier year. Did you declare a part of its interest on your US return for each year since then?",
  "q.deposit_earlier_years.help": "US tax law wants a part of the interest every year, although the bank pays only at the end. The earlier returns show it on Form 1040, line 2b.",
  "q.deposit_earlier_years.why": "Without the earlier parts, it is not settled how much belongs to {year}.",
  "q.deposit_earlier_years.option.declared": "Yes, for every year",
  "q.deposit_earlier_years.option.not_declared": "No, or not for every year",
  "q.deposit_earlier_years.option.not_resident_then": "I was not a US tax resident when it began",
  "q.deposit_money_after.name": "Money of the deposit that ended",
  "q.deposit_money_after.prompt": "{document}: this deposit ended in {year}. Where did the money go then?",
  "q.deposit_money_after.why": "Abroad it earns interest again, and the reports about accounts abroad count it where it was.",
  "q.deposit_money_after.option.long_deposit": "Into a new deposit abroad for more than one year",
  "q.deposit_money_after.option.long_deposit.hint": "Also when the bank renewed the old one by itself. The new deposit needs an entry of its own.",
  "q.deposit_money_after.option.account": "Into an account or a shorter deposit abroad",
  "q.deposit_money_after.option.account.hint": "Also when it was there only for a few days, and also in an account in somebody else’s name if the money is still yours. That account needs an entry too, with this money in its highest balance.",
  "q.deposit_money_after.option.left": "It was not in an account abroad after that",
  "q.deposit_money_after.option.left.hint": "For example moved to the US, spent, or given away on the same day.",
  "q.deposit_interest_in_account.name": "Interest of the deposit",
  "q.deposit_interest_in_account.prompt": "{document}: does the interest you entered for this account include the interest of a deposit that has an entry of its own here?",
  "q.deposit_interest_in_account.help": "When a deposit ends, its interest also stands in the list of the account the money went to. Look at the last day of the deposit.",
  "q.deposit_interest_in_account.why": "TaxFill counts that interest through the entry of the deposit. Counted twice, the tax here would be too high.",
  "q.deposit_in_balance.name": "Deposit in the balance",
  "q.deposit_in_balance.prompt": "{document}: do the balances you entered for this account include a deposit that was still running and has an entry of its own here?",
  "q.deposit_in_balance.prompt.ended": "{document}: is the money of the deposit that ended on December 31 in the balance of December 31 that you entered for this account?",
  "q.deposit_in_balance.prompt.both": "{document}: is a deposit that has an entry of its own here also in the balances you entered for this account? It can be one that was still running, or one that ended on December 31 and is in the balance of that day.",
  "q.deposit_in_balance.help.ended": "The deposit counts for that day through its own entry. In the balance of the account on that day, the same money would count twice.",
  "q.deposit_in_balance.help.both": "Each deposit counts through its own entry. Money that a deposit paid into the account when it ended on an earlier day is not meant: it belongs in the balance.",
  "q.deposit_in_balance.help": "Many apps show one sum for the account and its deposits. Money that a deposit paid into the account when it ended is not meant: it belongs in the balance.",
  "q.deposit_in_balance.why": "The reports about accounts abroad count each sum once. Counted twice, a report can look due that is not.",
  "q.foreign_accounts_over_day_limit.name": "Highest total abroad on one day",
  "q.foreign_accounts_over_day_limit.prompt": "Was there a day in {year} on which all your accounts abroad together held more than {limit}?",
  "q.foreign_accounts_over_day_limit.prompt.joint": "Was there a day in {year} on which all accounts abroad of you and your spouse together held more than {limit}?",
  "q.foreign_accounts_over_day_limit.help": "Add up in dollars what the accounts held on the same day. Money that moved from one account to another counts once. If you were a US tax resident for only a part of the year, only the days of that part count.",
  "q.foreign_accounts_over_day_limit.why": "The highest balances you entered add up to more than that, but they can be from different days. Form 8938 depends on the total of one day.",
} as const;
