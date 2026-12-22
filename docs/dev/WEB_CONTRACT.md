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
  routes/*.py   one APIRouter per area, thin: parse, call core, shape
  practice.py   the practice run's synthetic person, computed through taxfill_core
  static/       the built frontend (git-ignored; a wheel artifact)
packages/web/hatch_build.py            stops a wheel or sdist build that has no built frontend
packages/web/frontend/                 Vite + React + TypeScript + Tailwind + shadcn/ui (components vendored)
packages/web/frontend/e2e/             Playwright: app.spec.ts on a mock server, real.spec.ts on `taxfill web` itself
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
| `GET /api/returns` | `[{id, year, return_id, kind, stage, updated}]`, kind: new, checkup, amend |
| `POST /api/returns` `{year, kind}` | the new row |
| `DELETE /api/returns/{id}` | 204; purges that return's files only (`Workspace.purge_return`) |
| `GET, PUT /api/settings` | `{language: "zh" or "en" or null}` (null: follow the browser) |
| `GET /api/practice` | the synthetic person, documents, computed lines and sources; writes nothing |

- `GET /api/app`: `{"version": "0.1.0", "years": [{"year": 2026, "status": "planning_only"}, {"year": 2025, "status":
  "filing"}], "workspace": "~/taxfill-workspace"}`, newest year first.
- A return row is `{"id": "r_...", "year": 2025, "return_id": "default", "kind": "new", "stage": "empty", "updated":
  "2026-12-21T10:00:00-05:00" or null}`. `POST` answers 201. The list is newest first and includes returns the CLI or an
  MCP agent made (kind `new`). A `new` return takes the year's `default` return, the one those programs open, when it is
  free; every other return gets an id such as `checkup-1`. A planning-only year accepts only `new`.
- A year folder, `returns` folder or return folder that is a link is neither listed nor deleted, and nothing is created
  in it (409): a purge would destroy files outside the workspace.
- `web.sqlite3` is written only under the year's lock. A list opens it read-only; a create replaces an unusable one.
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

One fictional story, 2025: Alex Sample, single, on H-1B since at least 2023 and in the US since 2017, files Form 1040 with one
W-2. The filed copy carried $6,200 of withholding; the W-2 says $6,800. Every figure and the identity result come from
`taxfill_core` when the route is called; the as-filed column is the story's input. It writes nothing.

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

Pages: `#/returns/<id>` (overview with real progress), `#/returns/<id>/identity`, `#/returns/<id>/documents`. The
sidebar's Identity and Documents open the only or latest return, or a picker.

### Where things are kept

- Answers go into the profile (`Workspace.save_profile` with `expected_revision`, provenance user-stated), so the CLI
  and the MCP server see them. Nothing the profile already holds, from any program, is dropped or restated.
- What the profile cannot hold goes into owner-only JSON beside it, written by core through the same lock and atomic
  write, never into SQLite: `interview.json` (trips, "I don't know" marks) and `documents/entered/<doc id>.json` (box
  values). Each has a `schema`; a newer one is refused. `purge_return` removes both.
- New core modules: `presence.py` (trips to day counts, first day present), `entered_documents.py` (store, list,
  delete, check). An entered document also has its row in `profile.income_documents` (kind, `have`, file, owner).

### Interview

The server owns the questions; the page renders controls. No tax rule is written in TypeScript or in a route: which
question is open comes from `intake_checklist` and `classify_person`, and the conclusion is theirs unchanged.

| Route | Result |
|---|---|
| `GET /api/returns/{id}/interview` | `Interview` |
| `PUT /api/returns/{id}/answers` `{question, state, value?, revision}` | `Interview`; 409 `changed_elsewhere` when the revision is old |

```
Interview = {"revision": "...", "year": 2025,
  "steps": [{"id": "status" | "presence" | "household" | "states" | "documents" | "earlier", "state": "todo" | "started" | "done"}],
  "questions": [Question], "conclusion": Conclusion, "handled_later": ["tax_id", "address", "bank_account", ...]}
Question = {"id": "visa_periods", "person": "taxpayer" | "spouse", "step": "status", "control": Control,
  "state": "open" | "answered" | "unknown", "value": ... or null, "needed": bool,
  "options"?: [code], "min"?, "max"?, "years"?: [2025, 2024, 2023], "computed"?: {...}}
Conclusion = {"status": "resident" | "nonresident" | "dual_status" | "undetermined", "return_form": "1040" | "1040-NR"
  | "dual_status" | "undetermined", "definitive": bool, "supported": bool, "reason_codes": [code],
  "facts": {...numbers the reasons use: exempt years, weighted days...}, "missing": [{"question": id, "year"?: n}],
  "citations": [Citation]}
```

`state` in the PUT is `answered`, `unknown` or `clear`. "I don't know" is a real answer: it is kept, it is not asked
again on every visit, and the conclusion names it as missing where it matters. A question the facts make pointless is
not in the list; its stored answer is kept and comes back when it matters again.

| Control | Value |
|---|---|
| `yes_no`, `choice`, `date`, `integer`, `country`, `text` | `true`, a code, ISO date, number, ISO 3166 alpha-2 code, string |
| `visa_periods` | `[{"status": "F-1", "activity": "student" or null, "start": date, "end": date or null}]` |
| `presence` | `{"trips": [{"left": date, "returned": date or null}], "no_trips": bool, "day_counts": {"2024": 300}}`; `computed`: `{"2025": {"days": 351, "first_day": date or null, "source": "trips" or "stated"}}` |
| `state_periods` | `{"lived": [{"state", "start", "end"}], "worked": [{"state", "start", "end", "remote"}]}` |
| `dependents` | `[{"name", "relationship", "born", "has_ssn", "us_status"}]`, `[]` for none |
| `filed_forms` | `{"2024": "1040" or "1040-NR" or "dual_status" or "not_filed" or "unknown"}` |

Presence: from the first entry onward a person is in the US except for the trips. The day of leaving and the day of
coming back both count as days in the US. `years` always holds the tax year, the two before it and every year touched
by an F or J period, because the engine needs them all. A stated count wins over the trips and says so.

Text keys: `q.<id>.prompt`, `q.<id>.help`, `q.<id>.why`, `q.<id>.option.<code>`, `reason.<code>`; `.spouse` variants
where the wording differs. SSN, address and bank account are not asked in P2; the page says when they will be.

### Documents

| Route | Result |
|---|---|
| `GET /api/document-kinds` | `[{"kind": "W-2", "title", "source_url", "boxes": [{"key", "label", "type", "required"}]}]` from `DOC_SPECS`, without SSN, TIN and EIN boxes |
| `GET /api/returns/{id}/documents` | `[Document]` and the engine's required documents with their status |
| `POST /api/returns/{id}/documents` `{kind, owner, payer, boxes}` | 201 `Document` |
| `PUT`, `DELETE /api/returns/{id}/documents/{doc_id}` | `Document` (body has `revision`), 204 |

```
Document = {"id": "d_...", "kind": "W-2", "owner": "taxpayer" | "spouse" | "joint", "payer": "Example LLC",
  "boxes": {"1": "68000.00"}, "revision": "...", "missing": ["2"], "checks": [{"code": "...", "boxes": ["4"], "params": {}}]}
```

First: W-2, 1042-S, 1099-INT, 1099-DIV, 1099-B, with bilingual box names. Other kinds in `DOC_SPECS` are offered with
the printed English label. An empty box is "not entered", never zero. `checks` are arithmetic oddities to look at
again (for example W-2 box 4 far from 6.2% of box 3); they never say a document is right. Copy the printed figure.

## Text

- Every visible string is a key in `frontend/src/i18n/{zh,en}.ts`; both must have the same keys (a test fails
  otherwise). Server text is codes and parameters, never prose. Official names stay in English beside the Chinese:
  "标准扣除 (Standard deduction)".
- Plain words for someone who has never filed. No tool, op or pitfall names.

## Look

Sidebar: Home, My returns, Documents, Identity, Calculation, History, Settings. Home: four cards (2026 return, 2025
checkup, amend an earlier return, practice run), then recent returns with their real stage. Footer: "Data stays on
this computer". Calm and quiet: system fonts, one accent colour, light and dark, WCAG AA contrast, visible focus, works
from 360 px up. An area not built yet says so plainly and is not a dead button. 2026 is labelled "estimate only".
