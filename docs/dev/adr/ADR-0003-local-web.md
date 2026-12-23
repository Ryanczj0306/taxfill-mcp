# ADR-0003: A local web app beside the MCP server

- **Status:** Accepted by the user on 2026-12-21 (the approved plan for `taxfill web`).
- **Scope:** a third front end, `taxfill web`, for people with no AI client: a bilingual (zh / en) app in the
  browser, served from the user's own computer. The MCP server and the CLI keep working unchanged.
- **Tracked in:** [WEB_PROGRESS.md](../WEB_PROGRESS.md), phase by phase, each with its acceptance gate.

## Context

The engine is complete enough to serve a person directly, but three things were built for an agent that supplies
judgment: intake questions are English prose with no control types, no function computes a whole return line by line
(`estimate_refund` is a range), and no function reads a filed PDF back as form lines. A filing year's facts live in
plain files under the workspace, which the MCP tools, the CLI and any later agent all read.

## Decision

1. **Package.** `packages/web` (`taxfill-web`): FastAPI serving a prebuilt React bundle. `taxfill web` imports it
   lazily; the MCP install does not depend on it (`taxfill-mcp[web]`).
2. **Layering.** Routes call `taxfill_core` directly, never the MCP tools. A rule both front ends need lives once, in
   `taxfill_core.service`. New tax logic goes in core, never in a route or in TypeScript.
3. **Storage.** Workspace files stay the source of truth. A SQLite file inside the year folder holds interface state
   only (progress, document hashes); never a name, an SSN, a bank number or an amount. Purging the year removes both.
   *Amended 2026-12-22:* what the person has checked on the forms is not in SQLite, as first planned, but in `review.json` beside
   the answers. To tell what changed since a check, it keeps the checked amounts and what they rested on, and amounts
   belong with the tax files, under their lock, revision and owner-only mode.
4. **Loopback only.** 127.0.0.1, a random port, no option to listen elsewhere. A one-time launch token is exchanged
   for an HttpOnly, SameSite=Strict cookie and a key that the page sends in a header, because a browser shares cookies
   between the ports of 127.0.0.1. The browser command is given a private redirect file, never the token. Host and Origin are checked, CORS is off, the CSP allows only this origin,
   responses are `no-store`, there is no access log, and errors never echo input.
5. **No paths from the browser.** The client sends ids; the server chooses every path. An imported PDF is read in a
   separate process with a time limit and size and page caps; it is held in memory only and never written to disk.
6. **Printed forms.** *Added 2026-12-22.* A tax ID, an address or a bank account is typed at the export, goes into the PDF and is
   stored nowhere. A PDF is handed out without a stamp only when the person has checked every item, no check failed and the
   year's forms are final; else every page says that it is a draft. The app never signs and never sends.
7. **Promises kept.** No accounts, cloud, telemetry, CDN, web font or e-file. The only outbound traffic is the
   download of official blank forms. An AI feature would need its own ADR and an explicit opt-in.

## Rules for what the app may say

- No recomputed refund while residency is undetermined, or for facts outside the calculator's stated scope. "Cannot
  determine", naming the missing fact, is a normal answer.
- A pass reads "no mismatch found", never "correct" or "ready to file".
- Federal-only totals say so. As filed, IRS-adjusted, recomputed, and already paid or refunded are separate amounts.
- FICA withheld in error is its own finding, outside the income-tax difference.
- An election (First-Year Choice, section 6013) is explained and never made for the user.
- A planning-only year gives estimates and stamped rehearsals, never a filing form.

## Verification rule

`compute_return` may not supply its own `independent` values: a check fed by the same calculation proves nothing.
Its acceptance cases are worked by hand from the official instructions, with the working recorded beside the test.

## Consequences

- KG8 (ADR-0001: pack-path output frozen 2026-12-01 to 2027-04-15) holds. `golden_pack_path.py --check` and
  `golden_snapshots.py --check` must pass at every phase.
- The MCP tool count stays 23 and the op count stays as pinned; the app adds routes, not tools.
- A release gains a third distribution and a Node build step. The user holds the PyPI and signing steps.
- The workspace now has concurrent writers, hence its atomic writes, lock and owner-only modes.
