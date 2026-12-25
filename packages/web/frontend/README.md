# TaxFill web: frontend

The page `taxfill web` serves. Shapes and rules: [WEB_CONTRACT.md](../../../docs/dev/WEB_CONTRACT.md).

```bash
npm ci               # .npmrc turns install scripts off; nothing here needs one
npm run build        # type check, then build into ../src/taxfill_web/static (git-ignored)
npm test             # text keys, helpers and pages against a mocked API
npm run e2e          # the build in Chromium and WebKit, against a mock server with the real CSP and against `taxfill web`
```

The e2e tests need `npx playwright install chromium webkit` once; `npm run e2e -- --project=webkit` runs one engine. The
specs that use `e2e/real-server.ts` start `taxfill web` from the repo's `.venv` (`uv sync`), or with the Python in
`TAXFILL_PYTHON`, on a temporary workspace. Those that read a PDF or fill in the forms need the official blank forms in
`TAXFILL_BLANKS_CACHE` and are skipped without it.

- Visible text lives in `src/i18n` only: `en.ts` and `zh.ts`, split by area under `en/` and `zh/`. A test fails on text
  anywhere else. `zh/printed.ts` translates the names printed beside the boxes of a form.
- `tests/backend.fixture.json` lists what the backend can send, and a test fails when one of them has no text. After a
  change in the backend: `.venv/bin/python packages/web/tests/test_web_text_codes.py --write` from the repo root.
  `tests/forms.fixture.json` does the same for the forms, and `tests/forms-routes.fixture.json` holds real answers of their
  routes: `test_web_forms_codes.py` and `test_web_forms_fixtures.py` beside it renew them with `--write`.
- `tests/fake-return.ts` stands in for the questionnaire and documents routes, here and in the e2e mock server. It
  knows no tax rule: its conclusions are samples.
- `src/lib/webkit.ts` does two things about the focus that Safari leaves out. A new control needs nothing for it.
- `src/components/ui` holds vendored shadcn/ui components. The dialog uses the browser's own `<dialog>`: Radix's adds a
  `<style>` tag, which the CSP refuses.
- Money stays a string from the server to the screen. Tax logic belongs in `taxfill_core`, never here.
