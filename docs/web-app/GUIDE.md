# TaxFill guide

## What it is, and what it is not

TaxFill checks a U.S. federal tax return that you have already sent, and can also help you prepare a new one. It is made above all for
international students and people on work visas. It runs on your own computer, in Chinese and English, without an account. It goes on the internet only to download official blank forms, and it asks you first.

TaxFill is not a tax adviser, and nothing in it is tax advice. It never sends (e-files) or signs a return: you check it, sign
it and mail it. It is still in development and has not been released.

## Open it

**There is no public download yet.** Use only a file that you got directly from the person who built it; a TaxFill offered on a
website is not from us.

**On a Mac.** Open the `.dmg` file, drag TaxFill into Applications, and open it from there. Then eject the TaxFill disk
image and delete the `.dmg` file. When you close the window, TaxFill quits.

**The first time, macOS stops it.** Apple has not checked (notarized) this app, and macOS says so. Apple advises against opening
such an app. Go on only if you trust the person who gave you the file. Do not move it to the Trash.

- **macOS 15 or later:** try to open TaxFill once, and close the message. Choose Apple menu > System Settings, click Privacy &
  Security, scroll down to Security, and click Open Anyway. The button is there for about an hour. Confirm, and enter the
  password of your Mac if you are asked.
- **macOS 14 or earlier:** in Finder, open Applications, hold down Control and click TaxFill. Choose Open, then click Open.

These steps come from Apple: <https://support.apple.com/102445> and <https://support.apple.com/guide/mac-help/mh40616/mac>. We
have not yet tried them with a downloaded copy.

**In a terminal instead.** You need Python 3.11 or newer and the three TaxFill `.whl` files, from the person who built them. In the folder with these files, run
`python3 -m venv ~/taxfill-app` and `~/taxfill-app/bin/pip install taxfill_*.whl` once. After that, `~/taxfill-app/bin/taxfill web`
opens TaxFill in your browser each time. Press Ctrl+C in the terminal to stop it.

## Begin with the checkup

At the top of the home page is the **2025 checkup**. It compares the return you sent with your tax papers. After each step, the page
says what comes next:

1. **Bring in the return:** choose its PDF, or copy its main lines. Then say what happened afterwards: payments, a refund, letters
   from the IRS.
2. **Enter your W-2** and other tax papers.
3. **Answer the questions** about your visa, your days in the US and your family. They decide between Form 1040 and Form 1040-NR.
4. **See the results:** what is different, by how much, and why. If something has to be corrected, TaxFill fills in Form 1040-X.

Further down the home page:

- **Practice run:** the person in it is made up, and nothing is saved. A good first stop.
- **Amend an earlier return:** for when you know what was wrong. It fills in Form 1040-X. For now 2025 only.
- **2026 return:** for now an estimate only, from your latest pay stub.
- **2025 return:** from your papers and answers to forms that you print, sign and mail.

## Your data

- **Where it is:** in the folder `taxfill-workspace` in your home folder (in Finder: Go > Home). It holds your tax information and is
  not encrypted. The PDFs that you save go to Downloads.
- **Make a copy:** quit TaxFill, then copy the whole folder to a safe place. To go back to it, put it in the same place again.
- **Delete everything:** in TaxFill, open Settings and click Delete all data. Your saved PDFs and your own copies stay.

## Remove TaxFill

Delete your data first if you do not want to keep it. Quit TaxFill and drag it from Applications to the Trash; if you used the
terminal, delete the folder `taxfill-app` in your home folder. What is left: `taxfill-workspace` if you kept your data, your PDFs,
and small items named `org.taxfill.desktop` in the folder `~/Library` (in `Caches`, `WebKit`, `Preferences`, perhaps also
`HTTPStorages` and `Saved Application State`). They hold none of your tax information, and you can delete them. To get
there: in Finder, hold down Option, open the Go menu and choose Library. macOS also keeps small caches of its own, without your tax
information. The terminal way can leave downloads of pip in `~/Library/Caches/pip`.

## Supported

- Federal returns for 2025, and estimates for 2026
- State tax of California and New York for 2025: people who lived there all year and had only wages, interest and dividends. TaxFill gives
  the amount and a draft to copy from
- Tax residents, nonresidents, and years with both
- Common pay, interest, dividends, sales of shares, scholarships
- Sold shares from an employer (RSUs, ESPP, options) and interest from bank deposits abroad, with some exceptions
- A joint return by choice for a couple who were not both tax residents all year
- A Mac with an Apple chip (M series) and macOS 13.3 or later

## Not supported

- State tax of other states, a year with a move or with two states, itemized deductions for a state, and most state credits
- Freelance work or a business, rent, crypto, the sale of a home, funds or shares abroad, and other less common cases. Where
  TaxFill sees one, it says so and gives no figure
- The FBAR (accounts abroad) and Form 8938: TaxFill says when they are due, and you send or add them yourself
- Scans and photos of papers: you type in the figures
- Macs with an Intel chip. Nobody has tried it on Windows
