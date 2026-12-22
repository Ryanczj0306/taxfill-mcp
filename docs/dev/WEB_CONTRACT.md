# TaxFill web: interface contract

Binding for everyone building the app. Change this file in the same commit as the code that needs the change.
Rules and reasons: [ADR-0003](adr/ADR-0003-local-web.md).

## Layout

```
packages/web/pyproject.toml            taxfill-web; deps: taxfill-core==0.1.0, fastapi, uvicorn, python-multipart
packages/web/src/taxfill_web/
  app.py        create_app(root: Path, token: str, *, port: int) -> FastAPI   (no globals, no import-time state)
  launch.py     run(root, *, open_browser=True): random port on 127.0.0.1, token, uvicorn with the access log off
  security.py   the middleware: Host, Origin, session cookie and key, X-TaxFill header, response headers, error shape
  store.py      SQLite interface state inside the year folder (web.sqlite3), and the settings file in the root
  library.py    finds the returns; opened(id) is one return under its year's lock
  questions.py  the questionnaire: each question, what it answers for the engine, how it is read and written
  conclusion.py the engine's residency result as codes
  interview.py  reads the answers, changes one, shows the questionnaire
  routes/*.py   one APIRouter per area, thin: parse, call core, shape
  practice.py   the practice run's synthetic person, computed through taxfill_core
  static/       the built frontend (git-ignored; a wheel artifact)
packages/web/hatch_build.py            stops a wheel or sdist build that has no built frontend
packages/web/frontend/                 Vite + React + TypeScript + Tailwind + shadcn/ui (components vendored)
packages/web/frontend/e2e/             Playwright: app.spec.ts on a mock server; real.spec.ts and
                                       story.spec.ts (a whole story, server killed twice) on `taxfill web` itself
packages/web/tests/                    pytest
```

`taxfill web [--no-browser]` lives in `taxfill_mcp/cli.py`, imports `taxfill_web` lazily, honours `--root`, and
without the package prints how to install it and exits 2. It has no option for a host. `taxfill-mcp[web]` brings the
package; a plain `taxfill-mcp` install must not (`scripts/release_smoke.py --web absent`). The wheel carries the built
page and never the frontend sources (`scripts/release_check.py`).

## HTTP

- Launch URL `http://127.0.0.1:<port>/#t=<token>`: the token is in the fragment, so it never reaches a log or a Referer.
  The page POSTs it to `/api/session`, gets the cookie and the key, and removes it from the address bar. A token works
  once; the terminal command is how to get a new one.
- The browser is started on a file, not on that address, because other users of the computer can read a command's
  arguments: an owner-only page in a private temporary folder that redirects to it. It is removed at sign-in or on
  Ctrl+C; after a kill it can stay, but its token died with the server. A browser that cannot read the temporary folder
  (some sandboxed ones on Linux) needs the printed address.
- Everything under `/api` except `POST /api/session` needs the cookie and the header `X-TaxFill-Key: <key>`; without
  either, 401 `session_required`. The key is there because a browser sends a cookie of 127.0.0.1 to every port of it, so
  any local server the user visits could collect the cookie. The page keeps the key in sessionStorage, which belongs to
  one origin and one tab: a reload keeps the session, a tab opened by hand has none. Every non-GET also needs the header
  `X-TaxFill: 1` and an Origin equal to this origin. Host must be exactly `127.0.0.1:<port>`.
- Errors: `{"error": {"code": "...", "params": {...}}}`. `code` is a stable id the client translates. Never an input
  value, a local path or a traceback; validation errors carry field paths only.
- Money is a decimal string ("6800.00"); dates are ISO; ids are opaque. JSON only, except file import.
- Headers on every response: the CSP from the ADR (no inline script or style), `Cache-Control: no-store`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`,
  `Cross-Origin-Resource-Policy: same-origin`. A GET that names another Origin is refused too.
- The session cookie's name carries the port, because browsers share cookies between the ports of 127.0.0.1.

| P1 route | Result |
|---|---|
| `POST /api/session` `{token}` | `{"key": "..."}` + cookie |
| `GET /api/app` | version, supported years, each with `filing` or `planning_only`, workspace shown with `~` |
| `GET /api/returns` | `[{id, year, return_id, kind, stage, documents, updated}]`, kind: new, checkup, amend |
| `POST /api/returns` `{year, kind}` | the new row |
| `DELETE /api/returns/{id}` | 204; purges that return's files only (`Workspace.purge_return`) |
| `GET, PUT /api/settings` | `{language: "zh" or "en" or null}` (null: follow the browser) |
| `GET /api/practice` | the synthetic person, documents, computed lines and sources; writes nothing |

- `GET /api/app`: `{"version": "0.1.0", "years": [{"year": 2026, "status": "planning_only"}, {"year": 2025, "status":
  "filing"}], "workspace": "~/taxfill-workspace"}`, newest year first.
- A return row is `{"id": "r_...", "year": 2025, "return_id": "default", "kind": "new", "stage": "empty", "documents":
  0, "updated": "2026-12-21T10:00:00-05:00" or null}`. `POST` answers 201. The list is newest first and includes returns
  the CLI or an MCP agent made (kind `new`). A `new` return takes the year's `default` return, the one those programs
  open, when it is free; every other return gets an id such as `checkup-1`. A planning-only year accepts only `new`.
- A year folder, `returns` folder or return folder that is a link is neither listed nor deleted, and nothing is created
  in it (409): a purge would destroy files outside the workspace.
- `web.sqlite3` is written only under the year's lock. A list opens it read-only; a create replaces an unusable one.
- `documents` is how many papers are typed in.
- `stage` says what is on disk, the furthest of: `empty`, `documents`, `profile`, `positions`, `drafts`. None of them
  means the return is right or ready.
- Settings belong to the workspace, not to a year: `<root>/.web-settings.json`, owner-only, written atomically. Purging
  a year leaves them.
- Error codes: 400 `bad_request`; 401 `token_invalid` (wrong or already used), `session_required`; 403 `host_forbidden`,
  `origin_forbidden`, `header_required`; 404 `not_found`; 405 `method_not_allowed`; 413 `body_too_large`; 422
  `invalid_request` (`params.fields`), `year_not_supported`, `kind_not_available`; 409 `folder_is_link`; 400
  `upgrade_refused` for a WebSocket or other upgrade; 500 `internal`, `storage_unavailable`; 503 `workspace_busy`.
- A path outside `/api` serves the built file, `index.html` when its last part has no extension, else 404. Before the
  frontend is built, those pages say so with status 503.

## Pages

- Pages are hash routes (`#/returns/<id>`), so a reload needs nothing from the server and no id reaches it as a path.
- Every card and dialog that creates a return says what this version cannot do with it yet.
- The theme is not a setting: it is a cookie, `taxfill_theme` (`light` or `dark`; none follows the system), written by
  the page. localStorage belongs to one port and the port changes at each start.
- A home card whose 2026 return or 2025 checkup exists reads "Continue" and opens it. "New return" on My returns can
  still make another; the second of a kind and year is titled "2025 checkup (2)".

## Practice run

One fictional story, 2025: Alex Sample, single, on H-1B since at least 2023 and in the US since 2017, files Form 1040
with one W-2. The filed copy carried $6,200 of withholding; the W-2 says $6,800. Every figure and the identity result
come from `taxfill_core` when the route is called; the as-filed column is the story's input. It writes nothing.

```
{ "synthetic": true, "year": 2025,
  "person": {"name": "Alex Sample"},
  "identity": {"answers": [{"id": "status_2025", "value": "h1b"}, {"id": "status_2024", "value": "h1b"},
                           {"id": "status_2023", "value": "h1b"}, {"id": "first_entry_year", "value": 2017},
                           {"id": "days_2025", "value": 350}, {"id": "days_2024", "value": 345},
                           {"id": "days_2023", "value": 340}],
               "result": {"status": "resident", "return_form": "1040", "definitive": true,
                          "reason_codes": ["substantial_presence_met"], "citations": [Citation]}},
  "documents": [{"id": "w2-1", "type": "W-2", "issuer": "Example Employer LLC",
                 "boxes": [{"box": "1", "amount": "68000.00"}, {"box": "2", "amount": "6800.00"}]}],
  "lines": [{"line": "1a", "key": "wages", "as_filed": "68000.00", "recomputed": "68000.00", "difference": "0.00",
             "source": {"kind": "document" | "calculation" | "law", "document_id": "w2-1"?, "box": "1"?,
                        "formula": [{"op": "subtract", "line": "11b"}, ...]?, "citations": [Citation]}}],
  "totals": {"federal_only": true, "as_filed": {"kind": "owed", "amount": "215.00"},
             "recomputed": {"kind": "refund", "amount": "385.00"}, "difference": "600.00"},
  "findings": [{"code": "withholding_mismatch", "line": "25a", "document_id": "w2-1", "box": "2"}] }
Citation = {"title": "...", "url": "https://..."}
```

Line numbers are those printed on the 2025 Form 1040; `key` is the i18n key (`line.<key>`). Lines blank in this story
are left out. In `formula`, `op` is the operation of the whole line, repeated on each operand in order: `subtract` is
the first line minus the second, never below zero; `copy` is the same amount as that line; `tax_table` looks that line
up in the Tax Table. `difference` is recomputed minus as filed, so line 37 reads `-215.00`; `totals.difference` is the
full swing. Citation titles are the engine's own English text and can be long. The response has no filing status: the
page's own text says Alex is single. The page's test fixture, `frontend/tests/practice.fixture.json`, is this route's
output (a test compares them).

Screens: who Alex is, the documents,
as filed beside recomputed (each line opens to its source and calculation), what it means and what a real person would
do next. "Practice, fictional data" stays visible throughout.

## P2: questionnaire and documents

Pages: `#/returns/<id>` (overview with real progress and one next step), `#/returns/<id>/identity/<step>` (a step id or
`result`; without one, the first step still open; `/<person>.<question id>` after it goes to that question),
`#/returns/<id>/documents`, `/documents/new`, `/documents/new/<kind>` and `/documents/<doc id>`. The sidebar's Identity
and Documents open the return on screen or the only one, else a picker.

- An answer is saved when it is complete: a pick at once, typing after a pause. Half an answer stays in the control
  and says what it lacks when the person moves on; it is never sent.
- On 409 `changed_elsewhere` the page reads the return again. If the changed answer is another one, it sends this one
  again; if it is the same one, it keeps what is typed and asks which to keep.
- An edit that is unfinished, refused, in conflict or kept back by a failed save makes the saved conclusion out of date.
  While it is one the conclusion is drawn from (the `status`, `presence` and `earlier` steps, and `marital_status`), the
  panel, the overview and the result say "Cannot tell yet" and name the answer instead of a form. Whatever it is, its
  step is open and loses its tick.
- A document is saved with its button. A changed form says "Not saved yet" with Save and Discard, also when it is opened
  again, and the document list marks it. The draft is in this tab's memory only.
- A conflict shows the other version: the other answer in one line, or the boxes of a document that differ.
- The page says "saved" only when nothing typed waits to be sent. When the server is gone it says so in place of the
  page; half an answer is then lost, everything saved is there at the next start.
- One-click visa paths fill in the statuses and activities, never a date.

### Where things are kept

- Answers go into the profile (`Workspace.save_profile` with `expected_revision`, provenance user-stated), so the CLI
  and the MCP server see them. Nothing the profile already holds, from any program, is dropped or restated.
  `workspace_load` and `workspace_save` take a year and no return id, so other programs reach only the year's own return
  (`default`): a checkup, an amendment or a second return is the app's alone.
- What the profile cannot hold goes into owner-only JSON beside it, written by core through the same lock and atomic
  write, never into SQLite: `interview.json` (trips, "I don't know" marks, rows set aside) and `documents/entered/<doc
  id>.json` (box values). Each has a `schema`; a newer one is refused. `purge_return` removes both. Nothing is written
  behind a `documents` or `documents/entered` folder that is a link, because a purge would not follow it.
- A temporary file that a killed program left behind is removed at the next write in that folder, under its lock.
- `Workspace.save_answers(profile=, interview=, expected_revision=)` writes the two under one lock;
  `answers_revision()` covers both and is the interview's `revision`.
- New core modules: `presence.py` (trips to day counts, first day present), `entered_documents.py` (store, list,
  delete, check). An entered document also has its row in `profile.income_documents` (kind, `have`, file, owner). The
  file is the record: a kill can leave a file without its row, never a row without its file, and the next change adds
  the row. The profile knows no joint owner, so a joint document's row says `taxpayer` and its file says `joint`.

### Interview

The server owns the questions; the page renders controls. No tax rule is written in TypeScript or in a route: which
question is open comes from `intake_checklist` and `classify_person`, and the conclusion is theirs unchanged.

| Route | Result |
|---|---|
| `GET /api/returns/{id}/interview` | `Interview` |
| `PUT /api/returns/{id}/answers` `{question, person?, state, value?, revision}` | `Interview`; `person` is `taxpayer` when left out; 409 `changed_elsewhere` when the revision is old |

```
Interview = {"revision": "...", "year": 2025,
  "steps": [{"id": "status" | "presence" | "household" | "states" | "documents" | "earlier", "state": "todo" | "started" | "done"}],
  "questions": [Question], "conclusion": Conclusion, "handled_later": ["tax_id", "address", "bank_account", ...]}
Question = {"id": "visa_periods", "person": "taxpayer" | "spouse", "step": "status", "control": Control,
  "state": "open" | "answered" | "unknown", "value": ... or null, "needed": bool, "fixed"?: true, "variant"?: "code_w",
  "options"?: [code], "min"?, "max"?, "years"?: [2025, 2024, 2023], "optional_years"?: [2026],
  "activities"?: {"F-1": [code]}, "computed"?: {...}, "notes"?: [{"code", "params"}]}
Conclusion = {"status": "resident" | "nonresident" | "dual_status" | "undetermined", "return_form": "1040" | "1040-NR"
  | "dual_status" | "undetermined", "definitive": bool, "supported": bool, "reason_codes": [code],
  "facts": {"year", "days"?, "days_last"?, "days_before_last"?, "counted", "counted_last", "counted_before_last",
  "weighted_days": "243 1/3", "exempt_years": [2024], "residency_starting_date"?,
  "year_running"?: true, "here_from"?, "visa_from"?, "last_day_present"?, "next_year_met"?: true},
  "missing": [{"question": id, "person", "year"?: n}],
  "citations": [Citation], "limits": null or {"tax_year": 2025, "within": bool, "outside": [code], "inputs_open": n},
  "spouse": Conclusion without `spouse`, or null when not married}
```

`state` in the PUT is `answered`, `unknown` or `clear`. "I don't know" is a real answer: it is kept, it is not asked
again on every visit, and the conclusion names it as missing where it matters. `needed` says that the engine or the
conclusion still waits for the question; it is false once an answer is complete that only `interview.json` can hold (no
dependents, somebody else files, a year's form not known), although the engine goes on asking. A question the facts
make pointless is not in the list; its stored answer is kept and comes back when it matters again. "I don't know" on a
list (visa periods, trips, states, dependents) sets the rows aside in `interview.json`, and `clear` brings them back.

`variant` asks the same question in other words, `q.<id>.prompt.<variant>`: `hsa_coverage` has `code_w` when an entered
W-2 shows code W. The page adds `running` to `marital_status` itself while `year_running`.

| Control | Value |
|---|---|
| `yes_no`, `choice`, `date`, `integer`, `country`, `text` | `true`, a code, ISO date, number, ISO 3166 alpha-2 code, string |
| `visa_periods` | `[{"status": "F-1", "activity": "student" or null, "start": date, "end": date or null}]` |
| `presence` | `{"trips": [{"left": date, "returned": date or null}], "no_trips": bool, "day_counts": {"2024": 300}}`; `computed`: `{"2025": {"days": 351 or null, "first_day": date or null, "source": "trips", "stated", "recorded", "before_entry" or null, "from_trips": 351 or null, "through": date or null}}` |
| `state_periods` | `{"lived": [{"state", "start", "end"}], "worked": [{"state", "start", "end", "remote", "employer_state"}], "no_us_home": bool, "no_us_work": bool}` |
| `dependents` | `[{"name", "relationship", "born", "has_ssn", "us_status"}]`, `[]` for none |
| `filed_forms` | `{"2024": "1040" or "1040-NR" or "dual_status" or "1040_with_6013_election" or "not_filed" or "unknown"}` |

Presence: from the first entry onward a person is in the US except for the trips. The day of leaving and the day of
coming back both count as days in the US. `years` always holds the tax year, the two before it and every year touched
by an F, J, M or Q period, because the engine needs them all (`presence_years`). The third year before the tax year
joins them when a visa period touches it and the trips give its days, or the engine asks for it: it is part of last
year's day test, and being a resident last year decides when residency starts. A stated count wins over the trips
and says so. `days` null means the answers do not settle it, never zero: without `no_trips`, no trips is not an answer.
Counting stops today, so a year still running has `through` and the days so far; the user may state the year's total.

- Trips that contradict each other are refused with 422 and the first of `PresenceError.problems` as `code` and
  `params`; `params.trip` is the row's position. `count_presence(...).notes` are codes to show, not errors.
  The `presence` question carries them as `notes: [{"code", "params"}]`.
- `exceptions_not_applied` is always among them. Pub 519 leaves some days out (Canada and Mexico commuters, transit
  under 24 hours, foreign vessel crew, a medical condition, NATO visas, US territories) and lets up to 10 days not
  start residency; the app counts the ordinary case and says so.
- `PresenceResult.to_record()` gives the profile entries. They are user-stated, never `computed`: the engine reads a
  computed count as one from I-94 history and stops asking for a recount.

Question ids, in `questions.py`. A question is the pair of `id` and `person`; the spouse's have the same ids. The page
shows an id it does not know with a general text.

| Step | Ids |
|---|---|
| `status` | `us_status` (choice: `citizen`, `green_card`, `neither`), `green_card_since`, `citizenship` (taxpayer), `ever_in_us` (spouse, yes_no), `visa_periods` |
| `presence` | `first_entry` (date), `presence`, `first_day_present` (date, when the trips do not settle it and whenever the conclusion names it as missing) |
| `household` | `name`, `birth_date`, `marital_status` (choice: `married`, `unmarried`, `widowed`), `lived_apart`, `spouse_death_year`, `home_for_child`, `home_for_relative`, `dependents`, `child_care`, `other_filers`; for the spouse `name`, then the `status` and `presence` questions in their own steps |
| `states` | `state_periods` |
| `documents` | `marketplace_insurance`, `foreign_accounts` (yes_no), and the text questions of deductions and payments (`itemizable_items`, `estimated_payments`, `extension`, ...) that the documents raise; the word "none" is an answer |
| `earlier` | `filed_forms` |

- `LATER` in `questions.py` lists the engine questions P2 does not ask, each with the reason and its `handled_later`
  code: tax ID, address, bank account, filing status, the section 6013 election, bank-interest detail, and two 2026
  planning inputs. A test walks intake.py and fails on an id that is in no list.
- `fixed`: the answer belongs to a document or is one this page cannot show (`value` may be null). Changing it answers
  422 `answered_elsewhere`.
- `us_status` can read `citizen_or_green_card`: another program recorded a U.S. person without saying which. It can be
  shown and not chosen.
- A day count another program recorded (`source` `recorded`, note `recorded_elsewhere`) stays until the user types
  another count for that year. Trips and "clear" do not touch it.
- Saying again what is stored changes nothing, provenance included. A changed row keeps the fields not asked about.
- A tax year still running is counted up to today at every read, without saving; `optional_years` is the year after the
  tax year, for the First-Year Choice. The page shows it as an optional row, and the choice's text links to it.
- An entered document answers for itself: `w2_box14`, `hsa_coverage` and `dividend_boxes` are not asked when every such
  document is typed in, except `hsa_coverage` when one shows code W, for the months and who was covered. For this an
  empty box is read as empty on the paper, the one exception to "an empty box is not entered".
- The `visa_periods` note `starts_after_first_entry` (`period`, `here_from`, `visa_from`) says that the list begins
  after the first entry.
- Other 422 codes: `invalid_request` with `fields` (`body.value.0.start`), `question_not_available`, `periods_overlap`
  and `open_period_not_last` (`period`, `other`: rows from 0), `looks_like_tax_id`, `first_day_does_not_fit`. 409:
  `answers_damaged` (also for a damaged `meta.json`, on reading and writing), `newer_schema`.

The conclusion is the engine's result as codes (`REASON_CODES`), never its sentences. `other_rule_applies` and
`not_settled_other` stand for what has no code; the engine's citations are always beside them. The page is stricter than
the engine, never looser. It says `undetermined`, with no form, also when: the green-card start date is not given; a
citizen has a green-card date inside or after the year, or a visa period that runs into it (`citizen_with_visa`); the
tax year's own days are not recorded (the engine counts them as zero); or the year is not over and its remaining days
could still make a nonresident a resident. The trips go to the engine as days (`stays`), so that only days outside a
student or scholar period count in a year that has both, and the residency start and the 31 days in a row are looked for
on days spent here. Someone whose days end before December 31 and who is no resident in the next year gets
`left_before_year_end`: still `resident`, but the page does not call it a full year. `dual_status` is its own outcome
with `supported` false and `limits`, the bounds of what TaxFill prepares. Codes that start with `election_` or
`first_year_choice` describe possible choices; no answer records one.

The backend exports its lists of question ids, options, reason codes and `handled_later` as constants, so that a test
can compare them with the text keys.

Text keys: `q.<id>.prompt`, `q.<id>.help`, `q.<id>.why`, `q.<id>.option.<code>`, `reason.<code>`; `.spouse` variants
where the wording differs. SSN, address and bank account are not asked in P2; the page says when they will be.

### Documents

| Route | Result |
|---|---|
| `GET /api/document-kinds` | `[{"kind": "W-2", "title", "source_url", "owners": [...], "boxes": [{"key", "label", "type", "required"}]}]` from `DOC_SPECS`, without SSN, TIN and EIN boxes |
| `GET /api/returns/{id}/documents` | `{"documents": [Document], "required": [{"kind": "W-2", "status": "have" or "missing" or "not_applicable"}]}`: what is entered, and what the engine still wants |
| `POST /api/returns/{id}/documents` `{kind, owner, payer, boxes}` | 201 `Document` |
| `PUT`, `DELETE /api/returns/{id}/documents/{doc_id}` | `Document` (body has `revision`), 204 |

```
Document = {"id": "d_...", "kind": "W-2", "owner": "taxpayer" | "spouse" | "joint", "payer": "Example LLC",
  "boxes": {"1": "68000.00", "13_retirement": true}, "revision": "...", "missing": ["2"],
  "checks": [{"code": "...", "boxes": ["4"], "params": {}}]}
```

`PUT` replaces owner, payer and all boxes; the kind cannot change. Amounts are strings: `6,800.00` is read, `6800,00` is
refused. `owners` has no `joint` for one person's documents (W-2, IRA and HSA forms). Text that looks like an SSN, TIN
or EIN (nine digits, alone or grouped 3-2-4, 2-7, 3-6 or 3-3-3 with spaces, dots or dashes) is refused in every box,
name and answer. One exception: in 1099-B box 1a, what was sold, nine digits with a valid CUSIP check digit are kept.
Codes: `PROBLEM_CODES` (422) and `CHECK_CODES` in `entered_documents.py`; one damaged file makes the list answer
`document_damaged` with its id, and it can be deleted.

A refused document answers 422 with the first problem as `code` and `params`, and every one in `params.problems`
(`[{"code", "params"}]`), so the page can mark each box.

The engine has one label for every year, "Box 14a (before 2026: box 14)", and marks a later box, "Box 14b (2026
onward)". The page shows the number of the return's year and leaves out a box that year's paper does not have, unless
it already holds something.

First: W-2, 1042-S, 1099-INT, 1099-DIV, 1099-B, with bilingual box names. Other kinds in `DOC_SPECS` are offered with
the printed English label. An empty box is "not entered", never zero. `checks` are arithmetic oddities to look at again
(for example W-2 box 4 far from 6.2% of boxes 3 and 7, a box 12 code with no amount, a state that is none); they never
say a document is right. Copy the printed figure. The W-2 form has one state line; it says to keep a second one for
later and not to add a second W-2 for it.

## P3 engine: read, compute, compare

Core modules, no web imports. Tax year 2025, federal. Money inside is whole dollars rounded the way the forms say;
document boxes keep cents until the line that adds them.

```python
# compute_return.py
compute_return(facts: ReturnFacts) -> ComputedReturn        # raises OutOfScope(problems=[Problem])
facts_from_workspace(ws, today=None) -> FactsResult         # facts, or None with every problem; scope_id
check_facts(facts) -> (Scope, [Problem])                    # what facts_from_workspace ends with
all_questions() -> {id: Question}, read_answer(question, value)
PROBLEM_CODES, NOTE_CODES                                   # every code; each needs a text
Problem:       code, params, kind "missing"|"unknown"|"out_of_scope"
ReturnFacts:   year, form "1040"|"1040-NR", filing_status, residency Residency, documents [FactDocument], dependents,
               answers {"taxpayer.blind": value}, unknown ["taxpayer.blind"], notes [Note]
Residency:     status "resident"|"nonresident"|"dual_status", starting_date, citizen, country, statuses_in_year, result
ComputedReturn: year, form, filing_status, scope_id, forms {form_key: {line: Line}}, boxes {form_key: [checkbox line]},
               entries {form_key: {line: text}} (dates, a country, a treaty article, the rate of a Schedule NEC column),
               not_due {form_key: {line: Source}} (worked, and blank because of these inputs; "*": the whole form),
               outcome {kind "refund"|"owed"|"even", amount}, notes [Note(code, params)]
Line:          amount, source Source
Source:        kind "document"|"calculation"|"law"|"answer", inputs [{form, line} | {document_id, box} | {question}],
               op (one of OPS), citations

# read_return.py
read_return(pdf, year=2025, *, timeout, memory_mb) -> FiledReturn       # in a separate process; never raises for content
filed_from_entries(form, {line: amount}, *, year, filing_status) -> FiledReturn        # typed lines, the main path
combine([FiledReturn]) -> FiledReturn        # the return and its schedules read or typed one by one
KEY_LINES:     {form_key: (KeyLine(line, label, first),)}   # what to ask for; READABLE_FORMS = its keys
PARENTHESES_LINES: {form_key: {line}}        # boxes printed inside ( ): compare by size, the sign is as written
FiledReturn:   ok, form "1040"|"1040-NR"|None, year, filing_status, forms {form_key: FiledForm},
               copies {form_key: [FiledForm]}, problems [ReadProblem(code, params, blocking)]
FiledForm:     lines {key: FiledLine(raw, amount, page, how, confirm)}, boxes {key: FiledBox(checked, page, how, confirm)},
               unread [key], pages
               how "field"|"position"|"typed"

# line_boxes.py
line_boxes(form_key, year, *, blank=None, download=True) -> {line: LineBox}
LineBox:       line, type, page, rects [LineRect(pdf (x0, y0, x1, y1), left, top, width, height)], label

# checkup.py
checkup(filed, facts: ReturnFacts | CheckupFacts, history: FilingHistory | None = None, *, today=None) -> Checkup
checkup_facts(ws, *, today=None) -> CheckupFacts     # use this, not facts_from_workspace: it survives a refusal
amendment_draft(result: Checkup, filed, history=None) -> AmendmentDraft       # only when the person asks for one
FilingHistory: filed_on, extended, payments [TaxPayment(kind "with_return"|"after_filing", amount, paid_on)],
               refund_received, refund_difference, irs_changed, irs_adjusted, amended_before, spouse_filed,
               fica_parts {document_id: FicaPart(social_security, medicare)}, fica_repaid {document_id: amount}
Checkup:       year, form_check, document_checks [DocumentCheck], arithmetic [ArithmeticCheck], line_diffs [LineDiff],
               fica, deadlines [Deadline], totals, computed ComputedReturn|None, problems [Problem],
               unable [Unable(code, params)], residency
FormCheck:     code, filed, expected, residency, conditions [code], filed_status, expected_status, problems, citations
DocumentCheck: check, code, params, lines, boxes, not_entered, as_filed, documents, difference, hints [Hint(code, params)],
               confirm, citations
LineDiff:      form, line, as_filed, recomputed, difference (recomputed less as filed),
               reasons [Reason(code, params, caused_by [Ref])], source, confirm
FicaCheck:     findings [FicaFinding(document_id, code, exempt [Period], amount, at_most, conditions, ...)], amount,
               route, citations
Deadline:      code, date, passed, params, amount_limit, citations
Totals:        as_filed, irs_adjusted, recomputed (ReturnTotals each), paid, refund_received, difference, code,
               still_open, assumed_blank, citations
AmendmentDraft: op "form_1040x"|"amend_1040nr", switch, result (the op's own), missing [Unable], detail
```

Rules

- A fact that is missing, unknown or outside the scope gives a refusal with every reason at once. No partial total, no
  refund figure, ever. The checks that need no recomputation (form, W-2 match, FICA, deadlines) still run.
- Every figure on a computed return carries its source. Constants come from `knowledge/`, tax from `calc`.
- Printed relations of the form pack must hold (as `dual_status._check_relations` does), but they are not the proof: the
  proof is a hand-worked case per scope, written from the official instructions by someone who has not read the code.
- The filed figures are never "fixed". As filed, IRS-adjusted, recomputed and already paid or refunded stay apart.
- A difference is explained by its root: a changed withholding line causes the total, the refund and the amount owed.
- Scopes, in order: `resident_w2` (single, one or more W-2, standard deduction), `resident_common` (all filing statuses,
  interest, dividends with preferential rates, dependents credits, simple stock sales, itemized when larger),
  `nonresident_wages` (Schedule A (1040-NR) state tax, India Article 21(2), student treaty exemptions the engine knows,
  Schedule OI, Form 8843), `nonresident_income` (Schedule NEC: dividends, royalties, gains and the 183-day rule, portfolio and
  bank interest exemptions, 1042-S credit), `dual_status_wages` (through `dual_status_return`).
- FICA withheld in error is its own finding with its own amount and route (employer first, then Form 843 with 8316).

### The calculator (`taxfill_core/compute/`, imported through `compute_return.py`)

- **A scope is one file** in `compute/scopes/` with a module-level `SCOPE`; it is found by itself, so scopes are written
  side by side. It declares the documents (kind: boxes that may be filled) and the answers it uses. Any other document,
  filled box or answer that says something refuses (`document_kind_not_covered`, `box_not_covered`,
  `answer_not_covered`). The first scope by `order` that takes the facts computes them. If none does and
  only answers are missing, the simplest scope that could compute them asks; if something is outside, the reasons are those
  of the scope with a use for the most of the documents, boxes and answers. Shared helpers: `sheet.py` (lines, sources,
  printed relations, carried amounts), `w2.py`, `shared.py` (the one copy of every rule two scopes need: the document
  checks, who can reach a credit, the senior deduction, Form 8959, excess Social Security, the payments, refund or owed).
- **Amounts, dates and citations of a year are in `knowledge/federal/<year>.yaml`**, never in the code: `return_sources` has
  the citation of each rule without one of its own (`engine.source`). `compute/years.py` is the one list of years.
- **The same income twice.** Every scope calls `shared.check_documents`: two documents of one kind, owner and payer with the
  same figures (`SAME_DOCUMENT`; a Form 1042-S also by income code, a Form 1099-B also by its dates), or a Form 1042-S and a
  Form 1099 with the same income in whole dollars, are `possible_duplicate_document`. A payer nobody typed counts as the
  same. **The person says which it is**, for each pair: `possible_duplicate_document {documents: [id, id], question:
  "same_document", person: "<id>+<id>"}` is an open question, and the answer goes into `return_answers` under
  `"<person>.<question>"`, with `person` copied from the problem (the ids in sorted order): "different" counts both, "same" is
  `same_document_entered_twice {documents}` until one of the two is deleted. "I don't know" gives `question_unknown` with the
  same params. The answer is about the figures of that time: `update_document` drops it (from `return_answers` and
  `unknown`) when the owner, the payer or any box of either document changes, so a pair that is still alike, or alike again, is
  asked about anew. That changes the answers' revision. An answer or an "I don't know" about a deleted document is ignored. A
  kind that a scope takes must be in `SAME_DOCUMENT` or `NO_FIGURES`; a test holds it.
- **Answers** are keyed as in the questionnaire. What the profile and the questionnaire have no field for is stored in
  `interview.json` as `return_answers: {"taxpayer.blind": false}`; "I don't know" goes into its `unknown` list. The
  questions are `all_questions()` (control, options); a scope may add its own. Money is a string or a whole number.
  The three payment answers and `itemizable_items` stay in words: "none" is none, anything else needs the dollars
  (`estimated_tax_paid`, `overpayment_applied`, `extension_paid`, `itemized_amounts`), federal payments only.
- `question_open {question, person, year?}` and `question_unknown` raise a question (and `possible_duplicate_document`, about
  a pair of documents), only when a line depends on it. Always: `birth_date`, `blind`, `claimed_as_dependent`, `other_items`
  (a checklist, `[]` = none of them), Marketplace insurance, foreign accounts, the items to deduct and the three payments.
  Within reach only: `ssn_valid_for_work`, `main_home_in_us` (read from the state periods when they settle it),
  `eic_child_of_another`, `eic_disallowed_before`, `full_time_student`, `treaty_exemption`, `student_arrival_in_time`.
- Problem params hold ids, years, positions, codes and the row kind of the profile, never a typed amount or answer.
- `PROBLEM_CODES` and `NOTE_CODES` (`compute/codes.py`) list every code; `test_compute_codes.py` holds them to the source and
  to this file. `document_kind_not_covered` has `{document_id, document_kind}` for an entered document and
  `{document_kind, owner}` for a listed form that cannot be typed in here (1099-LTC, 1098). The figures of a Form 1098 are
  answers: `itemized_amounts`.
- Other problem codes: `document_missing` / `document_not_entered {document_kind, owner}`, `document_damaged {id}`,
  `document_box_missing` / `box_not_readable {document_id, box}`, `possible_duplicate_document {documents, question,
  person}`, `same_document_entered_twice {documents}`, `answer_not_readable`, `facts_contradict {questions}`,
  `residency_not_settled`, `year_not_covered`, `year_not_over`, `left_before_year_end`, `section_6013_election_not_covered`,
  `residency_not_covered`, `filing_status_not_covered`, `dependents_not_covered`, `claimed_as_dependent_not_covered`,
  `document_owner_not_covered`, `w2_code_not_covered`, `box_14_not_covered`, `negative_amount`, `excess_deferral_possible`,
  `item_not_covered {item}`, `itemizing_may_be_larger`, `savers_credit_may_be_due`, `eic_after_disallowance_not_covered`,
  `treaty_claim_not_covered`, `internal_check_failed {form, relation}`.
- Note codes: `underpayment_penalty_not_figured`, `one_employer_withheld_too_much_social_security {document_id}`,
  `treaty_exemption_not_claimed`, `treaty_not_checked`, `closer_connection_not_considered`.
- A dual-status year that ends as a resident has `form` "1040" and `residency.status` "dual_status". Residency is settled
  as on the residency page; `test_web_compute_residency.py` holds the two together.
- Form 8959 is filed only as its instructions say (Who Must File): over the amounts, or when more than 1.45% was withheld. The
  rounding of lines 19 and 21 alone makes no credit of $1.
- **A filer someone else can claim** (`claimed_as_dependent`; both resident scopes, and either spouse of a joint return):
  box 12a, and the standard deduction from the worksheet for dependents. Two more questions, each only when a line depends on
  it. `claimed_on_another_return`: does somebody claim them for the year? Then there is no student loan interest deduction, no
  education credit and no saver's credit. `claimant_has_to_file`: must the one who could claim them file a return, or do they
  file one for more than a refund of withheld or estimated tax? Then there is no earned income credit without a child (a joint
  return is not asked) and no dependents: `dependents_of_a_dependent_not_covered`. With "no" both are open, as printed
  (i1040gi pp. 18, 19 and 42), and the deduction stays limited. Notes: `student_loan_interest_not_for_a_dependent`,
  `education_credits_not_for_a_dependent`. A nonresident who needs the answer still refuses
  (`claimed_as_dependent_not_covered`), and so does investment income over $2,700 taxed at a parent's rate.
- `resident_w2` leaves these to later scopes and refuses them: itemizing that could be larger, the saver's credit, tips,
  overtime, HSA, any income beside wages.

#### `resident_common` (`compute/{common,household,investments,deductions,credits}.py`)

- A U.S. resident all year, any of the five statuses. Documents: W-2 (boxes 7 and 10 too), 1099-INT, 1099-DIV, 1099-B (one
  form is one sale, or a broker's total without a date), 1098-E, 1098-T. It fills Schedules 1, 1-A, 2, 3, A, B, D and 8812,
  and Forms 2441, 8863, 8949, 8959, 8960. The figures and the reasons come from one pass.
- **Persons.** Answers can be about `dependent_1`, `dependent_2`, ... in the order of the saved dependents, as in
  `return_answers: {"dependent_1.lived_with_you": true}`. The number is a place, not a name: when a dependent is added,
  removed or moved, the web must move or clear these answers. One past the end of the list is `answer_not_readable`.
- **A question appears when a line depends on it**, so answering can bring new ones; ask again after each save.
  Couple: `resident_all_year` (spouse), `married_at_year_end`, `spouse_itemizes`, `community_property_state`,
  `spouse_no_income_not_filing`, `separated_from_spouse`. Dependent: `can_be_claimed`, `relation` (choice),
  `lived_with_you`, `lived_with_you_in_us`, `full_time_student`, `permanently_disabled`, `has_itin_or_atin`; also
  `unlisted_child`, `credits_disallowed_before`. Income: `interest_adjustments`, `dividend_adjustments`,
  `nondividend_over_basis`, `sales_adjustments`, `foreign_account_income`, `foreign_accounts_over_10000`, `foreign_trust`,
  `capital_loss_carryover_short`, `capital_loss_carryover_long`. Under 24: `earned_over_half_support`, `parent_alive`.
  School, for each student: `education_expenses`, `aotc_claimed_four_years`, `half_time_toward_degree`,
  `finished_four_years`, `drug_felony`. Care: `care_expenses` (each child), `unable_to_care_for_self`,
  `care_benefits_carried_in`, `care_benefits_not_used`. Deductions: `mortgage_fully_deductible`, `charity_not_cash`,
  `qualified_tips`, `qualified_overtime` (each filer), `car_loan_interest`. `compute/common.py` says what each one means.
- `other_items` has a new item, `capital_loss_carryover`. Worked here: that one, `overtime_pay`, `tip_income`,
  `car_loan_interest`, `student_loan_interest`, `education_costs`, and `foreign_tax_paid` when a Form 1099 shows the tax.
  Every other item refuses.
- **Foreign tax** (1099-DIV box 7, 1099-INT box 6) up to $300, $600 on a joint return, is a credit on Schedule 3 line 1
  without Form 1116, and only by the person's own choice: `foreign_tax_credit` ("claim", "do_not_claim"). A claim asks for the
  conditions of i1040gi p. 115: `foreign_income_all_on_us_forms` (1: all of the year's foreign income is interest and
  dividends, and it and the tax are on Forms 1099 or K-3), `foreign_shares_held_16_days` (3: at least 16 days, and no duty to
  pass the payments on), `foreign_tax_creditable` (4 and 5: no Form 4563 or Puerto Rico exclusion; the tax was owed, with no
  refund or lower treaty rate open, to a country the United States recognizes and does not list for terrorism). The text must
  say that tax above the U.S. tax is lost and carries to no other year (`foreign_tax_over_the_tax_is_lost {amount}`). Over the
  limit, whatever was chosen, is `foreign_tax_credit_not_covered {limit}`; a condition not met is the same code with
  `{questions}`. Not claiming leaves the note `foreign_tax_credit_not_claimed`.
- Overtime is asked about with `overtime_pay` in `other_items`, or when a W-2 names it in box 14 (i1040gi p. 106). The other
  scopes refuse that label (`box_14_not_covered`).
- A form filed once per student or page has the keys `f8863`, `f8863_2`, ... and `f8949`, `f8949_2`, ...
- **Amounts and checkboxes only.** Text cells are left out and must be filled from the documents and the profile: payer names
  (Schedule B), description, dates and code (Form 8949), the decimals on Form 2441 line 8 and Form 8863 lines 6 and 17,
  the care provider, the school, the vehicle, Schedule EIC. A note names what the person still has to supply.
- Schedule B adds its rows as printed, in whole dollars, and lines 2b and 3b follow it. Without Schedule B the cents are
  added first.
- Checked and refused, never left out in silence: alternative minimum tax (Form 6251 is worked as a test), a child's
  investment income (Form 8615), the saver's credit, a mortgage or gifts past the simple limits, community property.
- More problem codes: `alternative_minimum_tax_not_covered`, `care_benefits_on_separate_return_not_covered`,
  `care_benefits_over_limit_not_covered {person}`, `care_for_unlisted_person_not_covered`, `child_elsewhere_not_covered
  {person}`, `child_unearned_income_tax_not_covered`, `community_property_not_covered`,
  `credit_after_disallowance_not_covered`, `dependent_cannot_be_claimed {person}`, `dividend_adjustments_not_covered`,
  `foreign_account_income_not_covered`, `foreign_trust_not_covered`, `gifts_of_property_not_covered`,
  `gifts_over_limit_not_covered`, `interest_adjustments_not_covered`, `itemized_deductions_not_covered`,
  `mortgage_interest_limit_not_covered`, `negative_amount {document_id, box}`, `nondividend_over_basis_not_covered`,
  `other_itemized_not_covered`, `sale_in_another_year {document_id}`, `sales_adjustments_not_covered`,
  `sales_not_covered {documents}`, `schedule_b_not_covered`, `separated_spouse_care_not_covered`,
  `spouse_not_resident_all_year`, `student_or_disabled_spouse_not_covered {person}`, `tips_beyond_box_7_not_covered
  {person}`, `tips_over_wage_base_not_covered {person}`, `too_many_payers_not_covered`, `unlisted_child_not_covered`.
- More note codes: `capital_loss_left_for_next_year {short_term, long_term}`, `care_provider_needed`,
  `care_statement_needed`, `child_credit_income_too_high`, `dependents_statement_needed`,
  `education_credits_income_too_high`, `education_credits_not_on_separate_return`, `fbar_due`, `form_8938_not_checked`,
  `niit_state_tax_not_deducted`, `sales_tax_not_considered`, `schedule_eic_needed`, `scholarship_more_than_tuition
  {document_id}`, `school_details_needed`, `spouse_must_itemize_too`, `student_loan_interest_not_on_separate_return`,
  `tips_and_overtime_not_on_separate_return`, `vehicle_number_needed`.
- Not checked: a treaty exemption of the spouse (only the taxpayer's own is asked about).

#### Nonresident and dual-status scopes (`compute/nonresident.py`, three files in `scopes/`)

- `nonresident_wages`: 1040-NR, single or married filing separately. Forms W-2, 1042-S (wages codes 18 and 20 and
  scholarship 16, exempt by treaty, code 04), 1098-E. `nonresident_income` takes over when there is a 1099-DIV, -INT, -MISC
  or -B or an investment 1042-S, with or without wages. `dual_status_wages`: Forms W-2 (at least one), 1099-INT (boxes 1,
  3, 4) and 1099-DIV (boxes 1a, 1b, 4), state tax as the one deduction, on `sched_a` and `sched_a_nr` by part of the year,
  arrival only; `form` is "1040" and `forms.f1040nr` is the statement, which stops at line 25d.
- **Which part of the year** a Form 1099's income was received in is asked, one amount for all documents of a kind, and
  never worked out from days: `nonresident_period_interest` (of 1099-INT boxes 1 and 3), `nonresident_period_dividends` (of
  1099-DIV box 1a), and only when the income is in both parts `nonresident_period_qualified_dividends` (box 1b) and
  `nonresident_period_other_withholding` (box 4 of both kinds). 0 is all of it as a resident. The resident part is on Form
  1040 lines 2b to 3b (Schedule B when due). The nonresident part: dividends on `sched_nec`, at 30% or the claimed treaty
  rate, that tax on `sched_2` line 17o and on the statement's lines 23a to 24; bank and documented Treasury interest is left
  out, and any other refuses `interest_not_covered`. Refused: net investment income tax (`dual_status_not_covered`), Form
  8615, and Schedule B for several payers whose income is in both parts (`schedule_b_not_covered`).
- A 1099 given to a nonresident goes on Schedule NEC, not on 1040-NR lines 3b or 7a: the form a payer chose changes neither
  the source nor the kind of the income. Bank and documented Treasury interest is not taxed (`interest_not_taxed`).
- A gain is taxed only with 183 or more days **of presence in the tax year** (exempt student days count) and a tax home in
  the U.S. This is not the residency test: a student can be a nonresident with 365 days.
- Treaty benefits need the person's "claim": `treaty_exemption` (China and Korea students, Canada's $10,000),
  `treaty_standard_deduction` (students from India), `treaty_investment_rates`. The rates are `investment_income` in
  `knowledge/treaties/*.yaml`. A teacher or researcher claim refuses.
- **A change of status in the year** (F-1 to H-1B, J-1 scholar to F-1): with the claim, `wages_while_student` asks for the
  part of the W-2 box 1 and Form 1042-S wages that is for work done while a student. The exemption is at most that and at most
  the treaty's yearly amount. Less than the wages on Form 1042-S, or more than all wages, is `facts_contradict`. India's
  standard deduction and a scholarship exempt by treaty refuse in such a year (`treaty_status_changed`). Every student claim
  has the note `treaty_student_work_is_your_position`: no source says whether optional practical training (OPT) pay counts.
  With several Forms W-2, state tax and only some of the pay earned as a student, `student_wages_on_w2` asks each form for
  its part of box 1. It is about a document: the problem's `person` is the document id and the answer is kept under
  `"<id>.student_wages_on_w2"`. The parts must add up (`facts_contradict`); an answer or an "I don't know" about a deleted
  document is ignored.
- **Years a treaty gives a student** (`student.time_limit_taxable_years`; only Korea's Article 21(1) counts them: 5 taxable
  years, the year of arrival is the first). When they are over nothing is offered and a claim is `treaty_time_limit_over`.
  When the record does not say when this stay began (an earlier entry in another status, whole years away), a claim asks
  `student_arrival_in_time {year}`: did you arrive for this stay in `year` or later?
- A sale needs its date (box 1c), and one of another year is `sale_in_another_year`, whatever the days of presence.
- State tax on treaty-exempt wages is left out of Schedule A (`state_tax_on_exempt_wages_left_out`; i1040nr p. 39), Form W-2
  by Form W-2 because 26 CFR 1.265-1(c) allocates directly first: the tax of a job that was all student pay goes with that
  pay. On a form with both kinds it is shared by box 16, which is a reading; `_state_tax_left_out` is the one place that
  decides it.
- Student loan interest without wages here changes nothing: Schedule NEC has no deductions. The note is the one of a
  separate return, `student_loan_interest_not_allowed`.
- Schedule OI is filled from recorded facts. What nobody was asked is in the note `schedule_oi_open {items}` and must be
  answered before filing; an empty item is not a "No".
- `first_year_choice` "make" sends a nonresident to `dual_status_wages`. Without an answer the note
  `first_year_choice_available` says it exists. The choice is never made for the person. The days of the next year come from
  the recorded stays, so before its day test is met the answer is `first_year_choice_not_available`. When last year's days do
  not settle whether it was a resident year, `filed_forms {year}` is asked.
- **Going back and forth between a treaty claim and the choice** needs no answer erased: what only the other path
  uses (`wages_while_student`, `student_wages_on_w2`, `spouse_itemizes`; the `nonresident_period_*` questions) is
  ignored. A treaty "claim" that still stands beside the choice refuses, and so does "yes" to `first_year_choice_last_year` on
  Form 1040-NR: that choice made the person a resident last year.
- Questions: `worked_outside_us`, `treaty_standard_deduction`, `treaty_investment_rates`, `dividends_from_us_companies`,
  `interest_from_bank_deposits`, `foreign_status_certified` (Form W-8BEN given to the payer), `royalty_type`,
  `tax_home_in_us`, `first_year_choice`, `first_year_choice_last_year`, `nonresident_period_wages`,
  `nonresident_period_withholding`, `nonresident_period_state_tax`, `nonresident_period_interest`,
  `nonresident_period_dividends`, `nonresident_period_qualified_dividends`, `nonresident_period_other_withholding`,
  `wages_while_student`, `student_wages_on_w2`; shared with `resident_common`: `spouse_itemizes`,
  `charity_not_cash`. `presence {year}` is asked when sales need the day count.
- More problem codes: `age_65_not_covered`, `income_code_not_covered {document_id, income_code}`, `treaty_status_changed`,
  `treaty_amount_over_limit`, `treaty_rate_not_covered {income}`, `treaty_gain_exemption_not_covered`,
  `state_tax_limit_not_covered`, `charity_limit_not_covered`, `dividend_source_not_covered`, `interest_not_covered
  {document_id}`, `royalty_not_covered`, `too_many_sales`, `investment_income_not_covered`, `no_investment_income`,
  `first_year_choice_made`, `first_year_choice_not_available`, `excess_social_security_not_covered`,
  `dual_status_not_covered`.
- More note codes: `schedule_oi_open {items}`, `form_8843_goes_with_it`, `treaty_statement_for_w2_wages`,
  `treaty_student_work_is_your_position`, `state_tax_on_exempt_wages_left_out`, `treaty_rates_not_claimed`,
  `payer_treated_as_us_person`, `interest_not_taxed`, `gains_not_taxed_under_183_days`, `gains_not_from_us_sources`,
  `no_net_gain`, `itemized_larger_than_standard`, `student_loan_interest_not_allowed`,
  `deductions_not_allowed_for_nonresident`, `dependents_not_allowed_for_nonresident`,
  `social_security_withheld_while_exempt`, `first_year_choice_available`, `first_year_choice_statement_needed`,
  `dual_status_paper_only`, `dual_status_statement_withholding {amount}` ("Stmt" and the amount beside line 25d).

#### Cases worked by hand (`packages/core/tests/data/hand_cases/`)

- 81 cases by someone who had only the official sources. `test_hand_cases.py` takes each one through a workspace and compares
  every line both ways, then puts the result through `checkup`, which must find nothing.
- A key changes only where a source proves it wrong; `corrections` in the file says what, why and where it is printed.
  `calculator.refuses` marks a case that must refuse. Two of those have a hand-worked answer but are outside what is
  built: a year of departure, and Form 1042-S in a dual-status year.

### Reading a filed return (`taxfill_core/read_return.py`, `line_boxes.py`)

- `ok` false: `problems` holds the reason (`blocking`) and nothing else is given. `BLOCKING_CODES` and `NOTICE_CODES` list
  every code with its params. `ok` true can still carry notices.
- **An empty line and an unread line differ.** `lines[key]` with `raw` "" was read and is blank. A key in `unread` is not
  known: never count it as zero. Typed returns list every line that was not typed there.
- `amount` is whole dollars, `raw` the text as filed ("-0-" is 0, cents are kept in `raw`). A text line (a date, a treaty
  article, a country) has `raw` only.
- Form, year and page come from the printed words, not the file name. Fields are matched to the official blank by name and
  place, so files joined or renamed by other programs read the same. A printed or flattened copy is read by position when
  it lies exactly over the official blank; `confirm` is then true on each line (`needs_confirmation`). A copy in
  another layout is `layout_unknown`, a picture `scanned`: ask for the key lines.
- Form 1040 with its dual-status statement on Form 1040-NR in one file is `two_returns`: ask for the 1040 alone.
- `filed_from_entries` takes the calculator's `filing_status` names as well; `FiledReturn` always has the short ones.
- macOS ties checkboxes of one name together when PDFs are joined and can change them. Such boxes carry `confirm`
  (`linked_fields`).
- The reader never downloads. With an official blank missing from the cache, a file that needs it is `blank_needed
  {forms}`: fetch those (`fetch.fetch_pack_blank`) and read again.
- Names, addresses, tax IDs, bank and phone numbers, and payer names are never returned. An amount box that holds words or
  an ID is `unread`. The few text lines take words from closed lists only: "Various" and "Inherited" for the dates of a sale,
  country names (`countries.py`) for Schedule OI items A and B and Form 8843, visa types and status words for item E, the
  code letters of Form 8949. Eight digits are a date only when the calendar has it. Anything else is `unread`.
- `rects` are shares of the page image (top-left origin, after CropBox and /Rotate); `pdf` is in points, bottom-left.
  `label` is the wording recorded in `knowledge/` and exists for few lines; `KEY_LINES` has a label for each of its lines.

### Comparing (`taxfill_core/checkup.py`)

- Codes are in `FORM_CODES`, `FORM_CONDITIONS`, `DOCUMENT_CODES`, `DOCUMENT_HINTS`, `REASON_CODES`, `FICA_CODES`,
  `FICA_CONDITIONS`, `FICA_ROUTE`, `DEADLINE_CODES`, `TOTAL_CODES`, `UNABLE_CODES`, `AMENDMENT_CODES`; each needs a text.
  `unable` is what could not be checked, with params; show it, it is never empty by silence.
- `history` is what only the person knows. `None` is "not answered" and is never read as zero or as "no".
- Every `difference` is what it should be less what was filed, for a line, a total and a document check alike.
- **Causes.** The filed amounts go through the computed return's own steps. A line that its inputs explain has one
  reason `follows` with `caused_by`, the lines the difference starts at (often several). A line that they do not explain
  is a cause itself and can also follow from others. `checked: false` on `follows`: the step (a credit table, a
  schedule) was not worked again with the filed amounts. Causes name documents, boxes or questions, never a payer.
- A line the correct return leaves blank follows from its inputs like any other (`not_due`): a credit claimed on too low an
  income is a consequence. `not_in_facts` is only for a line the calculator never works on.
- `arithmetic` is the filed return against its own printed calculations; it needs no facts. A line that was not given is
  never taken as zero: the relation is skipped, or the difference gets `lines_not_given`.
- Document checks allow 50 cents for each amount added. Hints are possibilities, all that fit. A nonresident's Forms
  1099-INT, the interest and dividends of a dual-status year, a spouse's documents on a separate return and kinds
  without a rule here are not compared and are listed in `unable`.
- Line by line only on the same main form. With the other form there are the form check and the totals.
- FICA: the person's own F, J, M or Q time as a nonresident, within the time worked for that employer. Only part of the
  time exempt: `split_needed` with `at_most`, until `fica_parts` gives the pay statements' figures. Additional Medicare
  Tax is left out (Form 8959, not Form 843). `amount` is empty while a finding is open.
- Deadlines state the rule, not advice. `refund_claim_prepaid` is the earlier day after which a claim no longer reaches
  withholding, for a return filed late without an extension. Exceptions (disability, disaster, bad debts, foreign tax)
  are not worked out: `special_claim_periods_not_considered`.
- Totals are federal income tax only, without interest or a later penalty. `still_open` is empty until payments, refund
  and later changes are known. A difference has a direction code whoever it favours, and no "too small" limit.
- `amendment_draft` returns the calc op's result or every missing fact. It does not cover a dual-status year (by the
  days or by the First-Year Choice, here and in the document checks alike), a second
  change of a Form 1040-NR, or a joint return turned into separate ones. The text of the explanation is the op's draft.

## P3 web: the 2025 checkup

For a return of kind `checkup` (year 2025). Five parts, each with its own state on the overview: Identity and Documents
(P2, unchanged), The return you filed, A few more questions, Results. The person may open Results at any time; it shows
what can be told so far and names what is missing.

Pages: `#/returns/<id>/filed` (choose: import a PDF, or type the key lines), `/filed/lines` (check and correct),
`/questions`, `/checkup` (results), `/checkup/<form>.<line>` (one difference open), `/checkup/amend`.

### Where things are kept

- Core module `filed_return.py`, beside `entered_documents.py` and with its rules (owner-only JSON, `schema`, lock, atomic
  write, revision, links refused, removed by `purge_return`): `filed.json` holds form, filing status, lines, boxes, which
  lines the person confirmed, and the `FilingHistory`. The PDF is never kept: it is read from a private temporary file,
  removed before the answer is sent, also after a failure or a kill (swept at the next start).
- Return questions go into `interview.json` `return_answers` through core (`read_answer` checks them).
- Nothing computed is stored. SQLite gets no amount, name or line.

### Routes

| Route | Result |
|---|---|
| `GET /api/returns/{id}/filed` | `{"revision", "filed": Filed or null, "history": History, "key_lines": {"1040": [...], "1040-NR": [...]}}` |
| `POST /api/returns/{id}/filed/import` (multipart, one PDF, 20 MB) | `Preview`; saves nothing |
| `PUT /api/returns/{id}/filed` `{form, filing_status, lines, boxes, confirmed, revision}` | as GET |
| `DELETE /api/returns/{id}/filed` | 204 |
| `PUT /api/returns/{id}/filed/history` `{history, revision}` | as GET |
| `POST /api/blanks` `{forms}` | 204; downloads official IRS blanks for `blank_needed`, only after the person agrees |
| `GET /api/returns/{id}/return-questions` | `{"revision", "questions": [Question], "elsewhere": [...]}` |
| `PUT /api/returns/{id}/return-answers` `{question, person, state, value?, revision}` | as GET |
| `GET /api/returns/{id}/checkup` | `CheckupView` |
| `POST /api/returns/{id}/checkup/amendment` | `AmendmentView`; computed on request, saved nowhere |

- Import runs `read_return` in its worker process. A line in `unread` is shown as "could not read", never as 0 or blank.
  Every line with `confirm` must be ticked or corrected before it counts; until then the checkup leaves it out and says so.
- Typed lines go through `filed_from_entries`; every wrong entry is marked at once. A line left empty is asked: blank on
  the return, or not looked at. The two are never the same.
- Return questions are what `compute_return` still asks (`question_open`, `question_unknown`), one round after another,
  rendered from `all_questions()`. A question that belongs to the questionnaire or a document links there (`elsewhere`).
  "I don't know" is an answer. `dependent_N` answers are cleared when the list of dependents changes.
- Elections and treaty claims are asked in neutral words with both outcomes explained; nothing is preselected.

### CheckupView

The engine's `Checkup` as codes and decimal strings, plus document titles. No engine English reaches the page except
citation titles.

- While residency is open, the view has no `totals.recomputed`, no `line_diffs` and no `computed`; a test sends every
  incomplete answer set through the route and looks for a figure.
- Order on the page: the form used and the form expected; what differs from the documents; the money
  (as filed, adjusted by the IRS, recomputed, already paid or received, in separate columns, "federal only"); line
  differences, root causes first and the lines that only follow folded under them; FICA in its own box with its own
  total; dates; what could not be checked, always visible and never folded away.
- With no difference: "No differences found in what was checked", with the list of what was checked. Never "correct",
  "right" or "ready to file". A test bans those words in both languages on this page.
- Each difference opens to: as filed, recomputed, reason, the documents and boxes behind it, the calculation steps, the
  official source.
- A date that has passed says what is no longer possible and what still is. It never says that a refund is certain.

### Amendment drafts

A button, never automatic. It says first that this is a draft to read, not a form to send, and that a refund claim is the
person's decision. Shows the op's own result (columns A, B, C or the 1040-NR replacement), what is still missing, and
that the state return and FICA are separate. PDF drafts come in P4.

### Errors added

`pdf_not_readable`, `pdf_encrypted`, `pdf_too_large`, `pdf_no_text`, `wrong_year`, `form_not_supported`, `two_returns`,
`blank_needed` (`forms`), `blank_unavailable`, `reader_timeout`; the reader's codes, mapped one to one and tested.

## Text

- Every visible string is a key in `frontend/src/i18n/{zh,en}.ts` or the files by area under `i18n/{zh,en}/`; both
  languages must have the same keys (a test fails otherwise). A box's English name is the printed label the server
  sends; its Chinese name is in `i18n/zh/printed.ts`, one per printed phrase.
- `frontend/tests/backend.fixture.json` holds every question id, option, code and document kind the backend can send.
  `test_web_text_codes.py` fails when it is out of date (`--write` renews it), `codes.test.ts` when one has no text.
- Server text is codes and parameters, never prose. Official names stay in English beside the Chinese:
  "标准扣除 (Standard deduction)".
- Plain words for someone who has never filed. No tool, op or pitfall names.

## Look

Sidebar: Home, My returns, Documents, Identity, Calculation, History, Settings. Home: four cards (2026 return, 2025
checkup, amend an earlier return, practice run), then recent returns with their real stage. Footer: "Data stays on
this computer". Calm and quiet: system fonts, one accent colour, light and dark, WCAG AA contrast, visible focus, works
from 360 px up. An area not built yet says so plainly and is not a dead button. 2026 is labelled "estimate only".
