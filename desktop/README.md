# The TaxFill desktop app

`TaxFill.app` is a window on the same `taxfill web`: a small shell (Tauri, in `shell/`) starts the service with a Python that is
inside the app, shows its page, and stops it when it quits. A person needs no Python, no terminal and no account.
Their guide is [`docs/web-app`](../docs/web-app/GUIDE.md), in Chinese and English; the build puts both texts into `guide.html`, which
is in the app's Help menu and in the dmg. Each language must fit on one printed page.

It is for Macs with Apple silicon and macOS 13.3 or later. **Windows is not verified: nobody has run it on Windows.**

## Build

On a Mac with Apple silicon, with git, [uv](https://docs.astral.sh/uv/), Node 22.12 or newer, Rust 1.91 or newer and the Command
Line Tools:

```bash
uv run --no-project python desktop/build.py     # --work FOLDER for another place than desktop/build
```

It takes about two minutes plus the downloads. The results are `desktop/build/dist/TaxFill.app` (105 MB) and
`TaxFill-<version>-arm64.dmg` (28 MB). In the app, Python itself takes 40 MB, TaxFill with its rules and form maps 32 MB, the other
packages 27 MB (PDFium is 7 MB of that) and the shell 5 MB; 24 MB of all this is byte code. The service
answers half a second after its start, and after one to two seconds the first time. The build works on a copy of the checkout, uncommitted files included,
keeps its caches in the work folder, opens no window and installs nothing. Two builds of the same files with the same tools give
the same app, byte for byte; the dmg differs, probably by the times and ids of its volume.

| Pinned in | What | To renew it |
|---|---|---|
| `python.lock` | Python, from python-build-standalone | another release: its names, and the sha256 from its `SHA256SUMS` |
| `requirements.lock` | the service's packages, as in `uv.lock` | `uv export --frozen --no-header --no-annotate --no-dev --no-emit-workspace --package taxfill-web --format requirements-txt --quiet > desktop/requirements.lock` |
| `build-backend.lock` | what builds our three wheels | `echo hatchling \| uv pip compile - --universal --python-version 3.12 --generate-hashes --no-header --no-annotate -o desktop/build-backend.lock` |
| `shell/package-lock.json`, `shell/Cargo.lock` | the Tauri CLI; the shell's crates | npm, cargo |

`THIRD-PARTY-NOTICES.txt` in the app has the license of everything in it, taken from the packages while building. A few Rust
crates come without one: `LICENCE_FROM` in `build.py` says whose text holds for them, and any other stops the build. The source of the parts under MPL-2.0 is linked there: of certifi, <https://pypi.org/project/certifi/>.

## Test

```bash
uv run pytest desktop/tests                    # TAXFILL_DIST=FOLDER for another place than desktop/build/dist
uv run pytest desktop/tests -m "not network"   # without irs.gov and GitHub
```

The tests take the app out of the dmg and run it hidden, with an empty environment and a new home folder, where it cannot read this
checkout, Homebrew or any other Python. They also kill the shell, kill the service, and start
the app twice. In the end the app must be unchanged: nothing may write into a signed app. No test can see
the print sheet, a dialog, Finder or a file that is dropped on the page: the self-test notes what the shell would have started. The shell's own tests:
`cargo test --locked` in `shell/`, and `TaxFill --self-test FOLDER`, which shows no window.

## Remove

Drag the app to the Trash. What stays is the workspace `~/taxfill-workspace` (the returns, the settings and the downloaded blank forms),
the PDFs saved in Downloads, small files named `org.taxfill.desktop` in `~/Library`,
and small caches that macOS keeps by itself in `/private/var/folders/…/C` and `/T` (`org.taxfill.desktop`, and the same name after
`com.apple.WebKit.GPU+`, `com.apple.WebKit.WebContent+` and `com.apple.WebKit.Networking+`). "Delete all data" in Settings empties the
workspace; the guide says this too. `desktop/build` holds everything that the build made.

## Not signed, not verified

- The app has an ad hoc signature: no paid certificate, no check by Apple. macOS refuses to open a downloaded copy at first; the
  person has to allow it in System Settings > Privacy & Security > "Open Anyway". This follows Apple's description; it has not been
  tried with a downloaded copy. `TAXFILL_SIGNING_IDENTITY="Developer ID Application: …"` signs with a certificate and the hardened
  runtime; that has not been tried, and notarizing is not built.
- Nobody has looked at the visible app yet: every test runs it hidden. The window, the menus, zoom, the dialogs, the guide under Help, the
  print sheet, dropping a file on the page, Finder and opening a link in the browser need one look by a person before a release.
- Not tried: another Mac, an older macOS, an Intel Mac (the app does not run there).
- **Windows: not verified, nobody has run it on Windows.** [`desktop.yml`](../.github/workflows/desktop.yml), started by hand, is meant to build an installer
  there. What the service does without what Windows lacks: it has no owner-only file modes, so the files have the permissions of the
  user's folder; it cannot refuse to open its settings database through a link (`O_NOFOLLOW`); the reader of a PDF has a time limit but
  no memory limit; a second start only ends, and does not bring the window to the front. The shell stops the service by closing its
  standard input, not with Ctrl+C.
