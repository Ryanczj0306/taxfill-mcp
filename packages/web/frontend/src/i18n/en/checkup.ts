// What the calculator says: problem.<code>, note.<code>, op.<step>. Params: docs/dev/WEB_CONTRACT.md, "Text".
export const checkup = {
  // Words put into the sentences below
  "person.taxpayer": "you",
  "person.spouse": "your spouse",
  "person.unnamed": "person {n} on your list of dependents",
  "residency.resident": "tax resident",
  "residency.nonresident": "nonresident",
  "residency.dual_status": "dual status, part resident and part nonresident",
  "residency.unknown": "not settled yet",
  "treaty_income.dividends": "dividends",
  "treaty_income.interest": "interest",
  "treaty_income.royalties_industrial": "royalties for patents and trademarks",
  "treaty_income.royalties_film_tv": "royalties for films and television",
  "treaty_income.royalties_copyright": "royalties for copyrights",
  "treaty_income.capital_gains": "gains from selling investments",
  "oi_item.b": "B, the country where you claimed residence for taxes",
  "oi_item.c": "C, whether you ever applied for a green card",
  "oi_item.d1": "D1, whether you were ever a US citizen",
  "oi_item.d2": "D2, whether you ever had a green card",
  "oi_item.e": "E, your visa type on December 31",
  "oi_item.f": "F, changes of visa or immigration status",
  "oi_item.g": "G, the dates you entered and left the US",
  "oi_item.h": "H, your days in the US in the last three years",
  "oi_item.i": "I, earlier US tax returns",
  "oi_item.j": "J, whether the return is for a trust",
  "oi_item.k": "K, the method used to find the source of your pay",
  "oi_item.months_claimed": "L1(c), the months for which you claimed the treaty in earlier years",
  "oi_item.l2": "L2, whether another country taxed that income",
  "oi_item.l3": "L3, whether a Competent Authority decided on the claim",
  "oi_item.other": "one more item of that form",

  // Why there is no figure: something is open
  "problem.other": "Something here still needs a look. Code: {code}",
  "problem.question_open": "“{question}” is not answered yet.",
  "problem.question_unknown":
    "You answered “I don’t know” to “{question}”. The figures need an answer here. You can come back once you have found out.",
  "problem.answer_not_readable": "The saved answer to “{question}” cannot be read. Please answer it again.",
  "problem.answer_not_covered":
    "Your answer to “{question}” leads to rules that TaxFill does not work out. If the answer is what happened, a tax professional can work out this return.",
  "problem.facts_contradict":
    "Two things here do not fit together: {places}. Look at them again and change the one that is wrong.",
  "problem.possible_duplicate_document":
    "These look like the same paper, or like the same money shown twice: {documents}. Say whether they are different.",
  "problem.same_document_entered_twice":
    "You said these are the same paper: {documents}. Delete one of them, so that nothing is counted twice.",
  "problem.document_missing":
    "A document seems to be missing: Form {document_kind} for {owner}. Your answers or other documents point to it. Add it, or change the answer.",
  "problem.document_not_entered":
    "Form {document_kind} for {owner} is on your list, but its figures are not here yet. Type them in.",
  "problem.document_box_missing":
    "Box {box} of {document_id} is empty here. Look at the paper and fill it in. If it is blank there too, enter 0.",
  // The boxes where a 0 would be wrong: a broker may leave them blank (Instructions for Form 1099-B, box 5).
  "problem.document_box_missing.1099-B.1b":
    "Box 1b of {document_id} is empty here. If it is blank on the paper too, enter the day you bought it, from your own records, or VARIOUS if you bought on several days.",
  "problem.document_box_missing.1099-B.1e": "Box 1e of {document_id} is empty here. If it is blank on the paper too, the broker does not know the cost. Enter what you paid, from your own records. Do not enter 0 for a cost you do not know: the whole price would then count as gain. If these shares came from an employer, look at your answer about how you got them again: the cost is then worked out another way.",
  "problem.document_box_missing.1099-B.2_long_term":
    "On {document_id}, neither short-term nor long-term is checked in box 2. If neither is checked on the paper, check long-term if you held it for more than one year, and short-term if not.",
  "problem.document_box_missing.1099-B.12":
    "Box 12 of {document_id} is not checked here. Check it if it is checked on the paper. If it is not, the broker did not report the cost to the IRS: enter the letter for Form 8949, B if you held it for one year or less, E if longer.",
  "problem.document_box_missing.1042-S.10":
    "Box 10 of {document_id} is empty here. It is the tax that counts as already paid for you. Copy it from the paper. If it is blank there, add boxes 7a and 8 and take off box 9.",
  "problem.document_box_missing.W-2.15_state":
    "Box 15 of {document_id} is empty here. The state decides what a label in the box “Other” stands for, such as DI or PFML. Enter it from the paper. If it is blank there too, enter the state you worked in.",
  "problem.document_box_missing.W-2.20":
    "Box 20 of {document_id} is empty here. In California, box 19 can be state disability insurance (SDI), which counts as state tax, or your employer’s own plan (VPDI), which does not. Enter the name printed there. If there is none, your pay stub shows which one it was.",
  "problem.box_not_readable":
    "What is entered in box {box} of {document_id} cannot be used. Compare it with the paper and enter it again.",
  "problem.box_not_readable.1099-B.applicable_8949_checkbox":
    "The letter for Form 8949 on {document_id} cannot be used. It is A, B, D or E, or X when the broker does not know how long you held it. Compare it with the paper and enter it again.",
  "problem.document_box_missing.named": "“{box}” is empty here on {document_id}. Look at the paper and fill it in.",
  "problem.document_box_missing.current":
    "“{box}” is empty here on {document_id}. Look at the paper and fill it in. If there was no such amount in this period, enter 0.",
  "problem.document_box_missing.ytd":
    "“{box}” is empty here on {document_id}. Look at the paper and fill it in. If there was no such amount this year, enter 0. If the paper shows no total for the year, add up all the pay stubs of the year.",
  "problem.box_not_readable.named":
    "What is entered under “{box}” on {document_id} cannot be used. Compare it with the paper and enter it again.",

  // Why there is no figure: TaxFill does not cover it
  "problem.document_kind_not_covered":
    "TaxFill can keep Form {document_kind}, but it cannot work out a return with it yet.",
  "problem.document_kind_not_covered.split_year":
    "You were a nonresident for one part of the year and a resident for the other. In such a split year, TaxFill cannot work out a return with Form {document_kind} yet. A tax professional can help.",
  "problem.box_not_covered":
    "Box {box} of {document_id} has an amount that TaxFill does not work out. Check that it is in the same box on the paper.",
  "problem.box_not_covered.named":
    "{document_id} has an amount under “{box}” that TaxFill does not work out. Check that the paper has it in the same place.",
  "problem.document_owner_not_covered":
    "{document_id} belongs to {owner}. This return is only for you, so the figures cannot include it. On a separate return, take it out here.",
  "problem.w2_code_not_covered":
    "Box {box} of {document_id} has the code {w2_code}. TaxFill does not work out what follows from it. The back of the W-2 explains the code.",
  "problem.box_14_not_covered":
    "Box {box} of {document_id} has an entry that TaxFill does not know. Compare it with the paper, or ask the employer what it stands for. If it belongs to another state than the one in box 15, write that state first, for example “NJ DI”.",
  "problem.negative_amount":
    "Box {box} of {document_id} has a minus amount. TaxFill does not work out returns with one. Check the paper.",
  "problem.negative_amount.named":
    "{document_id} has a minus amount under “{box}”. TaxFill does not work out returns with one. Check the paper.",
  "problem.paystub_of_another_year":
    "The pay date on {document_id} is not in {year}. Compare it with the paper, or enter a pay stub from {year}.",
  "problem.paystub_does_not_show":
    "This return needs box {box} of the W-2, and a pay stub does not have it ({document_id}). TaxFill can go on when the W-2 is entered.",
  "problem.pay_schedule_not_covered":
    "TaxFill can work out the pay still to come only with regular pay days ({document_id}). It can go on when the W-2 is entered.",
  "problem.taxable_scholarship_not_covered":
    "TaxFill cannot work out a return with a taxable scholarship yet. On your Form 1042-S, box 1 is 16 (scholarship), and box 3a does not say that a treaty exempts it (code 04).",
  "problem.income_code_not_covered":
    "{document_id} has income code {income_code} in box 1. TaxFill does not work out this kind of income.",
  "problem.item_not_covered":
    "You said this happened in the year: {item}. TaxFill does not work that out yet, so it shows no figure rather than one that leaves it out.",
  "problem.item_not_covered.interest_or_dividends":
    "You said there was interest or a dividend without a form here. If it is from a bank abroad, add it on the documents page as “Foreign bank interest”. Small interest from a US bank can go in as a Form 1099-INT. Then take the tick off here. TaxFill does not work out anything else of this kind without its form.",
  "problem.property_sale_not_covered":
    "You sold a home, land or other property. For a US tax resident a gain counts even when the property is abroad, and a home you lived in can be partly or fully exempt. TaxFill does not work that out yet, so it shows no figure.",
  "problem.year_not_covered": "TaxFill does not work out returns for {year} here.",
  "problem.year_not_over": "{year} is not over yet, so its figures can still change.",
  "problem.residency_not_settled":
    "It is not settled yet whether you were a tax resident or a nonresident. That decides the form. The page “Tax residency” shows what is still open.",
  "problem.residency_not_covered": "Your tax status for the year is: {residency}. This calculation does not cover it.",
  "problem.pay_without_w2_not_covered": "TaxFill cannot work out this return without pay from an employer that is on a Form W-2.",
  "problem.pay_paper_missing":
    "You had a job in {year}, but its pay is not here yet. Enter the Form W-2. If it has not come, enter your latest pay stub.",
  "problem.left_before_year_end":
    "Your time in the US seems to end on {last_day}. Your tax residency may have ended then too, which splits the year. TaxFill does not work that out. A tax professional can help.",
  "problem.section_6013_election_not_covered":
    "Another program recorded here that you and your spouse chose to be treated as tax residents (section 6013). The record does not say which kind of choice it was, so TaxFill cannot work with it.",
  "problem.joint_statement_unknown":
    "It is not known whether this joint return, or one of an earlier year, had the signed statement that a couple needs when one spouse was not a tax resident for all of the year. Without the answer there is no figure.",
  "problem.filing_status_not_covered":
    "TaxFill does not work out this return with the filing status “{filing_status}”. For a nonresident it covers only Single and Married filing separately.",
  "problem.dependents_not_covered":
    "TaxFill does not work out dependents on this kind of return. For a nonresident they matter mainly for people whose home is in Canada, Mexico, South Korea or India.",
  "problem.dependents_of_a_dependent_not_covered":
    "Someone can claim you as a dependent, so you cannot list dependents yourself. Look at both answers again.",
  "problem.claimed_as_dependent_not_covered":
    "A nonresident who someone else can claim as a dependent has a rule of their own, and TaxFill does not work it out.",
  "problem.age_65_not_covered":
    "For someone aged 65 or older, this kind of return has an extra deduction that TaxFill does not work out.",
  "problem.unlisted_child_not_covered":
    "A child lived with you who is not on your list. That can change your filing status, and TaxFill does not work it out.",
  "problem.child_elsewhere_not_covered":
    "{person} did not live with you for more than half of the year. Rules for parents who live apart may apply, and TaxFill does not work them out.",
  "problem.spouse_not_resident_all_year":
    "Your spouse was not a tax resident for all of the year. A joint return then takes a choice that both of you make, and by what is entered here there is none.",
  "problem.community_property_not_covered":
    "In a community property state, each spouse or registered domestic partner can have to report half of the other’s pay. TaxFill does not work that split out.",
  "problem.itemizing_may_be_larger":
    "The costs you entered may come to more than the standard deduction. TaxFill cannot tell yet, so it shows no figure. Fill in the amounts of those costs.",
  "problem.itemized_deductions_not_covered":
    "TaxFill cannot work out the itemized deductions (Schedule A) from these amounts.",
  "problem.other_itemized_not_covered":
    "You entered an amount under “Another deductible cost”. TaxFill cannot tell which rule applies to it. Set it to 0 to see the figures without it.",
  "problem.mortgage_interest_limit_not_covered":
    "Only part of the mortgage interest can be deducted. The worksheet for that is in IRS Publication 936, and TaxFill does not work it out.",
  "problem.mortgage_interest_limit_while_married":
    "By your answer, only part of the mortgage interest can be deducted. The worksheet for that is in IRS Publication 936, and TaxFill does not work it out. The limit here is $375,000 of debt, or $500,000 for a loan from before December 16, 2017, because you are married and file without your spouse. Publication 936 and the instructions for Schedule A name these limits only for Married filing separately. Going by those words alone, the limits would be $750,000 and $1,000,000. All of the interest could then count if your debt is below that and the whole loan was used for the home.",
  "problem.gifts_of_property_not_covered":
    "Gifts of things worth more than $500 need Form 8283, which TaxFill does not cover.",
  "problem.gifts_over_limit_not_covered":
    "Your gifts are large compared with your income. Limits can then apply that TaxFill does not work out.",
  "problem.charity_limit_not_covered":
    "Your gifts are more than 20% of your income. A limit can then apply that TaxFill does not work out for a nonresident.",
  "problem.state_tax_limit_not_covered":
    "Your state and local tax is above the limit for this deduction, or your income lowers that limit. TaxFill does not work that out on this kind of return.",
  "problem.excess_deferral_possible":
    "The W-2s show more money put into a 401(k) or similar plan than the yearly limit seems to allow. Compare box 12 with the papers. If the amounts are as printed, ask the plan soon how to take the extra out.",
  "problem.trump_account_contributions_over_limit":
    "The W-2s show more from the employer for a Trump account (box 12, code TA) than the yearly limit. The part above it is taxed, and TaxFill does not work that out.",
  "problem.excess_social_security_not_covered":
    "Several employers together withheld more Social Security tax than the yearly limit. In a split year TaxFill does not work out how you get it back.",
  "problem.savers_credit_may_be_due":
    "You put money into a retirement plan, and your income may allow the Saver’s credit (Form 8880). TaxFill does not work out this credit, so it shows no figure rather than one that leaves it out.",
  "problem.eic_after_disallowance_not_covered":
    "The IRS once turned down your earned income credit. Taking it again needs Form 8862, which TaxFill does not cover.",
  "problem.credit_after_disallowance_not_covered":
    "The IRS once turned down a credit for children or college. Taking it again needs Form 8862, which TaxFill does not cover.",
  "problem.federal_public_benefit_undecided":
    "{amount} of your credits is more than the income tax on this return. The IRS pays that part only if you, or your spouse on a joint return, are a US citizen, a US national or a “qualified alien”, such as a green card holder. TaxFill shows no figure until that is settled.",
  "problem.alternative_minimum_tax_not_covered":
    "Another way of figuring tax, the Alternative minimum tax (Form 6251), may apply. TaxFill does not work it out.",
  "problem.alternative_minimum_tax_while_married":
    "Another way of figuring tax, the Alternative minimum tax (Form 6251), may apply. TaxFill does not work it out. For this tax the law still sees you as married and filing without your spouse, although your filing status is Head of household. So the income free of this tax, called the exemption, is at most {exemption}. Form 6251 lists {amount} for Head of household. Going by those words alone, the form may show no tax.",
  "problem.child_unearned_income_tax_not_covered":
    "Because of your age and your interest or dividends, part of the tax may follow your parents’ rate (Form 8615). TaxFill does not work that out.",
  "problem.interest_adjustments_not_covered": "Your interest needs an adjustment that TaxFill does not work out.",
  "problem.dividend_adjustments_not_covered": "Your dividends need an adjustment that TaxFill does not work out.",
  "problem.nondividend_over_basis_not_covered":
    "Payments in box 3 of Form 1099-DIV went above what the shares cost. That part is taxed as a gain, and TaxFill does not work it out.",
  "problem.sales_adjustments_not_covered":
    "Some of your sales need an adjustment, for example of the cost. TaxFill does not work that out.",
  "problem.sales_not_covered":
    "TaxFill cannot work out the sales on {documents} from the boxes entered. If the paper lists several sales, enter each one with its dates, proceeds and cost.",
  "problem.sale_in_another_year":
    "A sale on {document_id} has a date in another year. Check the date. If it is as printed, the sale belongs on the return for that year.",
  "problem.share_paper_not_clear":
    "Two papers of the same day fit the sale on {document_id}, and the broker’s cost fits neither. TaxFill cannot tell which shares were sold. The broker’s list of the sold shares can show it.",
  "problem.share_cost_not_shown":
    "Nothing here shows the adjusted cost of the shares on {document_id}. Look for the broker’s pages after Form 1099-B, or for the confirmation of the day you got the shares. Ask the broker if you cannot find them.",
  "problem.share_source_not_covered":
    "TaxFill does not work out how the shares on {document_id} came to you. If they came in several ways, enter each kind as a sale of its own.",
  "problem.small_company_shares_not_covered":
    "The gain on {document_id} may be partly or fully free of tax because the shares were from a small company. TaxFill does not work that out. A tax professional can help.",
  "problem.section_83b_copy_needed":
    "For the shares on {document_id} you sent a section 83(b) election. Without its copy, their cost cannot be known. Ask the employer, who should have one, then change the answer.",
  "problem.option_kind_not_clear":
    "No paper shows which kind of option the shares on {document_id} came from. An incentive option (ISO) comes with Form 3921, and one of the ordinary kind with code V in box 12 of the W-2. Add the paper, or ask the employer.",
  "problem.option_shares_not_all_sold": "{document_id} has {shares} shares, and {sold} of them are on the sales you entered. You answered that you kept none. Add the missing Form 1099-B, or change the answer.",
  "problem.lot_with_a_loss_in_a_total":
    "{document_id} adds up several sales, and at least one of them was at a loss. Enter each sale on its own, with its dates, amounts and cost.",
  "problem.share_lots_apart":
    "What you paid for the shares on {document_id} cannot be told from the entries. Enter each sale on its own, with its dates and the cost in box 1e, and add Form 3921 or 3922.",
  "problem.share_costs_disagree":
    "For the shares on {document_id} you entered an adjusted cost of {adjusted}. Form 3921 or 3922 gives {worked}. Look at both again and change the one that is wrong.",
  "problem.incentive_shares_kept_not_covered":
    "You used an incentive stock option (ISO) and kept shares past the end of that year. That can bring the alternative minimum tax (Form 6251), and TaxFill does not work it out for these shares. A tax professional can help.",
  "problem.share_pay_from_abroad_not_covered":
    "Part of the pay in the shares on {document_id} was for work outside the US. The rules do not say clearly what then counts as their cost, so TaxFill does not work out this sale. A tax professional can help.",
  "problem.share_pay_not_on_w2": "Of the pay from the shares on {document_id}, {amount} is on no W-2 by your entries. The employer has to put this pay on the W-2. Look for it again. The adjusted cost may also hold a loss from another sale of the same year (wash sale). That loss is not pay. Then enter the adjusted cost without it, and TaxFill adds it itself. Only if pay is really missing, ask the employer for Form W-2c, which changes a W-2.",
  "problem.share_pay_not_on_w2.paystub": "Of the pay from the shares on {document_id}, {amount} is not on your pay stub by your entries. The employer has to put this pay on the W-2 of the year. The adjusted cost may also hold a loss from another sale of the same year (wash sale). That loss is not pay. Then enter the adjusted cost without it, and TaxFill adds it itself. If pay is really missing, look at a newer pay stub, or ask the employer when it will be there.",
  "problem.share_pay_over_w2":
    "By your answer, {amount} of pay in the shares on {document_id} is in box 1 of the W-2. This kind of pay is never in box 5, and by the boxes there is room for only {room}. Look at the W-2 again and change what is wrong.",
  "problem.loss_replaced_in_ira_not_covered":
    "The shares on {document_id} were sold at a loss, and new ones were bought in an IRA. TaxFill does not work out this case. A tax professional can help.",
  "problem.wash_sale_chain_not_covered": "The loss on {document_id} moves into the shares on {other}. The days of these sales do not say for sure how and when it counts, so TaxFill does not guess. A tax professional can help.",
  "problem.days_of_an_earlier_year_not_covered": "A loss that moved into the shares on {document_id} already held one from a sale in an earlier year (wash sale). The days of the shares sold then count for these too, and no paper here has them. The tax depends on whether they add up to more than a year, so TaxFill gives no figure. A tax professional can work it out with the papers of that year.",
  "problem.split_around_loss_not_covered": "The company split its shares on {date}, between the sale at a loss on {document_id} and a day on which new shares came or were sold. No rule says clearly how to match the shares then, so TaxFill does not work out this case. A tax professional can help.",
  "problem.last_year_loss_in_some_new_shares_not_covered": "By your answer about {document_id}, {shares} of the {came} shares that came on {date} took over a loss from a sale in the year before (wash sale). Those shares cannot take over a loss of this year, and the others can. TaxFill works this out only where all shares of a day took over a loss, or none did. If all {came} took one over, or none did, change your answer. If not, a tax professional can help.",
  "problem.last_year_loss_in_some_shares": "Only some of the shares on {document_id} hold a loss from a sale in an earlier year (wash sale). How much counts now depends on what each share cost, so TaxFill gives no figure for all of them together. If the broker’s list shows the shares with that loss apart, enter them as a sale of their own. If not, a tax professional can help.",
  "problem.other_shares_day_outside": "For the sale on {document_id} you entered other shares of {date}. Only the days from {first} to {last} count for it. Check the day.",
  "problem.other_shares_differ": "For {date} you entered one number of other shares for the sale on {document_id}, and another number for the sale on {other}. They are the same shares. Change the number that is wrong.",
  "problem.deferred_share_pay_not_covered":
    "Code GG or HH in box 12 of the W-2 says that the tax on some shares was put off to a later year. TaxFill does not work out sales of shares beside that. A tax professional can help.",
  "problem.stay_under_a_year_not_covered":
    "You came for a year or less and sold shares. Whether the gain is taxed in the US then depends on more than TaxFill asks. A tax professional can help.",
  "problem.too_many_sales":
    "There are more sales than the five rows on Schedule NEC. TaxFill does not write the extra statement.",
  "problem.schedule_b_not_covered":
    "This return needs Schedule B, the list of interest and dividends. TaxFill does not work it out for this kind of return.",
  "problem.foreign_account_income_not_covered": "By your answer, there is or may be more in your accounts abroad than bank deposits. Funds, wealth management products, shares and insurance have US tax rules of their own, often with Form 8621. TaxFill does not work them out, and as plain interest the figure would be wrong. Look up what it is in the app of the bank, or ask a tax professional.",
  "problem.foreign_trust_not_covered":
    "A trust outside the US can need extra forms, such as Form 3520, with high penalties for leaving them out. Ask a tax professional.",
  "problem.foreign_tax_credit_not_covered":
    "The credit for your foreign tax needs Form 1116, which TaxFill does not cover. Without the credit, TaxFill can go on; that is your choice.",
  "problem.tips_beyond_box_7_not_covered":
    "The tips entered for {person} are more than box 7 of the W-2. For the rest, the return needs records or a form that TaxFill does not cover.",
  "problem.tips_beyond_code_tp_not_covered":
    "The tips entered for {person} are more than the W-2 shows in box 12 with code TP. For the rest, the return needs records or a form that TaxFill does not cover.",
  "problem.too_many_employers_not_covered":
    "Schedule 1-A has room for five employers, and there are more for this: {item}. TaxFill does not write the extra page.",
  "problem.tips_over_wage_base_not_covered":
    "Pay is above the yearly limit for Social Security tax ({person}), so box 7 can leave out some tips. TaxFill does not work out this case.",
  "problem.care_benefits_on_separate_return_not_covered":
    "The W-2 shows money for dependent care (box 10). On a separate return the tax-free part depends on your spouse’s pay, and TaxFill does not work that out.",
  "problem.care_benefits_over_limit_not_covered":
    "Box 10 of the W-2 ({person}) is above the yearly limit. TaxFill does not work out how the extra part is taxed.",
  "problem.care_for_unlisted_person_not_covered":
    "You paid for care, but none of the people on your list had care costs. Add the person, or change the answer about child care.",
  "problem.separated_spouse_care_not_covered":
    "Some people who live apart from their spouse can take the care credit on a separate return. TaxFill does not work out that case.",
  "problem.student_or_disabled_spouse_not_covered":
    "For the care credit, a spouse who studies full time or cannot care for themselves can count as having earned some pay ({person}). TaxFill does not work that out.",

  // Why there is no figure: nonresidents and split years
  "problem.treaty_claim_not_covered":
    "TaxFill does not work out the treaty claim you chose. It covers pay and scholarships of students, for the countries it has on file. A tax professional can work out other claims.",
  "problem.treaty_status_changed":
    "Your visa status changed during the year. TaxFill does not work out this treaty claim for only part of a year.",
  "problem.treaty_amount_over_limit":
    "A Form 1042-S shows more exempt pay than the treaty allows for a year. Ask the employer or school about the form. It may have to be corrected.",
  "problem.treaty_time_limit_over":
    "Your country’s treaty covers a student only for a limited number of years, and that time is over by your answers. Look at the answer again, or choose not to claim it.",
  "problem.treaty_rate_not_covered":
    "TaxFill has no treaty rate on file for this income: {income}. Choose not to claim the treaty rate, or ask a tax professional.",
  "problem.treaty_gain_exemption_not_covered":
    "Some treaties leave gains from selling investments untaxed, with exceptions. TaxFill does not work out this claim.",
  "problem.dividend_source_not_covered":
    "Some of your dividends did not come from US companies. TaxFill does not work out those on a nonresident return.",
  "problem.interest_not_covered":
    "For a nonresident, TaxFill works out only bank interest, and Treasury interest with Form W-8BEN on file. {document_id} has other interest.",
  "problem.royalty_not_covered": "TaxFill does not work out this kind of royalty for a nonresident.",
  "problem.investment_income_not_covered":
    "You have interest, dividends, royalties or sales, and this calculation is only for pay and scholarships.",
  "problem.no_investment_income":
    "This calculation is for nonresidents with investment income, and you have entered none.",
  "problem.first_year_choice_made":
    "You made the First-Year Choice, so the year is split in two and this calculation for a full nonresident year does not fit.",
  "problem.first_year_choice_not_available":
    "By your days in the US, this return could not make the First-Year Choice. Look at the days again, and at your answer about that choice.",
  "problem.first_year_choice_waits":
    "It is too early for a return with the First-Year Choice. It can be sent on {day} at the earliest, if the stay in the US goes on without a break up to that day. Until then, Form 4868 keeps the time if it is sent by the due date. Pay the tax that it shows with it: the choice can depend on that payment.",
  "problem.first_year_choice_waits.open":
    "It is too early for a return with the First-Year Choice. It can be sent only after the day test for the following year is met, and that day is not known yet. Until then, Form 4868 keeps the time if it is sent by the due date. Pay the tax that it shows with it: the choice can depend on that payment.",
  "problem.first_year_choice_waits.late":
    "It is too early for a return with the First-Year Choice. It can be sent on {day} at the earliest, if the stay in the US goes on without a break up to that day.",
  "problem.first_year_choice_waits.open_late":
    "It is too early for a return with the First-Year Choice. It can be sent only after the day test for the following year is met, and that day is not known yet.",
  "problem.first_year_choice_year_not_covered":
    "TaxFill does not work out a return of your own with the First-Year Choice for {year} yet. That does not mean that the choice is closed to you.",
  "problem.dual_status_not_covered":
    "TaxFill cannot work out this split year with these amounts, for example because an extra tax on investment income applies. A tax professional can help.",
  "problem.internal_check_failed":
    "TaxFill’s own check of {form} failed, so it shows no figure at all. This is a fault in TaxFill, not in your answers. You can report it without sending any of your data.",
  "problem.treaty_exempt_pay_not_settled":
    "You claim that a treaty leaves part of your pay untaxed. The IRS texts do not settle how that pay counts here: {about}. So TaxFill shows no figure.",

  // Notes beside the figures
  "note.other": "There is one more note about these figures. Code: {code}",
  "note.underpayment_penalty_not_figured":
    "By these figures you owe $1,000 or more. A penalty for paying too little during the year (line 38, Form 2210) may be added. TaxFill does not work it out. The IRS can work it out and send a bill.",
  "note.one_employer_withheld_too_much_social_security":
    "One employer withheld more Social Security tax than the yearly limit ({document_id}). That does not come back through the return. Ask the employer for it.",
  "note.year_not_over_yet":
    "The year still runs until {until}, so these figures are an estimate. They count on what you entered to stay as it is. If you are in the US today, they count on you staying, except for the trips you entered.",
  "note.projected_from_paystub":
    "There is no W-2 yet, so the figures use {documents}: the pay and tax of the year so far, and the same again for each pay day still to come. Enter the W-2 when it arrives, and it takes the place of the pay stub.",
  "note.newer_paystub_exists":
    "There have been pay days since the pay date on {documents}. With the figures of the latest pay stub, the estimate comes closer.",
  "note.pay_days": "Pay days added: {count} ({dates}).",
  "note.pay_days.passed": "Of the pay days added here, {count} have passed.",
  "note.pay_days.none": "No pay day is left in the year.",
  "note.drafts_used":
    "The IRS has not finished all forms and instructions for this year. The figures on {forms} use drafts, so they can still change.",
  "note.work_authorization_not_answered":
    "Page 1 of the return asks whether you are a US citizen, a US national or allowed to work in the US. That is not answered here, so TaxFill left the box empty. It changes no amount.",
  "note.main_home_not_answered":
    "Page 1 of the return has a box to check if your main home, and your spouse’s on a joint return, was in the US for more than half of the year. That is not answered here, so TaxFill left the box empty. It changes no amount here.",
  "note.federal_public_benefit_not_paid":
    "{amount} of your credits is left out (Schedule 3-A). It is more than your income tax, and the IRS pays that part only if you, or your spouse on a joint return, are a US citizen, a US national or a “qualified alien”, such as a green card holder. What counts is the day you first claim these credits. A change of status after that day does not bring the amount back for this year. If you expect such a change, you can also leave these credits off at first and claim them later on an amended return (Form 1040-X), within the time allowed for it. Then the whole credit is left off at first, also the part that lowers your tax now. A tax professional can say what is better for you.",
  "note.treaty_exemption_not_claimed":
    "Your country has a tax treaty that may cover some of your income. The figures do not use it. Whether to claim it is your decision.",
  "note.treaty_not_checked":
    "TaxFill has no treaty on file for your country, so it did not check one. IRS Publication 901 lists the treaties.",
  "note.treaty_green_card_not_checked":
    "Some tax treaties still leave part of a student’s pay untaxed after the student has become a tax resident, also with a green card. One of them is the treaty with China. TaxFill does not know your citizenship, so it did not check this. IRS Publication 519 explains it.",
  "note.treaty_teacher_not_checked":
    "Your country’s tax treaty can exempt a teacher’s or researcher’s pay for a limited time. An H-1B or O-1 visa does not show whether you are one, so TaxFill did not check this. If you taught or did research at a university or a similar institution, see IRS Publication 901.",
  "note.closer_connection_not_considered":
    "If you were in the US for fewer than 183 days this year and kept closer ties to another country, you may still count as a nonresident (Form 8840). The figures do not consider that.",
  "note.capital_loss_left_for_next_year":
    "Not all of your loss from sales could be used this year. Left for next year: {short_term} short-term and {long_term} long-term. Keep a note of it.",
  "note.share_cost": "The cost of the shares on {document_id} is {cost} here: {parts}.",
  "note.share_cost.paid": "{amount} that you paid",
  "note.share_cost.pay": "{amount} that was taxed as pay",
  "note.share_cost.on_return": "{amount} of pay that no W-2 has and that this return adds",
  "note.share_cost.added": "{amount} of loss from another sale (wash sale)",
  "note.share_cost.and": ", and ",
  "note.share_cost.each": "That is {amount} for each share. Compare it with the value on the day you got them.",
  "note.share_cost.printed": "The broker’s form shows {amount}.",
  "note.share_cost.no_cost": "The broker’s form shows no cost.",
  "note.share_paid_is_whole_cost": "For the shares on {document_id}, what you paid, {paid}, is their whole cost here. So nothing of it was taxed as pay. Check that you paid this yourself, and that it is not the value of the shares.",
  "note.share_pay_over_label": "By your answers, the pay from the shares you sold ({documents}) comes to {amount}, and the W-2 shows only {printed} for it. If less was taxed as pay, the cost here is too high and the tax too low. Look at both again.",
  "note.order_of_sales_can_matter": "Several sales of {date} had a loss, and new shares took only a part of it: {documents}. Which loss counts now depends on the order of the trades. TaxFill goes by the order in which you got the shares. If the broker’s confirmations show another order for that day, ask a tax professional.",
  "note.last_year_loss_not_added": "By your answer, the shares on {document_id} took over a loss from a sale in the year before (wash sale). TaxFill has not added that loss. Look whether the cost has it already. If not, the tax comes out too high. If you entered an adjusted cost, you can add the loss there.",
  "note.new_shares_taken_last_year": "By your answer about {document_id}, all {shares} shares that came on {date} took over a loss from a sale in the year before (wash sale). TaxFill therefore moves no loss of this year into them. Check that the Form 8949 for the year before has that loss, with code W. If it was a sale of this year, the tax here can be too low.",
  "note.earlier_loss_can_hold_pay":
    "For {document_id}, you entered {amount} as the loss from a sale in an earlier year. But box 1e is only {room} above what the shares were worth on the day you got them. The rest of your amount can be the discount of the plan, and that is in the cost already. Counted twice, it makes the tax too low. Look again at box 1g of the Form 1099-B for the year of that sale.",
  "note.earlier_loss_can_hold_this_year":
    "For {document_id}, you entered {amount} as the loss from a sale in an earlier year. But box 1g on {other} has {printed} of a sale of this year (wash sale), and the broker can have added that to box 1e too. TaxFill works that loss out itself. If it is in your amount, it counts twice, and the tax comes out too low. Look again at box 1g of the Form 1099-B for the year of that sale.",
  "note.term_by_the_days":
    "Box 2 on {document_id} says long-term, but by the dates the shares were held for a year or less. TaxFill goes by the dates. If a loss from a sale in an earlier year moved into these shares (wash sale), the days of the shares sold then count too. The tax on a gain can then be lower than it is here.",
  "note.new_shares_in_a_total": "TaxFill takes the other shares you entered for {document_id} as kept, so the loss that moved into them does not count this year. If you sold some of them within a total ({documents}), part of the loss does count. Then enter the sales in that total one by one, or the tax comes out too high.",
  "note.share_cost_far_from_price": "For the shares on {document_id}, the adjusted cost is {adjusted}, and they were sold for {amount}. That is far apart. Check that you entered the cost of just this sale: not that of the whole statement, and not that of one share.",
  "note.list_of_lots_needed":
    "{document_id} adds up several sales. A list with the dates, amounts, cost and adjustment of each one has to go with the return. The broker’s pages can serve if they show the same as the columns of Form 8949. TaxFill does not write this list.",
  "note.share_price_fell_or_split":
    "One share on {document_id} was worth {value} when you got it and was sold for {price}. If the company split its shares in between, the cost here is too high. Check the answer about a stock split.",
  "note.form_3922_box_8_worked_out":
    "Box 8 of {document_id} is empty. By the other boxes, the price on the first day of the plan’s period was {price} a share, and the figures use that.",
  "note.share_pay_added": "Of the pay from the shares you sold ({documents}), {amount} is on no W-2. It is still taxed, so it is added on Schedule 1, line 8k, and it counts in the cost. Ask the employer first whether a corrected W-2 (Form W-2c) will come. If that one has the amount, change your answer.",
  "note.share_pay_added.paystub": "Of the pay from the shares you sold ({documents}), {amount} is not on your pay stub. It is still taxed, so it is added on Schedule 1, line 8k, and it counts in the cost. When the W-2 comes, look whether it has the amount, and change your answer then.",
  "note.share_pay_may_be_on_w2":
    "By your answer, no W-2 has the pay of {amount} from the shares on {document_id}. But box 1 is higher than box 5 by just this amount. It may be in box 1 already, and then it is taxed twice here. Ask the employer.",
  "note.share_loss_rests_on_answer": "{amount} of the loss on {document_id} counts only if no more shares of this company came to you from {first} to {last} than those on your papers and in your answers. RSUs that vest in that time count too.",
  "note.share_pay_rests_on_answer": "The pay from the option shares on {document_id} is {amount} lower here because they were sold for less than they were worth when you got them. That holds only if no more shares of this company came to you from {first} to {last} than those on your papers and in your answers.",
  "note.wash_sale_keep":
    "A loss of {amount} on {document_id} does not count now. It moves into the cost of {shares} other shares, and those count as held {days} days longer. Keep a note of it for the day you sell them.",
  "note.wash_sale_keep.no_days": "A loss of {amount} on {document_id} does not count now. It moves into the cost of {shares} other shares. Keep a note of it for the day you sell them.",
  "note.wash_sales_worked_out":
    "TaxFill works out the wash sales itself. The loss that does not count now is {amount} here, and box 1g has {printed} ({documents}). It is not lost: it is in the cost of the new shares.",
  "note.bought_loss_without_wash_sale":
    "A loss of {amount} on shares you bought yourself counts here ({documents}). If an employer also gives you shares of this company, part of it may not count now. The employer can have another name, as Google and Alphabet do. Then change the answer about how you got the shares.",
  "note.broker_loss_not_in_cost":
    "Box 1g of {other} shows a wash sale loss. By your answer, {amount} of it is not in the cost of the shares on {document_id}. If the broker did add it there, it counts twice here and the tax is too low. Compare the cost once more.",
  "note.loss_told_not_in_cost":
    "Other sales had a loss, and TaxFill has worked out itself where it goes (wash sale). By your answers, up to {amount} of it is not in the broker’s cost of the shares sold on {documents}. The broker may have added it there even if box 1g is empty. Then it counts twice here and the tax is too low. If the shares came from an employer, compare the adjusted cost with what they were worth on the day you got them. If you bought them yourself, compare box 1e with what you paid.",
  "note.broker_loss_taken_out": "By your answer, TaxFill has taken the loss of {amount} from another sale out of the adjusted cost for {document_id}. That leaves {cost}, and it should be what all these shares were worth on the day you got them. If they were worth more, the adjusted cost did not have the loss, and the tax comes out too high. Then change the answer to 0.",
  "note.adjusted_cost_below_box_1e": "The adjusted cost for {document_id} is {adjusted}, and box 1e has more: {printed}. Box 1e can hold a loss from another sale (wash sale) that the adjusted cost lacks. Then the tax comes out too high. If so, add that loss to the adjusted cost.",
  "note.earlier_loss_not_asked":
    "The adjusted cost for {document_id} may hold a loss from a sale in an earlier year (wash sale). That is possible if you sold shares of this company at a loss within 30 days before or after you got these. The W-2 shows enough pay for the whole cost, so TaxFill did not ask, and it treats the cost as pay. With such a loss, the days of the shares sold then count too, so long-term and short-term can be wrong here. If only some of these shares took over the loss, the tax can also come out too low. Look at box 1g of the Form 1099-B for the year of that sale.",
  "note.loss_under_a_gain":
    "All shares on {document_id} together have no loss. But their cost may hold a loss from a sale in an earlier year (wash sale), and it may be in only some of these shares. Those shares can then have a loss of their own. If you also got other shares of this company from {first} to {last}, that loss may not count now, and the tax here can be too low. TaxFill did not ask about this. The broker’s list shows what each share cost.",
  "note.days_of_an_earlier_year_missing": "A loss that moved into the shares on {document_id} already held one from a sale in an earlier year (wash sale). The days of the shares sold then count for these too, and no paper here has them. TaxFill treats the shares as held for a year or less. The tax for this year is the same either way. If a loss is left for next year, it can be long-term.",
  "note.wash_sale_smaller_than_box_1g":
    "Box 1g of {document_id} shows a wash sale loss of {printed}, and with the adjusted cost it is {amount}. A statement that explains the difference goes with the return. TaxFill writes it.",
  "note.care_provider_needed":
    "The care credit also needs the name, address and tax ID of whoever gave the care (Form 2441, Part I). Without them the IRS can turn it down.",
  "note.care_statement_needed": "Form 2441 has room for three people. The others go on a statement you attach.",
  "note.child_credit_income_too_high":
    "Your income is too high for the Child tax credit and the Credit for other dependents, so they are 0 here.",
  "note.dependents_statement_needed": "The form has room for four dependents. The others go on a statement you attach.",
  "note.education_credits_income_too_high": "Your income is too high for the education credits, so they are 0 here.",
  "note.education_credits_need_a_work_number":
    "From 2026 on, the education credits need a Social Security number that is valid for work. By your answers there is none, so they are 0 here. On a joint return the number of one spouse is enough.",
  "note.student_needs_a_work_number":
    "From 2026 on, the school costs of a dependent bring a credit only when the dependent has a Social Security number that is valid for work. By your answers {person} has none, so these costs are left out.",
  "note.school_not_eligible":
    "The school costs of {person} are left out, because by your answer students of that school cannot get US federal student aid.",
  "note.student_needs_a_number":
    "The school costs of {person} are left out. An education credit needs a US tax ID of the student, and by your answers there is none.",
  "note.education_credits_not_for_a_dependent":
    "Someone claims you as a dependent, so you cannot take the education credits. The person who claims you may be able to.",
  "note.education_credits_not_on_separate_return":
    "Education credits are not allowed on a separate return of a married person.",
  "note.care_credit_needs_a_joint_return":
    "The child care credit is only for unmarried people and for couples on a joint return. Your spouse was a nonresident. That can open the filing status Head of household, but not this credit, so it is left out. After six months apart it is open only to someone who paid more than half of the cost of the home in which the person cared for lived.",
  "note.care_costs_left_out":
    "What you paid for care brings no credit here. It counts only for a dependent child under 13 or for someone who lived with you and cannot care for themselves, and not when it was paid to your spouse, the child’s other parent, your own child under 19, or somebody who can be your dependent.",
  "note.education_credits_need_a_joint_return":
    "The education credits are not open to you, because your spouse was a nonresident and you do not file a joint return.",
  "note.deductions_need_a_joint_return":
    "The deductions for tips, overtime and people aged 65 or older are 0 here. A married person gets them only on a joint return, and Head of household does not change that.",
  "note.student_loan_interest_needs_a_joint_return":
    "Student loan interest is not deducted here. The law gives this deduction to a married person only on a joint return, and Head of household does not change that. The form’s instructions name only Married filing separately. Going by those words alone, {amount} could be deducted.",
  "note.unmarried_by_law_on_separate_return":
    "For some rules the law counts you as unmarried: you lived apart from your spouse for the last six months and paid more than half of the cost of the home in which your child lived. The form has no place for this. Several of you support the child, so Head of household is not open. The instructions go by the box Married filing separately, and so do the figures here. By the law you could have a standard deduction also when your spouse itemizes, and deductions and credits that a separate return leaves out, for example for student loan interest. Ask a tax professional before you claim one of them.",
  "note.capital_loss_limit_while_married":
    "You are married and file without your spouse, so a loss from sales lowers your other income by at most $1,500 a year. Schedule D names this limit only for Married filing separately. Going by those words alone, you could use {amount} this year. What is not used goes on to next year.",
  "note.itemized_limits_while_married":
    "You are married and file without your spouse, so two limits among the itemized deductions are half as high: the one for state and local taxes and, from 2026 on, the income from which mortgage insurance counts less. The instructions for Schedule A name these limits only for Married filing separately. Going by those words alone, your itemized deductions could be up to {amount}.",
  "note.standard_deduction_while_married":
    "There is no standard deduction here, because your spouse itemizes. For this rule the law still sees you as married and filing without your spouse, although your filing status is Head of household. The form names the rule only for Married filing separately. Going by those words alone, the standard deduction would be {amount}.",
  "note.age_amount_while_married":
    "The part of the standard deduction for age 65 or blindness is the lower one for married people here, because the law still sees you as married although your filing status is Head of household. The chart in the form’s instructions has the higher part for every Head of household. By that chart the standard deduction would be {amount}.",
  "note.spouse_age_as_head_of_household":
    "Your standard deduction is larger because your spouse is 65 or older or blind, had no income and is nobody’s dependent. The law allows this on any return without the spouse, and IRS Publication 501 says so too. The instructions for Form 1040 say not to check the boxes for the spouse as Head of household. Going by those words, the standard deduction would be {amount}. The IRS may ask about these boxes or take the extra amount off.",
  "note.medicare_tax_limit_while_married":
    "The Additional Medicare Tax (Form 8959) starts at $125,000 of pay here, because for this tax the law still sees you as married and filing without your spouse. The form itself lists $200,000 for Head of household. With that limit the tax would be {amount} lower.",
  "note.medicare_tax_limit_while_married_same_tax":
    "The Additional Medicare Tax (Form 8959) starts at $125,000 of pay here, because for this tax the law still sees you as married and filing without your spouse. The form itself lists $200,000 for Head of household. The tax is the same with either limit, so nothing needs to be changed on the form.",
  "note.investment_tax_limit_while_married":
    "The Net investment income tax (Form 8960) starts at an income of $125,000 here. Its instructions say that somebody married to a nonresident counts as Married filing separately for this tax. With the $200,000 that they list for Head of household, the tax would be {amount} lower.",
  "note.investment_tax_limit_while_married_same_tax":
    "The Net investment income tax (Form 8960) starts at an income of $125,000 here. Its instructions say that somebody married to a nonresident counts as Married filing separately for this tax. For Head of household they list $200,000. The tax is the same with either limit, so nothing needs to be changed on the form.",
  "note.investment_tax_limit_after_living_apart":
    "The Net investment income tax (Form 8960) starts at an income of $200,000 here, because the law sees you as unmarried after six months apart with your child at home. The form’s instructions name $125,000 for anybody married to a nonresident and say nothing about living apart. With that limit the tax would be {amount} higher.",
  "note.credits_need_a_tax_number":
    "The credits for children and other dependents are left out, because by your answers {person} has no US tax ID and did not apply for one in time.",
  "note.not_a_dependent":
    "By your answers, {person} is not your dependent this year and is left out of that list. The answer that decides it: {question}.",
  "note.claim_stays_with_you":
    "{person} counts for you here, although you answered that it cannot be you. {person} lived with you for more than half of the year. Nothing you answered gives {person} to the other parent or puts somebody else first. If {person} is on someone else’s return too, the IRS may ask both of you for proof.",
  "note.form_2120_needed":
    "Several of you support {person}, so the return needs Form 2120, which names the others. Keep the statements they signed. TaxFill does not make this form. {person} does not count for the filing status Head of household.",
  "note.fbar_due": "The highest values of your accounts outside the US add up to more than $10,000. Send the FBAR (FinCEN Form 114) online, separately from the return. It is free, at bsaefiling.fincen.gov, and it is a report, not a tax. It is due on April 15 after the year; whoever misses that has until October 15 without asking. For each account it asks for the bank, its address, the account number and the highest value. The return also asks for the country (Schedule B, line 7b).",
  "note.form_8938_not_checked": "With larger amounts abroad, Form 8938 can be due too. TaxFill can only check that for bank accounts, and only when all of them are entered here with their balances. The limits are in the instructions for Form 8938.",
  "note.foreign_tax_credit_not_claimed":
    "Your forms show foreign tax, and the figures do not use a credit for it, as you chose.",
  "note.foreign_tax_over_the_tax_is_lost":
    "{amount} of the foreign tax is above the US tax, so it brings nothing back. In the short way without Form 1116 it cannot be kept for another year.",
  "note.eic_spouse_was_nonresident":
    "Your return has the earned income credit, and your spouse was a nonresident for tax for at least part of the year. The law and IRS Publication 596 ask only about your own residency, so TaxFill counts the credit. But the steps in the Form 1040 instructions also ask about your spouse, and by them you would not get the credit and would check the box on line 27c. The IRS may ask about it. If you want to be sure, ask a tax professional before you claim it.",
  "note.niit_state_tax_not_deducted":
    "The Net investment income tax (Form 8960) could be a little lower with part of your state tax on line 9b. How to split that tax is your choice, so TaxFill left it at 0.",
  "note.sales_tax_not_considered":
    "You can deduct state sales tax in place of state income tax. TaxFill did not compare the two. It can matter if you live in a state without income tax.",
  "note.eic_child_not_listed":
    "{person} counts for the earned income credit without being your dependent. This credit does not ask who paid for a child’s support, or whether the child is a US citizen or resident. {person} goes on Schedule EIC, not into the list of dependents.",
  "note.schedule_eic_needed":
    "The earned income credit with a child also needs Schedule EIC. TaxFill does not make that page yet.",
  "note.scholarship_more_than_tuition":
    "On {document_id}, the scholarship (box 5) is larger than the tuition (box 1). The part used for living costs can be taxed. Compare it with what you reported.",
  "note.school_details_needed":
    "The education credit also needs the name, address and tax ID (EIN) of the school on Form 8863, line 22. Form 1098-T has them.",
  "note.spouse_must_itemize_too":
    "These figures itemize deductions on a separate return. Your spouse then has to itemize too, and cannot take the standard deduction.",
  "note.student_loan_interest_not_for_a_dependent":
    "Someone claims you as a dependent, so you cannot deduct student loan interest.",
  "note.student_loan_of_another":
    "Interest on a student loan that is not in your name is left out here. The person who has to pay the loan back may be able to deduct it, as if they had paid it themselves.",
  "note.espp_purchase_not_taxed":
    "Buying shares through an employee stock purchase plan (Form 3922) is not taxed yet. Keep the form. You need it when you sell the shares.",
  "note.foreign_tax_credit_not_for_nonresident":
    "Foreign tax on your dividends (box 7) is left out. A nonresident cannot get a credit for it.",
  "note.roth_ira_changes_nothing":
    "Money you put into a Roth IRA is not deducted, so the figures stay the same. With a high income, less or nothing may be put in. TaxFill does not check that limit.",
  "note.form_3520_due":
    "A gift or inheritance from people outside the US is not taxed here, but above $100,000 in a year it has to be reported on Form 3520. It is sent separately, by the due date of your return. The penalty for leaving it out can reach 25% of the gift.",
  "note.state_refund_not_taxed":
    "The refund of state income tax is left out of your income, because you did not itemize deductions for that year.",
  "note.foreign_income_not_taxed_here":
    "Your income from outside the US is left out. A nonresident is usually not taxed on it here.",
  "note.student_loan_interest_not_on_separate_return":
    "Student loan interest cannot be deducted on a separate return of a married person.",
  "note.student_loan_interest_not_allowed":
    "The student loan interest on your form is not deducted here, because this return does not allow it. On a nonresident return it needs US pay, and a married person cannot deduct it.",
  "note.tips_and_overtime_not_on_separate_return":
    "The deductions for tips and overtime are not allowed on a separate return of a married person, so they are 0 here.",
  "note.tips_not_on_the_w2":
    "Some tips are left out of the deduction, because only tips that a W-2 shows in box 12 with code TP count here. If your W-2 leaves them out, ask the employer for a corrected W-2.",
  "note.tips_on_the_w2_to_come":
    "Tips can lower the tax. How much counts will be in box 12 of the W-2, with code TP. A pay stub does not show it, so the estimate leaves the deduction out until you enter the W-2.",
  "note.tips_occupation_not_listed":
    "Box 14b of the W-2 has only the occupation code 000 ({person}). It stands for work whose tips cannot be deducted, so the figures leave them out.",
  "note.tips_by_employer_needed":
    "Schedule 1-A lists the tips of each employer on line 4. TaxFill knows only your total, so it filled in line 5 and left line 4 empty. Fill in line 4 yourself.",
  "note.overtime_not_on_the_w2":
    "Some overtime pay is left out of the deduction. From 2026 on only the amount that a W-2 shows in box 12 with code TT counts. If your W-2 leaves it out, ask the employer for a corrected W-2.",
  "note.overtime_on_the_w2_to_come":
    "Overtime can lower the tax. How much counts will be in box 12 of the W-2, with code TT. A pay stub does not show it, so the estimate leaves the deduction out until you enter the W-2.",
  "note.employer_number_needed":
    "{form} also asks for each employer’s name and number (EIN), which are on the W-2. TaxFill left these places empty: {lines}. Fill them in yourself.",
  "note.vehicle_number_needed":
    "The deduction for car loan interest also needs the vehicle number (VIN) on Schedule 1-A, Part IV.",
  "note.schedule_oi_open":
    "Schedule OI (Other Information) goes with Form 1040-NR and asks about you. These items change no amount, and you answer them under “Questions for the forms”: {items}. An empty box does not mean “No”.",
  "note.form_8843_goes_with_it":
    "Form 8843 goes with this return. It explains which of your days in the US do not count. It has no effect on the tax.",
  "note.treaty_statement_for_w2_wages":
    "The treaty exemption takes out pay that your W-2 counts as taxed. A statement with the treaty article and the amount has to go with the return. TaxFill puts it behind the forms.",
  "note.treaty_student_work_is_your_position":
    "The figures treat you as a student under the treaty while you work on OPT. Neither the treaty nor the IRS publications say plainly that this counts. This is your own position, so keep papers that support it. The IRS may see it differently.",
  "note.state_tax_on_exempt_wages_left_out":
    "State tax on pay that the treaty makes exempt was left out of the deductions, in proportion to box 16. How to share it out is one reading of the rules, and so your own position.",
  "note.voluntary_plan_not_deducted":
    "Box {box} of {document_id} shows {amount} for a voluntary or private insurance plan, such as VPDI in California or TDI in Hawaii. It is not deducted, because IRS Publication 17, chapter 11, does not allow that.",
  "note.flat_local_tax_not_deducted":
    "Box {box} of {document_id} shows {amount} of a flat local tax for having a job there, such as LST in Pennsylvania. It is not deducted, because it does not depend on what you earn. So it is not an income tax.",
  "note.new_york_insurance_not_deducted":
    "Box {box} of {document_id} shows {amount} for New York’s disability or family leave insurance. It is not deducted, because the W-2 does not say who the insurer is. It counts as state tax for certain only if the insurer is the state’s own, the New York State Insurance Fund (NYSIF). A notice at your workplace names the insurer, and your employer can tell you. If it is NYSIF, add “; NYSIF” at the end of that box here.",
  "note.wa_cares_not_deducted":
    "Box {box} of {document_id} shows {amount} for WA Cares. It is not deducted, because the IRS publications do not say whether it counts as state tax. Deducting it would be your own position.",
  "note.treaty_rates_not_claimed":
    "Your country’s treaty may have a lower rate for some of this income. The figures use 30%, because no treaty rate was claimed. That is your decision.",
  "note.payer_treated_as_us_person":
    "A bank or broker sent you Form 1099, as it does for US tax residents. For a nonresident it is Form 1042-S. Give them Form W-8BEN so that this changes.",
  "note.payer_form_fits_now":
    "A bank or broker sent you Form 1099, the form for US tax residents. For your time as a nonresident it was Form 1042-S. By your answers you count as a tax resident now, so Form 1099 fits from now on. If they ask, give them Form W-9.",
  "note.payer_form_depends_on_status":
    "A bank or broker sent you Form 1099, as it does for US tax residents. For a nonresident it is Form 1042-S. Which form they need from you depends on your tax status today: Form W-8BEN while you are a nonresident, Form W-9 once you are a tax resident.",
  "note.interest_not_taxed": "Some interest is left out on purpose. A nonresident pays no US tax on it.",
  "note.gains_not_taxed_under_183_days":
    "Gains from your sales are left out on purpose. You were in the US for fewer than 183 days in the year, and a nonresident then pays no US tax on them.",
  "note.gains_not_from_us_sources":
    "Gains from your sales are left out on purpose. By your answers your tax home was outside the US, so the gains are not US income.",
  "note.no_net_gain": "Your sales came to no gain overall. A nonresident cannot use the loss to lower other income.",
  "note.itemized_larger_than_standard":
    "Your itemized deductions would come to more than the standard deduction under the India treaty that you chose. You can compare both.",
  "note.gifts_without_itemizing":
    "Your gifts of money are deducted without itemizing, because that takes off at least as much as a list of your deductions would. At most $1,000 counts this way, and your state income tax is not deducted beside it.",
  "note.deductions_not_allowed_for_nonresident":
    "Some costs you entered are not deducted. A nonresident cannot deduct them.",
  "note.dependents_not_allowed_for_nonresident":
    "The dependents you listed bring nothing on this return. Most nonresidents cannot claim dependents.",
  "note.social_security_withheld_while_exempt":
    "Social Security and Medicare tax was withheld, although students on a visa are usually free of it while nonresidents. It never comes back through this return. Ask the employer first. The box about Social Security and Medicare shows more.",
  "note.first_year_choice_available":
    "You may be able to make the First-Year Choice, to be treated as a tax resident for the last part of the year. The figures do not use it. It is your decision.",
  "note.first_year_choice_statement_needed":
    "The First-Year Choice needs a signed statement attached to the return. IRS Publication 519 lists what it has to say.",
  "note.dual_status_paper_only":
    "A return for a split year goes by paper: Form 1040 with “Dual-Status Return” written across the top, and Form 1040-NR marked “Dual-Status Statement” behind it.",
  "note.dual_status_statement_withholding":
    "Write “Stmt” and {amount} beside line 25d of Form 1040. It is the tax withheld in the nonresident part, as shown on the statement.",
  "note.education_credit_not_open":
    "A nonresident cannot take the education credits, so tuition does not change this return.",
  "note.fbar_not_decided":
    "It is still open whether your accounts outside the US came to more than $10,000 together. That does not change the tax. It only decides whether you also file the FBAR (FinCEN Form 114).",
  "note.first_year_choice_closed":
    "The First-Year Choice is generally closed for this year, because of how or when the return was sent. There is a narrow exception for someone who can show, with clear and convincing evidence, that they took reasonable steps to follow the rules. Ask a tax professional if that could be you.",
  "note.scholarship_above_tuition":
    "On {document_id}, the scholarship (box 5) is larger than the tuition (box 1). The rest can be taxed. For a nonresident it is usually shown on Form 1042-S, so check whether you have one.",
  "note.treaty_not_claimed": "Worked out without the treaty. If you qualify and claim it, the tax is usually lower.",

  // How a figure was made
  "op.copy": "Copied from another line",
  "op.add": "Added up",
  "op.subtract": "One taken from the other",
  "op.subtract_not_below_zero": "One taken from the other, but never below 0",
  "op.multiply": "Multiplied",
  "op.calculate": "Worked out from the lines before it",
  "op.sum_boxes": "Added up from the boxes of your documents",
  "op.projected_from_paystub": "From your pay stub: the year so far, and the pay days still to come",
  "op.entered": "From your own answer",
  "op.tax_table": "Looked up in the IRS Tax Table",
  "op.tax_schedule": "Worked out with the IRS tax rates for higher incomes",
  "op.standard_deduction": "The standard deduction for your filing status",
  "op.additional_medicare_tax": "The extra Medicare tax on higher pay",
  "op.excess_social_security": "Social Security tax withheld above the yearly limit",
  "op.eic_table": "Looked up in the IRS table for the earned income credit",
  "op.fixed_amount": "An amount fixed by law",
  "op.federal_public_benefit": "The part of the credits that is paid only to citizens and “qualified aliens”",
  "op.treaty_exemption": "The part your treaty claim leaves untaxed",
  "op.wages_less_treaty_exemption": "Pay, without the part your treaty claim leaves untaxed",
  "op.state_tax_on_taxed_wages": "State tax, only for the pay that is taxed",
  "op.times_rate": "Multiplied by the tax rate",
  "op.period_share": "The share for one part of a split year",
  "op.no_standard_deduction": "0, because there is no standard deduction in a split year",
  "op.count": "A number of people or things, not an amount of money",
  "op.smaller_of": "The smaller of the amounts",
  "op.larger_of": "The larger of the amounts",
  "op.capital_gain_worksheet": "Worked out with the lower rates for long-term gains and qualified dividends",
  "op.share_cost": "What you paid for the shares, and what was taxed as pay",
  "op.share_cost_adjustment": "From the broker’s cost to the adjusted one, less any loss that does not count now",
  "op.share_pay": "Pay in shares that is on no W-2",
  "op.share_part": "The part of a sale that stands on this row",
  "op.capital_loss_limit": "A loss, up to what one year allows",
  "op.itemized_deductions": "Your itemized deductions, after their limits",
  "op.mortgage_insurance_phaseout": "Mortgage insurance, less at a higher income",
  "op.gifts_floor": "Gifts to charities, less 0.5% of your income",
  "op.net_investment_income_tax": "The extra tax on investment income of people with higher income",
  "op.student_loan_phaseout": "Student loan interest, less at a higher income",
  "op.credit_phaseout": "A credit, less at a higher income",
  "op.care_credit_rate": "The rate of the care credit for your income",
  "op.credit_limit": "A credit, up to the tax it can lower",
  "op.not_due": "Does not apply to you, so 0",
  "op.not_taxed": "Has no place on this line of a nonresident’s return",
  "op.other": "Another step",
  "op.as_filed": "Taken over from the return you sent",
  "op.state_tax_limit_reduced": "The limit for state and local tax, lowered because of a high income",
  "problem.cannot_be_divided":
    "“{question}” was answered for both of you together. The figures without the joint return need it for each of you alone, and TaxFill does not divide it.",
  "problem.foreign_tax_on_pay_not_covered":
    "Another country taxes pay for work abroad ({person}). Relief for that takes Form 1116 or Form 2555, which TaxFill does not work out, so there is no figure for this return. TaxFill does not check either whether a treaty helps with this pay.",
  "problem.other_foreign_income_not_covered":
    "There is income from outside the US that TaxFill does not work out on this return ({person}).",
  "problem.treaty_residence_abroad_not_covered":
    "One of you claims under a tax treaty to be a resident of another country. With the choice of a joint return, neither of you can do that. The two do not go together. TaxFill does not check whether another article of a treaty would still help.",
  "problem.joint_choice_after_death_not_covered":
    "Your spouse has died, and a joint return by choice would be needed. If a choice of an earlier year was in force, it still holds for the year of the death. Whoever acts for your spouse signs in your spouse’s place. TaxFill does not work out either case. Ask a tax professional.",
  "problem.investment_tax_of_each_not_covered":
    "The Net investment income tax counts each of you alone on this return. By your amounts it is due ({people}), and TaxFill does not work it out for this case.",
  "problem.neither_way_covered":
    "TaxFill cannot work out a finished return here either way, neither with the joint return by choice nor without it. The reasons are different for each. That does not mean that you cannot file. A tax professional can help.",
  "problem.investment_tax_apart_not_covered":
    "By your answers, the second choice for the Net investment income tax holds. Then that tax counts you as a US resident on a separate return too. TaxFill does not work that out.",
  "note.joint_return_not_before":
    "A return with a First-Year Choice can be sent on {day} at the earliest, if the stay in the US goes on without a break until then.",
  "note.joint_return_not_before.open":
    "A return with a First-Year Choice can be sent only after the day test for the following year is met. That day is not known yet.",
  "note.joint_return_not_open": "A joint return is not open here. {reasons}",
  "note.joint_return_not_open.declined":
    "At least one of you does not choose the joint return, so these figures are for a separate return.",
  "note.joint_choice_name_not_settled":
    "The name beside the box on Form 1040 here: {names}. The instructions for Form 1040 and Publication 519 differ about whose name goes there when one of you is still a nonresident and the other became a resident during the year. The tax is the same either way.",
  "note.foreign_pay_exclusion_not_checked":
    "The pay for work abroad counts in full here. Someone who lived and worked abroad long enough can sometimes leave out part of it, with Form 2555. TaxFill does not check that.",
  "note.spouse_treaty_not_checked":
    "Your spouse was in the US with a student or exchange status. A tax treaty could exempt some of that pay on a joint return too. TaxFill works out a treaty only for you, not for your spouse.",
  "note.fbar_without_accounts_of":
    "For the FBAR (FinCEN Form 114), the accounts abroad that belong to {person} alone do not count here. That report is for US citizens and for residents by the usual tests, and this choice makes nobody a resident for it.",
  "note.investment_tax_each_alone":
    "The choice of a joint return does not reach the Net investment income tax (Form 8960). Each of you is counted alone, and the form here is for one of you: {person}.",
  "note.investment_tax_form_of_each":
    "No Net investment income tax is due. But by the income, Form 8960 still goes with the return ({people}), and TaxFill does not fill it in for this case.",
  "note.investment_tax_election_made":
    "You both also chose to be taken together as residents for the Net investment income tax. That choice is made on Form 8960.",
  "note.investment_tax_election_goes_on":
    "You both also chose to be taken together as residents for the Net investment income tax. That choice is made on Form 8960 and goes on in later years.",
  "note.investment_tax_election_too_late":
    "The second choice, to be taken together for the Net investment income tax, is not offered here. By the rules it can be made only for the first year in which the spouse who is a US citizen or resident comes under that tax, and by your answers that was an earlier year.",
  "note.earlier_choice_not_answered":
    "These figures hold only if no choice of this kind from an earlier year stands in the way. Whether one of you has made one is not known here.",
  "note.joint_accounts_halved": "Each amount on a document in both names is split in half between the two of you.",
  "note.dependents_with_the_taxpayer": "Your dependents are on your own return here, not on your spouse’s.",
  "note.foreign_pay_taken_as_before_the_move":
    "The pay for work abroad is taken to be from before becoming a tax resident, so it is left out here ({person}).",
  "note.extension_payment_left_out":
    "The {amount} paid with the extension is left out here, because nothing says which of you it belongs to.",
  "note.choice_can_be_ended_until":
    "Either of you can end the choice for this year until {date}, including that day. IRS Publication 519 names this day. The regulation speaks of the due date with an extension, which would be {extended}. Once it has ended, neither of you can make it again.",
  "note.first_year_choice_after_the_time":
    "In general, the First-Year Choice counts only on a return sent in time, with an extension until {date} at the latest. By your days and today’s date, that is no longer possible. Ask a tax professional before you use this column.",
  "note.joint_return_safe_day_over":
    "You already sent a separate return, and the safe day for a joint return in its place, {day}, is over. A joint return may still be possible for a short time: when that day is a weekend or a holiday, or when you were a nonresident for tax without wages that US income tax has to be withheld from. No official text says so for a joint return. Ask a tax professional before you rely on it.",
  "note.joint_return_can_be_changed_until":
    "You have chosen the joint return. In general, it can be changed into separate returns only until the due date, {date}. If you had more time to file, that time ran until {extended}. Ask a tax professional before you count on that later day.",
  "note.joint_return_can_be_changed_until.date":
    "You have chosen the joint return. In general, it can be changed into separate returns only until the due date, {date}, including that day.",
  "note.foreign_accounts_left_out": "The questions about accounts abroad are left out here ({person}). No tax depends on them.",
  "note.foreign_accounts_not_divided":
    "Your answer about accounts abroad is for both of you, and it stands on each return here. No tax depends on it.",
  "op.own_share": "The part that belongs to one of you",

  // Interest from banks abroad
  "problem.foreign_interest_not_entered": "By your answers, there is interest from abroad that is not entered here. Add it on the documents page, with one entry for each account.",
  "problem.long_deposit_not_entered": "By your answer, there is a deposit for more than one year that pays only at the end, and it is not entered. A part of its interest counts every year. Add it on the documents page as “Long deposit abroad”.",
  "problem.deposit_interest_needed": "{document_id}: enter the interest that this deposit pays at its end. A part of it counts for this year, although the bank has not paid it yet. The receipt shows it as an amount or as a yearly rate.",
  "problem.deposit_money_not_entered": "{document_id}: by your answer, the {foreign} {currency} of this deposit went into an account or a shorter deposit abroad when it ended. No entry here has held that much. Add that account on the documents page, or raise its highest balance: on the day the money came in, it was in there.",
  "problem.deposit_money_not_entered.long_deposit": "{document_id}: by your answer, the {foreign} {currency} of this deposit went into a new long deposit abroad. No entry here begins on that day or later in the year. Add it on the documents page. If the new deposit began only in the next year, the money was in an account until then: choose that answer.",
  "problem.deposit_interest_counted_twice": "{document_id}: by your answer, the interest of this account includes interest of a deposit that has an entry of its own. Take that interest out of this entry, and also any tax the bank took from it.",
  "problem.deposit_counted_twice.ended": "{document_id}: by your answer, the balance on December 31 has the money of a deposit in it that ended on that day and has an entry of its own. Take it out of the balance on December 31. The highest balance keeps it.",
  "problem.deposit_counted_twice.both": "{document_id}: by your answer, the balances of this account include a deposit that has an entry of its own. Take a deposit that was still running out of both balances. Take one that ended on December 31 out of the balance on that day only.",
  "problem.deposit_counted_twice": "{document_id}: by your answer, the balances of this account include a running deposit that has an entry of its own. Take that deposit out of these balances.",
  "problem.year_end_balance_needed": "{document_id}: enter the balance on December 31. Whether Form 8938 goes with the return depends on that day. The limit is {limit} for all accounts abroad together.",
  "problem.foreign_entry_names_a_fund": "{document_id}: this looks like a fund or a wealth management product, not a bank deposit, because the name has “{word}” in it. Such products have US tax rules of their own, often with Form 8621, and TaxFill does not work them out. If it is a plain deposit, enter only the name of the bank.",
  "problem.interest_credits_differ": "{document_id}: the days you entered do not add up to the interest of the entry, or one of them is in another year. Compare both with the list of the bank.",
  "problem.deposit_before_residency_not_covered": "{document_id}: this long deposit began before you were a US tax resident. No official text settles how much of its interest is taxed then, so TaxFill shows no figure. Ask a tax professional.",
  "problem.deposit_ended_early_not_covered": "{document_id}: a long deposit that ended early pays other interest than planned, and TaxFill does not work out the yearly parts then. Ask a tax professional.",
  "problem.deposit_of_another_year": "{document_id}: this deposit did not run in the year of the return. Check its first and last day, or remove the entry.",
  "problem.deposit_parts_not_declared": "{document_id}: a part of this interest belonged on your returns of the earlier years. What to do about them is a question for a tax professional, and it comes before this return.",
  "problem.recurring_deposit_not_covered": "With a payment every month, each payment is a small deposit of its own. TaxFill does not work that out for deposits over more than one year. Ask a tax professional.",
  "note.foreign_interest_counted": "{dollars} of interest is from {document_id} ({country}): {foreign} {currency}, divided by {average}. A US tax resident declares interest from the whole world, also a small amount, and also when it is free of tax there.",
  "note.foreign_interest_counted.dollars": "{dollars} of interest is from {document_id} ({country}). A US tax resident declares interest from the whole world, also a small amount, and also when it is free of tax there.",
  "rate.irs": "{rate}, the yearly average rate of the IRS",
  "rate.treasury": "{rate}, the average of the four quarterly Treasury rates, as the IRS lists none for this currency",
  "rate.so_far": "{rate}, the average of the Treasury rates known so far",
  "rate.filed": "{rate}, about the rate your return seems to use",
  "bank.deposit": "{bank}, deposit until {day}",
  "note.deposit_taxed_at_the_end": "{document_id}: for so long a term this deposit pays very little interest. US tax law then does not spread it over the years, and all of it counts in {year}.",
  "note.deposit_taxed_at_the_end.short": "{document_id}: this deposit runs for one year or less. All of its interest counts in {year}, when the bank pays it, and none before.",
  "note.deposit_may_count_twice": "An account and a deposit at the same bank are both entered here. If the balances of the account include that deposit, the reports about accounts abroad count it twice. Open question: {questions}.",
  "note.long_deposit_part": "{document_id} ({country}): it runs for more than one year and pays at the end, {percent}% a year by your entry. US tax law wants a part of the interest every year. The part for this year is {foreign} {currency}, or {dollars} at {average}, although the bank has not paid it yet. Later years take the other {foreign_left} {currency}. Keep this page for them.",
  "note.long_deposit_part.last": "{document_id} ({country}): it ended this year and paid {percent}% a year by your entry. Earlier years took their parts of the interest. What is left for this year is {foreign} {currency}, or {dollars} at {average}.",
  "note.long_deposit_part.dollars": "{document_id} ({country}): it runs for more than one year and pays at the end, {percent}% a year by your entry. US tax law wants a part of the interest every year. The part for this year is {dollars}, although the bank has not paid it yet. Later years take the other ${foreign_left}. Keep this page for them.",
  "note.foreign_interest_in_two_parts": "{document_id}: you were a tax resident from {since} on. Interest credited from that day on counts: {counted}. Interest from before does not: {not_counted}. The amounts are in {currency}.",
  "note.foreign_interest_in_two_parts.none": "{document_id}: you were a tax resident from {since} on. All of the interest was credited before, so none of it is taxed here: {not_counted}. The amounts are in {currency}.",
  "note.foreign_interest_in_two_parts.all": "{document_id}: you were a tax resident from {since} on. All of the interest was credited from that day on and counts: {counted}. The amounts are in {currency}.",
  "note.foreign_bank_tax_not_credited": "{document_id}: the bank took about {taken_off} of tax. This return does not use it. The credit for tax to another country needs Form 1116 here, which TaxFill does not fill in. At most about {at_most} could count, because the tax treaty limits that tax to {percent}%. You can claim the credit later with Form 1040-X, for up to ten years. The rest can only be asked back in the other country.",
  "note.foreign_bank_tax_not_credited.no_limit": "{document_id}: the bank took about {taken_off} of tax. This return does not use it. The credit for tax to another country needs Form 1116 here, which TaxFill does not fill in. A tax treaty can limit how much of it counts. You can claim the credit later with Form 1040-X, for up to ten years.",
  "note.foreign_tax_credit_needs_form_1116": "Your Forms 1099 show {amount} of foreign tax. It is not credited here: because you also have interest from a bank abroad, the credit needs Form 1116, which TaxFill does not fill in. You can claim it later with Form 1040-X, for up to ten years.",
  "note.foreign_interest_not_taxed_here": "Interest from banks abroad is not taxed for a nonresident and is entered nowhere. A nonresident does not send an FBAR (FinCEN Form 114) for the year either.",
  "note.foreign_accounts_may_be_missing": "It is not settled that all your accounts abroad are entered here with their highest balance. The tax rests on what is entered. Answer this for the reports about accounts abroad: {questions}.",
  "note.foreign_accounts_not_entered": "By your answers, some accounts abroad are not entered here, and they had no interest. The reports about accounts abroad count them too.",
  "note.foreign_money_of_others": "If a part of the money in an account in your name belongs to somebody else, such as your parents, or your spouse when you file separately, all of its interest is still counted here. That is the safe side. Local law decides whose interest it is. If you want to declare less, please ask a tax professional. The reports count the whole account in any case.",
  "note.foreign_interest_stays_low": "{interest} of interest is entered for accounts abroad that held up to {highest}, and by your answer nothing is missing. If a long deposit or a fund turns up later, these figures change.",
  "note.foreign_interest_stays_low.beside_deposits": "Without the deposits that have an entry of their own, your accounts abroad held up to {highest}, and {interest} of interest is entered for them. By your answer nothing is missing. If another deposit or a fund turns up later, these figures change.",
  "note.foreign_interest_looks_low": "For the money in your accounts abroad, hardly any interest is entered, or for one of them none. Look once more for a deposit for more than one year, a deposit that renewed itself, or a fund. If one is missing, the tax here is too low. Open question: {questions}.",
  "note.foreign_interest_looks_high": "The interest of an entry about a bank abroad is more than a tenth of its highest balance. Compare both with the list of the bank. Open question: {questions}.",
  "note.foreign_money_changed": "If you changed more than about $5,000 of foreign money into dollars and its rate had risen since you got it, the gain can be taxable (when it is above $200 in one exchange). TaxFill does not work that out.",
  "note.foreign_rates_provisional": "The average rates for {year} are not published yet. The interest from abroad is changed at the average of the Treasury rates known so far, and the balances at the last of them. The figures can still move a little.",
  "note.fbar_accounts": "For {person}, the FBAR (FinCEN Form 114) takes the highest value of each account in the year, {total} together: {accounts}. The account numbers and the addresses of the banks are on your own papers.",
  "note.fbar_accounts.deposits": "For {person}, the FBAR (FinCEN Form 114) takes the highest value of each account in the year, {total} together: {accounts}. Money that went from one account into another counts in both, so this sum can be more than you ever had. The account numbers and the addresses of the banks are on your own papers.",
  "note.fbar_of_a_child": "An account abroad in the name of a child counts for the child and not here. If a child’s accounts came to more than $10,000, the child has an FBAR (FinCEN Form 114) of its own. A parent sends it for a child who is too young.",
  "note.fbar_not_due": "By the balances you entered, your accounts abroad together came to no more than {total}. That is not above $10,000, so no FBAR (FinCEN Form 114) is due. Schedule B still goes with the return, because there is an account abroad.",
  "note.fbar_not_due.provisional": "By the balances you entered and the last known rate, your accounts abroad together came to no more than {total}. That is not above $10,000, but the Treasury rate of December 31 decides whether an FBAR (FinCEN Form 114) is due. Look again when it is published. Schedule B goes with the return either way, because there is an account abroad.",
  "note.form_8938_due": "Your accounts abroad were worth {year_end} on December 31, and never more than {highest} during the year. The limits are {limit_year_end} on December 31 and {limit_any_day} on any day, for people who live in the US. So Form 8938 has to go with the tax return. TaxFill does not make it, and without it the return is not whole. The FBAR is a report of its own and is due as well. An account that you may only sign for counts for the FBAR and not for Form 8938.",
  "note.form_8938_due.open": "On at least one day of the year, your accounts abroad were worth more than {limit_any_day} together. That is the limit for people who live in the US. So Form 8938 has to go with the tax return. TaxFill does not make it, and without it the return is not whole. The FBAR is a report of its own and is due as well. An account that you may only sign for counts for the FBAR and not for Form 8938.",
  "note.form_8938_due.at_least": "Your accounts abroad were worth at least {year_end} on December 31, although a balance of that day is not entered. That is more than the limit of {limit_year_end} for people who live in the US. So Form 8938 has to go with the tax return. TaxFill does not make it, and without it the return is not whole. The FBAR is a report of its own and is due as well. An account that you may only sign for counts for the FBAR and not for Form 8938.",
  "note.form_8938_under_limits": "The bank accounts you entered came to {highest} at most. Form 8938 is due only above {limit_year_end} on December 31 or {limit_any_day} on any day, for people who live in the US. Shares, funds and insurance held abroad count for it too.",
  "note.form_8938_under_limits.by_answer": "The highest balances you entered add up to {highest}, but by your answer your accounts abroad never held more than {limit_any_day} on one day. Form 8938 is due only above that, or above {limit_year_end} on December 31, for people who live in the US. Shares, funds and insurance held abroad count for it too.",
  "note.form_8938_under_limits.by_answer_provisional": "By the last known rate, the highest balances you entered add up to {highest}, but by your answer your accounts abroad never held more than {limit_any_day} on one day. Form 8938 is due only above that, or above {limit_year_end} on December 31, for people who live in the US. The balances and the rate of December 31 decide. Shares, funds and insurance held abroad count for it too.",
  "note.form_8938_under_limits.provisional": "By the last known rate, the bank accounts you entered came to {highest} at most. Form 8938 is due only above {limit_year_end} on December 31 or {limit_any_day} on any day, for people who live in the US. The balances and the rate of December 31 decide. Shares, funds and insurance held abroad count for it too.",
  "note.form_8938_year_end_missing": "Form 8938 can be due: it depends on what your accounts abroad held on December 31. The limit for that day is {limit_year_end}. Add the balance for: {documents}.",
  "note.schedule_b_added_with_cents": "The rows of Schedule B show {listed} in all, and line 2 shows {total}. Each row is rounded by itself. Line 2 adds the amounts with their cents and is rounded once.",
  "op.add_with_cents": "Added with cents, then rounded",
} as const;
