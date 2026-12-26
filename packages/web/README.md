# taxfill-web

The TaxFill app in your browser, in Chinese and English, for people with no AI client. It runs on your own computer:
no account, no cloud, no telemetry, no e-file. Everything it produces is a review draft; you review, sign and file.

TaxFill's only outbound traffic is downloading blank forms from the tax agencies' own sites (or an exact, digest-checked
Internet Archive copy when a state site blocks scripts). The app needs them to fill in the forms and to read a printed PDF,
and asks you first.

> **What this version does.** Creating and deleting returns, questions about your status and days in the U.S. with the
> residency answer, its reasons and sources, typing in the boxes of your tax papers, a checkup of a 2025 federal return
> you have already filed (typed in, or read from its PDF), and a practice run on a made-up person. Where its rules cover
> your facts, it fills in the forms of a 2025 federal return, new or amended, and explains every amount beside the page.
> A couple of whom at least one was no tax resident all year sees the joint return by choice (IRC 6013(g) and (h)) beside the
> returns without it, and decides alone. You check the amounts one by one. Then it makes a PDF to sign and mail; before that, every page says that it is not checked.
> For 2026 it gives an estimate on the same kind of pages, all stamped as not for filing: a pay stub can stand in for a
> W-2 that has not come yet. It leaves out state tax.

## Run it

From PyPI (the [project README](https://github.com/Ryanczj0306/taxfill-mcp#quickstart) says whether a release is out):

```bash
uvx --from 'taxfill-mcp[web]' taxfill web   # --no-browser only prints the address
```

From a source checkout, build the page once (Node 22.12 or newer), then start it:

```bash
uv sync
(cd packages/web/frontend && npm ci && npm run build)   # writes src/taxfill_web/static/
uv run taxfill web
```

The command prints an address that works once. To open the app again, run the command again. Press Ctrl+C to stop.

## What protects it

- It listens on 127.0.0.1, on a random port. There is no option to listen elsewhere.
- The one-time token in the address becomes an HttpOnly, SameSite=Strict cookie and a key that this tab sends with each
  request. Host, Origin and the `X-TaxFill` header are checked before any route runs.
- The browser is started on a private temporary file that leads to the address, so the token is in no command line. If
  the browser cannot open that file, use the printed address.
- A year or return folder that is a link is not listed, so deleting never reaches files outside the workspace.
- The browser sends ids, never paths. Error answers are codes and never repeat what was sent.
- There is no access log. An internal error prints its type and place in the terminal, not its message.

## What it stores

Everything is in your TaxFill workspace (`~/taxfill-workspace` unless you chose another), shared with the CLI and the
MCP server.

| File | Content |
|---|---|
| `<year>/`, `<year>/returns/<id>/` | the returns, in the layout of `taxfill_core.workspace` |
| `profile.json` in a return | your answers: name, birth date, visa history, days, household. The CLI and the MCP server read the year's own return |
| `interview.json` in a return | what the profile has no field for: trips, "I don't know", what only the paper asks (such as the country of your passport) |
| `filed.json` in a return | the amounts and ticked boxes of the return you filed, and what happened since: payments, refund, IRS letters. The PDF itself is not kept |
| `documents/entered/` in a return | the box figures you typed. No SSN, TIN or EIN |
| `review.json` in a return | what you confirmed on the forms, with the amounts it rested on; your own text for Form 1040-X; what you will write by hand; when a PDF was made |
| `<year>/web.sqlite3` | interface state: which kind each return is. No name, SSN, bank number or amount |
| `.web-settings.json` | the language |

What you type for a PDF (SSN or ITIN, address, phone, e-mail, bank account) goes into that PDF and is stored nowhere else.
While the PDF is made, its pages lie in a folder of the return that only you can read; they are overwritten and removed at
once, and after a crash at the next start.

The light or dark choice is a cookie in your browser (`taxfill_theme`), because the app's port changes at each start.

Deleting a return overwrites and removes only that return's files. "Delete all data" in Settings does it for every return, and
removes the settings and the downloaded blank forms; other files in the folder stay. `taxfill purge <year>` removes the whole year. On
SSDs and copy-on-write disks overwriting cannot promise the old blocks are gone; use full-disk encryption.

## Tests

```bash
uv run pytest packages/web/tests
```

The page has its own tests: see `packages/web/frontend/README.md`. Decisions are in
`docs/dev/adr/ADR-0003-local-web.md`, the routes in `docs/dev/WEB_CONTRACT.md`.
