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
  work.py       long work, one piece at a time: ends with the page that asked for it, or with the app
  library.py    finds the returns; opened(id) is one return under its year's lock
  questions.py  the questionnaire: each question, what it answers for the engine, how it is read and written
  conclusion.py the engine's residency result as codes
  interview.py  reads the answers, changes one, shows the questionnaire
  routes/*.py   one APIRouter per area, thin: parse, call core, shape
  practice.py   the practice run's synthetic person, computed through taxfill_core
  static/       the built frontend (git-ignored; a wheel artifact)
packages/web/hatch_build.py            stops a wheel or sdist build that has no built frontend
packages/web/frontend/                 Vite + React + TypeScript + Tailwind + shadcn/ui (components vendored)
packages/web/frontend/e2e/             Playwright: app, filed and checkup-results.spec.ts on a mock server. On `taxfill
                                       web` itself: real, filed-real (a checkup typed in, a PDF read),
                                       checkup-draft-real, story.spec.ts (a return from the first question on, server
                                       killed twice) and checkup-story.spec.ts (two whole checkups in zh and en, one
                                       with the server killed on the way, one from a PDF, their figures worked out by
                                       hand in the file). steps.ts: what a person does, shared by the two stories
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

- `GET /api/app`: `{"version": "0.1.0", "years": [{"year": 2026, "status": "planning_only", "checkup": false},
  {"year": 2025, "status": "filing", "checkup": true}], "workspace": "~/taxfill-workspace"}`, newest year first. `checkup`:
  a filed return for that year can be entered and worked out again (`RETURN_YEARS`).
- A return row is `{"id": "r_...", "year": 2025, "return_id": "default", "kind": "new", "stage": "empty", "documents":
  0, "updated": "2026-12-21T10:00:00-05:00" or null}`. `POST` answers 201. The list is newest first and includes returns
  the CLI or an MCP agent made (kind `new`). A `new` return takes the year's `default` return, the one those programs
  open, when it is free; every other return gets an id such as `checkup-1`. A planning-only year accepts only `new`.
- A year folder, `returns` folder or return folder that is a link is neither listed nor deleted, and nothing is created
  in it (409): a purge would destroy files outside the workspace. A return in which one of its own files or folders is a
  link (`Workspace.links()`: answers, profile, `meta.json`, `filed.json`, entered documents, their folders) is listed, and
  every route on it answers 409 `folder_is_link`, deletion included: nothing is read or written behind the link, and a
  deletion that leaves the linked data in place is not called one. A link among the person's own papers in `documents`
  is theirs and stops nothing.
- The kind of a return is in its `meta.json` (`kind`), so it lasts as long as the return. `web.sqlite3` has a copy, and
  an older return without the field goes by that copy, by its `filed.json`, or by an id that starts with `checkup-`.
- `web.sqlite3` is written only under the year's lock. A list opens it read-only; a create replaces an unusable one. The
  journal of a write that a kill cut short is rolled back under that lock before the next read.
- `documents` is how many papers are typed in.
- `stage` says what is on disk, the furthest of: `empty`, `documents`, `profile`, `filed`, `positions`, `drafts`. None of them
  means the return is right or ready.
- Settings belong to the workspace, not to a year: `<root>/.web-settings.json`, owner-only, written atomically. Purging
  a year leaves them.
- Error codes: 400 `bad_request`; 401 `token_invalid` (wrong or already used), `session_required`; 403 `host_forbidden`,
  `origin_forbidden`, `header_required`; 404 `not_found`; 405 `method_not_allowed`; 413 `body_too_large`; 422
  `invalid_request` (`params.fields`), `year_not_supported`, `kind_not_available`; 409 `folder_is_link`; 400
  `upgrade_refused` for a WebSocket or other upgrade; 500 `internal`, `storage_unavailable`; 503 `workspace_busy`. A
  client that leaves while it sends is no error, and nothing is printed about it.
- Ctrl+C ends the app at once, also while a PDF is read or a blank is downloaded: work that nobody waits for is stopped.
- The page says that TaxFill has stopped only when a second request, `GET /api/settings`, fails too. A request can fail
  for its own reasons, such as a file that the browser may not read.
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
| `status` | `us_status` (choice: `citizen`, `green_card`, `neither`), `green_card_since`, `citizenship` (taxpayer; also with a green card that came during or after a time on a visa, when a treaty can still matter), `ever_in_us` (spouse, yes_no), `visa_periods` |
| `presence` | `first_entry` (date), `presence`, `first_day_present` (date, when the trips do not settle it and whenever the conclusion names it as missing) |
| `household` | `name`, `birth_date`, `marital_status` (choice: `married`, `unmarried`, `widowed`), `lived_apart`, `spouse_death_year`, `home_for_child`, `home_for_relative`, `dependents`, `child_care`, `other_filers`; for the spouse `name`, `birth_date` (where the calculator can need it: a joint return, a separate return with a spouse without income, a spouse who died in the year), then the `status` and `presence` questions in their own steps |
| `states` | `state_periods` |
| `documents` | `marketplace_insurance`, `foreign_accounts` (yes_no), and the text questions of deductions and payments (`itemizable_items`, `estimated_payments`, `extension`, ...) that the documents raise; the word "none" is an answer |
| `earlier` | `filed_forms` |

- Every question that a page can link to is in the list the questionnaire shows that person: a test follows the links of
  one person of each kind until the figures are there.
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

A year's `filed_forms` of `1040_with_6013_election` is a choice that goes on (Pub. 519, ch. 1). While it stands the result
is `undetermined` without a form, first reason `section_6013_election_continues`: both spouses count as residents, which
TaxFill does not work out. In a checkup, `dual_status` is not shown as "not supported": Results works out a simple split
year, but TaxFill fills in no forms for it.

The backend exports its lists of question ids, options, reason codes and `handled_later` as constants, so that a test
can compare them with the text keys.

Text keys: `q.<id>.prompt`, `q.<id>.help`, `q.<id>.why`, `q.<id>.option.<code>`, `reason.<code>`; `.spouse` variants
where the wording differs. SSN, address and bank account are not asked in P2; the page says when they will be, but not in
a checkup, where no form is filled.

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
read_return(pdf, year=2025, *, timeout, memory_mb, stop=None) -> FiledReturn       # in a separate process; never raises
                                             # for content. `stop` (a threading.Event) ends that process when it is set
filed_from_entries(form, {line: amount}, *, year, filing_status) -> FiledReturn        # typed lines, the main path
combine([FiledReturn]) -> FiledReturn        # the return and its schedules read or typed one by one
KEY_LINES:     {form_key: (KeyLine(line, label, first),)}   # what to ask for, with every line amendment_draft starts from
READABLE_FORMS = the keys of KEY_LINES
PARENTHESES_LINES: {form_key: {line}}        # boxes printed inside ( ): compare by size, the sign is as written
COUNT_LINES:   {form_key: {line}}            # money boxes of the form pack that hold a number of children or steps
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
               joint_statement, fica_parts {document_id: FicaPart(social_security, medicare)}, fica_repaid {document_id:
               amount}
Checkup:       year, form_check, document_checks [DocumentCheck], arithmetic [ArithmeticCheck], line_diffs [LineDiff],
               fica, deadlines [Deadline], totals, computed ComputedReturn|None, problems [Problem],
               unable [Unable(code, params)], residency
FormCheck:     code, filed, expected, residency, conditions [code], filed_status, expected_status, statement (the filed
               return needed the signed statement of section 6013), test_met_on (the day the next year's day test was
               met, beside `first_year_choice_too_early`), problems, citations
DocumentCheck: check, code, params, lines, boxes, not_entered, as_filed, documents, difference, hints [Hint(code, params)],
               confirm, citations
LineDiff:      form, line, as_filed, recomputed, difference (recomputed less as filed),
               reasons [Reason(code, params, caused_by [Ref])], source, confirm
FicaCheck:     findings [FicaFinding(document_id, code, exempt [Period], amount, at_most, conditions, ...)], amount,
               route, citations
Deadline:      code, date, passed, params, amount_limit, citations
Totals:        as_filed, irs_adjusted, recomputed (ReturnTotals each), paid, refund_received, difference, code,
               still_open, direction ("pay": tax to pay, on which interest runs; "claim": money to claim back in time; or
               null), assumed_blank, notes [Hint(code, params)], citations
AmendmentDraft: op "form_1040x"|"amend_1040nr", form "1040"|"1040-NR" (of the new figures), switch, result (the op's own),
               missing [Unable], detail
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
  Only when no document says what the person was paid: `any_w2`. "Yes" is a missing document, "no" the refusal
  `pay_without_w2_not_covered`: TaxFill does not guess that a paper is missing.
  Within reach only: `ssn_valid_for_work`, `main_home_in_us` (read from the state periods when they settle it),
  `eic_child_of_another`, `eic_disallowed_before`, `full_time_student`, `treaty_exemption`, `student_arrival_in_time`.
- Problem params hold ids, years, positions, codes and the row kind of the profile, never a typed amount or answer.
- `PROBLEM_CODES` and `NOTE_CODES` (`compute/codes.py`) list every code; `test_compute_codes.py` holds them to the source and
  to this file. `document_kind_not_covered` has `{document_id, document_kind}` for an entered document and
  `{document_kind, owner}` for a listed form that cannot be typed in here (1099-LTC, 1098). The figures of a Form 1098 are
  answers: `itemized_amounts`.
- Other problem codes: `document_missing` / `document_not_entered {document_kind, owner}` (the person said that there is
  one, or a list of documents does), `pay_without_w2_not_covered`, `document_damaged {id}`,
  `document_box_missing` / `box_not_readable {document_id, box}`, `possible_duplicate_document {documents, question,
  person}`, `same_document_entered_twice {documents}`, `answer_not_readable`, `facts_contradict {questions}`,
  `residency_not_settled`, `year_not_covered`, `year_not_over`, `left_before_year_end`, `section_6013_election_not_covered`,
  `residency_not_covered`, `filing_status_not_covered`, `dependents_not_covered`, `claimed_as_dependent_not_covered`,
  `document_owner_not_covered`, `w2_code_not_covered`, `box_14_not_covered`, `negative_amount`, `excess_deferral_possible`,
  `item_not_covered {item}`, `itemizing_may_be_larger`, `savers_credit_may_be_due`, `eic_after_disallowance_not_covered`,
  `treaty_claim_not_covered`, `internal_check_failed {form, relation}`. `CHECKUP_PROBLEMS` in `checkup.py` has one more,
  `joint_statement_unknown`.
- Note codes: `underpayment_penalty_not_figured`, `one_employer_withheld_too_much_social_security {document_id}`,
  `treaty_exemption_not_claimed`, `treaty_not_checked` (no treaty of that country is on file), `treaty_teacher_not_checked`
  (H-1B or O-1, from a country whose treaty can exempt the pay of a teacher or researcher),
  `closer_connection_not_considered`.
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
  standard deduction and a scholarship exempt by treaty refuse in such a year (`treaty_status_changed`). A claim on wages of a
  year with a time on optional practical training (OPT or STEM OPT) has the note `treaty_student_work_is_your_position`: no
  source says whether that pay counts. It is the person's own position.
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
  answered before filing; an empty item is not a "No". The items are `OI_OPEN`; a treaty's own is `treaty_1.months_claimed`.
- Treaty articles for students are offered to the student, never to a family member in F-2, J-2, M-2 or Q-3 status.
- `first_year_choice` "make" sends a nonresident to `dual_status_wages`. Without an answer the note
  `first_year_choice_available` says it exists. The choice is never made for the person. The days of the next year come from
  the recorded stays: the choice is open once the days so far meet that year's test, because more days cannot undo it, and
  before that the answer is `first_year_choice_not_available`. The Identity page, the question, the form check and the note
  go by the same rule. A total that the person typed for the next year is its count. When last year's days do not settle
  whether it was a resident year, `filed_forms {year}` is asked.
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
  `FICA_CONDITIONS`, `FICA_ROUTE`, `FICA_REPAID`, `DEADLINE_CODES`, `TOTAL_CODES`, `TOTAL_NOTES`, `UNABLE_CODES`,
  `AMENDMENT_CODES`, `CHECKUP_PROBLEMS`; each needs a text.
  `unable` is what could not be checked, with params; show it, it is never empty by silence.
- `history` is what only the person knows. `None` is "not answered" and is never read as zero or as "no".
- **A joint return with a nonresident.** It is open only with the choice of IRC 6013(g) or (h), which needs one spouse who is
  a citizen or resident at the end of the year and a signed statement. So when a filed joint Form 1040 has a spouse who
  was no resident all year, `history.joint_statement` is asked (`statement`), and until it is answered there is no expected
  form and no figure (`joint_statement_unknown`). With "yes", or a choice made in an earlier year and not ended
  (`CheckupFacts.choice_continues`), both are residents: such a return is not judged (`joint_choice_not_covered`,
  `section_6013_election_not_covered`). With "no" the condition is `joint_return_without_statement`. When neither spouse was
  a citizen or resident, no statement helps: `joint_return_of_two_nonresidents`, and nothing is asked. The draft of both is
  `joint_return_not_open`, never the rule that keeps a valid joint return from being split after the due date.
- **The First-Year Choice** is named in the form check only for a filed Form 1040 of a nonresident year, when it is made, or open
  and not answered (`first_year_choice_not_recorded`). A return sent before `test_met_on`, the day the next year's test was
  met, came too early for it: `first_year_choice_too_early`.
- **The standard deduction** a nonresident or a split year does not have is a cause of its own: the condition
  `no_standard_deduction_nonresident` when the forms differ and the new Form 1040-NR does not have it by the treaty with
  India, and the reasons `no_standard_deduction_nonresident` and `no_standard_deduction_split_year` on the line.
- Every `difference` is what it should be less what was filed, for a line, a total and a document check alike.
- **Causes.** The filed amounts go through the computed return's own steps. A line that its inputs explain has one
  reason `follows` with `caused_by`, the lines the difference starts at (often several). A line that they do not explain
  is a cause itself and can also follow from others. `checked: false` on `follows`: the step (a credit table, a
  schedule) was not worked again with the filed amounts. Causes name documents, boxes or questions, never a payer.
  Entered income that a line must not have is `not_taxed_here` or `belongs_on_form {form, lines}`; a child or other
  dependent who does not count is `person_not_counted {questions}`, with the answer that decided it; an amount that comes
  from a schedule nobody sent is `schedule_not_on_return {form}`, with what it is for (`about`, `documents`, `questions`).
- A line the correct return leaves blank follows from its inputs like any other (`not_due`): a credit claimed on too low an
  income is a consequence. `not_in_facts` is only for a line the calculator never works on.
- `arithmetic` is the filed return against its own printed calculations; it needs no facts. A line that was not given is
  never taken as zero: the relation is skipped, or the difference gets `lines_not_given`.
- Document checks allow 50 cents for each amount added. Hints are possibilities, all that fit. A nonresident's Forms
  1099-INT, the interest and dividends of a dual-status year, a spouse's documents on a separate return and kinds
  without a rule here are not compared and are listed in `unable`.
- `CheckupFacts.first_year_choice` is the recorded choice, set also while an open question leaves `facts` empty. With
  "make" a nonresident year is compared as a dual-status one, unless the calculator said
  `first_year_choice_not_available`. `arithmetic_checked` counts the printed calculations whose every line was given.
- Line by line only on the same main form. With the other form there are the form check and the totals. In a split year the
  lines of Form 1040 are compared. The Form 1040-NR beside it is a statement: it is not compared and not asked for
  (`statement_not_compared`), and it keeps no checkup open.
- FICA: the person's own F, J, M or Q time as a nonresident, within the time worked for that employer. Boxes 4 and 6 that are
  empty or 0 are `nothing_withheld`, which is how the Form W-2 of somebody who owes none looks, and nothing is asked. Only
  part of the time exempt: `split_needed {periods}` with `at_most`, until `fica_parts` gives the pay statements' figures. A
  family member (F-2, J-2, M-2, Q-3) owes these taxes: `family_not_exempt`. Additional Medicare
  Tax is left out (Form 8959, not Form 843). `amount` is empty while a finding is open. The route and the claim date are
  there while an amount is left; once the employer has paid all of it back, the route is `keep_the_letter`.
- Deadlines state the rule, not advice. `refund_claim_prepaid` is the earlier day after which a claim no longer reaches
  withholding, for a return filed late without an extension. `interest_from` is there while tax is still to be paid.
  What counts is the day a return was sent: one dated up to five days after the due date is `filed_just_after_due`, because
  the date can be the one it was accepted on. A payment before the year was over or after today is left out and named
  (`payment_date_impossible`). Exceptions (disability, disaster, bad debts, foreign tax) are not worked out:
  `special_claim_periods_not_considered`.
- Totals are federal income tax only, without interest or a later penalty. `still_open` is empty until payments, refund
  and later changes are known. A difference has a direction code whoever it favours, and no "too small" limit.
- **After a change** by the IRS or an own Form 1040-X, the return is what its total tax and total payments say, and only
  they are counted with. What that paper calls due or refunded settles what went back and forth before: line 20 of Form
  1040-X, like the bill of a CP2000, has the first refund in it. `overpaid` and `owed` are therefore compared and explained
  (`bill_includes_refund {refund}`, `bill_includes_payments {paid}`, `bill_not_explained`), never added. `still_open` is the
  recomputed outcome, plus what was paid, less the refund that was sent: received, or used for another debt.
  A refund that fits the first return or the changed one explains itself; any other needs a reason. One that has
  not come yet is `refund_not_arrived {amount}`. When the changed totals are the recomputed ones, `already_changed_by_irs`
  or `already_amended` says so, and the draft ends with `already_changed`.
- What the time limit leaves of a difference in the person's favour (IRC 6511(b)(2)) is a note: `claim_time_passed`, or
  `claim_limited {limit}`.
- `amendment_draft` returns the calc op's result or every missing fact. It does not cover a dual-status year (by the
  days or by the First-Year Choice, here and in the document checks alike), a second
  change of a Form 1040-NR, or a joint return turned into separate ones. The text of the explanation is the op's draft.
  Line 18 of Form 1040-X, the first overpayment, is worked out from the first return and never asked.

## P3 web: the 2025 checkup

For a return of kind `checkup` (year 2025). Five parts, each with its own state on the overview: Identity and Documents
(P2, unchanged), The return you filed, A few more questions, Results. The person may open Results at any time; it shows
what can be told so far and names what is missing.

Pages: `#/returns/<id>/filed` (choose: type the key lines, or import a PDF), `/filed/lines` (type, check and correct),
`/filed/history` (what happened afterwards), `/questions`, `/checkup` (results), `/checkup/<form>.<line>` (one difference
open), `/checkup/amend`. For another return, or a year whose `checkup` is false, they say that this is not part of it and
lead back.

- The overview names one next step, the first of: an unfinished answer, Identity, an unsaved document, the first
  document, unsaved lines, entering the return, lines to confirm, an unsaved history, the history, open questions or what
  another page settles, Results.
- The pages lead on by themselves too: Identity to Documents, Documents (once there is one) to the filed return, its lines
  to the history, the history to the questions, or to Results when the new figures are there already, the questions to
  Results.
- Typing is the main route. All money fields are one column: Tab goes field by field, Enter to the next amount, Shift
  and Enter back, and Enter in the last one to Save. A form begins with its most important lines; the others and the
  schedules open with a button.
- An empty field is a line nobody looked at, and it is not sent. "Blank" is ticked, for one line or with a button for all
  shown ones that are still empty.
- What a PDF brought is a draft. Amounts out of form fields need one look and Save. Each one with `confirm` waits for "same
  as on my copy" or a correction, a line that could not be read is an empty field that says so, and lines read as blank
  are confirmed together under a list of their numbers. A PDF with schedules only is added to the draft; one with a main
  form asks before it replaces another one.
- The page checks the 20 MB before it sends a file. Official blanks are downloaded only after the person agrees.
- The page reads the file before it sends it and keeps the bytes in memory for a second reading after a download. A file that
  the browser cannot open has its own message, which asks to choose it again. Reading and downloading can be cancelled, and
  leaving the page cancels both.
- The second main form of a split year cannot be added: TaxFill does not compare the statement, and it says so.
- The history asks for the share of a W-2's Social Security and Medicare tax only where the results need it, and names the
  dates of that share: a person reads it off pay stubs.
- It asks "Did your joint return have the signed statement?" (`joint_statement`) when `form_check.statement` says that the
  return needed one, in neutral words and with nothing picked.
- After a change it asks for total tax and total payments first, and says that the amount to pay on that paper usually has
  the first refund in it. It asks why a refund differs only when it fits neither the first return nor the changed one.
- The day of filing is the day the return was sent; the page says where the software shows it. Date fields have a first and
  a last day, and a payment outside them is marked in its field.
- Lines and history each have their own Save. A 409 caused by the other half is sent again with the new revision; one in
  the same half shows what the other version says and lets the person choose.
- Unsaved lines and history are in this tab's memory only, like a document. Closing the tab with any of them asks first.
- An answer to a question is saved at once, an amount after a pause, a list or several amounts with its button. A
  question that was open when the page opened keeps its place after it is answered; new ones appear below and are
  announced; those answered before are folded.
- `elsewhere` is listed once per question or document with a link to it. Every other problem of the calculator that no
  question on the page is about is told as well, so nothing that stops a figure stays silent. "I don't know" leaves no
  question open; the page and the overview say that there are no new figures without the answer.
- The focus stays where the person is: a button that takes itself away ("I don't know", "Answer it now", the Save of a
  list) hands it to the control or the card that took its place, and a closed dialog to the button that opened it.

### Where things are kept

- Core module `filed_return.py`, beside `entered_documents.py` and with its rules (owner-only JSON, `schema`, lock, atomic
  write, revision, links refused, removed by `purge_return`): `filed.json` holds form, filing status, lines, boxes, which
  lines the person confirmed, and the `History`. One `revision` covers all of it. The PDF is never kept and never on disk:
  the route holds it in memory and `read_return(bytes)` hands it to the reader's process through a pipe, so a failure or a
  killed server leaves nothing.
- Core module `return_answers.py`: return questions go into `interview.json` `return_answers` (`read_answer` checks them),
  "I don't know" into its `unknown`; `filing_status` goes into the profile. Its revision covers the profile, the
  questionnaire and every document, so a change of any of them in another window answers 409. An answer given here also
  changes the revision of `/interview`.
- Nothing computed is stored. SQLite gets no amount, name or line.

### Routes

| Route | Result |
|---|---|
| `GET /api/returns/{id}/filed` | `{"revision", "filed": Filed or null, "history": History, "key_lines": {"1040": [...], "1040-NR": [...], "sched_1": [...], ...}, "count_lines": {"sched_8812": ["4", ...], ...}, "adjusted_lines": [...], "filing_statuses": {"1040": [...], ...}}`; a row is `{form, line, label, first}`; `count_lines` hold a number and no money; `adjusted_lines` are `ADJUSTED_LINES`; the statuses are those the form has a box for |
| `POST /api/returns/{id}/filed/import` (multipart, one part named `file`, 20 MB) | `Preview`; saves nothing |
| `PUT /api/returns/{id}/filed` `{form, filing_status?, lines, boxes?, copies?, confirmed?, revision}` | as GET; replaces all lines, keeps the history |
| `DELETE /api/returns/{id}/filed` | 204 |
| `PUT /api/returns/{id}/filed/history` `{history, revision}` | as GET |
| `POST /api/blanks` `{forms}` | 204; downloads official IRS blanks for `blank_needed`, only after the person agrees. It waits at most 10 seconds for an answer of the IRS, tries a few times, and stops at the first form that no connection could be made for. 503 `blank_unavailable` names the `forms` still missing |
| `GET /api/returns/{id}/return-questions` | `{"revision", "questions": [ReturnQuestion], "elsewhere": [...], "problems": [...]}` |
| `PUT /api/returns/{id}/return-answers` `{question, person, state, value?, revision}` | as GET |
| `GET /api/returns/{id}/checkup` | `CheckupView` |
| `POST /api/returns/{id}/checkup/amendment` | `AmendmentView`; computed on request, saved nowhere |

All of them answer 422 `kind_not_available` for a return that is not a checkup, 409 `folder_is_link` when a file they
would read is a link, and 409 `answers_damaged` when the answers or `meta.json` cannot be read.

- `Filed`: `{form, filing_status, lines, boxes, copies, confirmed, to_confirm}`. `form` is "1040" or "1040-NR",
  `filing_status` one of the calculator's long names or null. `lines` is `{form key: {line: Line}}`; a `Line` is
  `{"state": "amount" | "blank" | "unread", "amount": "68000.00" or null, "how": "typed" | "field" | "position", "page",
  "confirm"}`. **A line left out was not looked at.** Money lines and checkboxes only; a box is `{"checked": true, false or
  null (could not be read), "how", "page", "confirm"}`. `copies` names forms with further copies (they are not kept).
- `confirmed` is `{form key: [line]}`; the server keeps only names that are there and need it. `to_confirm` is what still
  waits, `[{form, line}]`: lines, blank ones too, and the checkbox behind the filing status. A corrected line is sent with `how`
  "typed" and needs no confirming.
- `Preview` is `Filed` with `confirmed` empty, `year` and `notices` `[{code, params}]` (the reader's); it can be sent back
  as it is. `form` is null when the file holds schedules only.
- `History`: `{filed_on, extended, payments: [{kind: "with_return" | "after_filing", amount, paid_on}], refund_received,
  refund_difference: "treasury_offset" | "not_yet_issued", irs_changed, irs_adjusted: {total_tax, total_payments, overpaid,
  owed, columns}, amended_before, spouse_filed, joint_statement, fica_parts: {document id: {social_security, medicare}},
  fica_repaid: {document id: amount}}`. Money is a string; null is "not answered", an empty `payments` is "none". It can be
  saved before the lines. `columns` counts only with all of `ADJUSTED_LINES` (column A of Form 1040-X, lines 1 to 15).
  A payment is dated from January 1 after the tax year to today; another date is 422 `invalid_request` with the field
  `body.history.payments.N.paid_on`. Amounts about a document that was deleted are dropped with it.
- `ReturnQuestion`: `{id, person, control: "yes_no" | "money" | "choice" | "items" | "amounts", options, state: "open" |
  "unknown" | "answered", value, needed, optional, documents, year?, treaty?: {country, citations}, problem?:
  "facts_contradict" | "answer_not_readable", note?: "joint_return_needs_choice" | "joint_return_not_open"}`. `person` is sent
  back as it is: a person, `dependent_N`, a document id, or
  two ids joined by "+". Needed ones first, in the calculator's order; what was answered stays, to be changed.
- Two questions are more than `question_open`: `filing_status` (a married person, or a stored one that no longer fits)
  with the statuses the facts leave, and `first_year_choice` with `optional: true` where the residency rules make it
  available. Neither has a value before the person gives one. `filing_status` has a `note` about a joint return when a spouse
  was no resident all year: it needs a choice that TaxFill does not work out, or, for two nonresidents, it is not open
  and not among the options.
- `elsewhere`: `{"place": "questionnaire", "code", "step", "question", "person", "year"?}` or `{"place": "documents",
  "code", ...}` with `document_id`, `documents`, `document_kind`, `owner`, `box` or `boxes`. A question that is in
  `questions` is not repeated there. `problems` are the calculator's own, `{code, params, kind}`; one of kind
  `out_of_scope` says what is not covered.
- An answer to a question that is not shown is 422 `question_not_available`; one of the wrong shape `invalid_request`.
- Import runs `read_return` in its worker process, one file at a time, and does not hold the year's lock. Up to three more wait
  their turn, without a thread; the next is refused with 503 `too_busy`. When the page that asked is gone, or the app ends,
  the reading ends too (`work.py`). A line in `unread` is shown as "could not read", never as 0 or blank.
  Every line with `confirm` must be ticked or corrected before it counts; until then the checkup leaves it out and says so.
- Typed lines go through `filed_from_entries`; every wrong entry is marked at once. A line left empty is asked: blank on
  the return, or not looked at. The two are never the same.
- Return questions are what `compute_return` still asks (`question_open`, `question_unknown`), one round after another,
  rendered from `all_questions()`. A question that belongs to the questionnaire or a document links there (`elsewhere`).
  "I don't know" is an answer. `dependent_N` answers are cleared when the list of dependents changes.
- Elections and treaty claims are asked in neutral words with both outcomes explained; nothing is preselected.

### CheckupView

The engine's `Checkup` as codes and decimal strings, plus the kind and payer of each document. No engine English reaches the
page except citation titles, printed line labels and calculations (`relation`, as "9 == 1z + 2b"), and the draft
explanation of an amendment.

- Beside the engine's parts: `summary` `{income_tax: differences_found | already_changed | none_found | not_finished, fica:
  found | possible | none_found | not_checked}`, `checked` (what was looked at: `form`, `documents` with `checks`,
  `arithmetic` and `lines` with `count`, `fica`), `filed`, `to_confirm`, `unread`, `documents`, `count_lines` as in GET
  `/filed`, and `root` on each line difference (root causes come first). `none_found` needs every part: each line worked
  again, none waiting or unread, no form, copy or document left out, and the same total. `already_changed`: the lines as
  first sent differ, and the totals after the change of the IRS or an own amendment are the recomputed ones. The
  constants are in `checkup_view.py`.
- `form_check` has `statement` and `test_met_on`, and `totals` has `direction` and `notes` `[{code, params}]`
  (`TOTAL_NOTES`). The page shows the notes on the first card or beside the money, never folded: a refund that has not
  come, what a bill includes, a claim that is over or limited.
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
- The first card answers three questions before anything else: does the form fit the answers, is there a difference and
  which way, what could not be checked. On a phone of 360 x 780 px all three are on the first screen (tested), so of
  `form_check.conditions`, which come weightiest first, the card says the first two in few words (`results.form.brief.*`)
  and the section below it says all of them in full; advice comes below the answers. FICA comes last there, as separate
  money, and only when something was found or may be.
- The results and the draft are asked for once every answer on its way is saved (`afterSaving`). What is typed on another
  page and not saved is named above the results, with the way there.
- `/checkup/<form>.<line>` opens that difference wherever it is folded and goes to it. A line that follows from several
  causes stands in a group of its own. Every line of the new figures can be opened too, down to the boxes: it is the only
  way to see the steps when another form was filed and no line is compared.
- "Not answered" stands only for what the filed result needs: a payment where tax was due, a refund where one was.
- **Two directions, two texts**, chosen by `direction`, never by a sign on the page. "claim": whether to claim it is the
  person's decision, with the date limit. "pay": the IRS says to correct such a return (Pub. 17), interest runs from the due
  date (`deadline.interest_from`), paying sooner costs less, and a professional can help. Neither is advice to send
  anything. A return that asked for too large a refund which has not come yet is neither.
- In a split year the first card says which lines were compared and that the statement was not.
- Tested with every answer of the fixture, in both languages: `checkup-results.test.tsx` (words, order, links, axe) and
  `e2e/checkup-results.spec.ts` (360 and 1280 px, light and dark, axe with contrast).

### Amendment drafts

A button, never automatic. It says first that this is a draft to read, not a form to send, and that a refund claim is the
person's decision. Shows the op's own result (columns A, B, C or the 1040-NR replacement), what is still missing, and
that the state return and FICA are separate. PDF drafts come in P4. The results lead to it when there are differences and
new figures. When a reason rules the draft out (`rulesOut`), only that is shown, not what else would be missing. Lines of one
form that need the same are one sentence. Every line that can be missing is in `key_lines`, so there is a box to type it in
(tested in `test_checkup.py`, and from typed lines to a finished draft in `e2e/checkup-draft-real.spec.ts`).

`AmendmentView`: `{op: "form_1040x" | "amend_1040nr" or null, form: "1040" | "1040-NR" or null, switch, missing: [{code,
params}], direction, notes: [{code, params}], result or null}`. `direction` is that of the totals. `notes` are their
`claim_time_passed`, `claim_limited` and `refund_not_arrived`, shown at the bottom line, whose figure knows neither the time
limit nor that a refund has not come (an amended return counts it as paid out, as on line 18 of Form 1040-X). `form` is
the main form of the new figures, `switch` says that another one was filed. A change of form goes through `amend_1040nr`
both ways, so the page reads which way from `form`, never from `op`. For `form_1040x`, `result` has `columns` `[{line,
label, original, net_change, correct}]` and `lines` 16 to 23; for `amend_1040nr` `corrected` (`form` and its lines),
`comparison` by `role` and `settlement`. Both have `bottom_line` (positive: a refund), `explanation` and `citations`.

### Errors added

`pdf_not_readable`, `pdf_encrypted`, `pdf_too_large`, `pdf_no_text`, `wrong_year`, `form_not_supported`, `two_returns`,
`blank_needed` (`forms`), `blank_unavailable` (`forms`, 503), `reader_timeout`, `too_busy` (503). Every reason of the reader leads to one of
them (`READER_ERRORS`, tested) and is itself in `params.reason`. Too large is 413, everything else about a file 422.
Typed lines: `unknown_form`, `unknown_line`, `not_an_amount`, `amount_too_large`, `unknown_filing_status`,
`nothing_entered`, `two_returns`, with every wrong entry in `params.problems` and its place, never the value. `filed_damaged` (409):
the stored file cannot be read; it can still be deleted.

`frontend/tests/checkup-routes.fixture.json` holds real answers of these routes, one per story.
`test_web_checkup_fixtures.py` fails when it is out of date (`--write` renews it).

## P4: the forms, checked and exported

The person sees the finished paper forms, checks every item against its source, and exports a PDF to sign and mail. It
serves the kinds `new`, `checkup` and `amend` of a year in `RETURN_YEARS`, and `new` of a year in `ESTIMATE_YEARS` as an
estimate. `amend` has all parts and routes of a checkup: the same facts, with an amended return as its aim. A new `amend`
return is offered for `RETURN_YEARS` only; the dialog says which years are not.

**Goal** of a packet: `file` and `estimate` for `new`, by its year; `compare` (the recomputed return beside the filed
one) and `amend` for `checkup` and `amend`, which open with the one of their own name. A sheet that is in both is one
sheet, checked once.

Words used here: a **packet** is every sheet that goes together, in order; a **sheet** is one form of it; a **cell** is
one filled place on a sheet: an amount, a count, a checkbox or words. A **statement** is a page of our own, added because
the instructions ask for one. An **item** is what the person has to look at: a cell, or a whole statement.

### Core modules (no web imports)

The shapes are in `packet_models.py`; it is binding, and every module below imports it.

```python
# packet.py: which sheets, and what stands in each cell
build_packet(goal, facts: ReturnFacts, computed: ComputedReturn | None, *, paper: PaperAnswers, amendment: AmendmentDraft | None = None,
             filed: FiledReturn | None = None, explanation: str | None = None,
             profile: Profile | None = None) -> Packet      # profile: a death, the return of the year before, a later green card
CELL_RULES, SEQUENCE, BY_HAND_CODES, STATEMENT_CODES, SCOPE_FACTS, PACKET_NOTES

# paper_questions.py: facts that change no amount and that only the paper asks for. Kept in interview.json as `paper_answers`, apart
# from `return_answers`, because the calculator refuses an answer that no scope declares; "by hand" goes into `paper_by_hand`.
PAPER_QUESTIONS {id: PaperQuestion}, read_paper_answer(question, value), load_paper(ws) -> PaperAnswers
paper_questions(facts, computed, paper, **packet) -> [PaperQuestion]      # packet: goal and the rest of build_packet's
save_paper_answer(ws, *, question, person, state "answered"|"by_hand"|"clear", value, revision, now) -> PaperAnswers

# packet_pdf.py: from cells to paper and back
typeset(packet, personal: Personal | None = None, *, folder: Path, download=False) -> Typeset   # fills, verifies the set
Typeset:  packet, sheets {key: FilledSheet(pdf bytes, pages, boxes {line: LineBox})}, checks [PaperCheck], not_checked [PaperCheck]
          # go on with Typeset.packet: words that did not fit after all are left for the pen there
page_png(typeset, key, page, *, width) -> bytes   # of a sheet; a statement has no picture, the page shows its words
bind(typeset, *, stamp: str | None) -> bytes      # one flat PDF, in packet order, statements last, read back before it is returned
clear_work(folder)                                # what a killed call left there, overwritten and removed
DRAFT_STAMP, COMPARISON_STAMP, LOCK, unprintable(text) -> [letters]

# return_review.py: review.json beside filed.json, and the state of each cell
load_review(ws) -> Review; mark(ws, packet, checks, items, *, checked, revision, now) -> Review
acknowledge(ws, packet, codes, *, revision, now), save_explanation(ws, text | None, *, revision, now) -> Review
note_export(ws, entry, *, now), forget_deleted(ws, *documents, filed=False, now), delete_review(ws, *, now)   # these three take no revision
review(packet, checks, stored: Review, *, acknowledged=()) -> Reviewed   # states {sheet: {line: CellState}}, progress, stamp [reason]
forms_revision(ws, *, today) -> (revision, figures)

# filing_steps.py: what to do with the paper, as codes
filing_steps(packet, *, stamp: Reviewed.stamp, outcome, state, foreign, paid_online, deposit, filed_on=None, extended=None,
             payments=None, today) -> FilingSteps      # STEP_CODES, STEP_VALUES
```

Rules

- **Amounts come from `ComputedReturn` unchanged.** `packet.py` adds words and boxes, never an amount. For an amended
  return the cells of Form 1040-X are the calc op's own `lines`; nothing is worked out again.
- `build_packet` raises `PacketError`: `year_not_covered` for a year whose cells have no rules yet (2025 is the only one
  with them), `amendment_incomplete {missing}` while the draft of an amended return still needs something, also where
  nothing could be recomputed and `computed` is None.
- **Every sheet of the calculator is typeset.** `test_packet_path.py` takes each hand case that computes, and amended
  returns of both kinds, the whole way: facts, packet, paper questions, paper, every item checked, a file without a stamp,
  read back, filing steps; and once more with nothing checked. What the paper must show besides the amounts comes from
  keys written from the official forms by someone who had not read this code (`tests/data/paper_keys/`), compared cell by
  cell in both directions.
- **An empty cell is explained.** A cell the instructions want and nobody has settled is a paper question, a `by_hand`
  entry or, for a personal detail, a place in `Personal`. `CELL_RULES` in `packet.py` names for every text cell and
  checkbox of every pack used where its value comes from, and a test fails on one that is in no list. "No" is written
  only when a person said it or the scope makes it true (`source.kind` "scope", for example "not a trust").
- **Digital assets** are asked in every packet, for both spouses of a joint return: "Do not leave the question unanswered"
  (i1040 p. 16), and nothing that was entered proves a "No". A "Yes" brings the note `digital_assets_in_figures`: what was
  received or sold has to be in the figures too, and those come from the documents alone.
- What the form or its checks want and the instructions leave empty in this packet is in `Sheet.not_asked`: no failed check
  and no entry anywhere. A page with nothing else on it does not go along, so a further copy of Form 8863 or 8949 is the
  one page that is used.
- A country in an answer is a foreign one. A treaty claim beside a residence in another country is the note
  `treaty_residence_differs {treaty, residence}`.
- **Never on a sheet**: a paid preparer, a third-party designee, an electronic signature. The signature and its date are
  always by hand; `Packet.signers` says whose: a spouse who died does not sign.
- **Order** is by Attachment Sequence No.; `SEQUENCE` has them, and a test reads each number off its official blank. An
  amended return leads, the return behind it follows, then its attachments, then statements. The second main form of a
  dual-status year comes after everything that belongs to the first, and its Schedule OI goes with it (i1040nr p. 2).
- **Part II of Form 1040-X** begins with the reason, which only the person knows (`change_reason`, with sentences to pick
  from where what changed suggests one); the draft of the op, with the figures, follows it. While the reason is open the
  draft is in `Packet.explanation` alone. `save_explanation` replaces both.
- **Pages of our own** that a dual-status year brings say which part of the year they are about: a treaty applies to the
  part as a nonresident (Pub. 519 p. 45), and `deductions_by_period` tells why line 12e is more than Schedule A. The days
  "so far" of the first-year choice go on with the calendar; `Statement.running` has what of the count stays the same.
- **Typesetting** goes through `filler.fill_form` and `line_boxes`; no other code writes a form. A value that does not
  fit its cell is never cut: it goes by the form's own rule for long entries, or it is a `by_hand` entry. `packet.py`
  counts the lines as pdfium breaks them; where the page still says otherwise, `typeset` leaves the words for the pen
  (`not_printed`) and goes on. A bank's numbers are printed as they were typed, on Form 1040-NR too.
- **Checks** are `verify_filing` over the whole packet (relations, cross-form, clipping, checkboxes, identity). The
  calculator's own figures are never given as `independent`. Each result becomes `PaperCheck {part, form, lines,
  relation?, status}`: codes, no English of the engine; `form` is the key of the sheet. What could not be checked is in
  `Typeset.not_checked` and is shown (the reason `not_checked` of a stamp is another thing: items are left). A relation
  with a form that is not in the packet, because it is not needed, is neither. One with a schedule that stays out of an
  amended return, because it has not changed, is in `not_checked`, and its line is an item.
- An empty name, tax ID or address is no failed check: it is a place in `blanks`. What is typed must be the same on
  every sheet. Letters that the forms' font lacks are refused before anything is filled, `not_printable {field}`.
- **Read back.** `bind` reads its own flat PDF by the place of each cell and compares it with the packet: amounts and
  words as text and by the ink of each letter, a box by its ink (a ticked one has about a tenth of its inside covered at
  300 dpi). Then every page is compared pixel by pixel: in the lines of an entry and in ticked boxes it must look like the
  form that the filler wrote, everywhere else like the official blank with the stamp. The file may hold pages and nothing
  else: no note, field, script or layer. One difference and there is no file: `PacketError("read_back_failed", form,
  line)`. The one that is allowed: pdfium cuts a letter in the last point before the border of its cell, or does not.
  Where `read_return` knows the form, a test reads the same file with it too.
- **The stamp** stands on every page and says in English why, because the paper is English: `DRAFT - NOT CHECKED - DO NOT
  FILE`; `COMPARISON - NOT FOR FILING` for the goal `compare`; for a planning-only year the engine's rehearsal stamp.
  `stamp_check` must pass on every stamped page. `bind` puts the last two whatever it is given; the first is the
  caller's: `DRAFT_STAMP` whenever `Reviewed.stamp` has a reason, else None.
- **pdfium is not thread-safe.** All work with it in the server's own process holds one lock (`packet_pdf.LOCK`).
- **Files.** `fill_form` needs a path, so the sheets pass through `<return>/.work/`, mode 0700, for as long as one call
  takes. At its end they are overwritten and the folder is gone. What a killed call left goes with the next one, with
  `purge_return`, and at the start of the app, which calls `clear_work` for every return. A return that is deleted while
  its forms are typeset does not come back: `WorkspaceMissingError`, for the server 404 `not_found`. Nothing typeset is
  kept.
- **Personal details** (tax IDs, address, bank account, occupation, phone, e-mail) arrive with the request for the file,
  go into the PDF and nowhere else: not into a log, an error, `review.json` or SQLite. Names come from the profile as a
  suggestion; the person writes them as on the Social Security card. `Blank.field` names one, `Statement.details` the one
  that a page of our own prints in place of its line for the pen; the names are listed at `Personal`. One that is needed
  stands in one of the two, so the page can ask for those alone. `Personal` refuses only a key in `people` that is no
  person of a return: the server checks the rest. Its `ValidationError` shows no value, in `errors()` and `json()` neither;
  the `body` of FastAPI's `RequestValidationError` does, so nobody may log that. A detail that is longer than its cell, or
  that the form does not take, stops the file: `does_not_fit {form, line}`, `fill_refused {form, lines}`. An account number
  may have letters and hyphens; any other sign in it is `not_printable {field: "bank.account"}`, because only the person
  knows which to leave out (i1040 p. 63). Left empty, a detail is written by hand.
- **Steps**: `outcome` is what this packet brings or costs: `computed.outcome`, and of an amended return the draft's
  `bottom_line`, which can differ from the refund that the corrected return prints. `filed_on`, `extended` and `payments`
  are those of the filing history. `STEP_CODES` has the parameters of each step, `STEP_VALUES` the values that need words.

### What the person has checked

`review.json`, with the rules of `filed.json` (owner-only, schema, lock, atomic, revision, links refused, purged). It
holds amounts, so it lies with the answers and not in SQLite (ADR-0003, amended).

- `checked`: `{sheet: {line: {value, inputs: [[ref, value]], at}}}`: what was confirmed, and all that it rested on then,
  down to the boxes of the documents and the answers. A dependent stands there as a digest only, so a change shows no
  `before` and no `now`.
- `worked`: the lines that each line was last worked from, to notice a sum that has lost one.
- `by_hand`: the entries the person said they will do, as they were read; one that asks for something else is open again.
- `explanation`: the person's text for Part II of Form 1040-X; without one, the draft of the op.
- `exports`: `[{at, goal, sheets, stamp, reasons}]`, for the history. No amount and no personal detail: only keys of sheets
  and statements of the year, our own stamps and the reasons' codes are taken, else `invalid {fields}`.

State of a cell, worked out at each read:

| State | When |
|---|---|
| `open` | from a document, an answer, a table or a worksheet: the person has to look at it |
| `checked` | confirmed, and neither the value nor anything behind it has changed since |
| `changed` | confirmed before, but the value or something behind it, however far back, is another now, or a sum has lost a line; shows both |
| `follows` | plain arithmetic printed on the form, worked again by the checks, and everything it comes from is `checked` or `follows` |
| `waits` | plain arithmetic with something before it still to be checked |
| `failed` | a check found that it does not fit; it cannot be confirmed |

`ARITHMETIC` in `return_review.py` lists the steps that count as plain arithmetic. Any other step (a worksheet, a table, a
limit) is an item, because no printed calculation proves it, and so is a line whose relation could not be checked.

All statements of one code are one item, `{sheet: <code>, line: "text"}`: the person reads them whole. The file keeps a
digest of their words, so a changed one shows no `before`. Days that only go on with the calendar change nothing in it.

`stamp` is empty only when no cell is `open`, `changed`, `waits` or `failed`, no paper question is open (one that may stay
empty is no reason), every needed `by_hand` entry is acknowledged, no check failed and the goal is `file` or `amend`. Else
its reasons are `STAMP_REASONS`: `estimate`, `comparison`, `check_failed`, `not_checked`, `question_open`, `by_hand_open`,
all that apply. A stamped export is always open to the person.

**Which revision goes where.** The page holds one, `FormsView.revision`, which is `forms_revision(ws, today).revision`. The
server compares it under the year's lock and hands on the one that the module wants: `load_review(ws).revision` to `mark`,
`acknowledge` and `save_explanation`, `return_answers.questions_revision(ws)` to `save_paper_answer`. An export changes
neither id of the page.

Deleting a document or the filed return also deletes what was confirmed because of it (`forget_deleted`, called by the core
itself, before the file goes: a kill in between leaves something to delete again and never a stray amount). Entries for the
pen with an amount go too. A `review.json` that cannot be read or opened is `review_damaged`; it can still be deleted.

### Routes

| Route | Result |
|---|---|
| `GET /api/returns/{id}/calculation` | `CalculationView`, for `new`: what the calculator gives, or what it still needs |
| `GET /api/returns/{id}/forms?goal=` | `FormsView`; without `goal`, that of the kind |
| `GET /api/returns/{id}/forms/{sheet}/{page}?goal=&revision=&width=` | `image/png` of the filled page, without personal details |
| `PUT /api/returns/{id}/forms/checked` `{goal, items: [{sheet, line}], checked, revision}` | as GET `/forms` |
| `DELETE /api/returns/{id}/forms/checked` | 204; the whole `review.json` is gone, also a damaged one |
| `PUT /api/returns/{id}/forms/explanation` `{text, revision}` | as GET `/forms`; `text` null brings the op's draft back |
| `GET /api/returns/{id}/paper-questions`, `PUT /api/returns/{id}/paper-answers` | as `/return-questions` and `/return-answers`, for the paper's own questions |
| `POST /api/returns/{id}/export` `{goal, personal, acknowledged, revision}` | `application/pdf`; the header `X-TaxFill-Stamp` is `none` or the reasons. `acknowledged` is stored first, so that the steps know it |
| `POST /api/returns/{id}/filing-steps` `{goal, state?, foreign, paid_online, deposit}` | `FilingSteps`, with the stamp worked out from what is stored |
| `GET /api/history` | `[{return row, events: [{at, code, params}], amounts}]`, newest first |

- `/return-questions` and `/return-answers` now serve `new` and `amend` too; `/filed`, `/checkup` and
  `/checkup/amendment` serve `checkup` and `amend`. Any other use is 422 `kind_not_available`, a goal that the kind does
  not have `goal_not_available`, a year in neither list `year_not_supported`.
- `FormsView`: `{revision, figures, year, goal, goals, sheets: [{key, form, copy, role, sequence, pages}], cells:
  {sheet: [{line, kind, value, page, rects, state, source, before?, filed?}]}, blanks: {sheet: [{line, page, rects,
  why}]}, questions_open, by_hand, statements, checks, not_checked, progress: {items, checked, changed, failed}, stamp:
  [reason], explanation?, problems, elsewhere, notes}`. Without figures `sheets` is empty and `problems` and `elsewhere`
  say why, as in the checkup. `filed` is `{as_filed, difference}` in a checkup. `blanks` are places that stay empty
  until the export or for good: `personal`, `question`, `by_hand`. `rects` and `pages` count the pages that go along, from
  1; a statement comes with its words and its state.
- `revision` covers the answers, the documents, the filed return, what was confirmed and the day; the log of exports it
  leaves out. An image or an export asked for with an older one is 409 `changed_elsewhere`: what is printed is what was
  on the screen.
- `figures`, a second id in the view, covers all of that but the checked items and what was acknowledged. Typeset sheets
  and their pictures are kept in memory only, under it and the goal (at most four packets), so checking an item prints
  nothing again and the page does not fetch its picture again. One typeset with personal details is never kept.
- Typesetting runs through `LongWork`: one at a time, 503 `too_busy` when more than three wait. The year's lock is held
  only while the files are read.
- A picture is fetched with the key like every other answer and drawn on a canvas; the CSP stays as it is. It says
  nothing a screen reader needs: every cell is also in the list beside it.
- `personal` is checked before anything is printed: a tax ID by its form (never by asking anyone), a routing number by
  its check digit, a ZIP code, a state, letters the form's font has. 422 `invalid_request` names the fields, never a
  value.
- Errors added: `nothing_to_export` (422, with the problems), `read_back_failed` (500), `sheet_not_found` (404),
  `review_damaged` (409). Codes and parameters of the core: `PACKET_CODES`, `REVIEW_CODES`.

### Pages

`#/returns/<id>/calculation` (a new return), `/forms` and `/forms/<sheet>.<line>`, `/paper` (the paper's own questions),
`/export`, `/export/steps` (sign, put together, pay, mail), `/report` (differences, for printing), `#/history`.

- **Forms.** Left the page as it will be printed, right the explanation. A click, or an arrow key, takes one cell; the
  cell is framed on the page and its explanation opens: the amount, what the line is, where it comes from (each document
  box and answer with a link to correct it), the calculation with its lines, the official source, notes about it, and
  what does not fit. In a checkup, what was filed stands beside it. "Matches, next" confirms and goes to the next item;
  "Not right" leads to the place to correct it. Progress says how many are left. Checkboxes and words of one sheet can
  be confirmed together, once all of them are listed on the screen; amounts one by one.
- On a phone the list comes first, and an opened cell shows its strip of the page, large enough to read.
- Colour is never the only sign: a cell to check, a checked one, one that changed, one that differs from the filed
  return and one that failed each have a mark and words.
- **Export** names what is missing, then asks for the personal details, all optional: what is left empty is written by
  hand. It says that they go into the file only and are gone when the page is closed. With a stamp the button says so:
  "Export a draft marked as not checked". The file name has the year and the form, no name.
- **Report** is a page for printing or saving as PDF from the browser: what was compared, each difference with its
  reason and source, totals, what could not be checked. No tax ID, no address.
- **Steps** gives one list for this packet, with the address and the last day, each step with its official source. The
  first is `print_one_side`: every page on a sheet of its own, US Letter, at its own size, because the IRS does not accept
  two forms on one sheet (Pub. 1167, 6.2.6); the file asks the print dialog for the same. A packet that is stamped has the
  step `finish_first {reasons}` and the last days, and no other.
- **History** shows per return when it was made, changed, checked and exported, and for a checkup the filed, adjusted,
  paid and refunded amounts apart.
- The page never says "correct", "right", "complete" or "ready to file". With everything checked it says: "You have
  checked every item. TaxFill found nothing that does not fit. Whether to sign and send it is your decision."

### 2026, estimate only

`ESTIMATE_YEARS = (2026,)` in `compute/years.py`. `compute_return` works a 2026 return from final 2026 sources; what
rests on a draft is a note. While the year runs, a pay stub stands in for a Form W-2 (`paystub.paystub_to_w2`), and its
page asks how often the person is paid. Everything of a 2026 return says "estimate", the packet carries the rehearsal
stamp whatever was checked, and there are no mailing steps. When the year's knowledge is no longer planning-only, 2026
moves to `RETURN_YEARS`.

## Text

- Every visible string is a key in `frontend/src/i18n/{zh,en}.ts` or the files by area under `i18n/{zh,en}/`; both
  languages must have the same keys (a test fails otherwise). A box's English name is the printed label the server
  sends; its Chinese name is in `i18n/zh/printed.ts`, one per printed phrase.
- `frontend/tests/backend.fixture.json` holds every question id, option, code and document kind the backend can send.
  `test_web_text_codes.py` fails when it is out of date (`--write` renews it), `codes.test.ts` when one has no text.
- The checkup's words come from the engine's own lists: `frontend/tests/checkup.fixture.json` holds every code with the
  params it always has, every question, step, form and line. `test_web_checkup_codes.py` fails when it is out of date
  (`--write` renews it), `checkup-text.test.ts` when something has no text, a text uses a param that is not sent, or a
  text has a verdict word. `results.ts` has what the results and the draft page say between the codes. Keys, from
  `i18n/{en,zh}/{checkup,return-questions,return-check,lines}.ts`:

  | Key | What |
  |---|---|
  | `problem.<code>`, `note.<code>`, `op.<step>` | the calculator; a problem without a text there is one of the documents: `code.<code>` |
  | `q.<id>.<part>`, `.option.<code>`, `.option.<code>.hint` | as in the questionnaire; `.prompt.spouse` and `.prompt.dependent` where the words differ |
  | `formcheck.`, `formcheck.condition.`, `doccheck.`, `doccheck.name.<check>`, `dochint.`, `diff.`, `fica.`, `fica.condition.`, `fica.route.`, `total.`, `total.note.`, `unable.` | `CheckupView`; a hint among the reasons is `dochint.<code>`, `follows` with `checked: false` is `diff.follows.unchecked` |
  | `questions.note.<note>`; `about.<about>`; `oi_item.<item>` | the note of a question; what a schedule is for; an item of Schedule OI in words, never its code |
  | `deadline.<code>`, `.passed`, `.ahead` | the name of the day, and what is still possible |
  | `amend.<code>`, `amendment.role.<role>`, `amendment.settlement.<name>` | `AmendmentView`; its notes are `total.note.<code>`, but `amendment.note.refund_not_arrived`, which says how the form counts that refund |
  | `read.<code>`; `code.<code>` | the reader's notices and `params.reason` of a refusal; the errors of the routes |
  | `line.<form>.<line>`, `column.…`, `form.<form>`, `form.short.<form>` | `lineName(form, line)` and `formKey(form)` in `i18n/lines.ts` find the key, also for a row, a column or a second copy |

  The page turns a param into words before it goes into a text:

  | Param | Words |
  |---|---|
  | `question`, `questions` | `q.<id>.name`, joined with `list.separator` |
  | `person`, `owner` | `person.taxpayer`, `person.spouse`, the dependent's name or `person.unnamed`; of `same_document` the two documents |
  | `name` (in `q.…`) | the dependent's name; the prompt is `.prompt.dependent`, or `.prompt` when only dependents are asked |
  | `document_id`, `documents`; `document`, `other` (in `q.…`) | the document as `results.paper` names it: "W-2 from Example Systems", "W-2（Example Systems）"; no space around it in a Chinese text |
  | `places` of `facts_contradict` | `place.answers` with `questions`, or `place.boxes` with `document_id` and `boxes` |
  | `form`, `forms`, `filed`, `expected` of a form check | `form.short.<form>`; of `read.form_not_read` as sent |
  | `filing_status`, `filed_status`, `expected_status`, and both params of `filing_status_differs` | `q.filing_status.option.<status>` |
  | `residency`; `income`; `item` | `residency.<status>`; `treaty_income.<kind>`; `q.other_items.option.<item>` or `q.itemized_amounts.option.<item>` |
  | `line`, `lines` | the number printed on the form: `lineNumber` in `lib/filed.ts`, "1(h)" for "short_term.1.row03.h"; an entry of a list has none and goes by its name |
  | `relation` | the same numbers and signs, rates as percentages, dollars as money; it is empty for a step that is no formula, and then the sentence is `results.lines.arithmetic` |
  | `box`, `boxes`, `page`, `pages` | as sent, joined with `list.separator` |
  | `items` of `schedule_oi_open` | `oi_item.<item>`, joined with `answer.separator` because they have commas of their own |
  | `periods` | from and to as dates, both ends named; joined with `answer.separator` |
  | `amount`, `limit`, `short_term`, `long_term`, `refund`, `paid`, `difference` (without its sign), the other `expected` | money; `last_day`, `counted_from`, `test_met_on`, `paid_on`, `filed_on`, `due` are dates |
  | the amount of a line in `count_lines` | a whole number, without a dollar sign, where it is shown and where it is typed |
  | `year` of `student_arrival_in_time` | `from_year` |

- A question with `do_not_…` among its options is an election or a treaty claim: each choice has a hint of like length,
  and no text recommends one. Law that is not settled is called the person's own position.
- Server text is codes and parameters, never prose. Official names stay in English beside the Chinese:
  "标准扣除（Standard deduction）". One official name has one Chinese name everywhere (`i18n.test.ts` has the list): Tax Table
  is 税额表, never 税率表, and Publication 519 is 第 519 号出版物.
- Plain words for someone who has never filed. No tool, op or pitfall names.

## Look

Sidebar: Home, My returns, Documents, Identity, Calculation, History, Settings. Inside a checkup, The return you filed,
A few more questions and Results stand in place of Calculation; elsewhere Calculation opens the only checkup, or a
choice of them. Home: four cards (2026 return, 2025
checkup, amend an earlier return, practice run), then recent returns with their real stage. Footer: "Data stays on
this computer". Calm and quiet: system fonts, one accent colour, light and dark, WCAG AA contrast, visible focus, works
from 360 px up. An area not built yet says so plainly and is not a dead button. 2026 is labelled "estimate only".
