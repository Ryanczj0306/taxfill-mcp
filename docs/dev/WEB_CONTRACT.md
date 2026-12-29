# TaxFill web: interface contract

Binding for everyone building the app. Change this file in the same commit as the code that needs the change.
Rules and reasons: [ADR-0003](adr/ADR-0003-local-web.md).

## Layout

```
packages/web/pyproject.toml            taxfill-web; deps: taxfill-core==0.1.0, fastapi, uvicorn, python-multipart
packages/web/src/taxfill_web/
  app.py        create_app(root: Path, token: str, *, port: int) -> FastAPI   (no globals, no import-time state)
  launch.py     run(root, *, open_browser=True, stop_with_stdin=False): random port on 127.0.0.1, token, uvicorn with the
                access log off
  security.py   the middleware: Host, Origin, session cookie and key, X-TaxFill header, response headers, error shape
  store.py      SQLite interface state inside the year folder (web.sqlite3), and the settings file in the root
  work.py       long work, one piece at a time: ends with the page that asked for it, or with the app
  library.py    finds the returns; opened(id) is one return under its year's lock
  questions.py  the questionnaire: each question, what it answers for the engine, how it is read and written
  conclusion.py the engine's residency result as codes
  interview.py  reads the answers, changes one, shows the questionnaire
  packets.py    from a return to its filled forms, kept in memory without personal details (at most four)
  personal.py   the details typed for one file: read, refused by their names, never kept
  history.py    what happened with each return, from its files
  *_view.py     what the page gets as JSON: checkup_view the checkup, forms_view the calculation, the forms, the paper
  routes/*.py   one APIRouter per area, thin: parse, call core, shape
  notices.py    the licenses of the work of others
  practice.py   the practice run's synthetic person, computed through taxfill_core
  static/       the built frontend (git-ignored; a wheel artifact)
packages/web/hatch_build.py            stops a wheel or sdist build that has no built frontend
packages/web/frontend/                 Vite + React + TypeScript + Tailwind + shadcn/ui (components vendored)
packages/web/frontend/e2e/             Playwright, every spec in Chromium and in WebKit (Safari; engines.ts has where
                                       they differ): app, filed, checkup-results, forms, export, report and shell.spec.ts on a
                                       mock server (forms, export and shell with a test on the real one too). On `taxfill web`
                                       itself: real, filed-real (a checkup typed in, a PDF read), checkup-draft-real,
                                       story.spec.ts (a return from the first question on, server killed twice),
                                       checkup-story.spec.ts (two whole checkups in zh and en, one with the server killed
                                       on the way, one from a PDF), forms-story.spec.ts (eight people from the home
                                       card to the paper, in zh on a phone and in en on a desk), shares-story.spec.ts
                                       (a cost of 0 on a return that was sent, up to Form 1040-X) and
                                       interest-story.spec.ts (a bank in China left out of such a return). The figures of the
                                       stories are worked out by hand in the files. steps.ts and person.ts: what a person does, shared
                                       by the stories; look.ts: one page fits its window, and axe finds nothing
packages/web/tests/                    pytest
```

`taxfill web [--no-browser] [--stop-with-stdin]` lives in `taxfill_mcp/cli.py`, imports `taxfill_web` lazily, honours `--root`, and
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
| `GET /api/returns` | `[{id, year, return_id, kind, stage, exported, outdated, documents, updated}]`, kind: new, checkup, amend |
| `POST /api/returns` `{year, kind}` | the new row |
| `DELETE /api/returns/{id}` | 204; purges that return's files only (`Workspace.purge_return`) |
| `DELETE /api/data` | 204; every return, then the year notes, the settings and `<root>/.cache/blanks`, and the folder itself when it is empty. A file that is none of these stays. A return that cannot be deleted is the answer's error; the others are gone, the settings stay |
| `GET /api/notices` | `{text}`: the licenses of the npm packages in the page and of the Python packages (P5) |
| `GET, PUT /api/settings` | `{language: "zh" or "en" or null}` (null: follow the browser) |
| `GET /api/practice` | the synthetic person, documents, computed lines and sources; writes nothing |

- `GET /api/app`: `{"version": "0.1.0", "years": [{"year": 2026, "status": "planning_only", "checkup": false, "goal": "estimate"},
  {"year": 2025, "status": "filing", "checkup": true, "goal": "file"}], "workspace": "~/taxfill-workspace"}`, newest year
  first. `checkup`: a filed return for that year can be entered and worked out again (`RETURN_YEARS`). `goal`: what a new
  return of that year can be for (P4); null, it cannot be worked out.
- A return row is `{"id": "r_...", "year": 2025, "return_id": "default", "kind": "new", "stage": "empty", "exported":
  null, "outdated": false, "documents": 0, "updated": "2026-12-21T10:00:00-05:00" or null}`. `POST` answers 201. The list is newest first and includes returns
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
- `web.sqlite3` is written only under the year's lock, and as well as it goes: a create waits one second for a program that
  holds the file, writes nothing behind a link, and never fails because of it. A list opens it read-only; a create replaces
  an unusable one. The journal of a write that a kill cut short is rolled back under that lock before the next read.
- `documents` is how many papers are typed in.
- `stage` says what is on disk, the furthest of: `empty`, `profile`, `documents`, `filed`, `checked` (something on the forms was
  looked at), `exported`, `positions`, `drafts`. None of them means the return is right or ready. `exported` is when the last
  file without a mark was made, the one a person can sign; a draft does not count. `outdated`: something that file was
  printed from has changed since (see `grounds` under P4), so nobody should mail it.
- Settings belong to the workspace, not to a year: `<root>/.web-settings.json`, owner-only, written atomically. Purging
  a year leaves them.
- Error codes: 400 `bad_request`; 401 `token_invalid` (wrong or already used), `session_required`; 403 `host_forbidden`,
  `origin_forbidden`, `header_required`; 404 `not_found`; 405 `method_not_allowed`; 413 `body_too_large`; 422
  `invalid_request` (`params.fields`), `year_not_supported`, `kind_not_available`; 409 `folder_is_link`; 400
  `upgrade_refused` for a WebSocket or other upgrade; 500 `internal`, `storage_unavailable`; 503 `workspace_busy`, and
  `app_moved` in place of any other error once the program's own folder is no longer where it was at the start. A
  client that leaves while it sends is no error, and nothing is printed about it.
- Ctrl+C ends the app at once, also while a PDF is read or a blank is downloaded: work that nobody waits for is stopped.
- The page says that TaxFill has stopped only when a second request, `GET /api/settings`, fails too. A request can fail
  for its own reasons, such as a file that the browser may not read.
- A path outside `/api` serves the built file, `index.html` when its last part has no extension, else 404. Before the
  frontend is built, those pages say so with status 503.

## Pages

- Pages are hash routes (`#/returns/<id>`), so a reload needs nothing from the server and no id reaches it as a path.
- Home offers what `years` of `/api/app` offers: a new return of each year with a `goal` (`estimate` carries a badge), a
  checkup and an amended return of each year with `checkup`, and the practice run. A year without a goal can be started, and
  its card says that the figures cannot be worked out yet.
- The overview of a return numbers its steps by kind. `new`: Tax residency, Documents, A few more questions, Calculation, The
  forms, Print and mail (of an estimate: Save the estimate). `amend`: those of the checkup, then the forms and the export. It
  names one next step.
- `#/returns/<id>/calculation` (kind `new`) shows `GET /calculation`: the result, the day the return is due, the way from
  income to the result as lines of the form, and every line. Without figures it names what is missing, and what TaxFill does
  not work out comes first. `#/returns/<id>/paper` asks the questions of `GET /paper-questions`; each answer is saved at
  once, and one that does not fit stays in its field with the reason.
- The theme is not a setting: it is a cookie, `taxfill_theme` (`light` or `dark`; none follows the system), written by
  the page. localStorage belongs to one port and the port changes at each start.
- A home card whose return or checkup of that year exists reads "Continue" and opens it. "New return" on My returns can
  still make another; the second of a kind and year is titled "2025 checkup (2)". The last button of the practice run and
  a quiet line on a return of kind `new` lead to one's own checkup the same way (`ReturnButton`).
- The checkup card says what to have ready and that one can stop at any time.
- `helpWebKit` (`lib/webkit.ts`, called once in `main.tsx`) does two things that WebKit leaves out: a button that is clicked
  gets the focus, so that dialogs, menus and cards can give it back, and a field that gets the focus is scrolled clear of
  the bar with its Save button. A `Dialog` whose page goes away closes itself first.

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
`#/returns/<id>/documents`, `/documents/new`, `/documents/new/<kind>` and `/documents/<doc id>`. The sidebar's Tax
residency and Documents open the return on screen or the only one, else a picker.

- An answer is saved when it is complete: a pick at once, typing after a pause. Half an answer stays in the control
  and says what it lacks when the person moves on; it is never sent. A date with a part missing is half an answer and no
  empty one (`HALF_TYPED`).
- While the person is in a field, nothing in it changes by itself: an amount is written out ("15.00") when the field is left,
  and an answer that was emptied is taken back only then, for a new one usually follows. What is typed while a save is on
  its way stays and is saved after it.
- On 409 `changed_elsewhere` the page reads the return again. If the changed answer is another one, it sends this one
  again; if it is the same one, it keeps what is typed and asks which to keep.
- An edit that is unfinished, refused, in conflict or kept back by a failed save makes the saved conclusion out of date.
  While it is one the conclusion is drawn from (the `status`, `presence` and `earlier` steps, and `marital_status`), the
  panel, the overview and the result say "Cannot tell yet" and name the answer instead of a form. Whatever it is, its
  step is open and loses its tick.
- A document is saved with its button. A changed form says "Not saved yet" with Save and Discard, also when it is opened
  again, and the document list marks it. The draft is in this tab's memory only.
- The papers to look for begin with the W-2 for everyone (`checklist` in `lib/paper.ts`): the answers do not say who had
  a job.
- Someone who says "married" finds the way to the spouse's visa and days right under that answer.
- How the days add up: a year whose days do not count, or only in part, says how many the person was here and why they are
  left out. Nobody who was here all year reads "0 days".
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
  "state": "open" | "answered" | "unknown", "value": ... or null, "needed": bool, "fixed"?: true, "variant"?: "couple",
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

`variant` asks the same question in other words, `q.<id>.prompt.<variant>`. The page adds `running` to `marital_status` itself while `year_running`.

| Control | Value |
|---|---|
| `yes_no`, `choice`, `date`, `integer`, `country`, `text` | `true`, a code, ISO date, number, ISO 3166 alpha-2 code, string |
| `visa_periods` | `[{"status": "F-1", "activity": "student" or null, "start": date, "end": date or null}]` |
| `presence` | `{"trips": [{"left": date, "returned": date or null}], "no_trips": bool, "day_counts": {"2024": 300}}`; `computed`: `{"2025": {"days": 351 or null, "first_day": date or null, "source": "trips", "stated", "recorded", "before_entry" or null, "from_trips": 351 or null, "through": date or null}}` |
| `state_periods` | `{"lived": [{"state", "start", "end"}], "worked": [{"state", "start", "end", "remote", "employer_state"}], "no_us_home": bool, "no_us_work": bool}` |
| `dependents` | `[{"name", "relationship", "born", "has_ssn", "us_status"}]`, `[]` for none; `us_status` is `us`, `canada_mexico`, `no` or null. An old yes that did not say which reads as null, with the note `us_status_split` (`row`) |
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
  start residency; the app counts the ordinary case, says so and names them from the start (`EXCEPTIONS` in
  `presence-editor.tsx`, compared with the engine's list by a test).
- `PresenceResult.to_record()` gives the profile entries. They are user-stated, never `computed`: the engine reads a
  computed count as one from I-94 history and stops asking for a recount.

Question ids, in `questions.py`. A question is the pair of `id` and `person`; the spouse's have the same ids. The page
shows an id it does not know with a general text.

| Step | Ids |
|---|---|
| `status` | `us_status` (choice: `citizen`, `green_card`, `neither`), `green_card_since`, `citizenship` (taxpayer; also with a green card that came during or after a time on a visa, when a treaty can still matter), `ever_in_us` (spouse, yes_no), `visa_periods` |
| `presence` | `first_entry` (date), `presence`, `first_day_present` (date, when the trips do not settle it and whenever the conclusion names it as missing) |
| `household` | `name`, `birth_date`, `marital_status` (choice: `married`, `unmarried`, `widowed`), `lived_apart`, `spouse_death_year`, `dependents`, `child_care`, `other_filers`; for the spouse `name`, `birth_date` (where the calculator can need it: a joint return, a separate return with a spouse without income, a spouse who died in the year), then the `status` and `presence` questions in their own steps |
| `states` | `state_periods` |
| `documents` | `marketplace_insurance`, `foreign_accounts` (yes_no), and the text questions of deductions and payments (`itemizable_items`, `estimated_payments`, `extension`, ...) that the documents raise; `extension` only once the year is over, and until then the calculator takes "none"; the word "none" is an answer |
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
- An entered document answers for itself: `w2_box14` and `hsa_coverage` are not asked when every such document is typed in. For this an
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
with `supported` false and `limits`, the bounds of what TaxFill prepares. Codes that start with
`first_year_choice` describe a possible choice; no answer records one. What a couple can choose together is `joint` (below). `form_8843` beside `spouse` says whose days are left
out because of a visa, by when and where to: as in `FormsView`, null when nobody's.

A year's `filed_forms` of `1040_with_6013_election` is a choice that may go on (Pub. 519, ch. 1). While it stands the result
of the residency page is `undetermined` without a form, first reason `section_6013_election_continues`. The calculator does not
take it for granted: it asks the couple (`earlier_joint_choice`) and works the return ("The joint return by choice"). In a checkup, `dual_status` is not shown as "not supported": Results works out a simple split
year, but TaxFill fills in no forms for it.

The backend exports its lists of question ids, options, reason codes and `handled_later` as constants, so that a test
can compare them with the text keys.

Text keys: `q.<id>.prompt`, `q.<id>.help`, `q.<id>.why`, `q.<id>.option.<code>`, `reason.<code>`; `.spouse` variants
where the wording differs. SSN, address and bank account are not asked in P2; the page says when they will be, but not in
a checkup, where no form is filled.

### Documents

| Route | Result |
|---|---|
| `GET /api/document-kinds` | `[{"kind": "W-2", "title", "source_url", "owners": [...], "covered": true, "more_boxes": false, "boxes": [{"key", "label", "type", "required"}]}]` from `DOCUMENT_SPECS`, without SSN, TIN and EIN boxes. The two kinds about a bank abroad also have `currencies` and `rates`. `more_boxes`: the paper has boxes with amounts that the list leaves out, and the page says so. `covered`: false for a kind that TaxFill only keeps and works out no return with |
| `GET /api/returns/{id}/documents` | `{"documents": [Document], "required": [{"kind": "W-2", "status": "have" or "missing" or "not_applicable"}], "replaced": ["d_..."], "not_covered": ["d_..."]}`: what is entered, what the engine still wants, the pay stubs that no longer count, because the Form W-2 of the same job is there, and the papers that TaxFill works out no return with |
| `POST /api/returns/{id}/documents` `{kind, owner, payer, boxes}` | 201 `Document` |
| `PUT`, `DELETE /api/returns/{id}/documents/{doc_id}` | `Document` (body has `revision`), 204 |

```
Document = {"id": "d_...", "kind": "W-2", "owner": "taxpayer" | "spouse" | "joint", "payer": "Example LLC",
  "boxes": {"1": "68000.00", "13_retirement": true}, "revision": "...", "missing": ["2"],
  "checks": [{"code": "...", "boxes": ["4"], "params": {}}]}
```

The box `country` of a bank abroad is an ISO code of two letters ("CN") in these calls and in every note and step that goes to the
page. The workspace holds the English name, which Schedule B prints: browsers do not agree on English names. The U.S. and its
territories are no country abroad (31 CFR 1010.350(d) and 1010.100(hhh)): `country_not_readable`.

`PUT` replaces owner, payer and all boxes; the kind cannot change. Amounts are strings: `6,800.00` is read, `6800,00` is
refused. `owners` has no `joint` for one person's documents (W-2, IRA and HSA forms). Text that looks like an SSN, TIN
or EIN (nine digits, alone or grouped 3-2-4, 2-7, 3-6 or 3-3-3 with spaces, dots or dashes) is refused in every box,
name and answer. One exception: in 1099-B box 1a, what was sold, nine digits with a valid CUSIP check digit are kept. An
amount therefore has at most eight digits before the point: nine are `looks_like_tax_id {box}` in a money box,
`amount_too_large` on a line of the filed return, `amount_needs_commas {box}` in an entry about a bank abroad (won and yen reach nine digits), `invalid_request` in an answer or the history.
Codes: `PROBLEM_CODES` (422) and `CHECK_CODES` in `entered_documents.py`; one damaged file makes the list answer
`document_damaged` with its id, and it can be deleted.

A refused document answers 422 with the first problem as `code` and `params`, and every one in `params.problems`
(`[{"code", "params"}]`), so the page can mark each box.

The engine has one label for every year: "Box 14a (before 2026: box 14)", "Box 7 (before 2025: no number)" for a box the
older paper prints without one, "Box 14b (2026 onward)", "Box 16 (through 2020)", for the lettered items of a Schedule
K-1 "Part II item H (2021 onward; 2020: item G)", and for Form 1095-C "Part II line 17 (ZIP Code; 2020 onward)". The page
(`kindForYear`) shows the number of the return's year and leaves out a box that year's paper does not have, unless it
already holds something. The boxes are sent and stored under the keys of the list, never under a year's number.

A box's `type`: `money`, `number` (a price per share or a count of shares: any decimals, stored as typed without commas,
shown without a dollar sign), `int`, `code`, `state`, `checkbox`, `text`.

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
facts_from_workspace(ws, *, today=None, sent=None) -> FactsResult   # facts, or None with every problem; scope_id; offered,
                                                            # the keys of questions that may stay open; first_year_choice;
                                                            # joint: JointChoice|None. sent: joint_choice.Sent(form,
                                                            # filed_on, statement, extended) of a return that was sent
compare_choice(ws, *, today=None, sent=None) -> ChoiceComparison|None    # the returns with the choice of a couple and without it
likely_lines(ws, *, today=None) -> frozenset[(form, line)]  # where the facts on record make an amount likely
all_questions() -> {id: Question}, read_answer(question, value)
PROBLEM_CODES, NOTE_CODES                                   # every code; each needs a text
Problem:       code, params, kind "missing"|"unknown"|"out_of_scope"
ReturnFacts:   year, form "1040"|"1040-NR", filing_status, residency Residency, documents [FactDocument], dependents,
               answers {"taxpayer.blind": value}, unknown ["taxpayer.blind"], notes [Note], by_choice ByChoice|None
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
due_days(filed, facts: CheckupFacts, history=None) -> DueDays(due, abroad|None, abroad_sure, extended)    # as far as they are certain
FilingHistory: filed_on, extended, abroad, disaster, disaster_until, payments [TaxPayment(kind "with_return"|
               "after_filing", amount, paid_on, interest: of the amount, interest and penalties, None = not answered; .tax
               is the rest)],
               refund_received, refund_difference, irs_changed, irs_adjusted, amended_before, spouse_filed,
               joint_statement, abroad_before "no"|"yes"|"not_sure"|None, fica_parts {document_id: FicaPart(social_security, medicare)}, fica_repaid {document_id:
               amount}
Checkup:       year, form_check, document_checks [DocumentCheck], arithmetic [ArithmeticCheck], line_diffs [LineDiff],
               not_compared [NotCompared(form, line, code)], fica, deadlines [Deadline], totals,
               computed ComputedReturn|None (with lines 36 and 38 as filed), problems [Problem],
               unable [Unable(code, params)], residency, facts (what `computed` was worked out from, for `packet`; in no dump)
FormCheck:     code, filed, expected, residency, conditions [code], filed_status, expected_status, status_answers
               [question key] (what keeps out the status on the return), statement (the filed return needed the signed
               statement of section 6013), test_met_on (no return with the First-Year Choice before this day),
               joint_choice_until (beside `joint_return_without_statement`), joint_reasons [code] (why no choice is open),
               by_choice "g"|"h"|None (the new figures rest on that choice), education_credit (the
               amount beside `education_credit_not_open`), problems, citations
DocumentCheck: check, code, params, lines, boxes, not_entered, as_filed, documents, difference, hints [Hint(code, params)],
               confirm, citations
LineDiff:      form, line, as_filed, recomputed, difference (recomputed less as filed),
               reasons [Reason(code, params, caused_by [Ref])], source, confirm
FicaCheck:     code|None (why there is nothing to look at: FICA_NOT_CHECKED), params, findings [FicaFinding], withheld,
               repaid, amount (what is still open; the three are empty while a finding is), route, citations
FicaFinding:   document_id, code, params, exempt [Period], due [Period] (the rest of the time worked), social_security,
               medicare, additional_medicare, withheld (in the exempt time), repaid, amount (still open), at_most, conditions
CheckupFacts:  facts|None, problems, offered, joint JointChoice|None, residency, residency_problems, documents, statuses, jobs, spouse,
               spouse_us_person (a citizen or a green card), married, choice_continues, first_year_choice (as far as the
               return that was sent leaves it open), choice_sent "made"|"closed"|"too_early"|"not_open"|"not_recorded"|None
               (what that return did about it)
Deadline:      code, date, passed, unsure, later [Later(why, until|None)], params, amount_limit, citations
Totals:        as_filed, irs_adjusted, recomputed (ReturnTotals each), paid, interest (of it, as far as known),
               refund_received, refund_offset (of the refund, used for another debt), difference, code, still_open,
               direction (which way an amendment would go: "pay" more tax, "claim" money in time, or null), connection
               [Hint(code, params)] (how the amounts hang together), assumed_blank, notes [Hint(code, params)], citations
AmendmentDraft: op "form_1040x"|"amend_1040nr", form "1040"|"1040-NR" (of the new figures), switch, filed_status,
               expected_status, result (the op's own), explanation [str] (for Part II, in English), further (a refund was
               paid before), missing [Unable], blank_fits, detail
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
  the citation of each rule without one of its own (`engine.source`). `compute/years.py` is the one list of years:
  `RETURN_YEARS` are those a filed return can be read and compared for, `ESTIMATE_YEARS` those whose figures are an estimate. The
  calculator works both. A year goes from the second to the first once the IRS has posted the rest, and nothing else changes.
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
- **A question that may stay open.** `Check.offer` asks where `Check.need` would, but an open answer or "I don't know" stops
  nothing: the return is worked without it, and `Question.without` is the note that says what that leaves out, with the keys
  in `questions`. These are the treaty claims (worked as if not claimed, `treaty_not_claimed`), unless a Form 1042-S shows
  income as exempt by treaty already; `foreign_accounts` after "I don't know" and `foreign_accounts_over_10000`, which change
  no tax (`fbar_not_decided`; line 7a of Schedule B stays open); `taught_or_researched`; and `main_home_in_us` where no credit
  hangs on it, for the box beside the address on page 1 (`main_home_not_answered`). Such a note stands only beside a question that
  was offered to this person.
- **Answers** are keyed as in the questionnaire. What the profile and the questionnaire have no field for is stored in
  `interview.json` as `return_answers: {"taxpayer.blind": false}`; "I don't know" goes into its `unknown` list. The
  questions are `all_questions()` (control, options); a scope may add its own. Money is a string or a whole number, below
  100 million. A number of shares, or the price of one (control `number`), is a string with at most six decimals.
  The three payment answers and `itemizable_items` stay in words: "none" is none, anything else needs the dollars
  (`estimated_tax_paid`, `overpayment_applied`, `extension_paid`, `itemized_amounts`), federal payments only.
- `question_open {question, person, year?}` and `question_unknown` raise a question (and `possible_duplicate_document`, about
  a pair of documents), only when a line depends on it. Always: `birth_date`, `blind`, `claimed_as_dependent`, `other_items`
  (a checklist, `[]` = none of them), Marketplace insurance, foreign accounts, the items to deduct and the three payments.
  Only when no document says what the person was paid: `any_w2`. "Yes" is a missing document, "no" the refusal
  `pay_without_w2_not_covered`: TaxFill does not guess that a paper is missing. In a year in `ESTIMATE_YEARS` nobody may have
  the form yet, so `any_job` stands in its place; "yes" is `pay_paper_missing {year}`, a Form W-2 or the latest pay stub.
  A nonresident who says "no" to `any_w2` is asked `any_job` as well, because the last day to file hangs on the job and not on
  the form. Beside investments or a scholarship neither is asked, unless the person told of pay in another answer.
  Within reach only: `ssn_valid_for_work`, `main_home_in_us` (read from the state periods when they settle it),
  `eic_child_of_another`, `eic_other_has_to_file`, `eic_disallowed_before`, `full_time_student`, `treaty_exemption`, `student_arrival_in_time`,
  `taught_or_researched` (H-1B or O-1, from a country whose treaty can exempt the pay of a teacher or researcher).
- Problem params hold ids, years, positions, codes and the row kind of the profile, never a typed amount or answer.
- `PROBLEM_CODES` and `NOTE_CODES` (`compute/codes.py`) list every code; `test_compute_codes.py` holds them to the source and
  to this file. `document_kind_not_covered` has `{document_id, document_kind}` for an entered document, with `split_year: true` where only a year of two residencies stops it, and
  `{document_kind, owner}` for a listed form that cannot be typed in here (1099-LTC, 1098). The figures of a Form 1098 are
  answers: `itemized_amounts`.
- Other problem codes: `document_missing` / `document_not_entered {document_kind, owner}` (the person said that there is
  one, or a list of documents does), `pay_without_w2_not_covered`, `document_damaged {id}`,
  `document_box_missing` / `box_not_readable {document_id, box}`, `possible_duplicate_document {documents, question,
  person}`, `same_document_entered_twice {documents}`, `answer_not_readable`, `facts_contradict {questions, person?}` or
  `{document_id, boxes}`,
  `residency_not_settled`, `year_not_covered`, `year_not_over`, `left_before_year_end`, `section_6013_election_not_covered`,
  `residency_not_covered`, `filing_status_not_covered`, `dependents_not_covered`, `claimed_as_dependent_not_covered`,
  `document_owner_not_covered`, `w2_code_not_covered`, `box_14_not_covered`, `negative_amount`, `excess_deferral_possible`,
  `item_not_covered {item}`, `property_sale_not_covered` (a home or land, in place of the general reason), `itemizing_may_be_larger`, `savers_credit_may_be_due`, `eic_after_disallowance_not_covered`,
  `treaty_claim_not_covered` (a claim that no scope works, on Form 1040 or 1040-NR), `treaty_exempt_pay_not_settled {about}`
  (below), `internal_check_failed {form, relation}`. `CHECKUP_PROBLEMS` in `checkup.py` has one more,
  `joint_statement_unknown`.
- Note codes: `underpayment_penalty_not_figured` (at least $1,000 owed and less than 90% of the year's tax withheld: Form 2210, lines 1 to 7), `one_employer_withheld_too_much_social_security {document_id}`,
  `treaty_exemption_not_claimed` (the person said so), `treaty_not_claimed {questions}` and `fbar_not_decided {questions}`
  (nobody has answered), `treaty_not_checked` (no treaty of that country is on file), `treaty_teacher_not_checked` (after a
  "yes" to `taught_or_researched`), `closer_connection_not_considered`.
- A dual-status year that ends as a resident has `form` "1040" and `residency.status` "dual_status". Residency is settled
  as on the residency page; `test_web_compute_residency.py` holds the two together.
- Form 8959 is filed only as its instructions say (Who Must File): over the amounts, or when more than 1.45% was withheld. The
  rounding of lines 19 and 21 alone makes no credit of $1.
- **What a Form W-2 shows for a state or a town** (boxes 17, 19 and 14, which is "14a" here) is deducted only where it is an
  income tax. `w2.state_rows` decides that for every scope and the checkup, for Schedule A line 5a as for Schedule A (Form
  1040-NR) line 1a, and quotes the official texts. It goes by the label, by a state in front of it ("NJ DI"), else by box 15;
  DI and FLI beside UI/WF/SWF are New Jersey's. Contributions to a state's own fund count. A voluntary or private plan (VPDI;
  in New Jersey a row with a "P.P. #", in box 14 or in box 20), a flat local tax (LST; in box 19 by the name in box 20, in
  Colorado and West Virginia always) and WA Cares do not. New York's insurance for disability and family leave (NYSDI, NYPFL)
  counts only with "NYSIF" anywhere in box 14: other insurers are private plans (Rev. Rul. 81-192), and the form names none. The
  notes `voluntary_plan_not_deducted`, `flat_local_tax_not_deducted`, `wa_cares_not_deducted` and
  `new_york_insurance_not_deducted {document_id, box, amount}` say so, one for each kind in a box, and only where state tax is
  deducted or those rows would have made Schedule A the larger one. There too, `document_box_missing` asks for "15_state" where
  the label needs the state, and in California for "20" beside an amount in box 19: that can be SDI or VPDI. Any other label can
  be a deduction or another tax: `box_14_not_covered`, except those without an effect (dues, health plans).
- **A filer someone else can claim** (`claimed_as_dependent`; both resident scopes, and either spouse of a joint return):
  box 12a, and the standard deduction from the worksheet for dependents. Two more questions, each only when a line depends on
  it. `claimed_on_another_return`: does somebody claim them for the year? Then there is no student loan interest deduction, no
  education credit and no saver's credit. `claimant_has_to_file`: must the one who could claim them file a return, or do they
  file one for more than a refund of withheld or estimated tax? Then there is no earned income credit without a child (a joint
  return is not asked) and no dependents: `dependents_of_a_dependent_not_covered`. With "no" both are open, as printed
  (i1040gi pp. 18, 19 and 42), and the deduction stays limited. Notes: `student_loan_interest_not_for_a_dependent`,
  `student_loan_of_another` (after a no to `loan_in_own_name`, asked of each Form 1098-E with a deduction),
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
  `credit_after_disallowance_not_covered`, `dividend_adjustments_not_covered`,
  `foreign_account_income_not_covered`, `foreign_trust_not_covered`, `gifts_of_property_not_covered`,
  `gifts_over_limit_not_covered`, `interest_adjustments_not_covered`, `itemized_deductions_not_covered`,
  `mortgage_interest_limit_not_covered`, `negative_amount {document_id, box}`, `nondividend_over_basis_not_covered`,
  `other_itemized_not_covered`, `sale_in_another_year {document_id}`, `sales_adjustments_not_covered`,
  `sales_not_covered {documents}`, `schedule_b_not_covered`, `separated_spouse_care_not_covered`,
  `spouse_not_resident_all_year`, `student_or_disabled_spouse_not_covered {person}`, `tips_beyond_box_7_not_covered
  {person}`, `tips_over_wage_base_not_covered {person}`, `unlisted_child_not_covered`.
- **Ticked items that do not stop**: `state_tax_refund` (or Form 1099-G box 2) asks `itemized_refund_year`, and a no leaves it out
  with the note `state_refund_not_taxed`. `roth_ira_contribution` and `gift_from_abroad` bring the notes
  `roth_ira_changes_nothing` and `form_3520_due` (the last on Form 1040 only). On Form 1040-NR `foreign_income` asks
  `foreign_pay_for_us_work`, and a no brings `foreign_income_not_taxed_here`. `registered_partner` stops with
  `community_property_not_covered`.
- **Overtime and tips on Form 1040-NR** are worked on Schedule 1-A as on Form 1040. Beside pay that a treaty exempts they refuse.
- **Papers that only inform**: Form 3922 passes with the note `espp_purchase_not_taxed`, and Form 5498 with the value of the account
  and Roth money (box 10) alone. Box 7 of a nonresident's Form 1099-DIV passes with `foreign_tax_credit_not_for_nonresident`.
- **Shares from an employer** (`compute/employer_stock.py`). With sales, `sold_employer_stock`, unless Form 3921 or 3922, code V in
  box 12 or a label of box 14 (`w2.SHARE_PAY`) says it already. An answer in words that another program stored in
  `employer_stock_sales` settles it too. Then about each Form 1099-B, kept under `"<document id>.<question>"`, and each only where no
  paper settles it:

  | Question | Control | When |
  |---|---|---|
  | `share_source` | choice: `own_money`, `own_money_beside_plan`, `rsu`, `restricted_stock`, `espp`, `option`, `incentive_option`, `other` | no Form 3921 or 3922 of that day and company fits the broker's cost |
  | `adjusted_cost` | money | no form of the plan gives the cost |
  | `share_value` | number above 0 | `adjusted_cost` is unknown, and the sale is one lot |
  | `share_count` | number above 0 | the cost is worked out by the share and box 1a does not say how many |
  | `share_split` | number above 0 | the same, unless the shares were sold on the day they came or the broker's cost shows that there was none |
  | `share_price_paid` | money | `restricted_stock`, `option` or a plan outside section 423, when box 1e is empty, 0 or not below the cost |
  | `taxed_as_pay` | money | neither code V nor box 14 shows the pay. The question names the pay (`amount`, variant `with_amount`) and the `year` of the Form W-2; while only a pay stub is there for that year, the variants are `paystub` and `paystub_with_amount` |
  | `plan_under_423` | yes_no | `espp` without a Form 3922 or a label |
  | `section_83b_copy` | choice: `no`, `with_copy`, `without_copy` | `restricted_stock` |
  | `grant_work_abroad` | yes_no | the shares came while the person may have been a nonresident, and no paper dates the grant after the arrival |
  | `small_company_shares` | yes_no | held for more than five years |
  | `loss_in_a_lot` | yes_no | the form adds up several sales |
  | `replacement_shares` | lots: `[{day, shares}]`, `[]` for none | the sale has a loss, or an incentive option was sold below the value of its day. Always, whatever the papers show: kept shares that no paper has can have come first. Once for all sales of a company on one day; `first` and `last` are the 61 days, and `on_papers` `[{day, shares}]` is what the papers show of them, which is counted and not to be entered again |
  | `replacement_in_ira` | yes_no | after an answer with shares |
  | `wash_sale_in_cost` | money, 0 for none | the shares came within 30 days of another sale that has box 1g, or whose loss (above $1) TaxFill moves into them or into shares that can be in another account, and their cost comes from box 1e or `adjusted_cost`: the broker can have added that loss to it already (26 CFR 1.6045-1(d)(6)(iii)(A)), and box 1g may be blank for shares that are not covered. It is also asked of the next shares when shares whose cost holds such a loss were sold below that cost, and of those that a loss of the year before went to (`taken_last_year`). Without a box 1g it is not asked where the label of the Form W-2 has just the pay of all shares of the year that were sold, or where the losing shares are of the same lot and cost as much a share; it comes when everything else about the losing sale is said. More than box 1g, or than those sales can have lost, is `facts_contradict`, and so is less where nothing else can have taken the loss; where it can be, the note `broker_loss_not_in_cost` asks for another look, and without a box 1g the note `loss_told_not_in_cost`. The answer counts for own shares with a gain too. With an `adjusted_cost` the answer is about that one: `facts_contradict` where box 1e less the answer is the adjusted cost, or where `taxed_as_pay` is above the cost without it; else the note `broker_loss_taken_out` names that cost |
  | `earlier_wash_sale` | money, 0 for none | the shares came by January 30 of the year, or the form adds up several sales, and their cost has more than price and pay: box 1e is above the price on Form 3921 or 3922 and is not the value of the day (or a box 1g of this year is near), or `adjusted_cost` is above what `taxed_as_pay` and the price explain. It can hold a loss of a sale in any earlier year, which is no pay. More than that difference is `facts_contradict` |
  | `last_year_loss_in_every_share` | yes_no | `earlier_wash_sale` is above 0, and the sale has a gain, or a loss that new shares would take, or is one of an incentive option; not after `taken_last_year` has said it of that day. A no stops (`last_year_loss_in_some_shares`), but for a gain only where new shares came around the sale |
  | `taken_last_year` | lots: `[{day, shares}]`, `[]` for none | the first free new shares for a loss came by January 30 of the year: a loss of the year before can have gone into them, and a share takes only one (26 CFR 1.1091-1(e)). Of each day the number that took one. Once for a company; `first` and `last` are the days that a sale of this year and one of the year before can both reach. All shares of a day are passed over; some of a day stop (`last_year_loss_in_some_new_shares_not_covered`). More than came that day, a day on which none came, or none beside an `earlier_wash_sale` above 0 is `facts_contradict` |
  | `same_company` | yes_no | a loss or box 1g is near, and the names of the two companies only begin alike. `companies` has the name on this sale and those it is compared with. Names that are equal but for the legal form or the class of the shares are one company, and all others are two |
  | `split_in_the_year` | yes_no | new shares came, or were sold, on another day than the sale whose loss they take. Once for a company, at its first sale; `first` and `last` are the 61 days of all its sales |
  | `split_day` | date | after a yes. `first` and `last` as above. A day between the two days that are matched is refused, any other changes nothing |

  Shares bought with own money keep the broker's figures. But a loss on them is worked as one on plan shares when the person has shares
  of the same company from an employer: by another sale, a Form 3921 or 3922, the name on a Form W-2 with a label of box 14, or the
  answer `own_money_beside_plan`. The employer can have another name than that company, so `own_money` says that no employer gives
  shares of it, and the note `bought_loss_without_wash_sale` says how much rests on that.

  The questions about new shares come when everything before them is settled. For an incentive option `taxed_as_pay` comes after them.

  About the return: `incentive_shares_kept` (yes_no) beside a Form 3921 of the year, also without a sale. Of a nonresident with a gain
  who came less than a year before the sale: `stay_over_a_year` (yes_no). A nonresident whose gain is not taxed, or who has none by the
  broker's cost, is asked only what can bring pay that is on no Form W-2. `stock_pay_not_in_cost` is gone (`questions.RETIRED`): an answer that is
  still in a file is passed over.

  A value or number that a paper contradicts is `facts_contradict {document_id, questions, boxes}`, or
  `share_costs_disagree {document_id, adjusted, worked}` for the cost and `share_pay_over_w2 {document_id, amount, room}` for pay that box 1
  has no room for. Another paper or another look at an answer settles those, so their kind is `missing`, and so is that of
  `share_paper_not_clear`, `share_cost_not_shown`, `section_83b_copy_needed`, `option_kind_not_clear`, `lot_with_a_loss_in_a_total`, `last_year_loss_in_some_shares`,
  `share_lots_apart` and `share_pay_not_on_w2 {amount}`, each with `{document_id}` (the last with `paystub: true` while a pay stub stands in
  for the Form W-2). Of the answers about new shares:
  `other_shares_day_outside {document_id, date, first, last}`, and `other_shares_differ {document_id, other, date}` for one day with two
  numbers. Of a Form 3921 with more shares than the sales have, after the answer that none was kept: `option_shares_not_all_sold
  {document_id, shares, sold}`. Refused, `out_of_scope`: `split_around_loss_not_covered {document_id, date}`,
  `last_year_loss_in_some_new_shares_not_covered {document_id, date, shares, came}`, `share_source_not_covered`,
  `small_company_shares_not_covered`, `share_pay_from_abroad_not_covered`, `loss_replaced_in_ira_not_covered` and
  `wash_sale_chain_not_covered {other}`; `days_of_an_earlier_year_not_covered {document_id}` where the days of shares sold in an earlier year count too
  and the tax depends on them. Without a sale of their own: `incentive_shares_kept_not_covered`,
  `deferred_share_pay_not_covered`, `stay_under_a_year_not_covered`.

  Notes: `share_cost {document_id, printed, cost, paid, pay, added, on_return, each}`, with `unasked: true` where a loss of an earlier year can be in `pay` and nobody was asked, for every such sale (`added`: what an earlier wash sale put into
  it; `on_return`: the part of `pay` that goes on line 8k; `each`: the cost of one share),
  `share_paid_is_whole_cost {document_id, paid}`, `share_pay_over_label {documents, amount, printed}` (more pay by the answers than box 14 or
  code V shows), `last_year_loss_not_added {document_id}` (by the answer
  `taken_last_year` these sold shares took a loss of the year before, and `earlier_wash_sale` has none), `new_shares_taken_last_year
  {document_id, date, shares}` (by that answer no loss of this year goes into the shares of this day), `earlier_loss_can_hold_pay
  {document_id, amount, room}` (box 1e is only `room` above the value of the day), `earlier_loss_can_hold_this_year
  {document_id, other, amount, printed}` (a box 1g of this year can be in the answer), `term_by_the_days {document_id}` (box 2 says long-term
  and the days do not; a loss of the year before could explain it), `new_shares_in_a_total {document_id, documents}` (entered
  new shares count as kept, and a total of the same company may hold their sale), `order_of_sales_can_matter {documents, date}` (several losses of one day and too few new shares for all),
  `list_of_lots_needed {document_id}`, `share_price_fell_or_split {document_id, value, price}`,
  `share_cost_far_from_price {document_id, adjusted, amount}` (the cost is 1.5 times the price or more, or a tenth of it or less),
  `form_3922_box_8_worked_out {document_id, price}`, `share_pay_added {documents, amount}` (Schedule 1 line 8k),
  `share_pay_may_be_on_w2 {document_id, amount}`, `share_loss_rests_on_answer` and `share_pay_rests_on_answer`
  `{document_id, amount, first, last}`, `wash_sale_keep {document_id, amount, shares, days}` (`days` is 0 where
  a loss of the year before is in the sold shares: the days before it are on no paper here),
  `wash_sale_smaller_than_box_1g {document_id, amount, printed}`,
  `wash_sales_worked_out {documents, amount, printed}` (the wash sales are not those of box 1g, or a loss is in the cost of bought shares),
  `bought_loss_without_wash_sale {documents, amount}`, `broker_loss_not_in_cost {document_id, other, amount}`,
  `loss_told_not_in_cost {documents, amount}` (box 1g is empty; at most so much of the losses that TaxFill moved, or that the broker passed on beyond that, is not in the cost of these shares of the same
  broker, by the answers `wash_sale_in_cost`; one note for the return),
  `broker_loss_taken_out {document_id, amount, cost}`, `adjusted_cost_below_box_1e {document_id, adjusted, printed}` (box 1e can have a loss that the
  adjusted cost lacks), `earlier_loss_not_asked {document_id}` (box 14 covers the cost of shares that came by January 30, so `earlier_wash_sale` was not asked,
  and new shares came around the sale), `loss_under_a_gain {document_id, first, last}` (the same of a sale without a loss, and of older
  shares of an ordinary option, where box 1e can hold such a loss beside the price: some shares can have a loss of their own that new shares would take, and nobody was asked), `days_of_an_earlier_year_missing {document_id}` (the days are not known, and the tax is the same with either term). Steps: `share_cost`, `share_cost_adjustment`, `share_pay`, `share_part`.
  A loss goes share by share into the new shares, with the days the old ones were held (`compute/wash_sales.py`). A sale whose shares then
  have two terms, or a gain beside a loss that does not count, stands on two rows of Form 8949.
- **Interest from banks abroad** (`compute/foreign_interest.py`, `foreign_papers.py`). Nobody sends a U.S. form for it, so the person types two
  kinds of entry that only the web app has: `Foreign bank interest` (`payer_name`, `country`, `currency`, `interest`, `tax_withheld`, `highest_balance`,
  `balance_december_31`) and `Foreign bank deposit` (`payer_name`, `country`, `currency`, `deposit_amount`, `first_day`, `last_day`,
  `interest_at_end`, `tax_withheld`), for a term of more than one year with all interest at the end. Amounts are in the currency of the account.
  - Income is divided by the yearly average rate of the IRS, balances by the Treasury's rate of December 31, each account rounded up. For 2026 both
    are provisional (`foreign_rates_provisional {year}`): the mean of the ends of the quarters, and the newest rate. Seven currencies are not in the table of the IRS (BDT, IDR, MYR, NPR, PHP, PKR, VND): the
    mean of the Treasury's quarterly rates stands in. `rates` of these kinds, `{year: {currency: [for income, for balances]}}`, is only for the
    dollars that the page shows beside a box.
  - Line 2b, Schedule B Parts I and III (a row for each bank and country, step `add_with_cents` on line 2), and all that hangs on them: the
    limits of the earned income credit, the Net investment income tax, the child tax credit.
  - Questions. `foreign_accounts` (questionnaire) comes first, and a no ends it. An entry counts as a yes. After a yes: `foreign_account_income`
    while nothing is entered; `foreign_account_products` ("bank_interest", "long_deposit", "something_else", "recurring_deposit", "not_sure") with an entry or a
    yes to that; with an entry `foreign_accounts_all_entered`, which is needed; `foreign_accounts_over_10000` only where the entries do not settle it.
    `foreign_interest_left_out` is needed after a no or "I don't know" to `foreign_accounts_all_entered`, and offered where the accounts held more than
    $10,000 with interest under 0.1% of that, or one held more than $1,000 with 0. `foreign_accounts_over_day_limit` (with `amount`, the limit of
    Form 8938 for one day) is needed where only the sum of the highest balances is over it. After "I don't know" to `foreign_accounts` the question
    `foreign_account_income` is needed. Of one entry (key `<document id>.<question>`): `foreign_interest_checked` with interest over a tenth of the
    highest balance, and of a deposit (variant `deposit`, with `percent`, `first`, `last`) under 1% (in rupees 4%) or over 10% a year or for more than six years;
    `deposit_in_balance` of an account at the bank of a deposit: needed where a report depends on it, and offered where one is due anyway, because the amounts
    to copy do. Never about a deposit whose money went into an account when it ended: each of the two counts it. Where Form 8938
    depends on it, it is also asked about one that ended on December 31, whatever the bank of the account in that currency (variant `ended`; `both` with a running one beside it).
    `interest_credits` in a year of two
    residencies, `deposit_ended_early`, `deposit_money_after` ("long_deposit", "account", "left") when the deposit ended in the year before December 31, and `deposit_earlier_years` ("declared", "not_declared", "not_resident_then") when the deposit began
    in an earlier year.
  - A deposit that ended on December 31 counts in full for that day, once together with one that begins on it. In a year of two parts the highest
    balance does not decide Form 8938 alone: only the days as a resident count, so `foreign_accounts_over_day_limit` is asked.
  - `deposit_interest_in_account` of an account in the country and the currency of a deposit that ended in the year, with interest that is at least 95% as
    much (60% if the bank took tax off), on a joint return of either spouse: the bank writes the interest of the deposit into the list of the account too. Needed; a yes is `deposit_interest_counted_twice {document_id}` until
    it is taken out. No question and no tax where the deposit ended before the first day as a resident.
  - All interest of an account in the person's name is counted, also on money of the parents (`foreign_money_of_others`). An account in both names on a separate return is taken as the person's own (`facts.whole_accounts`), with the same note; one of the spouse alone still stops. The comparison of a couple halves the interest of a joint account.
  - A new or changed entry drops the answers to `foreign_interest_left_out`, `foreign_accounts_over_day_limit` and every `deposit_in_balance` and `deposit_interest_in_account` and a no to
    `foreign_accounts_all_entered`; a deleted one drops a yes to it.
  - `interest_credits` has the control `credits`: `[{day, amount}]` in the currency of the account. The question carries `currency`, `total` (what the
    days have to add up to), `first` and `last`.
  - Problems: `foreign_account_income_not_covered {said}`, `recurring_deposit_not_covered`, `foreign_interest_not_entered`,
    `foreign_entry_names_a_fund {document_id, word}`, `interest_credits_differ`, `deposit_of_another_year`, `deposit_ended_early_not_covered`,
    `deposit_before_residency_not_covered` and `deposit_parts_not_declared`, each of these with `{document_id}`.
    `long_deposit_not_entered`; `deposit_interest_needed` (no interest is entered), `deposit_money_not_entered {document_id, said, foreign, currency}` (the money went on abroad
    in something that is not entered; `said`: the answer) and `deposit_counted_twice {document_id, which}` (`which`: "running", "ended" on December 31, so that only the balance of that day has it too, or "both", as the variant
    of the question); `year_end_balance_needed {document_id, limit}` where Form 8938 depends on it.
  - Notes: `foreign_interest_counted {document_id, foreign, currency, rate, average, dollars, country}` (`average`: "irs", "treasury", "so_far", or "filed", the rate of a return that was sent: where the rate is from), `long_deposit_part` (the same and
    `foreign_left` and `percent`, what the deposit pays a year), `foreign_interest_in_two_parts {document_id, since, currency, counted, not_counted}` (lists of `{day, amount}`),
    `foreign_bank_tax_not_credited {document_id, taken_off, percent, at_most}` (the last two null without a known treaty limit),
    `foreign_tax_credit_needs_form_1116 {amount}` in place of the credit for the tax on Forms 1099, `foreign_interest_not_taxed_here` for a
    nonresident, `foreign_money_changed`, and beside questions that may stay open `foreign_accounts_may_be_missing`,
    `foreign_interest_looks_low`, `foreign_interest_looks_high` and `deposit_may_count_twice`. `foreign_interest_stays_low {interest, highest, deposits}` (without the deposits that have an entry, if there are any: `deposits`) once nothing is missing,
    `foreign_accounts_not_entered`, `foreign_money_of_others`, `deposit_taxed_at_the_end {document_id, year, short}` (`short`: a term of one year or less; else too little interest to
    spread: 26 CFR 1.1273-1(d)), and `schedule_b_added_with_cents {listed, total}` where the rounded rows do not add up to line 2. `foreign` and `foreign_left` are in `currency`, everything else in dollars.
  - Reports beside the return: `fbar_due`, `fbar_accounts {person, total, accounts: [{document_id, amount, until}]}` for each person,
    `fbar_of_a_child` with dependents, `fbar_not_due {total, provisional}`; `form_8938_due {highest, year_end, at_least, limit_year_end, limit_any_day}` (`year_end` null when a balance is missing;
    `at_least`: one is missing, and the others are over the limit without it),
    `form_8938_under_limits {highest, provisional, ...}`, `form_8938_year_end_missing {documents, ...}` (of an estimate), else `form_8938_not_checked`. With `form_8938_due` the
    paper has `by_hand.form_8938 {sequence}`, and with `fbar_due` the step `leave_out` names the `fbar`.
  - Step `form_8938 {year, url, instructions, sequence, highest, year_end, at_least}` in `assemble`, needed: TaxFill does not make this form. The page
    does not call the file ready while it is due, and says what is missing.
  - Step `fbar {year, date, until, time "open" | "extended" | "late", each, child, amended, accounts: [{person, total, accounts: [{bank, country, amount, until}]}], url}`
    in the part `beside` of `FilingSteps`, which is there with a stamp and for an estimate too: the report waits for no page of the return.
    `each`: both of a couple send one. `amended`: it may have been sent already.
    `child`: there are dependents. `until`: the last day of a deposit. `fbar_look_again {year, total, url}` on an estimate that is under the limit.
  - `statement.more_payers {count}`: Schedule B has 14 rows for interest and 15 for dividends. With more, the last row says "See attached
    statement" with the sum of the rest, and a page of our own lists these. Countries go on in the second line of 7b, and what
    does not fit there either is `statement.foreign_accounts`.
- **Those shares on the paper** (`share_pages.py`). Column (e) is the broker's cost with code B and the difference in (g) where the
  IRS has it (box 12 of Form 1099-B), else the cost worked out here, B and 0; code W adds the loss that does not count.
  - `statement.share_cost`, one page of our own, last of all: each sale that stands on a row of Form 8949 or on Schedule NEC line 16,
    with its place, plan, what was paid, what was taxed as pay and where that stands, an earlier wash sale, the cost, box 1e, and why a
    wash sale is smaller than box 1g (Instructions for Form 8949, pp. 6 and 10). Of a couple the sales are under the name of each.
    What was paid and taxed is one amount where no paper tells them apart, and so is what can hold a loss of an earlier year that nobody
    was asked about: neither this page nor Part II of Form 1040-X calls that pay. A sale that is only in the sums of Schedule D line 1a or 8a has none.
  - `by_hand.list_of_lots {forms, boxes}`, needed: the person adds the list behind each row with code M, one for each letter, or behind
    a row of Schedule NEC (`boxes` empty). TaxFill has only the totals. Column (a) refers to it, (b) and (c) are empty.
  - Step `efile_lots {url}`, not needed: who files electronically with the totals of Form 8949 mails the lists with Form 8453.
  - An amended return whose only reason is this cost or this pay asks no `change_reason`: the draft of Part II says it, with the page. So does the draft for interest abroad that was left out.
    The Form W-2 that holds the pay in a changed cost is among the papers to attach.
- **People on the list** (`compute/people.py`): each is a qualifying child, a qualifying relative or no dependent, by the tests of
  the Instructions for Form 1040 (2025), pp. 17-21. The tests are asked one by one, and only of those whom they can concern. Who
  fails one is left out with the note `not_a_dependent {person, question}`; the rows of the form number the rest, so row 1 of
  the form can be `dependent_2`. After a no to `can_be_claimed` about an own child at home come `released_to_other_parent` and
  `who_comes_first` ("other_parent_first", "relative_first", "neither"): with "neither" the child still counts, with the note
  `claim_stays_with_you {person}`. A child whom nobody can list, because of the citizenship or their own support, can still count
  for one person (IRC 152(c)(4)): the same two questions then come with the variants `own_child_unlisted` and
  `other_child_unlisted`, and without Form 8332. From 16 on `married_at_year_end` is asked of such a child, because a married one
  counts only as a dependent (IRC 2(b)(1)(A)(i), 32(c)(3)(B)).
  A stepchild at home on the return of the stepparent alone: `released_to_other_parent` and, only after a yes there, `who_comes_first` come
  with the variant `not_a_parent`, and no figure before the answer. "neither": Head of household and the earned income credit stay, as with
  the form of an own child, but the cost of care does not count (IRC 21(e)(5)). Any other answer: the child brings nothing, because every
  parent who claims the child comes first, and then a higher AGI (IRC 152(c)(4)). Of a grandchild, a brother or sister or a foster child
  the no to `can_be_claimed` already ends it, and that question asks for the parents.
  A stepchild on the return of the stepparent alone, or a foster child, who lived elsewhere: a qualifying relative at most (IRC 152(c)(1)(B);
  152(e) is for a parent). `can_be_claimed` comes first, with the variant `no_parent_elsewhere`, and only after a yes the income and the support.
  All yes: the credit for other dependents. An own child elsewhere, and a stepchild on a joint return, stay `child_elsewhere_not_covered`.
  A married person's return without the spouse: a stepchild who is a relative at most, at home or elsewhere, is no dependent, and nothing more
  is asked. What the stepparent pays counts as paid by the parent (IRC 152(d)(5)(A)(ii)). The note `not_a_dependent` then has the question
  `relation`.
  A no to `paid_most_support` brings `multiple_support` (Form 2120): a yes makes the person a dependent who never
  counts for Head of household, with the note `form_2120_needed {person}`. The status Head of household and Qualifying surviving
  spouse follow from the same people and `paid_home_cost`. The two old profile answers about a home count as the whole test only in a profile that the questionnaire
  did not write.
- **The earned income credit has no support test and no test of citizenship** (IRC 32(c)(3)(A)). Who is left out of the list by
  `supports_self` or by the residency is asked about once more for it, on every filing status, and only while a figure or the box
  on line 27c hangs on it. Whoever counts has the note `eic_child_not_listed {person}`, and no box among the dependents.
- **Six months apart** make somebody unmarried with any own child at home who is a dependent, a grown one too, or whom the other
  parent claims by Form 8332 (IRC 7703(b)(1)), and with more than half of the cost of that home paid (7703(b)(2)): `paid_home_cost` is
  asked for it, also of somebody who is head of household through a parent. For the credit for care
  it can be the home of anybody whose care counts (IRC 21(e)(4)).
- **A child whom several support makes somebody unmarried by the law and opens no Head of household** (IRC 7703(b), 152(d)(3),
  2(b)(3)(B)(ii)). On a separate return the figures follow the form's box. Where that takes something away (the standard deduction
  beside a spouse who itemizes, the higher amount for age or blindness, student loan interest, tips, overtime, seniors, education),
  `apart_last_six_months` and `paid_home_cost` are asked and the note `unmarried_by_law_on_separate_return` names the law.
- **Head of household beside a nonresident spouse** is still married for tips, overtime, seniors, care and education,
  and for student loan interest: `student_loan_interest_needs_a_joint_return {amount}`, what the instructions' words would leave.
- **A married head of household deducts at most $1,500 of a capital loss**, also after living apart (IRC 1211(b)(1); Pub. 550
  (2025), p. 101): `capital_loss_limit_while_married {amount}`, what the words of Schedule D line 21 would allow.
- **Beside a nonresident spouse in the home a head of household has no standard deduction when the spouse itemizes** (IRC 63(c)(6)(A)
  and (g)): `spouse_itemizes` is asked, line 12b is checked, and `standard_deduction_while_married {amount}` has the deduction by
  the words of the form. What age and blindness add is the amount of somebody married (63(f)(3) and (g)):
  `age_amount_while_married {amount}` has the standard deduction by the chart of the instructions. The spouse's age and blindness
  count when the spouse had no income and is nobody's dependent (63(f)(1)(B) and (2)(B), 151(b)): `spouse_no_income_not_filing` is
  asked, and `spouse_age_as_head_of_household {amount}` has the deduction by the words of the instructions, which leave them out.
- **A married head of household has the limits of a separate return on Schedule A**, also after living apart: half the amount for
  state and local taxes (IRC 164(b)(6)) and, from 2026 on, half the income for mortgage insurance (163(h)(3)(E)).
  `mortgage_interest_limit_while_married` stops in place of `mortgage_interest_limit_not_covered`: the limits of debt are half as well
  (163(h)(3)(B)(ii) and (F)), which the forms say of married filing separately alone.
  `itemized_limits_while_married {amount}`: the itemized deductions by the words of the instructions, where they would be more.
- **Beside a nonresident spouse in the home a head of household has the limit of $125,000** on Form 8959 (IRC 3101(b)(2)(B)):
  `medicare_tax_limit_while_married {amount}`, the tax more than with the $200,000 the form lists. Form 8960 has the same limit for them (26 CFR 1.1411-2(a)(2)(iii)(A)):
  `investment_tax_limit_while_married {amount}`. Where a form goes along with this limit and the tax is the same with either one, the
  note is `medicare_tax_limit_while_married_same_tax` or `investment_tax_limit_while_married_same_tax`. After six months apart with an own child it is $200,000, and beside a
  nonresident spouse `investment_tax_limit_after_living_apart {amount}` has the tax more by the words of the instructions.
- **Form 6251 is tested for them with the exemption and the 28% rate of a separate return** too (IRC 55(b)(1)(C) and (d)(1)), and with
  the rates of a head of household on a gain. Where only that adds tax it is
  `alternative_minimum_tax_while_married {exemption, amount}`: the exemption of the law, and the one Form 6251 lists.
- More note codes: `capital_loss_left_for_next_year {short_term, long_term}`, `care_costs_left_out`, `care_credit_needs_a_joint_return`,
  `care_provider_needed`, `credits_need_a_tax_number {person}`, `deductions_need_a_joint_return`,
  `education_credits_need_a_joint_return`, `eic_child_not_listed {person}`, `eic_spouse_was_nonresident`, `not_a_dependent {person, question}`,
  `care_statement_needed`, `child_credit_income_too_high`, `dependents_statement_needed`,
  `education_credits_income_too_high`, `education_credits_not_on_separate_return`, `school_not_eligible {person}`,
  `student_needs_a_number {person}`, `fbar_due`, `form_8938_not_checked`,
  `niit_state_tax_not_deducted`, `sales_tax_not_considered`, `schedule_eic_needed`, `scholarship_more_than_tuition
  {document_id}`, `school_details_needed`, `spouse_must_itemize_too`, `student_loan_interest_not_on_separate_return`,
  `tips_and_overtime_not_on_separate_return`, `treaty_green_card_not_checked`, `vehicle_number_needed`.
- **A resident who came to study can still claim the student article** where the treaty's exception to its saving clause
  reaches them (Pub. 519 (2025) pp. 66-68; `compute/resident_treaty.py`): from China also with a green card, from Korea without
  one and within its five years. `treaty_exemption` is offered for wages on a Form W-2. Line 1a keeps box 1; the exempt
  amount is Schedule 1 line 8z as a negative amount, with `entries.sched_1["8z.type"]` ("Exempt income, China, Article 20(c)"),
  and with it Form 1040 line 8. After a change of status, and with a green card, `wages_while_student` asks for the part
  earned as a student. Schedule 8812 line 18a counts only the taxed pay. Where the sources do not settle what exempt pay does
  to another figure, the claim is `treaty_exempt_pay_not_settled {about}`, never a guess: `earned_income_credit`,
  `care_credit`, `state_tax_deduction`. A teacher's or researcher's claim is `treaty_claim_not_covered`. With a green card the
  citizenship is not asked, so somebody who studied here before it and has wages gets the note `treaty_green_card_not_checked`
  in place of an offer.
- Not checked: a treaty exemption of the spouse (only the taxpayer's own is asked about).

#### Nonresident and dual-status scopes (`compute/nonresident.py`, three files in `scopes/`)

- `nonresident_wages`: 1040-NR, single or married filing separately. Forms W-2, 1042-S (wages codes 18 and 20 and
  scholarship 16, exempt by treaty, code 04), 1098-E. Line 25g is box 10 of Form 1042-S, the credit after boxes 8 and 9, and
  never box 7a; an empty box 10 is asked for. `nonresident_income` takes over when there is a 1099-DIV, -INT, -MISC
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
- **No education credit** in a year with a nonresident part (i1040nr p. 37; Pub. 970 (2025) pp. 11 and 22). So a Form 1098-T,
  `education_costs` and the school answers change nothing and stop nothing: `education_credit_not_open`, and
  `scholarship_above_tuition {document_id}` when box 5 is more than box 1. `student_loan_interest` in `other_items` is worked
  from a Form 1098-E on Form 1040-NR too, and is `document_missing` without one.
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
  pay. On a form with both kinds it is shared by box 16, which is a reading; `state_tax_left_out` is the one place that
  decides it.
- **A Form 1099 for somebody who was a nonresident**: the payer took the person for a U.S. person. What that means depends on
  the next year (`Residency.next_year`, by its days so far): `payer_treated_as_us_person` when that is a nonresident year too, so
  that a Form W-8BEN puts it straight, `payer_form_fits_now` when the person is a resident by then (also in a dual-status year,
  which ends as one), and `payer_form_depends_on_status` while the next year is not known.
- `worked_outside_us` is asked only where the days leave room for it: nobody who was in the United States all year is asked.
- Student loan interest without wages here changes nothing: Schedule NEC has no deductions. The note is the one of a
  separate return, `student_loan_interest_not_allowed`.
- Schedule OI is filled from recorded facts. What nobody was asked is in the note `schedule_oi_open {items}` and must be
  answered before filing; an empty item is not a "No". The items are `OI_OPEN`; a treaty's own is `treaty_1.months_claimed`.
- Treaty articles for students are offered to the student, never to a family member in F-2, J-2, M-2 or Q-3 status.
- `first_year_choice` "make" sends a nonresident to `dual_status_wages`. Without an answer the note
  `first_year_choice_available` says it exists. The choice is never made for the person. The days of the next year come from
  the recorded stays: the choice is open once the days so far meet that year's test, because more days cannot undo it, and
  before that the answer is `first_year_choice_waits {day, by}` (kind `missing`; `day` null: not known; `by`: the last day for Form 4868,
  null once it is over), as long as the days that are left of that year can still be enough, and
  `first_year_choice_not_available` stands only where the days do not allow it, whatever is still to come. The Identity page, the question, the form check and the note
  go by the same rule. A total that the person typed for the next year is its count. When last year's days do not settle
  whether it was a resident year, `filed_forms {year}` is asked.
- **For a return that was sent** (`sent`), the choice is what that return did (`residence.choice_sent`): it is made on a Form
  1040 sent on or after `test_met_on`, and nowhere else (Pub. 519 (2025) pp. 10-11). So a sent Form 1040-NR has closed it
  (note `first_year_choice_closed`, whatever was answered), and one sent too early, or that the days do not allow, did not
  make it: the person is a nonresident all year.
- **Going back and forth between a treaty claim and the choice** needs no answer erased: what only the other path
  uses (`wages_while_student`, `student_wages_on_w2`, `spouse_itemizes`; the `nonresident_period_*` questions) is
  ignored. A treaty "claim" that still stands beside the choice refuses, and so does "yes" to `first_year_choice_last_year` on
  Form 1040-NR: that choice made the person a resident last year.
- **The day the test was met stays known after the year is over**: it is worked out from the stays, so a return sent before it is
  too early whenever somebody looks. Only where the record has a total that is not that of the stays is there no day, and then the
  form check says so (`first_year_choice_day_unknown`), of one person and of a couple.
- Questions: `worked_outside_us`, `treaty_standard_deduction`, `treaty_investment_rates`, `dividends_from_us_companies`,
  `interest_from_bank_deposits`, `foreign_status_certified` (Form W-8BEN given to the payer), `royalty_type`,
  `tax_home_in_us`, `first_year_choice`, `first_year_choice_last_year`, `nonresident_period_wages`,
  `nonresident_period_withholding`, `nonresident_period_state_tax`, `nonresident_period_interest`,
  `nonresident_period_dividends`, `nonresident_period_qualified_dividends`, `nonresident_period_other_withholding`,
  `wages_while_student`, `student_wages_on_w2`; shared with `resident_common`: `spouse_itemizes`,
  `charity_not_cash`. `presence {year}` is asked when sales need the day count.
- More problem codes: `age_65_not_covered`, `income_code_not_covered {document_id, income_code}`,
  `taxable_scholarship_not_covered {document_id}` (Form 1042-S, code 16, without a treaty exemption), `treaty_status_changed`,
  `treaty_amount_over_limit`, `treaty_rate_not_covered {income}`, `treaty_gain_exemption_not_covered`,
  `state_tax_limit_not_covered`, `charity_limit_not_covered`, `dividend_source_not_covered`, `interest_not_covered
  {document_id}`, `royalty_not_covered`, `too_many_sales`, `investment_income_not_covered`, `no_investment_income`,
  `first_year_choice_made`, `first_year_choice_not_available`, `first_year_choice_waits {day, by}`, `first_year_choice_year_not_covered {year}`, `excess_social_security_not_covered`,
  `dual_status_not_covered`.
- More note codes: `schedule_oi_open {items}`, `form_8843_goes_with_it`, `treaty_statement_for_w2_wages`,
  `treaty_student_work_is_your_position`, `state_tax_on_exempt_wages_left_out`, `treaty_rates_not_claimed`,
  `payer_treated_as_us_person`, `payer_form_fits_now`, `payer_form_depends_on_status`, `interest_not_taxed`,
  `gains_not_taxed_under_183_days`, `gains_not_from_us_sources`,
  `no_net_gain`, `itemized_larger_than_standard`, `gifts_without_itemizing`, `student_loan_interest_not_allowed`,
  `deductions_not_allowed_for_nonresident`, `dependents_not_allowed_for_nonresident`,
  `social_security_withheld_while_exempt`, `first_year_choice_available`, `first_year_choice_statement_needed`,
  `dual_status_paper_only`, `dual_status_statement_withholding {amount}` ("Stmt" and the amount beside line 25d).

#### The joint return by choice (`compute/joint_choice.py`, `joint_compare.py`)

A married couple of whom at least one was no resident for the whole year can file jointly only by a choice of both to be treated as residents
all year: IRC 6013(g) and (h), Pub. 519 (2025) ch. 1, pp. 11-14. The hand cases and the rules behind every line are in
`packages/core/tests/data/hand_cases_joint_choice/`. **Nobody's choice is made here**: nothing is preselected, no order means
anything, and no text says that one way is better.

```
JointChoice:   state "not_needed"|"open"|"in_force"|"not_open"|"not_settled", sides [Side] (taxpayer, spouse), options [JointOption],
               reasons [code], problems [Problem] (with not_settled)
Side:          person, residency, january_1, december_31 "resident"|"nonresident"|None (before any choice), first_year FirstYear|None,
               family_alone (days are left out as those of the family of somebody who was no exempt individual then), problems
FirstYear:     start (first of 31 days in a row, and the first day of residency), end_of_31_days, present_until, absences_counted
               [day], met, day, days_needed, days_next_year, counted_to
JointOption:   section "g"|"h", first_year_choices [person], names [person] (beside the box of Form 1040), met, day
ByChoice:      section, in_force, names, own {person: Residency} (without the choice), first_year {person: FirstYear}, met, day
ChoiceComparison: joint, option (the way the joint figures are worked with), ways [Way], extension WithTheExtension|None
Way:           way "joint_by_choice"|"separate_by_choice"|"without_choice", returns [WayReturn], problems, notes, tax|None, back|None
WayReturn:     person "both"|"taxpayer"|"spouse", computed ComputedReturn|None, why "no_income"|None
WithTheExtension: tax, paid, to_pay
```

- **One source.** `FactsResult.joint` and `CheckupFacts.joint` say which choice is open, from the residency of both as
  `residence.settle` finds it. None: not married for the year. `open` has every way in `options`: (g) with one nonresident on
  December 31, (h) with two residents then, and each once more with the First-Year Choices that change that. `not_settled`: the
  residency of one of them is open, or an earlier return is recorded and nobody has said what became of its choice; no way is offered.
- **`reasons`** of `not_open`: `nobody_a_resident` (both nonresidents on December 31, and no First-Year Choice can change it),
  `choice_ended`, `choice_used` (once in a lifetime for (h); also with another spouse, by the regulations; the Code speaks of
  "such two individuals"), `choice_rests` (a (g) choice is suspended in a year in which neither is a citizen or resident),
  `spouse_died` (a choice for or after the year of a death is not worked here; one in force holds for the year of the death, 26 CFR
  1.6013-6(b)(2), which is not worked either: `joint_choice_after_death_not_covered`), `first_year_choice_closed` (resident in the year before), and about a return that was sent
  `first_year_choice_not_made` and `sent_before_the_day`. A separate return of the taxpayer says nothing about the spouse, whose own
  First-Year Choice stays open until the last day with Form 4868, and after it unless nobody sent a return for the spouse
  (`history.spouse_filed` false). Who fails the rules of the First-Year Choice files as a nonresident, but for
  clear and convincing evidence of steps taken in time (26 CFR 301.7701(b)-4(c)(3)(v), (vi)). That is said, and nothing is worked.
  `too_late_after_separate`: a separate return was sent, and three years from its last day are over (IRC 6013(b)(2)(A)) by the latest
  day that this can be (`joint_choice.joint_closed`): April 15, or June 15 for a nonresident of whom no wages under withholding are
  known (IRC 6072(c)), moved from a weekend or a holiday (26 CFR 301.7503-1(a)). The day that is shown stays April 15
  (`joint_until`); from the next day until then the joint return is offered with the note `joint_return_safe_day_over {day}`, and the
  deadline `refund_claim_joint` is `unsure` with `joint_day` in `later`. It is the only
  reason then, and it also comes with `in_force` and `not_needed`: from the next day on no joint return is offered or compared,
  to any couple.
- **`Side.family_alone`**: the days of a family are left out only while the visa is "derived from and dependent on" that of an exempt
  individual (26 CFR 301.7701(b)-3(b)(8)). What holds for other days is not said there, so the day test stays as it is and the page
  names the doubt.
- **`day`**: a return with a First-Year Choice cannot be sent before the test for the next year is met. `met` false and a
  `day`: the first day if the person stays here without a break. `met` false without a day: not known. The figures are worked
  all the same, with the note `joint_return_not_before {day}`. Until then Form 4868 keeps the time (`extension`).
- **Questions**, in `return_answers`: `joint_choice` of each spouse ("choose", "do_not_choose"); `earlier_joint_choice`
  ("none", "g_in_force", "g_ended", "h_used", "g_ended_and_h_used", of the two in any marriage); `first_year_choice` and
  `first_year_choice_last_year`, now of the spouse too. On the return by choice only: `treaty_residence_abroad` (one of them is a
  resident of another country under a treaty), of each `foreign_pay` (money: pay for work abroad from January 1 to December 31 that
  is on no Form W-2, in dollars), `foreign_pay_taxed` (another country took tax from it) and `other_foreign_income`; and
  about the Net investment income tax `investment_tax_together_before`, `investment_tax_owed_before` and `investment_tax_together`. For the comparison only: `country_of_citizenship` of the spouse (words)
  and `mortgage_within_separate_limit` (is all of the interest deductible with half of the limit too?).
- **With the choice** `facts.residency` is a resident's, `facts.by_choice` has the rest, `form` is "1040" and the scopes of residents
  work it. The box `filing_status.nra_spouse_election` of `f1040` is ticked by the calculator; the names beside it
  (`filing_status.nra_spouse_name`) and the statement are for the paper: `names`, `section`, `own` and `first_year` have what they
  need. `in_force`: no new statement, but the box and the names again. A choice in force also holds on separate Forms 1040.
- **Without it**, or with one "do not choose", the joint status falls away. Where one status is left the return has it, with the
  note `joint_return_not_open {reasons}`; else `filing_status` is asked.
- **While they decide** (`asked` in `facts_of`: a joint return is wanted, one of them has said "choose" or "I don't know", or both chose and
  an answer about the choice is missing) `facts.py` names what is asked about the choice, and of everything else only what the return has
  with the choice and without it (`_either_way`). No list of codes: both returns are looked at, and what only one of them would
  ask or refuse is not known yet. That holds without a filing status too, because the status comes with the decision. When every way is
  refused, and not for the same reason, `neither_way_covered` says that none leads to a finished return. "I don't know" to
  `earlier_joint_choice` holds back only the return by the choice. Where nobody has said anything, the return without the choice stands as it is; only when
  something refuses it that the joint return would take is the decision asked for instead. One "do not choose", or separate returns as
  the filing status, settles it, whatever the other one says. The table of every state is `test_joint_choice_states.py`.
- Refused on the return by choice: `treaty_residence_abroad_not_covered`, `foreign_tax_on_pay_not_covered {person}` (Forms 1116 and
  2555 are not here), `other_foreign_income_not_covered {person}`, `investment_tax_of_each_not_covered {people}`.
- **Net investment income tax**: the choice does not reach it. Each spouse counts alone with $125,000, and half of a joint account
  is a reading, not a text. `investment_tax_together` is the second election on Form 8960, and is asked only when the tax
  differs. With (g) it belongs to "the first taxable year ... in which the United States taxpayer is subject to tax under section
  1411" (26 CFR 1.1411-2(a)(2)(iii)(B)(2)) and has no effect in another ((B)(3)). So first, for a choice in force,
  `investment_tax_together_before` (yes: it goes on, and nothing more is asked); then, where one of them alone owes the tax,
  `investment_tax_owed_before` (yes: the note `investment_tax_election_too_late`, and no offer); only then the election itself. (h) has
  no such condition ((B)(iv)(B)). On a separate return of a nonresident under a (g) in force that would owe the tax as a resident,
  `investment_tax_together_before` is asked too, and yes is refused: `investment_tax_apart_not_covered`. An amount of one spouse has the op `own_share`. Notes: `investment_tax_each_alone {person}`,
  `investment_tax_form_of_each {people}` (each is over the amount, and nothing is filled in), `investment_tax_election_made` for (h),
  `investment_tax_election_goes_on` for (g).
- Other notes: `foreign_pay_exclusion_not_checked`, `joint_choice_name_not_settled {names}` ((g) with one dual-status spouse: two
  official texts name different people), `spouse_treaty_not_checked`, `fbar_without_accounts_of {person}`: a resident by the choice of
  the couple alone is none "under 26 U.S.C. 7701(b)" (31 CFR 1010.350(b)(2)), so `foreign_accounts_over_10000` leaves out what
  belongs to that person alone (variants `only_taxpayer`, `only_spouse`). Somebody who is a resident by the First-Year Choice reports only
  accounts held in the period that it covers (76 FR 10234), and the help of the question says so. The joint way has
  `earlier_choice_not_answered` while nobody has said whether an earlier choice stands in the way, and
  `first_year_choice_after_the_time {date}` where a First-Year Choice cannot come on a return in time any more.
- **`compare_choice`** (with `sent=checkup.return_sent(ws)`, as `known_facts` has it) works while a choice is open or in force, also before anybody has decided. `tax` is the total tax of the returns of
  a way, `back` the refunds less what is owed (below zero: to pay). A way with `problems` has neither; a return of it that
  could be worked is still there. Under a choice in force there are three ways, and "without_choice" is the year if the choice were
  revoked, which ends (g) for good; it is there only while it still can be (`choice_can_be_ended_until {date, extended}`). `extension` is the tax "as if you were a nonresident alien for the entire year" (Pub. 519 (2025)
  p. 11), beside the total payments expected (Form 4868, line 5); null once the return is due. Every text about it says to pay that tax:
  the time counts "provided that the individual pays with his or her extension application the amount of tax" (26 CFR
  301.7701(b)-4(c)(3)(v)(A)). What the couple told together and nobody can divide is `cannot_be_divided {question, person}`, also for a sale of employer shares in both names (`sold_employer_stock`): the boxes could be halved, but not the answers about the shares.
  A choice made with a return that was sent (`sent.statement`) has "without_choice" only as long as a joint return can in general still
  be changed into separate ones (26 CFR 1.6013-1(a)(1); Pub. 501 (2025) p. 8), with the note `joint_return_can_be_changed_until {date,
  extended}`: until the due date (with a day that the IRS gave for a disaster, as the dates of the checkup have it), or until the extended one, or June 15 for who lived abroad, where there was more time or nobody has said (`extended` null: there was none).
  The notes of a way: `joint_accounts_halved`, `dependents_with_the_taxpayer`, `foreign_pay_taken_as_before_the_move {person}`,
  `extension_payment_left_out {amount}`, `foreign_accounts_left_out {person}` (no Schedule B for them; no tax rests on it) and
  `foreign_accounts_not_divided` (line 7a of Schedule B is the answer of both on each return). Show them. These returns are figures
  and never go to the paper.
- `return_questions` and `save_return_answer` with `compare=True` add the questions that only the comparison needs, with the note
  `for_the_comparison` and `needed` false. A `Question` can have the control `words` (at most 60 characters).

#### Tax year 2026, an estimate

- **A line has the number printed on the form of its year**, in `forms`, in every `Ref` and in every param. Lines moved from 2025 to
  2026: `compute/lines.py` is the one table, and the code writes a line that moved by its name (`total_tax` is 24, then 24a). A
  name never leaves the calculator.
- **Before the year is over** `facts_from_workspace` goes on, with the note `year_not_over_yet {until}`. Someone here today is
  taken to stay to December 31, but for the trips on record (`presence.counted_to`, the one place of that rule). A change of
  status, a trip or a marriage counts as it is entered. A year in `RETURN_YEARS` refuses until it is over, with `year_not_over`.
- **A pay stub in place of the Form W-2** (`compute/paystubs.py`). In a year in `ESTIMATE_YEARS` the latest pay stub of a job stands
  in for its Form W-2 until that one is entered: the year up to its date, and the later pay days of the year like the one on it.
  The scopes see a Form W-2 whose `FactDocument.projected` names what each box is worked from, so that a source, a problem or a
  question always names the pay stub's own box. A line that adds such boxes has the op `projected_from_paystub`. Notes:
  `projected_from_paystub {documents, pay_days}`, and `newer_paystub_exists {documents, pay_days}` when a later pay day has
  passed; `pay_days` is `{document id: [day]}`, the days that were added, or those that a newer pay stub would show.
  - Boxes: `<name>_current` is this pay period and `<name>_ytd` the year so far. An amount that a pay stub shows for one is needed
    for the other while pay is still to come.
  - Questions, keyed `<document id>.<question>` and each asked only when a figure hangs on it: `job_goes_on` (to December 31),
    `job_last_day`, `pay_frequency`, `usual_gross_pay` (this pay is more than 5% off the average of the year: a bonus, unpaid
    leave, a job that began during the year) and `last_pay_day` (of the year, when the last pay can fall on either side of New
    Year). `same_job`, keyed `<id>+<id>`: whether two papers with different employer names are about one job.
  - Pay belongs to the year in which it is paid. The two payroll taxes follow the rates, but what the pay stub shows for them
    comes first; somebody with F, J, M or Q status in the year has to enter it. Pay into a plan stops at the yearly limit.
  - Problems: `paystub_of_another_year {document_id, year}`, `pay_schedule_not_covered {document_id}` (no regular pay days) and
    `paystub_does_not_show {document_id, box}`, a box of the Form W-2 that no pay stub has and a line needs.
  - In a year in `RETURN_YEARS` a pay stub is no document for the return.
- `drafts_used {forms}`: the forms with a figure that rests on a draft, because the form is one or because a rule on it was read in
  draft instructions. It follows the packs' `source_status` and the citations, so it ends by itself.
- **The status on the day of filing.** What the profile settles is not asked (a citizen, a green card, `benefit_status.py`).
  `citizen_or_work_authorized`, of each filer, is the new question on page 1. No amount hangs on it, so it may stay open:
  `work_authorization_not_answered {questions}`, and the box stays empty. The box for the main home beside the address is the
  same: `main_home_in_us` of each filer (a child who lived there with an unmarried filer answers it, and one "no" settles it for
  both spouses), or `main_home_not_answered {questions}`, on every Form 1040, that of a dual-status year too.
  `citizen_or_qualified_alien`, once for the return and yes when it is true of either spouse, is line 8 of Schedule 3-A. It is
  asked last, with nothing else open, and only when part of the earned income credit, the additional child tax credit or the
  American opportunity credit would be paid out. "No" takes that part off on line 32b, with `federal_public_benefit_not_paid
  {amount}`. "I don't know" gives no figure: beside `question_unknown` stands `federal_public_benefit_undecided {amount}`, what
  the answer decides.
- Form W-2 box 12 code TA (employer money for a Trump account) needs nothing up to the yearly limit of one person and is
  `trump_account_contributions_over_limit` above it.
- **Gifts of money without Schedule A**, Form 1040 line 12f, up to $1,000 or $2,000 on a joint return (IRC 170(p)). After
  `charity_not_cash`, `charity_not_public` asks for the part of the money that went to a donor-advised fund, a supporting
  organization or a private foundation. Both are asked only when the line can change something. The standard deduction together
  with this line is what Schedule A has to beat.
- **Schedule A.** With mortgage interest `mortgage_insurance_premiums` is asked (line 8d, `mortgage_insurance_phaseout`), until the
  income leaves nothing of them. The gifts lose 0.5% of the income (line 15, `gifts_floor`), and in the 37% bracket line 18 is less
  than its parts (`itemized_deductions`). One of the two boxes of line 18 is always ticked.
  Beside an income below zero Schedule A is worked unless medical costs or gifts are on it: `itemized_deductions_not_covered`,
  because 7.5% of such an income is no floor for medical costs, and gifts are over every limit then and go to later years.
- **Four rules came with 2026 and hold for 2025 too**, whose texts say the same: the last row of the EIC Table with its note (in
  `calc.eic_table_amount`; when the table gives nothing for the earned income, line 27c is checked), the cents of a couple's excess
  Social Security tax, the box about the main home (every filer has to say yes; while somebody has not answered and nobody has said
  no, the note is `main_home_not_answered {questions}`), and Schedule A beside an income below zero.
- **The box on line 27c** follows the order of the instructions (Lines 27a, 27b, and 27c, Steps 1 to 6), because only some stops name
  it: with line 11b below the limit, a filer without a number valid for work has it whatever the age, the status or the
  investment income, and so has somebody without earned income who passes every step before Worksheet A. A spouse who was a
  nonresident for a part of the year (`spouse.resident_all_year`, on a separate or head of household return filled from what is
  known, never asked; yes while the choice of an earlier joint return goes on) ticks it where there is no credit anyway. A separated spouse with a child keeps the credit, which the law
  gives by the filer's own residency (IRC 32(c)(1)(D)), with the note `eic_spouse_was_nonresident`: the instructions name the
  spouse too.
- **Tips and overtime** count as Form W-2 box 12 shows them (and box 14b, which is read too), each employer on a line of its own
  (Schedule 1-A lines 4a to 4e and 16a to 16e, the names in `entries.sched_1a`). Code TT is the overtime, so nobody is asked. Code
  TP is every tip, so `qualified_tips` still is: more than the code shows is `tips_beyond_code_tp_not_covered {person}`. More than
  five employers are `too_many_employers_not_covered {item}`. Notes: `tips_not_on_the_w2`, `overtime_not_on_the_w2`, or
  `tips_on_the_w2_to_come`, `overtime_on_the_w2_to_come` while a pay stub stands in for a W-2,
  `tips_occupation_not_listed {person}` (box 14b has only 000), `tips_by_employer_needed` (not all tips of several employers count,
  so line 4 stays empty), `employer_number_needed {form, lines}` (an EIN is not kept).
- **Education credits** need a Social Security number that is valid for work: of one filer, `education_credits_need_a_work_number`,
  and of a student who is a dependent, `student_needs_a_work_number {person}`.
- **Form 1040-NR: gifts of money** go the way that deducts more. One is Schedule A (Form 1040-NR), less 0.5% of the income. The other is
  line 12b, up to $1,000 and 60% of the income, without state tax and also beside the standard deduction of a student from India; the note
  `gifts_without_itemizing` says so when that leaves something out. `charity_not_public` is asked only when line 12b would win.
  Above 20% of the income `charity_limit_not_covered` stands only where Schedule A could be the larger one.
  One of the two boxes of Schedule A line 9 is always ticked, and in the 37% bracket the line is less than its parts.
- **Dependents on Form 1040-NR**: residents of Canada and Mexico have them, and the child tax credit, as on Form 1040. Lines 1a and 1b
  of Schedule 3-A are then 0. Residents of South Korea and India stay `dependents_not_covered`, and so does 2025.
- **Form 1042-S**: from 2026 on, codes 02 and 04 in box 3a also stand beside a rate that is only reduced. Box 3b then says which it was;
  a blank one is `document_box_missing`.
- **A year with a change of status**: `dual_status.work_dual_status` takes the year, the MCP op `dual_status_return` in front of it
  answers for 2025 only. State tax of each part goes on that part's own Schedule A, and Form 1040 line 12e adds both.
  Itemized deductions with an income in the 37% bracket are `itemized_deductions_not_covered`: no text says how two schedules share
  the cut. The First-Year Choice of a year waits for the days of the next one, so for 2026 it is
  `first_year_choice_year_not_covered {year}`: not worked yet, whatever the days are.
- **Leaving** (`left_before_year_end`): somebody away over the New Year has not left when a day to come back is on record, also while
  the year still runs. `presence.stays_onward` follows the trips on record to the end of the next year, and `residence.last_day_here`
  is the one rule, for the calculator and for the residency page.

#### Cases worked by hand (`packages/core/tests/data/hand_cases/`)

- 81 cases by someone who had only the official sources. Ten more were worked from the official texts by the one who wrote or
  reviewed that part: four about a resident's treaty claim (`rt01` to `rt04`), six about box 14 of Form W-2 (`nw14` to `nw18`,
  `rc20`).
  `test_hand_cases.py` takes each one through a workspace and compares every line both ways, then puts the result through
  `checkup`, which must find nothing. `blank` as an expected amount: the calculator must not have the line at all.
- A key changes only where a source proves it wrong; `corrections` in the file says what, why and where it is printed.
  `calculator.refuses` marks a case that must refuse. Two of those have a hand-worked answer but are outside what is
  built: a year of departure, and Form 1042-S in a dual-status year.
- `hand_cases_2026/e*.yaml`: 36 returns of 2026, also with every checkbox. `test_hand_cases_2026.py` compares them the same way,
  and `test_compute_paystubs.py` the two Forms W-2 that were worked from a pay stub.
- `hand_cases_2026/r*.yaml`: 33 cases about the credits that are paid out (T.D. 10064). `test_hand_cases_2026_refunds.py` compares the 20
  that are a whole Form 1040 within reach, with every answer to `citizen_or_qualified_alien`, and shows that nine others refuse.
  `r15`, a Form 1040-NR, is in `test_compute_abroad_2026.py`.
- `hand_cases_foreign_interest/`: the rules about interest from banks abroad with their sources (`rules.yaml`) and 25 returns.
  `test_hand_cases_foreign_interest.py` compares every line, and each case without its interest.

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

- Codes are in `FORM_CODES`, `FORM_CONDITIONS`, `DOCUMENT_CODES`, `DOCUMENT_HINTS`, `REASON_CODES`, `NOT_COMPARED_CODES`,
  `FICA_CODES`, `FICA_CONDITIONS`, `FICA_NOT_CHECKED`, `FICA_ROUTE`, `FICA_REPAID`, `DEADLINE_CODES`, `TOTAL_CODES`, `TOTAL_NOTES`,
  `CONNECTION_CODES`, `UNABLE_CODES`, `AMENDMENT_CODES`, `CHOICE_CLOSED`, `CHECKUP_PROBLEMS`; each needs a text.
  `unable` is what could not be checked, with params; show it, it is never empty by silence.
- `history` is what only the person knows. `None` is "not answered" and is never read as zero or as "no".
- **A joint return with a nonresident.** It is open only with the choice of IRC 6013(g) or (h), which needs one spouse who is
  a citizen or resident at the end of the year and a signed statement. So when a filed joint Form 1040 has a spouse who
  was no resident all year, `history.joint_statement` is asked (`statement`), and until it is answered there is no expected
  form and no figure (`joint_statement_unknown`). With "yes" both have chosen, and a choice of an earlier year that is in force
  needs no statement: the return of two residents is worked and compared (`by_choice`). With "no" the condition is
  `joint_return_without_statement`: both are asked `joint_choice`, the new figures are those of the way they take, and the draft of
  the joint one names the statement in its explanation. `joint_choice_until` is the last day on which the couple can, in general,
  still make the choice on an amended joint return (26 CFR 1.6013-6(a)(4); Pub. 519 (2025) pp. 12-13; three years from the day
  the return counts as filed or two from a payment). It is not moved from a weekend: 26 CFR 301.7503-1(a) speaks of acts "within a
  prescribed period" and names a claim for refund, but not this choice, so the earlier day is the safe one. **After a separate return**
  a joint one is open for three years from the due date only, "without regard to any extension of time" (IRC 6013(b)(2)(A)), so
  that day is the last one if it is earlier. The claim for the refund of such a return has the same day, for every couple
  (6013(b)(3)(B)): `refund_claim_joint` stands in place of `refund_claim`, and no later payment adds to it. Empty while the
  day the return was sent is not known. No choice open: `joint_return_of_two_nonresidents` (and nothing is asked),
  `joint_choice_closed` (used, ended, or a death) or `joint_choice_not_settled` (it takes a First-Year Choice that this return
  did not or could not make), with `joint_reasons`. The draft of separate returns is `joint_return_not_open`, never the rule that
  keeps a valid joint return from being split after the due date. Where all documents are the taxpayer's, what is to be paid or
  comes back (`still_open`) is given for their own return; else it is `separate_beside_joint`. While the residency of
  one of them is not settled, `joint_choice_not_covered` and `section_6013_election_not_covered` remain.
- **The First-Year Choice** is behind the person here, so the question is whether the return that was sent made it, and it is
  named only for a filed Form 1040 of a nonresident year: `first_year_choice_not_recorded` (open, and nobody has said),
  `first_year_choice_too_early` (sent before `test_met_on`), `first_year_choice_not_open` (said to be made, and the days do not
  allow it), `first_year_choice_day_unknown` (made; it counts if the return was sent on `test_met_on` or later, and that day,
  or the day it was sent, is not known), `first_year_choice_not_made` (it was open, and the person says that the return did not
  make it: normally closed now). Beside a sent Form 1040-NR nothing is asked or said about it.
  Where the days are what keeps it closed, `form_check.choice_closed` has the reason, one of `CHOICE_CLOSED`: `days_in_a_row
  {days, needed}` (the longest stay of the year, 31 are needed), `days_to_year_end {days, needed, window}` (from the first day of
  such a stay to December 31, 75% of `window`; up to 5 days abroad are counted in) or `next_year_test_not_met`.
  The choice is made on a return sent by its due date with extensions (26 CFR 301.7701(b)-4(c)(3)(v)), so one on a later return
  is `first_year_choice_late {filed_on, due}` in `unable`: whether the IRS takes it is not for this page. While something is
  open that could still have given the return more time, it is `first_year_choice_may_be_late` with the same params.
- `head_of_household_nonresident`: that status is not for somebody who was a nonresident at any time of the year.
- `left_before_year_end` is the form code of a year that residency ends in (`problems`: `last_day`): no form is expected and
  nothing is compared line by line. `married_filed_single` is a condition of its own beside `other_filing_status`: "Single" by
  someone who was married on December 31. `education_credit_not_open`: a Form 1040 of a nonresident year took one, and
  `education_credit` is line 29 and line 3 of its Schedule 3 together.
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
  from a schedule nobody sent is `schedule_not_on_return {form}`, with what it is for (`about`, `documents`, `questions`). It
  gives way to the named causes below when they make up the whole amount; beside them, `about` names the rest.
- **Named causes.** Where the size of a difference shows what is behind it, the reason says that and carries every figure its
  sentence needs, in place of a general code:

  | Code | Params |
  |---|---|
  | `state_tax_limit`, `state_tax_limit_old` | `limit`; the second also `old`, the limit of the years before that the return used |
  | `state_tax_limit_reduced` | `limit` = `full` less `cut`; `cut` = `percent` of `over`, and `over` = `income` less `threshold`; never below `lowest`; `half`: a married person without a joint return, half of it |
  | `itemized_over_state_tax_limit` | `limit`; `itemized`: what the return itemizes with that limit; `expected`: the standard deduction, which is larger; `half`: the limit of a married person without a joint return |
  | `standard_deduction_larger`; `itemized_deduction_larger` | `itemized`; `standard`: what the return has, and `expected` |
  | `preferential_rates_not_used` | `expected`, `kinds` (`qualified_dividends`, `long_term_gain`) |
  | `senior_deduction_not_used` | `amount`, `each`, `people`, `questions` (the birth dates) |
  | `net_investment_income_tax_missing` | `amount`, `threshold` |
  | `child_credit_lower`, `child_credit_higher` | `on_return`, `expected` = `children` x `child_amount` + `others` x `other_amount` less `cut` (a high income), at most `limit` (the tax that is left; null when it does not decide), `used` (what the return seems to take for a child, or null), `persons` |
  | `additional_child_credit_differs` | `on_return`, `expected`, `children`, `used`, `persons` (line 28) |
  | `education_credit_not_open` | `amount`; a year with a nonresident part has none |
  | `treaty_amount_not_claimed` | `amount`, `answered`: the return has it, and the answer here does not claim it, or nobody has answered |
  | `treaty_amount_not_covered` | `amount`, `why` (`treaty_claim_not_covered` or `treaty_time_limit_over`) |
  | `treaty_exemption_not_on_return`; `treaty_amount_differs` | `amount`; `expected` |
  | `treaty_standard_deduction_not_claimed` | `answered`: the return has it (Article 21(2) with India), as with `treaty_amount_not_claimed` |
  | `treaty_standard_deduction_not_used` | `itemized` on the return, `expected` |
  | `treaty_rate_not_claimed` | `percent` (10 or 15, null when it cannot be told), `usual` 30, `kind` (`dividends`, `interest`, `royalties`, `capital_gains` or null), `answered` |
  | `treaty_rate_not_covered` | `percent`, `usual`, `kind`: the person claims it, and TaxFill does not work that rate |
  | `state_tax_on_exempt_wages` | `state_tax`, `expected`: the part on taxed pay; `wages` and `state_wages` when it is shared by them, else null. One reading of the instructions |
  | `not_state_tax` | `amount`, `documents`, `boxes`, `kinds` (`voluntary_plan`, `flat_local_tax`): deducted as state income tax, and none |
  | `wa_cares_deducted` | `amount`, `documents`, `boxes`. No official text says whether it counts: a reading too |
  | `new_york_insurance_deducted` | `amount`, `documents`, `boxes`. It depends on the insurer, whom the form does not name: open too |
  | `share_cost_as_printed` | `documents`, `printed`, `cost`, `pay`, `added` (loss of another sale in the cost): the line is what it comes to with the broker's cost of these sales |
  | `wash_sale_not_on_return` | `documents`, `amount`, `printed`: the line is what it comes to with no more of a wash sale than box 1g has |
  | `foreign_interest_left_out` | `amount`, `documents`: interest of banks abroad that is not on line 2b |
  | `same_number_in_dollars` | `amount`, `currency`, `documents`: the return has the number of these entries in their currency as dollars, or somebody typed dollars as that currency. Before the usual reason of the line, which stays. Also where the line is just that number and another paper is missing |
  | `half_of_joint_account` | `amount`, `documents`: a separate return has half of the interest of these accounts in both names, which can be right. Before the usual reason too |
  | `other_interest_left_out` | `amount`, `documents`: the same of U.S. forms, where banks abroad are entered too. Where several papers would fit, neither is there |
  | `share_pay_not_on_return` | `amount`, `documents`: pay that is on no Form W-2, missing on Schedule 1 line 8k |
  | `line_left_out` | `form`, `line`, `amount`, `documents`, `boxes`, `questions`, `about` |

  `seems: true` in the params of any of them: the line itself was not given, and a total that was is off by just this one
  amount and no other. The text must say "seems". When no single amount fits, the reason stays `lines_not_given`.
- A line the correct return leaves blank follows from its inputs like any other (`not_due`): a credit claimed on too low an
  income is a consequence. `not_in_facts` is only for a line the calculator never works on.
- Pay for work abroad on a joint return by choice: left off it is `foreign_pay_left_out {amount, questions}`; on it, the hint of the
  check of the wages is `foreign_pay_on_return {amount}`.
- **A schedule that is not entered** is `form_not_given {form}` only when the return can have had it: the line that takes its
  amount from there has one, or nobody looked at that line. A blank line says that there was none, as do the standard
  deduction on line 12e and, for Schedule B, no more than $1,500 on lines 2b and 3b and no account abroad. Then nothing is
  left to enter, and what the schedule would bring is a difference on that line. The reason `schedule_not_given` follows the
  same rule: an amount too small for a Schedule B is held against the documents (`documents_differ`).
- `arithmetic` is the filed return against its own printed calculations; it needs no facts. A line that was not given is
  never taken as zero: the relation is skipped, or the difference gets `lines_not_given`.
- Document checks allow 50 cents for each amount added. Hints are possibilities, all that fit. A nonresident's Forms
  1099-INT, the interest and dividends of a dual-status year, a spouse's documents on a separate return and kinds
  without a rule here are not compared and are listed in `unable` (`document_kind_not_compared`, with `waits: true` for a kind that
  has a rule while the return is not worked out yet). A Form 1098-T is not listed in a year with a nonresident
  part, where it has no use. A line that documents were entered for and nobody typed is `document_line_not_read {check, lines}`,
  with `lines` as `{form, line}`. `scholarship_above_tuition {document_id, amount}`: box 5 of a Form 1098-T is so much more than
  box 1, and the return shows no scholarship as income. What paid for living costs is income (Pub. 970 (2025) p. 5).
- `CheckupFacts.first_year_choice` is the recorded choice as far as the return that was sent leaves it open, set also while an
  open question leaves `facts` empty. With "make" a nonresident year is compared as a dual-status one. When `choice_sent` is
  `closed`, `too_early` or `not_open` it is a nonresident year, whatever was answered.
  `arithmetic_checked` counts the printed calculations whose every line was given.
- Line by line only on the same main form. With the other form there are the form check and the totals. In a split year the
  lines of Form 1040 are compared. The Form 1040-NR beside it is a statement: it is not compared and not asked for
  (`statement_not_compared`), and it keeps no checkup open.
- FICA: the person's own F, J, M or Q time as a nonresident, within the time worked for that employer. `code` says why there is
  nothing to look at: `work_visa {statuses}` (these taxes are due on such work all year), `no_such_visa`, `no_form_w2`,
  `residency_not_settled`. Whom it does not concern is said before the residency is settled.
  `exempt` and `due` are the two parts of the time worked. Boxes 4 and 6 that are empty or 0: in exempt time
  `nothing_withheld`, which is how the Form W-2 of somebody who owes none looks, with `because` when some of the time was not
  exempt; with no exempt time at all `nothing_withheld_while_due {because}`, a question for the employer. Somebody in student
  status all that time may work for the own school, whose pay is exempt for a resident too (IRC 3121(b)(10)): then it is
  `nothing_withheld_student {because}`, or `nothing_withheld_at_school {because}` when a Form 1098-T is from the same payer, and
  nobody is to be asked. `because` is
  `resident_not_exempt`, `family_not_exempt` (F-2, J-2, M-2, Q-3) or `status_not_exempt`, and a finding of these names when tax
  was withheld, as it should be. Only part of the time exempt: `split_needed {periods}` with `at_most`, until `fica_parts`
  gives the pay statements' figures; when these are 0, `nothing_withheld_while_exempt {because}`, and nothing is to be asked
  of that employer. Additional Medicare Tax is left out (Form 8959, not Form 843).
- Three amounts, of each finding and of all together: `withheld` in the exempt time, `repaid` by the employer so far, and
  `amount`, what is still open. More repaid than withheld is the condition `repaid_more_than_withheld`: one of the entries is
  to be looked at again. The totals are empty while a finding is open. The route and the claim date are there while an
  amount is left; once the employer has paid all of it back, the route is `keep_the_letter`.
- Deadlines state the rule, not advice, and only what concerns this person. A return sent in time has `filed_on_time
  {filed_on}` (its date is the last day that was open) in place of `return_due` and `extended_due`; `extended_due` is there
  only with an extension, `interest_from` only while tax is still to be paid, and the days of a refund claim only while
  something can be claimed. `refund_claim_prepaid` is the earlier day after which a claim no longer reaches withholding and
  estimated tax, for a return that was sent late. The exceptions (disability, bad debts, foreign tax, a disaster at the end of
  the three years) are not worked out: the page says so beside the day of the claim, and they are no gap of the checkup.
  What counts is the day a return was sent: one dated up to five days after its last day, also after the one that it had with
  Form 4868, is `filed_just_after_due`, because the date can be the one it was accepted on. A payment before the year was over
  or after today is left out and named (`payment_date_impossible`).
- **The day follows the person, not the form that was sent.** June 15, and December 15 with Form 4868, only for a nonresident
  without wages under withholding (IRC 6072(c); lines 1a and 25a of the form that was sent); April 15 and October 15 for
  everybody else. Two more months for a citizen or tax resident who lived and worked abroad (26 CFR 1.6081-5(a)(5)), on a joint
  return also when that is true for one of the two. For somebody it is not for, the answer is named: `abroad_not_counted`.
  Tax withheld on a Form 1099 (line 25b) counts as paid on April 15 for a nonresident due in June as well (IRC 6513(b)(1)), so it
  has an earlier day, `refund_claim_1099`. Interest runs from the 15th itself, also where that was a weekend; neither Form 4868
  nor the months abroad move it.
- **What is open is read each way.** `date` is the day by what is known, which is the earliest: the one to act by. `later` names
  what would make it a later day, and until when (`LATER_CODES`): `nonresident` (residency is open), `wages` (lines 1a and 25a are
  not known), `extension`, `abroad` and `disaster` (not answered), `abroad_residency` (lived abroad, and residency is open),
  `abroad_letter` and `form_2350` (what the IRS can have given a citizen or resident abroad beyond these: two more months by letter
  after Form 4868, and Form 2350, whose approval names the day; Pub. 54, ch. 1; only behind a return sent later than the other
  extensions reach), and what no official text settles: `other_form` (a nonresident without wages sent Form 1040), `abroad_left`
  (a resident by days alone, who may have been none any more in April), `disaster_payment` (whether a notice is about the tax as well) and `weekend` (whether the
  end of the look-back moves to the next working day). `together`: more than one of them, where that is later still. `passed` means
  over in every reading, `unsure` over by `date` and not in every one. **Late, too late or lost is said only with `passed`.**
  `extension_unknown`, `abroad_unknown` and `disaster_unknown` in `unable` are there only for a return that was sent after its last
  day by what is known, and not where there is nothing to claim; `disaster_unknown` also while tax is unpaid, for the interest.
  A return sent in time raises no question about a disaster: `interest_from` then has `params.disaster` "unknown", and the page says
  beside it that the interest can start later. After an answer that sentence is gone.
- **More time after a disaster** (`disaster`, `disaster_until`): no list of the places is kept here, the page links to that of the
  IRS, and a notice moves a day by a year at most (IRC 7508A(a)). Until it is answered, `later` has it with `until` null. The day of
  the notice counts as an extension for sending the return, and for the look-back of a claim (IRC 7508A(f), Public Law 119-64, for
  claims made after December 26, 2025). For a return due on April 15 it moves the interest too; after Form 4868 the notice can be
  about the return alone (26 CFR 301.7508A-1(f), example 6), and that stays open.
- **Lines 36 and 38** are nobody's to compare: how much stays with the IRS for the next year is the person's choice
  (`persons_choice`), and the penalty for estimated tax is the IRS's or the person's own figure (`penalty_not_figured`). Both
  are carried into the new figures as filed, lines 35a and 37 follow from them, and they stand in `not_compared`, never
  among the differences or their causes.
- Totals are federal income tax only, without interest or a later penalty. `still_open` is empty until payments, refund
  and later changes are known. A difference has a direction code whoever it favours, and no "too small" limit.
- `still_open` = the recomputed outcome + `paid` - `interest` - `refund_received` - `refund_offset`; below zero, tax is still
  unpaid. It alone says what is to be paid now. `direction` is that of the difference, so both can be there: a correction in
  the person's favour (`claim`, or null while it only lowers tax that was never paid) and tax still to pay.
- **Interest in a payment.** Form 1040-X leaves interest and penalties out of what was paid (Instructions, p. 9), so only the
  tax in a payment is counted. Payments go to the tax first, then to penalties, then to interest (Rev. Proc. 2002-26, sec.
  3.02). For a payment with the return, the penalty of line 38 is taken off without asking; for a later one the person is
  asked (`interest`). While that is open and money seems to be due back, `still_open` is empty, and
  `payment_may_hold_interest {amount}` says how much more was paid than the tax. While nothing seems to be due back the
  figure stays, and `interest_not_answered {amount}` says that more is open if part of these payments was interest.
  Payments that come to just what was due hold none. **The question has to say that the penalty of line 38 counts** when the
  later payment covered it. Some leave it out because the return shows it already; that is recognised when the payments or
  the paper about a change bear it out. Where nothing does, it is taken as counted, and for whoever left it out, what is
  owed is then shown too low, by that penalty at most.
- **A treaty that the return uses and the new figures leave out** (exempt pay, the standard deduction of a student from India,
  the lower rates of Schedule NEC): while nobody has decided about it, because the person has not answered or said "I don't
  know", or because TaxFill does not work that claim, the difference can be this benefit alone. It is then no debt:
  the note `treaty_claim_left_out` stands beside the difference, `still_open` and `direction` are empty, no date for interest is
  given, and there is no draft (`treaty_claim_left_out` in `missing`), which would give the claim up. With "I do not claim it",
  or when the time that the treaty gives is over, the figures count as they are.
- **Both ways while a treaty claim is open.** `Checkup.with_treaty` is the same checkup with a claim as the answer to every open
  treaty question ("I don't know" is open too): `questions`, `recomputed`, `difference`, `code`, `still_open`, and `fits`, true when
  then no line of the return differs. Null when nothing is open, or while the claim takes answers nobody has given.
  `claims_on(filed)` names the treaty questions whose claim the return itself uses.
- **`only_a_reading`** (a note, and in `missing` of a draft): all of the difference comes from `state_tax_on_exempt_wages`,
  `wa_cares_deducted` or `new_york_insurance_deducted`. Neither a source nor the entered papers settle these, so it is told as
  open, never as an amount that is owed.
- **Figures of other people than the return** are a comparison. Those of one of a couple beside their joint return have the note
  `separate_beside_joint`; those of a couple beside the return of one of them, when the other sent a return too
  (`history.spouse_filed`), `spouse_return_left_out`, or `spouse_return_unknown` in `unable` while nobody has said. What was
  paid and refunded then says nothing about them: `still_open`, `connection` and `direction` are empty, no date for interest
  is given, and there is no draft. There is a `difference` only where it can be relied on: beside a joint return whose lines 9
  and 33 are the person's alone, or when the totals after a change are the new ones. When the spouse sent no return, the
  figures of the couple count as they are. On the lines, what the spouse's papers bring is `filing_status_differs`.
- **After a change** by the IRS or an own Form 1040-X, the return is what its total tax and total payments say, and only
  they are counted with, here and in the draft: "nothing differs" is said of them alone. What that paper calls due or
  refunded settles what went back and forth before: line 20 of Form 1040-X, like the bill of a CP2000, can have the first
  refund, earlier payments and interest in it. `overpaid` and `owed` are therefore compared and explained
  (`bill_includes_refund {refund}`, `bill_includes_payments {paid}`, `bill_includes_interest {amount}`), never added;
  `bill_not_explained` only when neither the refund, with or without the one the change brought, nor the payments nor
  interest explain it. A refund that fits the first return or the changed one explains itself; any other needs a reason.
  One that has not come yet is `refund_not_arrived {amount}`. When the changed totals are the recomputed ones,
  `already_changed_by_irs` or `already_amended` says so, and the draft ends with `already_changed`.
- **A bill of the IRS that is not owed.** What a letter asks for and nobody has paid is no money that moves, but it stays until
  the letter is answered: `irs_bill_not_owed {bill, amount}`, the last of `connection`, beside another one if money moves too.
- **The IRS sent too much** (`irs_sent_too_much {amount}`, with the usual words about what goes back): more came than the return
  asked for. Up to $50,000 it charges no interest on that before it asks for the money (IRC 6404(e)(2)), so there is no
  `interest_from` when that is all that is owed.
- **The payment made with an extension** is on line 16 of Form 1040-X, not on lines 12 to 15, so it is easily missing from
  the typed total payments. When only the total with that payment is a known one (the first return's or the recomputed
  one), it is added and said (`extension_payment_added {amount}`), unless the outcome on the paper fits the typed total
  better. When only the typed total is a known one, nothing is added. When both are, or neither is, it is added only if
  that outcome is explained with it, to the dollar, and not without it.
  **It counts once**, also where it was entered once more among the payments, or where the return has it on Schedule 3 and the
  person names it as a payment too: `extension_payment_counted_once {amount}`. A payment that only the answers know
  (`extension_paid`) and the return does not have is a difference on the line; the draft then waits for the person's account at the
  IRS (`extension_payment_differs {on_return, expected}`).
- `connection` puts the amounts into sentences, in order: what was refunded (`received`, `used_for_debt`, `on_its_way
  {amount}`) and `paid {amount}`, then what the new figures make of it: `refund_less` or `refund_more {refund, amount}`,
  `owed_less` or `owed_more {owed, amount}` (`amount` is what goes back, comes back or is still to be paid), or
  `nothing_moves`. When nothing was paid or refunded yet: `new_refund {refund}`, `lowers_what_is_owed` or
  `raises_what_is_owed {before, after}`. It is empty without a difference, and while `still_open` is.
- What the time limit leaves of a difference in the person's favour (IRC 6511(b)(2)) is a note: `claim_time_passed`, or
  `claim_limited {limit}`, both by the latest of the readings. Where an earlier one leaves less, `claim_may_be_late` stands there,
  alone or beside `claim_limited`: the claim is not called over, and its draft stays on offer.
- `amendment_draft` returns the calc op's result or every missing fact. It does not cover a return that no scope works
  (`return_not_covered`; `not_recomputed` is for figures that an answer can still bring), a dual-status year (by the days or by
  the First-Year Choice, here and in the document checks alike), a second change of a Form 1040-NR, a joint return turned into
  separate ones, or a change to a joint return when the spouse sent a return too (`spouse_return_left_out`).
  - Where `interest_abroad_in_doubt` of the view is true (line 2b is another than the new one, interest from abroad is entered, and U.S. forms
    alone do not explain the difference; or Form 1040-NR was sent in place of Form 1040) it asks whether earlier years lack such interest too, or the IRS wrote about it
    (`history.abroad_before`: "no", "yes", "not_sure"): `abroad_before_unknown` while open, and any other answer than "no" is
    `abroad_before_not_covered {said}`, because which procedure fits is not for a program to say.
    Where Form 8938 was due with the return as well, it asks whether that form was there (`history.form_8938_sent`: "yes", "no", "not_sure"): `form_8938_unknown`
    while open, and any other answer than "yes" stops the draft with `form_8938_left_out {said}`.
  - The IRS "accepts any posted exchange rate that is used consistently". Where line 2b fits a rate that was posted in the year (`filed_interest.py`, with 1% for what a
    bank adds), `other_rate` of the view is "used": the new figures keep the interest of the return, the note `other_rate_used {on_return, expected}` stands in `totals.notes`,
    and there is no difference and no doubt for that. Where Schedule B was typed, its rows decide: rows at the yearly
    average leave no other rate, and only the rows of banks abroad show one. Where every row has its papers, those without one are what was left out,
    also beside a row at another rate; a row that could hold such a paper too is nobody's for certain. It is "asked" where the rows leave it open, and without them where a U.S. form is entered (a wrong
    amount of it looks the same) or a missing paper would explain the line to the dollar: then `interest_in_full_unknown`, alone, until `history.interest_in_full` (true or false) is there. False always counts more than a rate.
    While it is "asked", no paper is named as left out. The answer can bring the question about earlier years, so the page loads the view again after saving it.
  - Schedule B lists payers in any order and in as many rows as one likes, so its rows are compared by amount, also several that add up to one. A bank abroad with a row is
    in no doubt. Where several are left on both sides, or the
    rows that differ do not make up the whole difference, line 2 or 6 has it.
  - For a citizen, or someone with a green card all year, Form 1040 is settled without a result of the residency tool. Of a
    citizen Part II says "U.S. citizen or resident", where the op would say "resident alien".
  - Column A is the return as it stands now, so after a change the lines "as adjusted" (`irs_adjusted.columns`) are asked
    for. Line 18 of Form 1040-X, the first overpayment, is worked out from the first return and never asked. Line 16 takes
    tax only (Instructions for Form 1040-X, p. 9), so a payment whose interest nobody named is `payment_interest_unknown`.
  - It asks for no line of the filed return that the printed sums prove (`_worked_out`), and for the parts of a sum, not for
    the sum. `blank_fits`: the return adds up when every `line_not_given` is blank, so the page may ask that in one question.
  - `explanation` is for Part II: why the return changes, in up to four sentences, and beside them every one about shares from an employer and interest that was left out: the filing status, a paper that was left
    out, then causes the line alone would not show (`_WHY`: a tax or deduction left off, a limit, lower rates, a treaty), and
    otherwise the line with both amounts. After a switch of form, where no line is compared, it names the treaty that the new
    return claims. Then the op's lines. After an earlier change it only says that column A is the
    return as changed. `further` is false when no refund was paid before: then a refund is not a "further" one.

## P3 web: the 2025 checkup

For a return of kind `checkup` (year 2025). Five parts, each with its own state on the overview: Tax residency and Documents
(P2), The return you filed, A few more questions, Results. The person may open Results at any time; it shows
what can be told so far and names what is missing.

Pages: `#/returns/<id>/filed` (choose: type the key lines, or import a PDF), `/filed/lines` (type, check and correct),
`/filed/history` (what happened afterwards), `/questions`, `/checkup` (results), `/checkup/<form>.<line>` (one difference
open), `/checkup/amend`. For another return, or a year whose `checkup` is false, they say that this is not part of it and
lead back.

Two addresses are for a page that needs one thing from another (`lib/router.tsx`):

- `/filed/lines?lines=<form>.<line>,…` (`linesPath(id, lines)`) shows these lines alone, each marked "Needed", with how many
  are still open and a button for the whole return. A form without a line (`sched_8812`) is that whole schedule. A line of the
  other main form is left out. `saveBlank(id, lines)`
  (`lib/filed.ts`) saves lines as blank without going there; one that has an amount keeps it.
- `?back=<page>` (`withBack(to, back)`), on the pages of Tax residency, Documents, the filed return, the questions and the
  paper's own questions: the link at the top, and the way on after a save, lead back to that page and say so. `Back` in
  `lib/router.tsx` has the pages. One of P4 carries its goal, `forms.amend` or `export.compare`; `forms` leads to the place
  that was open there.

- The overview names one next step, the first of: an unfinished answer, Tax residency, an unsaved document, the first
  document, unsaved lines, entering the return, lines to confirm, an unsaved history, the history, open questions or what
  another page settles, Results.
- The pages lead on by themselves too: Tax residency to Documents, Documents (once there is one) to the filed return, its lines
  to the history, the history to the questions, or to Results when the new figures are there already, the questions to
  Results.
- Typing is the main route. All money fields are one column: Tab goes field by field, Enter to the next amount, Shift
  and Enter back, and Enter in the last one to Save. A form begins with its most important lines; the others and the
  schedules open with a button.
- Lines, history and documents have one bar with their Save button (`SaveBar`), in view however long the form is. Once
  saved, the answer and the way on stand there in place of the button, announced and with the focus on the way on. The
  button comes back with the next change. A new document has its own address by then, and a deleted one has left its page,
  before the list is read again: nobody who has gone on is called back.
- An empty field is a line nobody looked at, and it is not sent. "Blank" is ticked, for one line or with a button for all
  shown ones that are still empty. That button takes itself away, and the sentence in its place gets the focus.
- While lines 34 and 37 are both empty in a saved return, the bar leads to them first and says why; the way on stays beside it.
- An amount on line 12 of Form 1040-NR brings the lines of its Schedule A right under it, because that line is their total.
  The page says that only students and trainees from India have a standard deduction there instead.
- What a PDF brought is a draft. Amounts out of form fields need one look and Save. Each one with `confirm` waits for "same
  as on my copy" or a correction, a line that could not be read is an empty field that says so, and lines read as blank
  are confirmed together under a list of their numbers. What is left is counted in ticks to make, here and on the overview:
  one for each entry and the filing status, one for all blank lines of a form (`ticksOf`). While there is none yet, the main
  button leads to the first. A PDF with schedules only is added to the draft, and a return joins schedules that came first
  (`withPreview`): what it does not contradict stays with its tick, and the notices of both are shown. It asks before it
  replaces an amount with another one, naming the forms, and before a main form replaces another.
- The page checks the 20 MB before it sends a file. Official blanks are downloaded only after the person agrees.
- The page reads the file before it sends it and keeps the bytes in memory for a second reading after a download. A file that
  the browser cannot open has its own message, which asks to choose it again. Reading and downloading can be cancelled, and
  leaving the page cancels both.
- The second main form of a split year cannot be added: TaxFill does not compare the statement, and it says so.
- The history asks for the share of a W-2's Social Security and Medicare tax only where the results need it, and names the
  dates of that share: a person reads it off pay stubs.
- It asks about more time only behind a return that was sent after its last day (`due`, or `due_extended` with Form 4868): whether
  the person lived and worked abroad, unless `due_abroad` is null, and whether the IRS gave the place more time because of a
  disaster, with the day of the notice and a link to the IRS list. A yes to living abroad makes `due_abroad` the last day for the
  second question where `due_abroad_sure` says that it settles the day. An answer that is there stays in sight, and one about living
  abroad that does not count says so.
- It asks "Did your joint return have the signed statement?" (`joint_statement`) when `form_check.statement` says that the
  return needed one, in neutral words and with nothing picked.
- After a change it asks for total tax and total payments first, and says that the amount to pay on that paper usually has
  the first refund in it. Each field says where its figure stands: in the letter, on the Form 1040-X that was sent (total
  payments: lines 12 to 15, column C, and what line 16 has from the request for more time), or both, as was answered. It
  asks why a refund differs only when it fits neither the first return nor the changed one.
- For a payment after filing it asks how much of it was interest and penalties. Not answered is not 0, and more than the
  payment is marked at once. For one with the return it asks only where some can be: paid after April 15, or more than line 37.
- It does not ask about a refund when line 37 of the return has an amount and nothing was changed since: a sentence says so,
  and a button brings the question back. On a joint return it does not ask whether the spouse sent one too.
- The day of filing is the day the return was sent; the page says where the software shows it. Date fields have a first and
  a last day, and a payment outside them is marked in its field.
- Lines and history each have their own Save. A 409 caused by the other half is sent again with the new revision; one in
  the same half shows what the other version says and lets the person choose. What is typed while a save is on its way stays
  in the form and is not saved yet.
- Unsaved lines and history are in this tab's memory only, like a document. Closing the tab with any of them asks first.
- The questions page says about how many there will be (`aboutHowMany`), loads what the questions name before it draws
  them, and scrolls to the one a link leads to (`/questions/<person>.<question>`) when it is there.
- An answer to a question is saved at once, an amount after a pause, a list or several amounts with its button or with
  "Next". "Next" stops only for what cannot be read, was refused or changed elsewhere, and for a question that its own
  save has brought. A question that was open when the page opened keeps its place after it is answered; new ones appear
  below and are announced, below the opened list of earlier answers too; those answered before are folded.
- How many are open is counted without the optional ones, which are marked and counted apart. The size of the page is told
  only while something is open.
- "Did any of these happen": "None of these" first, then what many people have, then the rest in folded groups under "Less
  common", each with a count of what is ticked inside. `lib/item-groups.ts` has the groups; a test compares them with the
  calculator's items. An item without a group stands among the common ones.
- The filing status on the filed return is named at its option, and not picked. An optional question does not count as open.
- A treaty question whose claim the filed return uses comes with `note` "used_on_return" and counts as open until it is
  answered: the difference may be this claim alone.
- `first_year_choice` has two wordings: a choice between `make` and `do_not_make` for a return still to be made, and, when
  its `control` is `yes_no`, whether the return that was sent made it (`q.first_year_choice.<part>.sent`).
- **Amending** has all parts of a checkup, because the draft comes out of the comparison (P4). Where the year has a checkup
  already, the dialog says that it holds the return that was sent, and leads there.
- After a Form 1040-NR was sent, the page of Tax residency does not offer the First-Year Choice; it says that it is normally closed.
- Somebody here to study, or as an exchange visitor, finds Form 1042-S on the list of papers. Its box 13b, the
  country code, is not asked: no figure needs it.
- `treaty_exemption` says in plain words when the treaty of that country usually applies (`treaty_when.<country>.<who>`,
  from Pub. 901): students and trainees, pay, and teachers for someone on J-1 or Q-1.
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
  questionnaire, every document and the filed return, so a change of any of them in another window answers 409. An answer given here also
  changes the revision of `/interview`.
- Nothing computed is stored. SQLite gets no amount, name or line.

### Routes

| Route | Result |
|---|---|
| `GET /api/returns/{id}/filed` | `{"revision", "filed": Filed or null, "history": History, "key_lines": {"1040": [...], "1040-NR": [...], "sched_1": [...], ...}, "count_lines": {"sched_8812": ["4", ...], ...}, "adjusted_lines": [...], "filing_statuses": {"1040": [...], ...}, "due", "due_abroad", "due_abroad_sure", "due_extended"}`; a row is `{form, line, label, first}`, and `first` are the lines every return has and those where this person's facts make an amount likely (`likely_lines`); `count_lines` hold a number and no money; `adjusted_lines` are `ADJUSTED_LINES`; the statuses are those the form has a box for; `due`, `due_abroad` and `due_extended` are the last day to send the return as far as it is certain for this person: without more time, for somebody who lived abroad (null: not for a nonresident), and with Form 4868; `due_abroad_sure` is false where the day abroad is only possible, for a resident by days alone or with an open residency |
| `POST /api/returns/{id}/filed/import` (multipart, one part named `file`, 20 MB) | `Preview`; saves nothing |
| `PUT /api/returns/{id}/filed` `{form, filing_status?, lines, boxes?, copies?, confirmed?, revision}` | as GET; replaces all lines, keeps the history |
| `DELETE /api/returns/{id}/filed` | 204 |
| `PUT /api/returns/{id}/filed/history` `{history, revision}` | as GET |
| `POST /api/blanks` `{forms}` | 204; downloads official IRS blanks for `blank_needed`, only after the person agrees. It waits at most 10 seconds for an answer of the IRS, tries a few times, and stops at the first form that no connection could be made for. 503 `blank_unavailable` names the `forms` still missing |
| `GET /api/returns/{id}/return-questions` | `{"revision", "questions": [ReturnQuestion], "elsewhere": [...], "problems": [...]}` |
| `PUT /api/returns/{id}/return-answers` `{question, person, state, value?, revision}` | as GET |
| `GET /api/returns/{id}/joint-choice` | `JointChoiceView`, for every kind; saves nothing |
| `GET /api/returns/{id}/checkup` | `CheckupView` |
| `POST /api/returns/{id}/checkup/amendment` | `AmendmentView`; computed on request, saved nowhere |

All but the questions answer 422 `kind_not_available` for a new return. All answer 409 `folder_is_link` when a file they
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
- `History`: `{filed_on, extended, abroad, disaster, disaster_until, payments: [{kind: "with_return" | "after_filing", amount,
  paid_on, interest}], refund_received, refund_difference: "treasury_offset" | "not_yet_issued", irs_changed, irs_adjusted:
  {total_tax, total_payments, overpaid, owed, columns}, amended_before, spouse_filed, joint_statement, abroad_before: "no" | "yes" | "not_sure", interest_in_full, form_8938_sent: "yes" | "no" | "not_sure", fica_parts: {document id:
  {social_security, medicare}}, fica_repaid: {document id: amount}}`. Money is a string; null is "not answered", an empty `payments` is "none". It can be
  saved before the lines. `interest` is the part of a payment that was interest and penalties, never more than its amount;
  the page asks for it of one after filing, and of one with a late return. `columns` counts only with all of `ADJUSTED_LINES` (column A of Form
  1040-X, lines 1 to 15).
  A payment is dated from January 1 after the tax year to today; another date is 422 `invalid_request` with the field
  `body.history.payments.N.paid_on`. `disaster_until`, the day that a notice of the IRS gave, counts only with `disaster` true and
  lies between April 16 after the tax year and December 31 of the year after that; another day is refused in the same way.
  Amounts about a document that was deleted are dropped with it.
- `ReturnQuestion`: `{id, person, control: "yes_no" | "money" | "number" | "choice" | "items" | "amounts" | "date" | "words" | "country", options, state: "open" |
  "unknown" | "answered", value, needed, optional, documents, year?, treaty?: {country, citations}, problem?:
  "facts_contradict" | "answer_not_readable", note?: "joint_return_needs_choice" | "joint_return_not_open" | "joint_return_too_late" |
  "joint_return_safe_day_over" | "head_of_household_not_open" | "used_on_return" | "for_the_comparison", variant?: "until_death" | "joint" | "own_child" | "other_child" |
  "elsewhere" | "relative" | "own_child_unlisted" | "other_child_unlisted" | "not_a_parent" | "joint_choice" |
  "only_taxpayer" | "only_spouse" | "with_form_w7" | "with_amount",
  amount?, first?, last?}`. `variant` is another wording (`until_death`: `resident_all_year` and `blind` of a spouse who died in the year; `joint`: what a
  joint return counts for both; `joint_choice`: `first_year_choice` of a couple that has chosen the joint return; `only_…`: of whom alone the accounts abroad count for the FBAR; `with_form_w7`: the number of a spouse can be applied for with the joint return; the next four: the rule that says who can list a dependent, for `can_be_claimed`;
  then two of a child whom nobody can list, for `can_be_claimed` and `who_comes_first`; `not_a_parent`: a stepchild on the return of the stepparent alone, for `released_to_other_parent` and `who_comes_first`;
  `own_child` also with `lived_all_year` of a surviving spouse's child; `with_amount`: `taxed_as_pay` with the pay to look for),
  `amount` what the question compares with (`income_under_limit`) or that pay, `first` and `last` the days it asks about. `person` is sent
  back as it is: a person, `dependent_N`, a document id, or
  two ids joined by "+". Needed ones first, in the calculator's order; what was answered stays, to be changed.
- `optional`: the return is worked without an answer, and a note of the calculator says what that leaves out. Such a question
  is not `needed`.
- `used_on_return`: the filed return uses this treaty claim, so the question is there without the calculator asking for it, with
  `needed` and `optional` false. With the standard deduction by the treaty with India, `blind` and `claimed_as_dependent` come too.
- Two questions are more than `question_open`: `filing_status` (a married person, or a stored one that no longer fits)
  with the statuses the facts leave, and `first_year_choice` with `optional: true` where the residency rules make it
  available. In a checkup that one is a `yes_no` about the return that was sent (`value` true or false; stored as "make" or
  "do_not_make"), and it is not there when Form 1040-NR was sent. `return_questions` and `save_return_answer` take
  `sent=False` for a return still to be made, where it stays a choice. Neither has a value before the person gives one. `filing_status` has a `note` about a joint return when a spouse
  was no resident all year: it needs the choice of both, or, for two nonresidents, it is not open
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
  "I don't know" is an answer. `dependent_N` answers stay with the person when the list of dependents changes: they move with the
  place, stay when a name or a date is put right, and go with somebody who is taken off the list or replaced.
- Elections and treaty claims are asked in neutral words with both outcomes explained; nothing is preselected.

### CheckupView

The engine's `Checkup` as codes and decimal strings, plus the kind and payer of each document. No engine English reaches the
page except citation titles, printed line labels and calculations (`relation`, as "9 == 1z + 2b"), and the draft
explanation of an amendment.

- Beside the engine's parts: `summary` `{income_tax: differences_found | already_changed | balance_unpaid | none_found |
  not_finished, fica: found | possible | none_found | not_checked}`, `next` (below), `checked` (what was looked at: `form`,
  `documents` with `checks`, `arithmetic` and `lines` with `count`, `fica`), `filed`, `to_confirm`, `unread`, `documents`,
  `count_lines` as in GET `/filed`, `interest_abroad_in_doubt` (the draft and the history ask about earlier years), `other_rate` (null, "used" or "asked"), and `root` on each line difference (root causes come first). `none_found` needs every
  part: each line worked again, none waiting or unread, no form, copy or document left out, and the same total.
  `already_changed`: the lines as first sent differ, and the totals after the change of the IRS or an own amendment are the
  recomputed ones. `balance_unpaid`: either of these two, and tax is still unpaid, which is then the headline.
  `not_finished` too while a treaty claim that the return uses is open and, as far as is known, the only thing that differs. The
  constants are in `checkup_view.py`.
- `with_treaty` `{questions, recomputed, difference, code, still_open}` or null: the amounts if the person claims the treaty,
  where they are others than without it. `form_check.choice_closed` is `{code, params}` or null.
- `form_check` has `statement`, `test_met_on`, `joint_choice_until`, `joint_reasons`, `by_choice` and `education_credit` for the sentences of its
  conditions. `fica` has `code` and `params` when there was nothing to look at, and `withheld`, `repaid` and `amount`; each
  finding has these three too, and `due` beside `exempt`.
- `totals`: `as_filed`, `irs_adjusted` and `recomputed` `{total_tax, total_payments, overpaid, applied, owed, penalty, outcome:
  {kind, amount}}` or null, then `paid`, `interest`, `refund_received`, `refund_offset`, `difference`, `still_open`, `code`,
  `direction`, `connection` and `notes` (both `[{code, params}]`), `assumed_blank`, `federal_only`, `citations`. What is
  open now is `still_open` alone, whichever way, and it stands on the first card whenever it is not zero. Empty is not
  zero: then a note, or `unable`, says what is missing. The page shows the notes on the first card or beside the money,
  never folded: a refund that has not come, what a bill includes, interest nobody named, a claim that is over or limited, a
  treaty claim that is left out, that the figures are of other people than the return, that the IRS sent too much, that a payment
  counts once, and that a difference is one reading alone.
- `deadlines` `[{code, date, passed, unsure, later: [{why, until}], params, amount_limit, citations}]`. Each says
  `deadline.<code>.passed`, `.unsure` or `.ahead`, and below it what would make it a later day. `filed_on_time`, `fica_claim` and
  `refund_claim_payment` and `refund_claim_joint` hang on nothing that can be open, so they are never `unsure`.
- `not_compared` `[{form, line, code}]`: lines 36 and 38, when the filed return has them. One quiet sentence beside what
  could not be checked; it is not counted there and does not stand in the way of `none_found`.
- `next` `[{code, params}]` (`NEXT_CODES`): one to four things the person can do now, in this order. While an answer, a day or a
  line is open that could still change the figures, `read_draft` and `pay_balance` are not among them. A schedule that is
  not entered changes no figure and does not hold them back. While the open treaty claim alone makes the difference, only what
  is due with the claim too is asked for.

  | Code | When |
  |---|---|
  | `enter_return` | nothing of the filed return is there |
  | `answer_irs {bill, amount}` | a letter of the IRS asks for `bill`, and `amount` of it is not owed by the new figures: the letter names the day to answer by |
  | `answer_questions` | an open answer keeps the figures away or could change them, such as whether the return made the First-Year Choice |
  | `settle_treaty` | whether to claim a treaty is open, or "I don't know", and it would change something. The button leads to that question |
  | `check_residency` | another main form is expected: the visas and the days alone decide it, so they are looked at first |
  | `enter_trips {year}` | the return made the First-Year Choice, and of the next year only a number of days is known, not the day the test was met: the questionnaire, days in the United States of that `year` |
  | `confirm_lines` | lines to confirm or unread (`to_confirm`, `unread`), totals or a filing status that are missing (`unable`), or a schedule that is not entered (`form_not_given` in `unable`, `schedule_not_given` among the reasons) |
  | `add_history` | what is open, or the draft, depends on what happened after filing; also the interest in a payment, whether there was more time for a return sent after its last day, whether the spouse sent a return too, and the shares of a W-2 (`fica_parts`) |
  | `check_scholarship {amount}` | a scholarship was above the tuition and the return shows no taxable part (Schedule 1, line 8r) |
  | `check_extension_payment {on_return, expected}` | the return and the answers name different payments with Form 4868 |
  | `check_payments {amount}` | nothing differs, and so much more was paid than the return asks for. After a change of the return only what was paid too much once it was sent (`kind` `after_filing`) |
  | `check_repayment` | an employer paid back more Social Security and Medicare tax than was withheld, by the entries |
  | `check_entries` | something differs, or an entry does not fit the others (`bill_not_explained`, a box missing on a W-2). Alone when nothing else can be done and not all was compared |
  | `read_draft` | something differs, a claim is not too late, and a draft is there or needs only lines its own page asks for. Not where the return as it was sent has the new figures and only the change of the IRS has not (then `add_history` does not ask for the draft either), unless there is money to claim |
  | `pay_balance {amount}` | tax is unpaid |
  | `wait_for_refund {amount}` | a refund has not come yet, or a change of the IRS or the person gives so much back |
  | `ask_employer` | Social Security or Medicare tax was withheld in exempt time and the employer has not answered yet (no entry in `fica_repaid`), or none was withheld while it was due |
  | `fica_claim` | the employer answered (an entry, 0 included), and an amount is still open that can be claimed in time |
  | `ask_professional` | TaxFill does not work out this return, a reason rules the draft out for good (also a treaty claim on the return that is not worked here, and a return of the spouse's own), the time to claim is over, or the First-Year Choice was made on a late return |
  | `file_fbar {time}`, `check_fbar` | `time` "open", "extended" or "late" as in the step `fbar`. Accounts abroad above $10,000 together, or nobody has said how much they held: FinCEN Form 114, a duty of its own. These two are never pushed off the list by the others |
  | `keep_papers` | nothing to do: always alone |
- While residency is open, the view has no `totals.recomputed`, no `line_diffs` and no `computed`; a test sends every
  incomplete answer set through the route and looks for a figure.
- Order on the page: what came out; what the person can do now (`next`, in its order, a verb first, with a button where the
  app has a page for it); Social Security and Medicare tax, only when an amount was found; what is missing for the figures;
  what could not be checked, never folded, with `not_compared` as one quiet sentence that is not counted; then the details,
  each folded with its result beside its name: form, documents, money, lines (root causes first), sums, notes, FICA, dates,
  what was checked. A part of the details without anything to open (FICA for somebody it does not concern) is one sentence.
- With no difference: "No differences found in what was checked", with the list of what was checked. Never "correct",
  "right" or "ready to file". A test bans those words in both languages on this page.
- Each difference opens to: as filed, recomputed, reason, the documents and boxes behind it, the calculation steps, the
  official source.
- A date that has passed says what is no longer possible and what still is. It never says that a refund is certain. One that is
  over only by what is known (`unsure`) says that it can still be in time, and with what.
- **The first card**, in this order: one sentence with the cause or the outcome in words (`components/checkup/headline.ts`);
  the amounts side by side ("As filed", "After the change", "Worked out again"); where it stands now, or that the income tax
  is settled; what else the card has to say; then in one line each the form, what could not be checked if there is something, and "federal
  only". Under the steps stands that all of this is a draft to read.
  On a phone of 360 x 780 px everything up to where it stands now is on the first screen (tested).
  - The sentence comes from the form and the filing status first, then from the `root` differences, the weightiest first:
    dollars of tax before dollars of income, each reason code with a text of its own (`head.<code>`, or `head.amounts`,
    which says the line in words). A cause that two forms have in common is said once. Two more causes follow, then a count.
  - While the choice behind a return is open (`joint_return_without_statement`, `first_year_choice_not_recorded`,
    `first_year_choice_day_unknown`) that is the sentence, also without a difference, and nothing is called settled.
  - Without new figures the sentence names what is missing, never "no two totals". After a change that did not give the new
    totals, it says that first and the causes on the first return after it.
  - While `with_treaty` is there, the amounts have a column without the claim and one with it, the sentence is the question, and
    where it stands now is told both ways. Its button leads to the question. Which way is the person's to decide.
  - What is missing for new figures is a list, at most three "{name}: {what the answer decides}", then a count.
  - A bill of the IRS that is not owed is named with its amount before anything is said to go back or to be settled.
  - What the IRS sent too much (`irs_sent_too_much`) goes back, but is never called tax, and no interest is said to run on it.
  - Itemized deductions that the return leaves out are named by what they are for (`head.deduction.<kind>`), not by their total.
  - Nothing is said to have been compared before something was: no "nothing has stood out so far" on an empty checkup.
  - Where it stands now is `connection`, then the interest. No interest is said to run while a question that can change the
    figures is open (`answer_questions` in `next`). Empty `still_open` is "not known yet", never settled. Where the difference is
    only a comparison (`asideNotes`: `treaty_claim_left_out`, `separate_beside_joint`, `spouse_return_left_out`), that note
    stands there instead.
- The results and the draft are asked for once every answer on its way is saved (`afterSaving`). What is typed on another
  page and not saved is named above the results, with the way there.
- `/checkup/<form>.<line>` opens that difference wherever it is folded and goes to it. A line that follows from several
  causes stands in a group of its own. Every line of the new figures can be opened too, down to the boxes: it is the only
  way to see the steps when another form was filed and no line is compared.
- "Not answered" stands only for what the filed result needs: a payment where tax was due, a refund where one was.
- **Two directions, two texts**, chosen by `direction`, never by a sign on the page: which way an amendment would go. "claim":
  whether to claim it is the person's decision, with the date limit. "pay": the IRS says to correct such a return (Pub. 17),
  and a professional can help. Neither is advice to send anything. Whether something is to be paid now is a sentence of its
  own, chosen by `still_open`: interest runs from the 15th (`deadline.interest_from`), and paying sooner costs less. While that day
  is `unsure`, interest "may already be running", and no day to pay by is named.
  Both can stand there: "The correction lowers what you owe from $947 to $547. That is still unpaid, and interest is running."
  Too large a refund that has not come yet is "pay" with nothing to pay.
- The line beside the folded notes names the forms that go with the return and asks whether they were in it (`GOES_WITH`: Form 8843,
  Schedule OI, and Schedule B where there are accounts abroad). The step of `ask_employer` names the employer and both taxes.
- FICA shows three amounts once some was repaid: withheld without need, paid back, still open (`amount`). With `code` there is
  only `fica.not_checked.<code>`, without steps.
- In a split year the first card says which lines were compared and that the statement was not.
- Tested with every answer of the fixture, in both languages: `checkup-results.test.tsx` (words, order, links, axe) and
  `e2e/checkup-results.spec.ts` (360 and 1280 px, light and dark, axe with contrast).

### Amendment drafts

A button, never automatic. It says first that this is a draft to read and that the forms to print come after it, and that a
refund claim is the person's decision. Shows the op's own result (columns A, B, C or the 1040-NR replacement), what is still
missing, and that the state return and FICA are separate. The results lead to it when there are differences and new figures.
When a reason rules the draft out (`rulesOut`), only that is shown, not what else would be missing, and what is still open or
unpaid is said there too. The draft begins with the amounts from `connection`, then what is to be done with it in order: check,
open the forms (`/forms?goal=amend`), attach, pay or wait, look at the state return. Every line that can be missing is in
`key_lines`, so there is a box to type it in
(tested in `test_checkup.py`, and from typed lines to a finished draft in `e2e/checkup-draft-real.spec.ts`).

`AmendmentView`: `{op: "form_1040x" | "amend_1040nr" or null, form: "1040" | "1040-NR" or null, signers: [person], switch, filed_status,
expected_status, further, explained, missing: [{code, params}], open_lines: [{form, line, state}], blank_fits, direction, notes:
[{code, params}], open: [{code, params}], attach: [{form, lines: [{line, amount}]}], papers: ["W-2" | "1042-S"], states: ["CA"]
or null, count_lines, totals, interest_from: {date, passed, unsure} or null, result or null}`. `direction` is that of the totals.
`signers` leaves out a spouse who died. `explained`: the draft of Part II gives the reason already, so the page does not ask for it.
`notes` are their `claim_time_passed`, `claim_limited`, `claim_may_be_late`, `refund_not_arrived`, `extension_payment_added` and
`extension_payment_counted_once`, shown at the
bottom line, whose figure knows neither the time limit nor that a refund has not come (an amended return counts it as
paid out, as on line 18 of Form 1040-X). `form` is the main form of the new figures, `switch` says that another one was
filed. A change of form goes through `amend_1040nr` both ways, so the page reads which way from `form`, never from `op`.
For `form_1040x`, `result` has `columns` `[{line, label, original, net_change, correct}]` and `lines` 16 to 23; for
`amend_1040nr` `corrected` (`form` and its lines), `comparison` by `role` and `settlement`. Both have `bottom_line`
(positive: a refund), `explanation` and `citations`.

- `totals` is that of `CheckupView`, so the page can begin with its `connection` ("You already received $585. The new
  figures give $385, so $200 goes back."). `interest_from` is there while tax is unpaid. `filed_status` and
  `expected_status` stand at the top when they differ. `further`: a refund was paid or is on its way, and only then a
  refund here is a "further" one.
- `explanation` is English, for Part II of the form: first why, then the lines.
- `open`: an answer that is still missing and could make this draft void, at the top with the way to it:
  `first_year_choice_not_recorded`, `first_year_choice_day_unknown`, `treaty_not_claimed {questions}`.
- `attach`: the schedules that go with the draft, each with its new amounts (whole dollars, numbers of `count_lines` as such). For a
  whole new return all of them, and Schedule OI and Form 8843 without amounts where they belong; for Form 1040-X the new or changed
  ones. `papers`: which documents go in front. Both from the Instructions for Form 1040-X (12/2025), pp. 2 and 11.
- `states`: the states with an income tax where the person lived or worked that year, for the step about the state return; an empty
  list leaves the step out, and null (not said, or an employer in another state) keeps it general.
- "Both of you sign" is said for a joint return only.
- **Lines that are not settled.** `open_lines` are the lines of the filed return the draft still needs, with `state`
  `not_given` (nobody looked at it), `unread` or `to_confirm`: the `line_not_given` and `line_not_confirmed` of `missing`.
  Printed sums settle most lines, so the list is empty in the usual case. With `blank_fits` the page asks once whether all
  those `not_given` are blank on the return. "All blank" is one `PUT /filed` with `{"state": "blank", "how": "typed"}` for
  each of them beside the lines already there (`saveBlank(id, lines)`), then the draft is asked for again. "No, fill them
  in" opens just these (`linesPath(id, lines)`). Without `blank_fits` they cannot all be blank, because the return does not
  add up then, and only the second way is offered.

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
Typeset:  packet, sheets {key: FilledSheet(pdf bytes, pages, on_paper [printed page number], boxes {line: LineBox})}, checks [PaperCheck], not_checked [PaperCheck]
          # go on with Typeset.packet: words that did not fit after all are left for the pen there
page_png(typeset, key, page, *, width) -> bytes   # of a sheet; a statement has no picture, the page shows its words
bind(typeset, *, stamp: str | None) -> bytes      # one flat PDF, in packet order, statements last, read back before it is returned
clear_work(folder)                                # what a killed call left there, overwritten and removed; one in use stays
DRAFT_STAMP, COMPARISON_STAMP, LOCK, unprintable(text) -> [letters], half_width(text), has_plain_form(text)

# return_review.py: review.json beside filed.json, and the state of each cell
load_review(ws) -> Review; mark(ws, packet, checks, items, *, checked, revision, now) -> Review
acknowledge(ws, packet, entries, *, revision, export=None, now), save_explanation(ws, text | None, *, revision, now) -> Review
note_export(ws, entry, *, now), forget_deleted(ws, *documents, filed=False, now), delete_review(ws, *, now)   # these three take no revision
review(packet, checks, stored: Review) -> Reviewed   # states {sheet: {line: CellState}}, progress, stamp [reason]
forms_revision(ws, *, today) -> (revision, figures)

# filing_steps.py: what to do with the paper, as codes
filing_steps(packet, *, stamp: Reviewed.stamp, outcome, state, foreign, paid_online, deposit, facts: CheckupFacts=None,
             history: FilingHistory=None, extension: WithTheExtension=None, today) -> FilingSteps      # STEP_CODES, STEP_VALUES
choice_too_late(packet, today) -> Step | None      # a First-Year Choice on a return that is sent late
return_due(packet, today) -> Deadline;  checkup.days_of(filed, facts, history, today, computed, unsent=False) -> (calendar, [Deadline])
```

Rules

- **One calendar for every last day.** The steps take their days from that of the checkup (`checkup.days_of`), so the two pages
  never differ. An amended return goes by what the checkup was given, `facts` and `history`; without the day the first return was
  sent, by a return sent in time (`if_on_time`). A first return goes by the packet's facts, and today counts as the day it is sent:
  what nobody was asked (an extension, living abroad, a disaster) is open. A step says `passed` only when the day is over in every
  reading; `unsure` with `later` `[{why, until}]` is over but for the points named, those of `LATER_CODES` that are still ahead.
  `extended_due` and `abroad_extension` are offers until the return is due, unless there was an extension; after that they stand
  in `later`. Interest runs from the 15th, and the two penalties each from a day of their own (`since`, `pay_by`, `file_by`).
- **Amounts come from `ComputedReturn` unchanged.** `packet.py` adds words and boxes, never an amount. For an amended
  return the cells of Form 1040-X are the calc op's own `lines`; nothing is worked out again.
- `build_packet` raises `PacketError`: `year_not_covered` for a year whose cells have no rules (2025 and 2026 have them)
  and, in a year of `ESTIMATE_YEARS`, for any goal but `estimate`; `amendment_incomplete {missing}` while the draft of an
  amended return still needs something, also where nothing could be recomputed and `computed` is None.
- **Every sheet of the calculator is typeset.** `test_packet_path.py` takes each hand case that computes, and amended
  returns of both kinds, the whole way: facts, packet, paper questions, paper, every item checked, a file without a stamp,
  read back, filing steps; and once more with nothing checked. What the paper must show besides the amounts comes from
  keys written from the official forms by someone who had not read this code (`tests/data/paper_keys/`), compared cell by
  cell in both directions. `test_packet_2026.py` does the same with 2026, where the stamp never goes, and
  `test_paper_keys_2026.py` has eight keys of that year.
- **An empty cell is explained.** A cell the instructions want and nobody has settled is a paper question, a `by_hand`
  entry or, for a personal detail, a place in `Personal`. `CELL_RULES` in `packet.py` names for every text cell and
  checkbox of every pack used where its value comes from, and a test fails on one that is in no list. "No" is written
  only when a person said it or the scope makes it true (`source.kind` "scope", for example "not a trust").
- **Digital assets** are asked in every packet, for both spouses of a joint return: "Do not leave the question unanswered"
  (i1040 p. 16), and nothing that was entered proves a "No". A "Yes" brings the note `digital_assets_in_figures`: what was
  received or sold has to be in the figures too, and those come from the documents alone.
- **People on the paper.** Only a dependent has a row. Who is on the list and is none (`not_a_dependent`) is left out, so row 1
  can be `dependent_2`: `FormsView.sheets[].people` says whose each row is. Who is supported by several needs a Form 2120, which
  has no pack: `by_hand.form_2120 {people, sequence}`, with its place in the step `stack`. The child who opens Head of household
  or Qualifying surviving spouse and is no dependent is named beside the status (`dependent_N.full`); where the list does not say
  who that is, it is `qualifying_child_name` for the pen.
- **Form 8949, column (f)** has the codes of a sale in the order of the alphabet: `B` for a cost that is not the broker's, `M` for
  a total of many lots, `T` for the other term, `W` for a wash sale. For shares from an employer the calculator gives them in
  `entries["f8949"]`, with the name of the broker and "see attached statement" in column (a) of a total, whose columns (b) and
  (c) stay empty. The cost in (e) has the step `share_cost`, and the adjustment in (g) `share_cost_adjustment`.
- **Form 3520** never goes into the envelope: with the note `form_3520_due` the step `leave_out` names it. The same for the FBAR (`fbar_due`).
- **Work authorization** (`citizen_or_work_authorized`) is new on the main forms of 2026 and goes to each filer: a citizen,
  a national, or lawfully authorized to work on the day the return is filed, or was due (draft i1040 (2026) p. 19). What
  was told in the questionnaire counts; if nothing was, it is asked, and never taken for a "No". Both main forms of a
  dual-status year say the same.
- What the form or its checks want and the instructions leave empty in this packet is in `Sheet.not_asked`: no failed check
  and no entry anywhere. A page with nothing else on it does not go along, so a further copy of Form 8863 or 8949 is the
  one page that is used.
- A country in an answer is a foreign one. A treaty claim beside a residence in another country is the note
  `treaty_residence_differs {treaty, residence}`.
- **Never on a sheet**: a paid preparer, a third-party designee, an electronic signature. The signature and its date are
  always by hand; `Packet.signers` says whose: a spouse who died does not sign.
- **An estimate of 2026** has nothing to sign: no `signature` entry, no page that is `signed`, no `signers`, and no place
  for an occupation, an IP PIN, a phone, an e-mail or a bank account. Its `by_hand` entries tell why a place is empty and
  what the return will want there; none is `needed`. The questions of the paper are asked all the same: the answers are
  kept for the return.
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
  FILE`; `COMPARISON - NOT FOR FILING` for the goal `compare`; for a planning-only year the engine's rehearsal stamp, which
  on each form says whether the form itself is still a draft. `stamp_check` must pass on every stamped page. `bind` puts the
  last two whatever it is given; the first is the caller's: `DRAFT_STAMP` whenever `Reviewed.stamp` has a reason, else None.
  `stamp_of(typeset, stamp)` gives the words that stand on the packet then, for the log and the screen.
- **pdfium is not thread-safe.** All work with it in the server's own process holds one lock (`packet_pdf.LOCK`).
- **Files.** `fill_form` needs a path, so the sheets pass through `<return>/.work-<process id>/`, mode 0700, for as long as one call
  takes. At its end they are overwritten and the folder is gone. What a killed call left goes with the next one, with
  `purge_return`, and at the start of the app, which calls `clear_work` for every return. A folder that another running app
  works in is locked and stays. A return that is deleted while
  its forms are typeset does not come back: `WorkspaceMissingError`, for the server 404 `not_found`, and nothing of it stays in memory. Nothing typeset is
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
  An estimate has none, whatever is given.
- **Steps**: `outcome` is what this packet brings or costs: `computed.outcome`, and of an amended return the draft's
  `bottom_line`, which can differ from the refund that the corrected return prints. `filed_on`, `extended` and `payments`
  are those of the filing history. `STEP_CODES` has the parameters of each step, `STEP_VALUES` the values that need words.
  A year in `ESTIMATE_YEARS` has other steps, all in `mail`: `not_for_filing`, then `pay_estimated_tax` (an offer, never
  `needed`: only while $1,000 or more will be owed and the last day to pay ahead has not passed, `pay_ahead_by`; Form 1040-ES
  or 1040-ES (NR) of the year), then what comes next: `wait_for_documents`
  (the papers that the employer, the school and the banks still send, each with its last day), `wait_for_final_forms` (the
  forms with a figure that rests on a draft, of the form or of its instructions, while there is one) and `look_again`; and in
  `dates` the day the return is due.

### The joint return by choice, on paper

`Packet.facts.by_choice` decides all of it; every other packet is as before. Sources: Form 1040 p. 1; Instructions for Form 1040
(2025) pp. 13-14; Pub. 519 (2025) ch. 1, pp. 10-14; 26 CFR 1.6013-6(a)(4), 1.6013-7 and 301.7701(b)-4(c)(3)(v); Instructions for
Form W-7 (Rev. December 2024) pp. 5-6.

- **Form 1040** has the box `filing_status.nra_spouse_election` and beside it `filing_status.nra_spouse_name`, a personal detail:
  `spouse.full`, `taxpayer.full`, or `couple.full` for both. In 2026 the pair stands in the section "Other Information". There is no
  "Dual-Status" anywhere, and no Form 1040-NR.
- **Pages of our own**, in this order: `first_year_choice {year}` for each who makes that choice, signed by that person alone, then
  `joint_choice {section: "g"|"h", year}`, signed by both. A choice in force has neither. `Statement.people` says whose page it
  is: `["spouse"]`. Empty (every other return): the people who sign the return. So two pages can have the code `first_year_choice`,
  and also `visa_types` and `exempt_years_statement`; tell them apart by `people`. For `review.json` two pages with one code are one item, as before.
- **Form 8843** goes along for each of the two who left out days, by what each was without the choice. With both the sheets are
  `f8843` (the taxpayer's) and `f8843_2` (the spouse's); with the spouse alone it is `f8843`. `Sheet.people[""]` says whose.
- **Paper questions** that now come with `person` "spouse" too: `passport_country`, `other_citizenships`, `visa_on_last_day`,
  `last_entry`, `days_present`, `days_excluded`, `school`, `program_director`, `teaching_institution`, `green_card_steps`,
  `green_card_steps_explained`. The school of an F-2 or J-2 is that of the husband or wife, so it is asked once, of the other one,
  and `at` has both sheets. New: `citizenship` (control `country`): what the spouse is a citizen of, if nobody has said.
  `spouse_has_tax_id` is asked on this return too, then with the param `joint: true`.
- **A spouse without a number**: the place on Form 1040 stays empty ("Leave the area of the SSN blank", Instructions for Form W-7
  p. 5), the statement says that it is applied for, and `by_hand` has `form_w7 {people}` with no place: the person fills in Form W-7
  and puts it in front of the return. Its place in the step `stack` is `before` the first sheet.
- **`Personal.spouse_address`**: one line, only if the husband or wife lives at another address; each statement needs the address of both.
  Empty: that of the return. It is asked for by `Statement.details` like every detail.
- **Too early.** A return with a First-Year Choice cannot be sent before the test for the next year is met (`by_choice.met`). Until
  then `file` and `amend` have the stamp reason `too_early`: the draft stamp stays whatever was checked.
- **An amended return** that makes the choice (`amend`, not in force): the corrected Form 1040 has the box "Other" with the word
  "Amended" also behind a Form 1040-X with figures, the statement goes along, and both sign Form 1040-X. `change_reason` is
  not asked, because the draft begins with the reason.
- **Steps** (`filing_steps`, with the new argument `extension: WithTheExtension | None`, from `compare_choice`):
  - `wait_to_send {day, people}` in `mail`: not before this day; `day` null: not known yet. `people`: who makes the First-Year
    Choice. Also beside `finish_first`, and in the steps of an estimate.
  - `ask_for_more_time {by, until, tax, paid, to_pay, url}` after it: Form 4868 by `by`, which gives time until `until`, with the
    tax as if a nonresident all year. `tax`, `paid` and `to_pay` are null without `extension`. Not once that day is over or the
    person has said that there is an extension.
  - `sign_statement {statement, people}`: one for each page, with the people of that page.
  - `with_form_w7 {address}` has `needed` true and stands instead of `mail_to` and `private_delivery`; `paper_only.why` can be
    `form_w7`: a return with an application for an ITIN cannot be sent electronically.
  - `efile_not_settled {form}` instead of `efile_possible` while a statement of the choice goes along: no text read here says
    whether that can be sent electronically; paper is safe.
  - `after_the_choice {section, year}` in `keep`: (g) goes on in the years after `year`, with the box and the name again and no new
    statement, until it ends; (h) was for `year` alone and cannot be made again.
  - `revoke_choice_by {year, date, extended}` in `dates`, only for a (g) choice in force and only while that day is ahead: either of them can end it
    for the year, and it cannot be made again. The Publication says the due date, the regulation the date with an extension.
  - `joint_choice_by {date, passed}` in `dates`, of an amended return that makes the choice: the last day in general. Not moved from a
    weekend, and after a separate return never later than three years from the due date: see `joint_choice_until`.
  - `amend_later_years {year}` in `mail`, of the same: a return that one of them has sent for a year after `year` has to be
    amended too. Only once there can be one.

### The joint return by choice, on the pages

Nothing is picked before the couple says it, no way is recommended and no figure is called better. One component,
`joint-choice.tsx`, says what the choice means on the page of the residency, above the questions, under the calculation and in
the results of a checkup; its words are `i18n/*/joint-choice.ts`.

- `conclusion.joint` (`GET /interview`): null for whoever is not married or needs no choice, else `{state: "not_settled" | "not_open" |
  "open" | "in_force", made: the return that was sent had the statement, so it is told and not offered, statement_open: a joint return was sent and nobody has said whether it had the statement, so the section asks that alone (`ways` is empty, and there are no cards), extend_by: the last day for Form 4868 or null, options: [{section, first_year_choices, names, met, day}], reasons: [code], earlier: whether an earlier choice still holds is asked first,
  family_alone: [person]}`. A couple to whom it is not open reads
  the `reasons`, as `joint.reason.<code>`.
- `JointChoiceView`: `{revision, year, joint, answers: {taxpayer, spouse}, question, option, ways: [{way, back, still, amounts, returns: [{person,
  why, computed}], problems, notes}], extension}`. An answer is "choose", "do_not_choose", "unknown" or null; `question` is the key of the card
  where the couple decides now. `amounts` are `income`, `adjusted`, `deductions`, `taxable`, `total_tax` and `payments` of all returns of a
  way together, null while one of them cannot be worked out; `back` below zero is to pay. `still`: what is left of
  `back` after the refund that came and what was paid (`checkup.left_after`), null without a sent return or where that is not known.
  With one way alone the page compares nothing. `extension` is `{tax, paid, to_pay}`.
- The two cards `joint_choice` are always there while the choice is open, and `optional`. "I don't know" keeps everything as it is, and
  the page says what is missing. Once both choose, a joint return is not asked for again under `filing_status`, and what only a return
  without the choice asks or rules out is not named while something about the choice is still asked.
- `/return-questions` also has what only the comparison needs, with the note `for_the_comparison`; the figures wait for none of it.
  `country_of_citizenship` goes to the page with the control `country` and a code; core stores the name.
- `form_check` has `joint_reasons` and `by_choice`. The notes `joint_return_not_before` without a `day` and `joint_return_not_open` without
  `reasons` have words of their own, `.open` and `.declined`.
- `FormsView.statements` have `people`: whose page it is and who signs it. An entry of `by_hand` has `people` where its sheets are each
  about one person, the two Forms 8843 of a couple.
- `POST /filing-steps` works the comparison out for a new return that is too early, so that `ask_for_more_time` has its amounts. The
  stamp `too_early` is settled by nothing but time: the page leads to the steps and not to the forms.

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
its reasons are `STAMP_REASONS`: `estimate`, `comparison`, `too_early`, `check_failed`, `not_checked`, `question_open`, `by_hand_open`,
all that apply. A stamped export is always open to the person.

**Which revision goes where.** The page holds one, `FormsView.revision`, which is `forms_revision(ws, today).revision`. The
server compares it under the year's lock and hands on the one that the module wants: `load_review(ws).revision` to `mark`,
`acknowledge` and `save_explanation`, `return_answers.questions_revision(ws)` to `save_paper_answer`. Making a file changes
neither id of the page; what is acknowledged with it changes the first.

Deleting a document or the filed return also deletes what was confirmed because of it (`forget_deleted`, called by the core
itself, before the file goes: a kill in between leaves something to delete again and never a stray amount). Entries for the
pen with an amount go too. A `review.json` that cannot be read or opened is `review_damaged`; it can still be deleted.

### Routes

| Route | Result |
|---|---|
| `GET /api/returns/{id}/calculation` | `CalculationView`, for `new`: what the calculator gives, or what it still needs |
| `GET /api/returns/{id}/forms?goal=` | `FormsView`; without `goal`, that of the kind |
| `GET /api/returns/{id}/forms/{sheet}/{page}?goal=&figures=&width=` | `image/png` of the filled page, without personal details; `width` 600 to 2400, else 1200 |
| `PUT /api/returns/{id}/forms/checked` `{goal, items: [{sheet, line}], checked, revision}` | as GET `/forms` |
| `DELETE /api/returns/{id}/forms/checked` | 204; the whole `review.json` is gone, also a damaged one |
| `PUT /api/returns/{id}/forms/explanation` `{text, revision}` | as GET `/forms`; `text` null brings the op's draft back |
| `GET /api/returns/{id}/paper-questions?goal=` | `PaperQuestions`: the paper's own questions, open and answered |
| `PUT /api/returns/{id}/paper-answers` `{question, person, state, value?, goal?, revision}` | as GET; `state` "answered", "by_hand" or "clear" |
| `POST /api/returns/{id}/export` `{goal, personal, acknowledged, revision}` | `application/pdf`; the header `X-TaxFill-Stamp` is `none` or the reasons, `X-TaxFill-Revision` the next one of the page. `acknowledged` is all that the person will do by hand, `[{code, params}]` as the view gave them; one that is asked otherwise now is 422 `by_hand_not_there`. It is stored with the file, in one write, so that the steps know it. An `estimate` with a personal detail is 422 `invalid_request` |
| `POST /api/returns/{id}/filing-steps` `{goal, state?, foreign, paid_online, deposit}` | `FilingSteps`, with the stamp worked out from what is stored, `names`, `outcome` and `form_8843` as in `FormsView`. In `write_by_hand` a place is `{code, params, needed, at: [{sheet, line, page}]}` |
| `GET /api/history` | `[{return, events: [{code, at, params}], amounts, problems}]`, newest first |

- `/return-questions` and `/return-answers` now serve `new` and `amend` too; `/filed`, `/checkup` and
  `/checkup/amendment` serve `checkup` and `amend`. Any other use is 422 `kind_not_available`, a goal that the kind does
  not have `goal_not_available`, a year in neither list `year_not_supported` (`POST /api/returns` says it too for `amend`
  outside `RETURN_YEARS`; a planning-only year stays `kind_not_available`). `/api/app` has each year's `goal` for a new
  return: `file`, `estimate` or null, nothing is worked out.
- `CalculationView`: `{revision, year, goal, computed: {form, filing_status, outcome, forms, notes} or null, due:
  {date, passed} or null (the day the return and its tax are due, of an estimate too; `notes` are without those that the forms settle),
  pay_ahead: a day or null (until when tax for the year of an estimate can be paid ahead, as in the step), wait: null or {day: the first day a return with a First-Year Choice can be sent, or null}, questions_open, documents, count_lines, problems, elsewhere, form_8843}`.
- `FormsView`: `{revision, figures, year, goal, goals, outcome, sheets: [{key, form, copy, role, sequence, pages, numbers, people, top}], cells:
  {sheet: [{line, kind, value, page, rects, state, source, statement?, before?, filed?}]}, blanks: {sheet: [{line, page, rects,
  why}]}, questions_open, by_hand, answers, statements, checks, not_checked, progress: {items, checked, changed, failed}, stamp:
  [reason], exported, explanation?, problems, elsewhere, form_8843, notes}`. Without figures `sheets` is empty and `problems` and `elsewhere`
  say why, as in the checkup. `filed` is `{as_filed, difference}` in a checkup. `blanks` are places that stay empty
  until the export or for good: `personal`, `question`, `by_hand`. `rects` and `pages` count the pages that go along, from
  1; a statement comes with its words and its state. A cell that is `changed` has `changes: [{ref, how, before, now}]`, a
  blank `what` waits for it, an entry of `by_hand` `acknowledged`; `explanation` is `{text, own}`. `personal` lists the
  details to ask for, by the names of their inputs (`taxpayer.first`, `address.zip`, `bank.kind`); `documents` and `names`
  are for the words around it. A problem has the `kind` of the checkup's, or `amendment` for what the draft still needs.
  - `exported`: null, or `{at, outdated}` of the last file that can be signed. `FilingSteps` has it too, and an event
    `exported` of the history has `outdated` among its `params`. Each entry of `exports` in `review.json` has `grounds`
    (`export_grounds` in `return_review.py`), a digest of the profile, the questionnaire, the filed return, the entered
    documents and the explanation at that time. The file is `outdated` when they give another digest now, or when that
    cannot be told. So a change is seen also after the new figures were looked at, when no item is `changed` any more. The
    return's page, the lists, the export, the steps and the history then say not to mail it, also while there are no figures.
    A document that was deleted and typed in again counts as another one. A new version of TaxFill that
    works out another amount is not seen this way, only by the items that it opens again.
  - `outcome` `{kind, amount}`: what this packet brings or costs. Of an amended return the refund or payment that there was
    already is counted, so lines 34 to 37 of the corrected return can say something else.
  - `numbers`: for each page that goes along, the page number printed on it: `[2]` for a further copy that is page 2 alone.
    `at` of `by_hand` has it as `page`, None where no form has a box for the place (a signature has it in `params`).
  - `people`: `{row: person}`, who a sheet or a row of it is about: `{"": "dependent_1"}` for a further Form 8863.
  - `top`: `{text, page, rects}` or null, words of ours across the top, "_____" for a personal detail.
  - `statement`: the code of the page of our own that says what the cell has no room for.
  - `answers`: `{key: value}` for every question that a cell or a statement rests on, so that a person confirms an answer
    they can see. Amounts are strings, days ISO, countries codes; a question without an answer has no entry. `statements`
    have `inputs`, the questions behind them.
  - `notes` begin with `first_year_choice_late {due, sure, extended}` when the return with that choice is late.
- `documents`, here and in the check: `[{id, kind, payer, owner, sale?, until?, country?}]`. `until`: the last day of a deposit abroad. `country`: that of an account abroad. `sale` is on every Form 1099-B, because a broker sends one form
  for many sales: `{what, came, gone, price}` from boxes 1a to 1d, each null when it cannot be read.
- A **problem** has `because` where it is `out_of_scope`, or is in `REFUSED_FOR`, and an answer or a document is the reason: `[{place: "questions",
  person, question} | {place: "questionnaire", step, person, question} | {place: "documents", document_id}]`
  (`REFUSED_FOR` in `compute/codes.py`).
- `form_8843`: null, or `{people, alone_by, address, form, citations}`: whose days are left out because of an F, J, M or Q
  visa. It goes with that person's return, or alone to `address` by `alone_by`. `people` has the taxpayer and the spouse;
  of children TaxFill knows no visa, so the page says that it is for them too. TaxFill does not make a Form 8843 alone.
  The residency conclusion has the same, and `nothing_to_export` too, beside `problems` and `elsewhere`.
  `no_return: [citation]` is added for a new return when the taxpayer is in `people` and was on F, J, M or Q all year, `due` is
  the day in June, there is no document, nothing was paid ahead, and nothing else is open or refused: such a student, teacher
  or trainee, and their family, has no return to file without income taxed in the US (i1040nr p. 7 and Table A), and the page
  says that first.
- `due` without figures is April 15, and June 15 only for a nonresident who surely had no wages subject to withholding (IRC
  6072(c)): `any_job` is no, `any_w2` is not yes, no tick or document tells of pay from an employer (tips, overtime, a W-2, a
  pay stub, a Form 1042-S with code 18, 19 or 20 that no treaty exempts), and the First-Year Choice is neither made nor open.
  Whatever leaves this open shows the earlier day.
- `PaperQuestions`: `{revision, year, goal, questions: [{id, person, control, options, most, optional, state, params, value,
  at, columns, citations}], documents, problems, elsewhere}`. A country is its ISO code both ways, the paper has its name.
  An answer that does not go with the facts is kept and comes back with 200 and the question still `open`; the page says so.
- `revision` covers the answers, the documents, the filed return, what was confirmed and the day; the log of exports it
  leaves out. A change or an export with an older one, or a picture with older `figures`, is 409 `changed_elsewhere`:
  what is printed is what was on the screen. An export that acknowledges something changes it, and its header has the next.
  A refused export changes nothing, so the page can go on with the one it has.
  The day is part of both ids, so an open page gets one 409 after midnight.
- `figures`, a second id in the view, covers all of that but the checked items and what was acknowledged. Typeset sheets
  and their pictures are kept in memory only, under it and the goal (at most four packets), so checking an item prints
  nothing again and the page does not fetch its picture again. One typeset with personal details is never kept.
- Typesetting runs through `LongWork`: one at a time, 503 `too_busy` when more than three wait. The year's lock is held
  only while the files are read.
- A picture is fetched with the key like every other answer and drawn on a canvas; the CSP stays as it is. It says
  nothing a screen reader needs: every cell is also in the list beside it.
- `personal` is checked before anything is printed: a tax ID by its form (never by asking anyone), a routing number by
  its check digit, a ZIP code, a state, letters the form's font has. 422 `invalid_request` names the fields
  (`body.personal.taxpayer.tax_id`), never a value; `plain` names those of the fields
  that have only letters with a plain form (Š as S). Full-width letters are taken as the ordinary ones. `does_not_fit` has
  the `field` beside form and line.
  `address.foreign_country` is an ISO code.
- The file is called `TaxFill-<year>-Form-<form>-<YYYY-MM-DD-HHMM>.pdf`, with the time of the export; a draft and a comparison
  have `-DRAFT` and `-COMPARISON` behind the form, an estimate `-ESTIMATE` before it.
- `amounts` of the history: `{as_filed, irs_adjusted, recomputed, paid, interest, refund_received, refund_offset}`, or null
  where nothing is worked out. `problems` names the files that cannot be read (`filed_damaged`); the other rows stay.
- Errors added: `nothing_to_export` (422, with `problems`, `elsewhere` and `form_8843`), `read_back_failed` (500), `sheet_not_found` (404),
  `review_damaged` (409). `/api/blanks` covers every pack of `CELL_RULES[year]` (`year` optional). Codes and parameters of the core: `PACKET_CODES`, `REVIEW_CODES`.

### Pages

`#/returns/<id>/calculation` (a new return), `/forms` and `/forms/<sheet>.<line>`, `/paper` (the paper's own questions),
`/export`, `/export/steps` (sign, put together, pay, mail), `/report` (differences, for printing), `#/history`. `/forms`,
`/paper` and `/export` take `?goal=`, `/paper/<person>.<id>` opens one question. The calls are in `lib/forms.ts`.
`tests/forms-routes.fixture.json` holds real answers, `tests/forms.fixture.json` every code that needs words;
`test_web_forms_fixtures.py` and `test_web_forms_codes.py` renew them with `--write`, `forms-text.test.ts` asks for the words.

- **Forms.** Left the page as it will be printed, right the explanation. A click, or an arrow key, takes one cell; the
  cell is framed on the page and its explanation opens: the amount, what the line is, where it comes from (each document
  box and answer with a link to correct it), the calculation with its lines, the official source, notes about it, and
  what does not fit. In a checkup, what was filed stands beside it. "Matches, next" confirms and goes to the next item;
  "Not right" leads to the place to correct it. Progress says how many are left. Checkboxes and words of one sheet can
  be confirmed together, once all of them are listed on the screen; amounts one by one.
  `/forms/<sheet>` is the list of a sheet, `/forms/<sheet>.words` its words and ticks, `/forms/<code>.text` a page of our
  own. `components/forms/order.ts` makes the stops, `facts.ts` the words: names of cells in `i18n/*/cells.ts` (`line.any.*`
  for all main forms, `.ask` for a pair of yes and no, `.year` for a year), steps and sources those of the checkup. A click
  or key in the first 300 ms after a place has come counts for nothing, nor after a new amount has come to the same place.
  Whoever leaves by "Not right" comes back to the same place, with the amount before and now; that amount is in memory
  only. Escape closes "Not right" first, then goes to the list. While Part II is being typed nothing can be confirmed,
  and `LeaveGuard` asks before the words are lost.
- A copy of a form says whose it is (`whose` in `facts.ts`), a page has the number printed on it, and an answer stands in
  words beside its name (`answer`), a birth date with the age at the end of the year.
- What we print is English. In another language the page says below each printed sentence what it means: `aid.*` in
  `i18n/*/reading.ts` has the sentence as it is printed, with names for what changes in it, and `components/forms/reading.ts`
  finds it by its words. A sentence of the person's own stays as it is. Whoever changes a printed sentence changes `aid.*`
  too (`forms-page.test.tsx`).
- On a phone the list comes first, and an opened cell shows its strip of the page, large enough to read. The heading below
  is the name of the place in the frame, also for a word or a tick. In a low window (`low:`, 32rem) the strip is lower and
  the buttons do not stay at the bottom.
- With questions still open, the page says "Every item is checked, 2 questions are still open", not the sentence below.
- Colour is never the only sign: a cell to check, a checked one, one that changed, one that differs from the filed
  return and one that failed each have a mark and words.
- **Export** names what is missing, then asks for the personal details, all optional: what is left empty is written by
  hand. It says that they go into the file only and are gone when the page is closed. With a stamp the button says so:
  "Export a draft marked as not checked", and beside the finished draft nothing is named to write or to sign: it is only to
  look at. The file name has no name of a person. What was typed lives in the
  state of the page alone. `LeaveGuard` asks before it is lost; it listens to `popstate`, which comes before the
  `hashchange` that the router waits for. A comparison or an estimate asks for no details.
- **Report** is a page for printing or saving as PDF from the browser: what was compared, each difference with its
  reason and source, totals, what could not be checked. No tax ID, no address.
- **Steps** gives one list for this packet, with the address and the last day, each step with its official source. The
  first is `print_one_side`: every page on a sheet of its own, US Letter, at its own size, because the IRS does not accept
  two forms on one sheet (Pub. 1167, 6.2.6); the file asks the print dialog for the same. A packet that is stamped has the
  step `finish_first {reasons}` and the last days, and no other. The estimate of 2026 has its own list, without an address, under
  headings of its own (`estimateGroups`): pay ahead if you want, what to wait for, when all of it is there, the last days.
  The page asks where the person lives and how the money goes, with nothing chosen; until then the steps that hang on it
  (`HANGS` in `components/export/steps.tsx`) do not show.
- What is printed from the browser stands in `PrintSheet` (`components/export/sheet.tsx`, `print.css`): black on white,
  without menu and buttons; `screen-only` marks what stays off the paper.
- **History** shows per return when it was made, changed, checked and exported, and for a checkup the filed, adjusted,
  paid and refunded amounts apart.
- The page never says "correct", "right", "complete" or "ready to file". With everything checked it says: "You have
  checked every item. TaxFill found nothing that does not fit. Whether to sign and send it is your decision."

### 2026, estimate only

`ESTIMATE_YEARS = (2026,)` in `compute/years.py`. `compute_return` works a 2026 return from final 2026 sources; what
rests on a draft is a note. While the year runs, a pay stub stands in for a Form W-2 (`paystub.paystub_to_w2`), and its
page asks how often the person is paid. Everything of a 2026 return says "estimate".

Its forms are filled, explained and checked off one by one like those of 2025, for the goal `estimate` alone. Every page has
a stamp, whatever was checked: `REHEARSAL — PLANNING ONLY — NOT FOR FILING`, or `REHEARSAL — DRAFT FORM — NOT FOR FILING` on a
form that the IRS has only as a draft (on Dec 24, 2026 both Schedules A, Schedule 3-A and Form 8949), which has the IRS's own
warning too. Nothing in it is to be signed, paid or mailed; the steps say what comes next instead.

The pages ask for nothing that an estimate can do without: no personal details, and the questions of the forms can all be
skipped. Looking at each item is an offer too, the PDF can be saved at once. What was looked at stays so as long as nothing
behind it changes, so when a Form W-2 takes the place of the pay stub, only the places that rest on it are asked again. What the
estimate counts on (the year still runs, the pay stub, the drafts) and what is not in it (credits that are not paid out, a
penalty) stand above the way it was worked out (`COUNTS_ON`, `NOT_IN_IT` in `pages/calculation.tsx`). The last step is
called "Save the estimate", not "Print and mail" (`useIsEstimate`).

When the year's knowledge is no longer planning-only, 2026 moves to `RETURN_YEARS`. Before that, `packet.py` needs a look at
what it left out: the places that only a signed return has, the final instructions in place of the drafts in `_DOCUMENTS`
and `_PAGES`, the letters of the forms that are drafts now (`_SIZE`, `ROOM`), and Form 1040-X.

## State returns: California and New York, 2025

For a new return of a person who lived in one of the two states all year and whose Form 1040 has only wages, interest and dividends. Everything
else is refused with a code and no figure.

- `taxfill_core/compute/states/`: `ca.py` (Form 540, Schedule CA) and `ny.py` (Form IT-201) start from the finished `ComputedReturn`
  and never work out federal tax. `returns.py` says which states have a return (`state_scope`) and refuses what is not covered;
  `answers.py` keeps the answers. The figures of the law are in `knowledge/state_returns/<state>_2025.yaml`, each with its official source.
  No MCP tool reads that folder, so the frozen output (KG8) does not change.
- The answers are in `states.json` of the return, apart from `interview.json`: an answer about a state makes no federal form out of date.
- `state_pdf.draft_pdf`: the official blanks filled from the lines. Every page is stamped as a draft, and names, tax IDs, addresses,
  dependents and bank details stay empty. There is no file to sign.

| Route | Answer |
|---|---|
| `GET /api/returns/{id}/states` | `StatesView` |
| `PUT /api/returns/{id}/state-answers` `{state, question, value, revision}` | `StatesView`; `value` null takes the answer away; 409 `changed_elsewhere`; 422 `question_not_available`, `answer_not_readable` |
| `GET /api/returns/{id}/states/{state}/draft` | the PDF; 422 `nothing_to_export {problems}`, `blank_needed {forms}` |
| `POST /api/blanks` `{state, forms, year}` | with `state` ("CA", "NY") the official blanks of that state, after the person said yes |

All of them are for the kind `new` only (422 `kind_not_available`).

```
StatesView: revision, year, residence_known, due {date, passed} | null, documents {id: {kind, payer}},
            states [{state, role, must_file, result | null}]
result:     form, questions [{id, control "yes_no"|"money"|"choice"|"items", options, params, value}], problems [{code, kind, params}],
            computed {outcome {kind, amount}, forms {form: [{line, amount, source}]}, notes [{code, params}]} | null
```

- Questions: both states `both_residents`, `us_dividends {most}`, `use_tax`, `paid_ahead`, `state_items`; California `health_coverage`,
  `renter`; New York `city`, `yonkers_work`, `retirement_414h`, `college_savings`. Only those that change something are asked.
- A line is named as on the pack: "31", and "2b_B" for column B of line 2b. A source names an answer as "ca.use_tax".
- Problem codes, `missing`: `state_question_open {question}`, `state_federal_first`, `state_w2_without_state {document_id}`,
  `state_wages_missing {document_id}`, `state_local_tax_unclear {document_id}`, `state_414h_on_w2 {document_id}`, `state_amount_too_high {question, most}`.
- Problem codes, `out_of_scope`: `state_not_covered`, `state_year_not_covered {year}`, `state_part_of_year_not_covered {role}`,
  `state_two_states_not_covered {states}`, `state_spouse_elsewhere`, `state_federal_not_covered`, `state_needs_form_1040`,
  `state_filing_status_not_covered {filing_status}`, `state_claimed_not_covered`, `state_income_not_covered {lines}`, `state_treaty_not_covered`,
  `state_itemized_not_covered`, `state_paystub_not_covered`, `state_health_penalty_not_covered`, `state_item_not_covered {item}`,
  `state_city_changed`, `state_yonkers_work_not_covered`, `state_w2_of_another_state {document_id, state}`, `state_wages_differ {document_id}`;
  and `internal_check_failed`.
- Note codes: `state_credits_left_out {credits}`, `state_underpayment_possible`, `state_it2_needed`, `state_quarters_by_hand {items}`,
  `state_w2_says_nothing {document_id}`, `state_local_tax_elsewhere {document_id}`.
- The page is `#/returns/<id>/state` (`pages/states.tsx`). A choice is saved at once, an amount and a list with their button. The texts are in
  `i18n/{en,zh}/states.ts`; `tests/states-routes.fixture.json` has the server's own answers (`test_web_states_fixtures.py --write`).

## P5: the desktop app

A Mac app that a person without developer tools can open, use and remove. It is the same `taxfill web`: one Python service on
127.0.0.1 and one window that shows it, on the same workspace. Windows has a build flow that is labelled "not verified". Build, test,
sizes and what is not signed: [desktop/README.md](../../desktop/README.md). The guide for people:
[docs/web-app](../web-app/GUIDE.md).

```
desktop/
  build.py             the whole build, one command; every download pinned by sha256
  python.lock          python-build-standalone: the archives and their sha256, for each platform
  requirements.lock    from uv.lock by `uv export` (hashes); a test fails when it is out of date
  build-backend.lock   what builds the three wheels (hashes)
  licences/            the license texts of two projects whose crates carry none
  guide.html           the frame that build.py fills with docs/web-app/GUIDE.zh-CN.md and GUIDE.md
  shell/               Tauri 2: Cargo.lock, package-lock.json with the CLI, icons, ui/ (Starting, Stopped); no capability at all
  tests/               test_locks.py runs with the offline suite; test_bundle.py takes the built app out of the dmg, on a Mac
```

### The package

- Python: python-build-standalone, the wheels of this checkout and the locked packages in it, without pip, tests, Tcl/Tk and headers,
  and without `mcp`, which only the MCP server needs. Byte code is written at build time (`unchecked-hash`), because nothing may
  be written into a signed app: the service runs with `-I -B`. PyInstaller is out: the PDF reader starts `sys.executable -I -B -c`.
- `.app` by the Tauri CLI, `.dmg` by `hdiutil`, with a link to Applications and the guide. No step opens a window or drives Finder.
- Signed ad hoc, unless `TAXFILL_SIGNING_IDENTITY` names a certificate (not tried). Not notarized.
- Apple silicon only, macOS 13.3 or later (the page needs Safari 16.4). Bundle id `org.taxfill.desktop`: ids, paths, metadata and
  notices name no person. No path of the computer that built it is in the app; the build and a test look for one.
- Licenses: `npm run build` writes `static/notices-page.txt` (Vite's `build.license`, with Tailwind and shadcn/ui added), and
  `scripts/release_check.py` fails without it. `build.py` writes `Contents/Resources/THIRD-PARTY-NOTICES.txt` for everything in the
  app, and stops at a package without a license text. `GET /api/notices`, shown in Settings, gives that file when it is beside the
  folder of the running Python (`sys.prefix`); else the page's file and the license files of the installed Python packages.

### The service and the shell

1. The shell runs `python3 -I -B -m taxfill_mcp.cli web --no-browser --stop-with-stdin` in the home folder and holds its stdin.
   The address is alone on the second line of stdout: `^  (http://127\.0\.0\.1:\d+/#t=[A-Za-z0-9_-]{43})$`. The shell takes the first
   line that is such an address and nothing else. It is never logged, and stderr never has it.
2. The service ends within one second once its stdin closes, so it ends with the shell however that ends: work in hand is told to
   stop, and what does not is cut off after 0.7 s. What is read from stdin means nothing. The PDF reader, its only child process,
   ends by itself when its parent is gone (`_limit_self` in `read_return.py`; not on Windows). On quit the shell closes stdin, waits
   3 s, then kills.
3. One instance: a lock, and on a Mac a private socket by which a second start brings the window to the front
   (`~/Library/Caches/org.taxfill.desktop`).
4. "正在启动 / Starting" at once. When the service ends by itself, or its page does not begin to load within 60 s: a page in both
   languages with "Start again" and where the data is. A service that freezes later is not noticed.
5. The page gets no Tauri command. What it needs goes one way, through addresses that the shell catches and never loads, in their
   exact text only:
   - `https:` opens in the default browser, nothing else does;
   - `taxfill-shell:print` prints the window; the start script points `window.print` at it, and the page calls just that;
   - `taxfill-shell:show-file` shows the last saved file in Finder;
   - `taxfill-shell:start` is "Start again", from the shell's own page only.
   Everything else outside the service's own origin is refused. WebKit refuses such an address without asking about unsaved input;
   Chromium, and so perhaps a window on Windows, asks first.
6. Only files that the page itself made are saved, under a safe name that ends in `.pdf`, into Downloads, never over a file that is
   there ("name 2.pdf"); the folder is made when it is missing. Then the shell sends
   `new CustomEvent("taxfill:saved", {detail: {name}})` on `window`. When saving fails, `name` is empty and a dialog says so.
7. The page is in the app when `window.__TAXFILL_SHELL__` is truthy before its script runs (`frontend/src/shell.ts`). It then says that
   the file is being saved and, after the event, where it is, with "Show in Finder", or that it could not be saved; and it speaks of no terminal and no browser
   when it has lost the service.
8. The web store is private: cookies and storage end with the window, so the choice of light or dark does too.
9. Menus in the language of the system: about, print, hide, quit; undo, redo, cut, copy, paste, select all; reload, actual size,
   zoom in, zoom out; close, minimize; help, which opens the guide in the app at that language. The two dialogs have both languages.
   Tauri's own handler of dropped files is off, so that the page gets them.
10. Closing the window quits the app. Quit (also from the Dock and at logout), closing and reloading ask first when the page has
    unsaved input.
11. `--self-test FOLDER`: no window on the screen, no Dock icon. It goes through the session, a page, a picture on a canvas, two
    downloads into the folder and one that fails, the caught addresses, those that must be refused, zoom, print and help in the
    menu, the question before each way to leave, and "Start again" after the service is killed. It notes what it would have
    printed, opened or asked, writes `result.json` and ends with 0 or 1. The script is part of the program; it takes no code from outside.

"Delete all data" in Settings is `DELETE /api/data` (see HTTP).

### Gate

- `desktop/tests`: the app from the dmg runs with an empty environment and a new home, where the repo, the user's home folder,
  Homebrew, every other Python and the developer tools cannot be read. The self-test passes; the service is gone within 5 s after a
  normal quit, after `kill -9` of the shell and of the service itself; a second start starts no second service;
  `codesign --verify --deep --strict` passes, and the app is unchanged after all of it.
- Removing: after the app is deleted, only the places that the guide names are left, and the caches that macOS keeps by itself
  (desktop/README.md); "Delete all data" empties the workspace.
- Each language of the guide fits on one printed page.
- Not verified, and said so: the visible window, its dialogs and the print sheet; another Mac, an Intel Mac, an older macOS;
  Gatekeeper on a downloaded copy; Windows.

### Windows (not verified)

`.github/workflows/desktop.yml`, started by hand only: the same shell, the Windows build of python-build-standalone, an NSIS installer.
The file and the README say "not verified: nobody has run it on Windows", and the README lists what the service does without
owner-only file modes, `O_NOFOLLOW` and memory limits.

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
  | `problem.<code>`, `note.<code>`, `op.<step>` | the calculator; a problem without a text there is one of the documents: `code.<code>`. `problem.<code>.<kind>.<box>`: the sentence of one box, as of a cost that the broker left blank, where the general "enter 0" would be wrong |
  | `q.<id>.<part>`, `.option.<code>`, `.option.<code>.hint` | as in the questionnaire; `.prompt.spouse` and `.prompt.dependent` where the words differ, `.hint.resident` for a choice that a tax resident makes on another line, `.sent` for the other wording of `first_year_choice` |
  | `items.group.<group>`; `treaty_when.<country>.<who>` | the groups of `other_items`; when a treaty usually applies |
  | `formcheck.`, `formcheck.condition.`, `formcheck.choice_closed.`, `doccheck.`, `doccheck.name.<check>`, `dochint.`, `diff.`, `fica.`, `fica.condition.`, `fica.not_checked.`, `fica.route.`, `total.`, `total.note.`, `total.connection.`, `not_compared.`, `next.`, `unable.` | `CheckupView`; `results.next.*` has the words of a step that has to name something, and its button; a hint among the reasons is `dochint.<code>`, `follows` with `checked: false` is `diff.follows.unchecked` |
  | `questions.note.<note>`; `about.<about>`; `oi_item.<item>` | the note of a question; what a schedule is for; an item of Schedule OI in words, never its code |
  | `deadline.<code>`, `.passed`, `.unsure`, `.ahead`; `deadline.later.<why>` | the name of the day, and what is still possible; what would make it a later day |
  | `amend.<code>`, `amendment.role.<role>`, `amendment.settlement.<name>` | `AmendmentView`; its notes are `total.note.<code>`, but `amendment.note.refund_not_arrived`, which says how the form counts that refund |
  | `amendment.still_open.<code>`, `amendment.paper`, `amendment.attached` | what is open about a draft, a paper that goes with it, a schedule with its new amounts |
  | `head.<reason>`, `head.<reason>_answered`, `head.not_deducted`, `head.kind.<kind>`, `results.form.brief.<condition>`, `results.now.*`, `results.first.*`, `results.detail.*` | the first card and the lines beside the folded parts, in `results.ts`. A `head` text also has `{line}` ("Tax withheld on Forms W-2 (line 25a)"), `{was}` and `{now}` |
  | `read.<code>`; `code.<code>` | the reader's notices and `params.reason` of a refusal; the errors of the routes |
  | `line.<form>.<line>`, `column.…`, `form.<form>`, `form.short.<form>` | `lineName(form, line, year)` and `formKey(form)` in `i18n/lines.ts` find the key, also for a row, a column or a second copy. A name stands at the number that the line has in 2025; the table there says where a line from 2026 on has its name |

  The page turns a param into words before it goes into a text:

  | Param | Words |
  |---|---|
  | `question`, `questions` | `q.<id>.name`, joined with `list.separator` |
  | `person`, `owner` | `person.taxpayer`, `person.spouse`, the dependent's name or `person.unnamed`; the document, or the two, that a question is about |
  | `name` (in `q.…`) | the dependent's name; the prompt is `.prompt.dependent`, or `.prompt` when only dependents are asked |
  | `document_id`, `documents`; `document`, `other` (in `q.…`) | the document as `results.paper` names it: "W-2 from Example Systems", "W-2（Example Systems）"; no space around it in a Chinese text |
  | `places` of `facts_contradict` | `place.answers` with `questions`, or `place.boxes` with `document_id` and `boxes` |
  | `form`, `forms`, `filed`, `expected` of a form check | `form.short.<form>`; of `read.form_not_read` as sent |
  | `filing_status`, `filed_status`, `expected_status`, and both params of `filing_status_differs` | `q.filing_status.option.<status>` |
  | `residency`; `income`; `item` | `residency.<status>`; `treaty_income.<kind>`; `q.other_items.option.<item>` or `q.itemized_amounts.option.<item>` |
  | `line`, `lines` | the number printed on the form: `lineNumber` in `lib/filed.ts`, "1(h)" for "short_term.1.row03.h"; an entry of a list has none and goes by its name |
  | `relation` | the same numbers and signs, rates as percentages, dollars as money; it is empty for a step that is no formula, and then the sentence is `results.lines.arithmetic` |
  | `box`, `boxes`; `page`, `pages` | a box by the number that the paper of the return's year prints ("2_long_term" is 2, "14a" of a 2025 W-2 is 14), one of a pay stub by its name: `paystub.<box>` with `paystub.current` or `paystub.ytd`, and the text is then `<key>.named` where one exists, for an amount `<key>.current` or `<key>.ytd` before it; a page as sent; joined with `list.separator` |
  | `items` of `schedule_oi_open` | `oi_item.<item>`, joined with `answer.separator` because they have commas of their own |
  | `periods` | from and to as dates, both ends named; joined with `answer.separator` |
  | `amount`, `limit`, `short_term`, `long_term`, `refund`, `paid`, `owed`, `before`, `after`, `difference` (without its sign), the other `expected` | money; `last_day`, `counted_from`, `test_met_on`, `paid_on`, `filed_on`, `due`, `joint_choice_until`, `until` are dates |
  | `statuses`; `about`; `kinds`; `because` | names of visas; `about.<x>`; `head.kind.<kind>`; `results.fica.because.<x>` |
  | `check`; `kind` of `treaty_rate_not_claimed` and `treaty_rate_not_covered` | `doccheck.name.<check>`; `treaty_income.<kind>` |
  | `seems`, `half`, `used` of the child credit | a sentence more after the reason: `diff.seems`, `diff.state_tax_limit_reduced.half`, `diff.itemized_over_state_tax_limit.half`, `diff.child_credit_used`. `answered` picks one of two headlines |
  | `old`, `exemption`, `full`, `cut`, `over`, `threshold`, `lowest`, `standard`, `itemized`, `each`, `on_return`, `child_amount`, `other_amount`, `used`, `bill`, `state_tax`, `wages`, `state_wages`; `income` of `state_tax_limit_reduced` | money as well. `percent`, `usual`, `children`, `others`, `people`, `days`, `needed`, `window` are numbers. The list is `_MONEY` in `checkup_view.py`; a test puts every param into one kind |
  | the amount of a line in `count_lines` | a whole number, without a dollar sign, where it is shown and where it is typed |
  | `year` of `student_arrival_in_time` | `from_year` |
  | `since`; `treaty`, `residence` | a date; countries |

- The words of the forms come the same way from `tests/forms.fixture.json` (`test_web_forms_codes.py`, `forms-text.test.ts`),
  and there a word whose code nobody sends fails too. Keys, from `i18n/{en,zh}/{forms,cells,reading,paper,export,history,overview}.ts`:

  | Key | What |
  |---|---|
  | `code.<code>` | the refusals of the routes, also those of `PacketError` and `ReviewError` |
  | `by_hand.<code>`, `statement.<code>`, `packet_note.<code>` | an entry for the pen, the name of a page of our own, a note of the packet. A note of the calculator says `note.<code>`; it has a text here too where that one holds for a checkup only (`packetNote` in `components/checkup/words.ts`) |
  | `forms.statement.<code>`, `about.<form>.<line>`, `about.main.<line>` | a sentence on what a page of our own is for, or a line; only those that matter most have one. The line is that of 2025, as in `line.<form>.<line>`; `about.paystub.<line>` stands in its place while a pay stub stands in for the Form W-2, `about.<form>.<line>.<year>` where the amount in it is that of one year |
  | `cell_state.<state>`, `stamp.<reason>`, `check.<part>`, `scope.<code>` | the state of a cell, why a page is stamped, what a check looked at, what is true of every return made here |
  | `line.any.<line>`; `line.<form>.<line>.ask`, `.year` | names of cells that are no amount: for all main forms; for a pair of yes and no; for a year, `{n}` |
  | `pq.<id>.name`, `.prompt`, `.why`, `.column.<column>` | the paper's own questions |
  | `detail.<name>` | a personal detail, by the last part of its name; `forms.detail.<name>` where a place on the paper takes two of them, or one of two |
  | `aid.<page>.<sentence>`, `aid.part.<part>` | a printed sentence in the words of the page (above) |
  | `paper_step.<code>`; `step_value.<param>.<value>`, `step_value.<code>.<param>.<value>` | a step with the paper; a param of it that is a code itself |
  | `past.<code>` | an event of the history |

- A question with `do_not_…` among its options is an election or a treaty claim: each choice has a hint of like length,
  and no text recommends one. Law that is not settled is called the person's own position.
- Server text is codes and parameters, never prose. Official names stay in English beside the Chinese:
  "标准扣除（Standard deduction）". One official name has one Chinese name everywhere (`i18n.test.ts` has the list): Tax Table
  is 税额表, never 税率表, and Publication 519 is 第 519 号出版物.
- Where a value in Latin letters or digits meets a Chinese character, `translate` puts the space; a text does not need one around
  its `{name}`. Sentences are joined with `sentences` (`lib/text.ts`): no space after a Chinese stop.
- One word for one thing, in both languages (`i18n.test.ts` bans the others): tax that the employer sent to the IRS is
  "withheld", 预扣, and line 25a, the W-2 and the practice run each say so once. The menu, the list of parts and the page of
  one thing have one name, and so has the way there: the file is made under "Print and mail". The link above a heading
  (`UpLink`) names the page it leads to, a list as "All documents", and "Back to" stands only where `back` leads to the page
  a person came from.
  An estimate is 估算, to amend is 更正, the return that was sent is 提交, a page that goes along for a treaty is a 声明. Nothing
  speaks of "two totals".
- Plain words for someone who has never filed. No tool, op or pitfall names.

## Look

Sidebar: Home, My returns, Documents, Tax residency, Calculation, History, Settings. Inside a checkup, The return you filed,
A few more questions and Results stand in place of Calculation, then The forms and Print and mail (a new return: the questions,
Calculation and these two); elsewhere Calculation opens the only return that has figures, or a choice of them. Home: the
practice run, a card for each thing that can be started, then recent returns with their real stage. Footer: "Data stays on
this computer". Calm and quiet: system fonts, one accent colour, light and dark, WCAG AA contrast, visible focus, works from
360 px up. An area not built yet says so plainly and is not a dead button. 2026 is labelled "estimate only".
Of the numbered steps the first one with a page has the filled button, the others an outlined one. A drop-down list has its own
arrow (`Select`), because Safari draws its own too low to hit. A fold inside a fold turns only its own arrow (named groups:
`group/more`, `group/items`, `group/before`, `group/steps`).
