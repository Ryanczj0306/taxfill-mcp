# Paper keys

What stands on the finished paper besides the amounts, worked by hand from the official forms and instructions for 18
fictional people of 2025 and 8 of 2026: which sheets and in which order, every text cell and box, what stays blank and
why, statements, what is done by hand, papers to attach, signatures, payment, mailing address, dates. No program was used,
and the people who wrote the program did not see these files before it was finished.

- `residents/`, `nonresidents/`: 2025, one `pk_*.yaml` per person. `case` names the hand case in `../hand_cases` that has the amounts.
- `cells_*.yaml`: what every text cell and box of 2025 asks for, what settles it, and the question for the cells that no
  document settles.
- `steps_*.yaml`: general rules for signing, putting together, attaching, paying, mailing and keeping (2025).
- `2026/`: one `pk26_*.yaml` per person. These are estimates: nobody can file 2026 yet, and part of the forms and most of the
  instructions were drafts on 2026-12-24. Each key has its amounts itself, and what only an estimate has: the stamp, what
  waits for the person's word, what can still change, and what the real return needs. `case` names the hand case in
  `../hand_cases_2026` with the same person, if there is one. A cell is in one of three places: `cells`, `either_way` (more than one
  entry is right, `''` is an empty cell) or `left_blank_on_purpose`.

Social security numbers are compared by their digits: Form 1040 and Form 1040-X print nine digits, other forms print hyphens.
