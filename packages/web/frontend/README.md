# TaxFill web: frontend

The page `taxfill web` serves. Shapes and rules: [WEB_CONTRACT.md](../../../docs/dev/WEB_CONTRACT.md).

```bash
npm ci               # .npmrc turns install scripts off; nothing here needs one
npm run build        # type check, then build into ../src/taxfill_web/static (git-ignored)
npm test             # text keys, helpers and pages against a mocked API
npm run e2e          # the build in Chromium, against a mock server with the real CSP, then against `taxfill web`
```

`e2e/real.spec.ts` starts `taxfill web` from the repo's `.venv` (`uv sync`), or with the Python in `TAXFILL_PYTHON`, on a
temporary workspace.

- Visible text lives in `src/i18n/en.ts` and `zh.ts` only; a test fails on text anywhere else.
- `src/components/ui` holds vendored shadcn/ui components. The dialog uses the browser's own `<dialog>`: Radix's adds a
  `<style>` tag, which the CSP refuses.
- Money stays a string from the server to the screen. Tax logic belongs in `taxfill_core`, never here.
