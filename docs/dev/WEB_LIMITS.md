# What the web app works out, and what it does not

This page is for people who want to know, before they type anything, whether `taxfill web` can help them, and where its figures can
still be wrong. The app says most of this on its own pages when it matters. The routes, codes and rules are in
[WEB_CONTRACT.md](WEB_CONTRACT.md), the decisions in [ADR-0003](adr/ADR-0003-local-web.md).

**The rule:** where the app has no rule for something, it names it and shows no figure. It does not leave it out in silence. The list at
the end has the places where that does not work yet.

## What it works out

- **Years:** a federal return for 2025, for filing, and an estimate for 2026. A 2025 return that was already sent can be checked, and the
  app drafts Form 1040-X.
- **People:** citizens and tax residents (Form 1040), nonresidents (Form 1040-NR), and a year that is split between the two by arrival.
  All five filing statuses on Form 1040, and the joint return by choice of a couple where one of the two was not a resident.
- **Income:** pay on Forms W-2, interest and dividends, sales on Form 1099-B, shares from an employer, and interest from bank deposits abroad.
- **Deductions and credits:** the standard deduction and the usual itemized ones, tips, overtime, car loan interest and the deduction for
  seniors, student loan interest, the credits for children, care, education and low pay, and the foreign tax credit without Form 1116.
- **State tax, 2025:** California (Form 540 with Schedule CA) and New York (Form IT-201, with the taxes of New York City and Yonkers), for a
  whole year of living there with nothing but wages, interest and dividends on Form 1040. The app gives the figure of every line and a draft
  without personal details to copy from.
- **Treaties:** the parts for students from China, Korea and India, Canada's $10,000, and lower rates on dividends and the like.

## What gets no figure

The app says so and gives the reason. Nothing of it is guessed.

- Freelance or business income, rent, retirement and Social Security money, unemployment benefits, crypto, the sale of a home or land,
  partnerships and trusts, money put into a traditional IRA or an HSA, and insurance from the Marketplace.
- Alternative minimum tax, a child's investment income (Form 8615), community property, and Forms 1116 and 2555.
- State returns of other states and years, and in California and New York: a part of the year, two states, a married person who files
  separately, itemized deductions, income exempt by a treaty, state wages that differ from box 1, local tax without the name of the town,
  work in Yonkers by somebody who lives elsewhere, months without health coverage in California, and the items the page lists.
- **A sale of shares in a split year.** Forms such as 1099-B, 1099-G, 1098-E and 1042-S are worked out only in a year with one residency.
- **Accounts abroad:** funds, wealth management products, shares and insurance. A deposit with a payment every month for more than a year, a long
  deposit that ended early, and one that began before the person was a tax resident.
- **Shares from an employer:** incentive option shares kept past the end of the year, pay for work abroad, shares replaced in an IRA, a total
  for many lots with a loss in it, a stock split between a loss and the new shares, pay put off by section 83(i), and shares of a small
  company held for more than five years.

## What the person still has to do

- Send the FBAR (FinCEN Form 114) online. It is no part of the return. The app lists the banks and the amounts.
- Get Form 8938 where it is due. The app says so, but does not make it, and does not call the file ready.
- Add the broker's list of every sale where one Form 1099-B stands for many lots. The app knows only the totals.
- Read Part II of Form 1040-X. Where only shares or interest from abroad was wrong, its text is ready. In any other case the app asks for words
  of one's own.

## Known limits: state tax

- **Credits with a form of their own are named, not worked out:** the earned income credits, the credits for children and child care, tuition,
  the real property credit and New York City's elimination credit. The figure is then too high or the refund too low, never the other way.
- **The standard deduction is always taken.** The app does not work out whether itemizing for the state alone would be better, and says so.
- **What the person has to know:** the part of a fund's dividends that comes from the United States, use tax, and a contribution to a
  public retirement plan (414(h)) are asked, not found on the papers. An answer of 0 where there is an amount changes the tax;
  only a 414(h) label in box 14 is noticed.
- **New York above an income of $107,650:** the tax can be $1 apart from one worked with another way of rounding. The worksheets do not say
  where to round.
- **A penalty for paying too little during the year** is named where the amount owed is large enough, not worked out.
- **The draft is not a file to send.** New York also wants Form IT-2, which the app does not make, and the county, the school district and the
  items about a second home stay empty.
- The rules were tested against the whole official tax tables and with cases worked by hand. No real state return was used.

## Known limits: shares from an employer

- **Days of an earlier year.** When a loss of an earlier year moved into the shares, the days of the old shares count too, and the app does not have
  them. It stops where it sees that the tax depends on them. Elsewhere a gain can stand as short-term though it is long-term, which
  makes the tax too high. Only some of these cases have a note.
- **Some shares of a lot hold a loss of an earlier year, and others do not.** For shares of January whose pay is covered by the label on the Form W-2, and for
  older option shares, the app cannot see it and does not ask. The tax can then be too low. Where the sale shows no loss, a note says so. For January shares it also
  says so beside a loss, where new shares came around the sale; for older option shares with a loss there is no note.
- **A loss that the broker already put into the cost.** The app asks how much it is. The note about a loss that is not in the cost needs
  the same broker name on both Forms 1099-B, and many people whose answer of 0 is true will see it too. An answer above 0 that is too small makes the
  tax too high, without a note of its own. Losses of $1 or less are not asked about.
- **Pay that is not on the Form W-2** can be named beside a stop that is about an earlier loss in the same shares.
- **Two equal sales** at two brokers, or of husband and wife, still stop as a paper entered twice.
- **A sale in both names** is not divided when a couple compares a joint return with two separate ones. The app says that it cannot be divided.
- The rules were tested with invented papers. No real form of a broker was used.

## Known limits: interest from banks abroad

- **Whose interest it is.** An account in both names counts in full on a separate return, also when a part of the money is the spouse's or the parents'.
  The tax can be too high, never too low, and a note says so. Only the comparison of a couple's returns gives each half of the interest.
  A separate return that was sent with half of it is shown as too low, and the app says at that line that half can be right.
- **The rate.** For 2025 the app takes the yearly average of the IRS. A sent return with another posted rate is left as it is. Where two
  banks share one row of Schedule B, or the return had no Schedule B, the app can take a missing few dollars for another rate, or
  another rate for missing interest.
- **Which bank is missing.** The app names a bank by its amount. With several banks of nearly the same amount, with one bank on several rows, or with
  a U.S. bank and a bank abroad on one row, it can name the wrong one. The sum stays the same, or is a few dollars too high.
- **A very small amount** that was reported only in part, without a row of its own, is called left out altogether. That is less than $10.
- **The same number in two currencies.** The app asks whether dollars were typed as another currency, or whether the return was not converted. Only the
  person can tell.
- **Earlier years.** The app asks about them once interest from abroad is in doubt, also where only a form of a U.S. bank was wrong. An answer that all
  interest was on the return stays when the entries change later.
- **Form 8938.** Accounts that one may only sign for are added up with the others, so the app can name the form where it is not due.

When one person has both parts, Part II of Form 1040-X names every reason. Where the form itself changes, from 1040-NR to 1040 or back, no line is compared:
Part II then says what the new return has about the shares and the interest, not what the old one had. The pages behind the return explain the shares and the banks each on
their own.

## Known limits: children whom somebody else lists

- **A grandparent, a brother or sister, an aunt or uncle, or a foster parent** of a child whom one parent let the other claim by Form 8332 can still have
  Head of household and the earned income credit, if no parent comes first and nobody else has a higher income (AGI). The app asks for that only of a
  stepparent. For the others the answer that they cannot list the child ends it, and the child brings nothing. The tax can then be too high, never too low.
- **A stepchild on the return of a married person without the spouse.** The app takes it that the spouse is the child's parent. Then what the stepparent
  pays counts as paid by the parent, and a stepchild who is no qualifying child brings no $500 credit (IRC 152(d)(5)(A)(ii)). The law says this for "the
  remarriage of a parent"; the app goes by it for a first marriage too. It does not ask whether the spouse is the parent of a stepchild from
  an earlier marriage. The return can then be $500 too high, never too low, and the note about the child says so. The refund estimate has the other figure in its range.
- **The estimate for two separate returns of a couple, with the amounts of both entered.** A stepchild who lived elsewhere counts for nothing in the sum,
  although the spouse who is the parent could have the child tax credit with Form 8332. The sum can then show a refund that is too low.
- **The refund estimate, a child of whom it is not recorded where they lived.** It takes it that the child lived with the filer, and says so only where
  the earned income credit hangs on it. If a stepchild, a foster child or a grandchild lived elsewhere, up to $2,200 for each is too much. The questionnaire asks for the home
  (`lived_with_you`) of every child, so this is for who skips the question. A sentence or a wider range would change the estimate of
  every family without that answer, so it waits for the end of the output freeze (KG8, April 15, 2027).
