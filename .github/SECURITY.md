# Security policy

taxfill handles the most sensitive documents most people own — SSNs, wages,
addresses, bank accounts — so this file states plainly what the tool does with
them, what it promises, and where to report a problem.

## Reporting a vulnerability

Use **GitHub private vulnerability reporting** on this repository (Security →
"Report a vulnerability"). Please do not open a public issue for anything that
could expose user data. You should hear back within a week; fixes for anything
that leaks PII take priority over all feature work.

## Threat model (what taxfill is and is not)

- **100% local.** The engine, the MCP server, the CLI and the web app run on your machine.
  There are no accounts, no cloud, no telemetry, and no logs kept by the tool
  itself. The **only** outbound traffic is downloading blank official form
  PDFs from the tax agencies' own sites (`fetch_blank`; the web app asks first) — or, when a state host refuses
  scripted downloads, an exact Internet Archive copy of that same URL, used only
  if its bytes match the pinned SHA-256 — which sends nothing about you.
- **The web app answers only this computer.** `taxfill web` (in development, not
  released) listens on 127.0.0.1, on a random port, with no option to listen
  elsewhere. Its address carries a token that works once and becomes an HttpOnly,
  SameSite=Strict cookie and a second key that only the page holds, because browsers
  send a 127.0.0.1 cookie to every other local server too. The browser is started on
  an owner-only temporary file, so the token is not in a command line that other
  users of the computer can read. Every request's Host, and every write's Origin and
  `X-TaxFill` header, are checked, so another web page cannot read or change
  anything through it. The page loads nothing from other sites, answers are not
  cached, there is no access log, and errors are codes that never repeat what
  was sent. It does not protect against other programs running under your own
  user account: those can read the workspace files anyway.
- **The Mac app is the same service in a window of its own** (not released). Its page
  cannot call the app. It reaches it only through a few exact addresses: print, show the
  saved file, open an https link in your browser. The window keeps no cookies or storage
  after it closes. The app is not notarized by Apple.
- **Your agent is part of the picture.** taxfill is driven by an AI agent over
  MCP or a shell. Anything a tool RETURNS — results, and especially error
  messages — lands in that agent's transcript, which the client may log or
  sync. That is why error text is treated as an exfiltration surface (below).
- **Paper only.** Nothing is e-filed and nothing is transmitted to the IRS or
  any state. Output is a PDF you review, sign and mail.

## Where your data lives

Everything taxfill writes lives under **one directory you own**:

| What | Where |
|---|---|
| The resumable workspace (profile.json with SSN/address, source documents, RECONCILIATION.md, and the filled drafts the agent writes to its `drafts/` folder — `fill_form` writes wherever its `out_path` points, and the skill files point it there) | `~/taxfill-workspace/<year>/` — override with the `TAXFILL_WORKSPACE` env var; an existing `./taxfill-workspace` from an earlier release keeps working |
| Answers and document figures typed into the web app: `profile.json`, `interview.json` (trips, "I don't know", what only the paper asks), `filed.json` (the amounts and ticked boxes of the return you filed, and what happened since: payments, refund, IRS letters; a PDF you choose is read in memory and not kept), `review.json` (what you confirmed on the forms, with the amounts it rested on, and when a PDF was made) and `documents/entered/` (box amounts and payer names; text shaped like an SSN, TIN or EIN is refused), owner-only | the return's folder in that workspace; purging or deleting the return removes them |
| Cached **blank** form PDFs (public documents, no PII) | `<repo>/.cache/blanks` from a checkout; `<workspace root>/.cache/blanks` from an installed wheel; override with `TAXFILL_BLANKS_CACHE` |
| The web app's own state: which kind each return is, and the language. No name, SSN, bank number or amount | `<year>/web.sqlite3` and `.web-settings.json` in the workspace |
| The SSN or ITIN, address, phone, e-mail and bank account typed into the web app for a PDF | in that PDF, which your browser or the Mac app saves, and nowhere else. While it is made, its pages pass through an owner-only folder of the return, overwritten and removed at once (after a crash, at the next start) |

The server, the CLI and `taxfill purge` resolve the workspace through the same
function, so what one writes the others can always find.

## Deleting your data

`taxfill purge <year>` overwrites every file's bytes before unlinking, then
removes the year's directory. **The honest caveat:** on copy-on-write
filesystems (APFS, Btrfs, ZFS) and wear-leveled SSDs the original blocks can
survive the overwrite — treat purge as best-effort sanitization, and use full-
disk encryption if the threat you care about is physical access to the drive.
Deleting a return in the web app does the same to that return's files only;
the language setting is outside every year, so a purge leaves it. "Delete all
data" in its Settings deletes every return, the settings and the downloaded blank
forms; other files in the folder, and the PDFs you saved, stay.

## PII in error messages

Error text travels farther than any other output, so:

- identifier-shaped content (SSN/ITIN patterns, 6+-digit runs) is **redacted**
  before an error echoes a submitted value — one shared implementation
  (`taxfill_core.redact`) serves the engine's own errors and the CLI, under
  test either way;
- pydantic validation errors over MCP report field paths and messages only,
  never input values;
- the verifier's check details never echo identifying values (tested).

Names and addresses are not pattern-redactable; the rule for those is simpler —
they are never echoed into an error at all. If you find a path where any of
this fails, that is exactly what the reporting channel above is for.

## Dependencies

Runtime dependencies are deliberately few (`certifi`, `pydantic`, `pypdf`,
`pypdfium2`, `PyYAML`, `mcp`) and pinned by `uv.lock`; the packaging CI job installs the
built wheel into a clean environment on every push. The web app adds `fastapi`,
`uvicorn` and `python-multipart`, only with the `taxfill-mcp[web]` extra; FastAPI
is held below 0.142, the first version with tracing built in. Its page is built
from `package-lock.json` with install scripts off.
