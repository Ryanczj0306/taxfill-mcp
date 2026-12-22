# TaxFill web: interface contract

Binding for everyone building the app. Change this file in the same commit as the code that needs the change.
Rules and reasons: [ADR-0003](adr/ADR-0003-local-web.md).

## Layout

```
packages/web/pyproject.toml            taxfill-web; deps: taxfill-core==0.1.0, fastapi, uvicorn, python-multipart
packages/web/src/taxfill_web/
  app.py        create_app(root: Path, token: str, *, port: int) -> FastAPI   (no globals, no import-time state)
  launch.py     run(root, *, open_browser=True): random port on 127.0.0.1, token, uvicorn with the access log off
  security.py   the middleware: Host, Origin, session cookie, X-TaxFill header, response headers, error shape
  store.py      SQLite interface state inside the year folder
  routes/*.py   one APIRouter per area, thin: parse, call core, shape
  practice.py   the practice run's synthetic person, computed through taxfill_core
  static/       the built frontend (git-ignored; a wheel artifact)
packages/web/frontend/                 Vite + React + TypeScript + Tailwind + shadcn/ui (components vendored)
packages/web/tests/                    pytest
```

`taxfill web [--no-browser]` lives in `taxfill_mcp/cli.py`, imports `taxfill_web` lazily, honours `--root`, and
without the package prints how to install it. It has no option for a host.

## HTTP

- Launch URL `http://127.0.0.1:<port>/#t=<token>`: the token is in the fragment, so it never reaches a log or a Referer.
  The page POSTs it to `/api/session`, gets the cookie, and removes it from the address bar. A token works once; the
  terminal command is how to get a new one.
- Everything under `/api` except `POST /api/session` needs the cookie. Every non-GET also needs the header
  `X-TaxFill: 1` and an Origin equal to this origin. Host must be exactly `127.0.0.1:<port>`.
- Errors: `{"error": {"code": "...", "params": {...}}}`. `code` is a stable id the client translates. Never an input
  value, a local path or a traceback; validation errors carry field paths only.
- Money is a decimal string ("6800.00"); dates are ISO; ids are opaque. JSON only, except file import.
- Headers on every response: the CSP from the ADR (no inline script or style), `Cache-Control: no-store`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`.

| P1 route | Result |
|---|---|
| `POST /api/session` `{token}` | 204 + cookie |
| `GET /api/app` | version, supported years, each with `filing` or `planning_only`, workspace shown with `~` |
| `GET /api/returns` | `[{id, year, return_id, kind, stage, updated}]`, kind: new, checkup, amend |
| `POST /api/returns` `{year, kind}` | the new row |
| `DELETE /api/returns/{id}` | 204; purges that return's files |
| `GET, PUT /api/settings` | `{language: "zh" or "en" or null}` (null: follow the browser) |
| `GET /api/practice` | the synthetic person, documents, computed lines and sources; writes nothing |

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
