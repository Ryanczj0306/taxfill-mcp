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
compute_return(facts: ReturnFacts) -> ComputedReturn        # raises OutOfScope(problems=[Problem(code, params)])
facts_from_workspace(ws) -> FactsResult                     # ReturnFacts, or the open facts and out-of-scope codes
ReturnFacts:   year, form "1040"|"1040-NR", filing_status, residency (the engine's settled result), documents, people
               (born, blind, dependents), deductions, payments, treaty claims the person confirmed
ComputedReturn: form, filing_status, scope_id, forms {form_key: {line: Line}}, outcome {kind, amount}, notes [code]
Line:          amount, source Source
Source:        kind "document"|"calculation"|"law"|"answer", inputs [{form, line} | {document_id, box} | {question}],
               op code, citations

# read_return.py
read_return(pdf, year) -> FiledReturn        # fillable official PDFs only; anything else says so with a code
FiledReturn:   form, year, lines {key: FiledLine(raw, amount, page)}, boxes {filing status, ...}, unread [key], problems

# checkup.py
checkup(filed, facts) -> Checkup
Checkup:       form_check, document_checks, line_diffs [LineDiff], fica, deadlines, totals, unable [code]
LineDiff:      form, line, as_filed, recomputed, difference, reasons [Reason(code, params, caused_by)], source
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
