# taxfill-web

The TaxFill app in your browser, in Chinese and English, for people with no AI client. It runs on your own computer:
no account, no cloud, no telemetry, no e-file. Everything it produces is a review draft; you review, sign and file.

TaxFill's only outbound traffic is downloading blank forms from the tax agencies' own sites (or an exact, digest-checked
Internet Archive copy when a state site blocks scripts). This version of the app does not download any.

> **What this version does.** A start page, creating and deleting returns, a practice run on a made-up person (as filed
> beside recomputed, with the source of each line), the language and the look. It does not read your documents or
> prepare your return yet; its Documents, Identity, Calculation and History pages say so.

## Run it

```bash
uvx --from 'taxfill-mcp[web]' taxfill web   # --no-browser only prints the address
```

From a source checkout, build the page once (Node 22 or newer), then start it:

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
| `<year>/web.sqlite3` | interface state: which kind each return is. No name, SSN, bank number or amount |
| `.web-settings.json` | the language |

The light or dark choice is a cookie in your browser (`taxfill_theme`), because the app's port changes at each start.

Deleting a return overwrites and removes only that return's files. `taxfill purge <year>` removes the whole year. On
SSDs and copy-on-write disks overwriting cannot promise the old blocks are gone; use full-disk encryption.

## Tests

```bash
uv run pytest packages/web/tests
```

The page has its own tests: see `packages/web/frontend/README.md`. Decisions are in
`docs/dev/adr/ADR-0003-local-web.md`, the routes in `docs/dev/WEB_CONTRACT.md`.
