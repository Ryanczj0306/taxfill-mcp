#!/usr/bin/env python
"""Build the desktop app: TaxFill.app and its dmg on a Mac, an installer on Windows (not verified: nobody has run it).

    uv run --no-project python desktop/build.py [--work FOLDER] [--only-python]

It needs git, uv, Node with npm, and Rust; on a Mac also the Command Line Tools. Everything is made in the work folder
(desktop/build, which git ignores) from a copy of this checkout, uncommitted files included; the results are in its
`dist`. Nothing is installed, no window opens, nothing is uploaded.

1. The web page and the three wheels, from the copy.
2. Python: the archive of python.lock, without what the service never needs, with the packages of requirements.lock and
   the three wheels in it, and with its byte code, because nothing may write into a signed app.
3. The shell, by the Tauri CLI that desktop/shell/package-lock.json pins, with the guide of docs/web-app in it.
4. The licences of all that is in the app. The build stops when a package has none.
5. Mac: Python goes into Contents/Resources; every program file is signed, from the inside to the outside: ad hoc, or with
   the certificate that TAXFILL_SIGNING_IDENTITY names (not tried: there is none). Then the dmg.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
WINDOWS = sys.platform == "win32"
TARGET = "x86_64-pc-windows-msvc" if WINDOWS else "aarch64-apple-darwin"
MACOS = "13.3"  # the oldest macOS whose own Safari can show the page
WHEELS = ("taxfill-core", "taxfill-web", "taxfill-mcp")
EXPORT = ("uv", "export", "--frozen", "--no-header", "--no-annotate", "--no-dev", "--no-emit-workspace",
          "--package", "taxfill-web", "--format", "requirements-txt", "--quiet")

# What the service never needs, below Python's folder. The rest of the standard library stays.
UNUSED = [f"{'Lib' if WINDOWS else 'lib/python3.12'}/{name}" for name in (
    "site-packages", "config-3.12-darwin", "ensurepip", "idlelib", "lib2to3", "pydoc_data", "test", "tkinter", "turtledemo",
    "turtle.py", "venv")]
UNUSED += ["include", "libs", "Scripts", "tcl", "pythonw.exe", "DLLs/_tkinter.pyd", "DLLs/tcl*", "DLLs/tk*", "DLLs/_test*",
           "DLLs/_ctypes_test.pyd"] if WINDOWS else [
    "include", "share", "lib/lib*", "lib/pkgconfig", "lib/itcl*", "lib/tcl*", "lib/thread*", "lib/tk*",
    "lib/python3.12/lib-dynload/_tkinter.*", "lib/python3.12/lib-dynload/_xxtest*", "lib/python3.12/lib-dynload/xx*"]

# Rust crates that carry no licence file: whose text it is that holds for them, by their repository.
LICENCE_FROM = {
    "https://github.com/dropbox/rust-alloc-no-stdlib": "alloc-no-stdlib",  # the same project
    "https://github.com/servo/stylo": "cssparser",  # MPL-2.0 too, a text without names
    "https://github.com/madsmtm/objc2": HERE / "licences" / "objc2-MIT.txt",  # LICENSE-MIT.txt at commit 7ae07cf7fd23
    "https://github.com/wravery/webview2-rs": HERE / "licences" / "webview2-rs-MIT.txt",  # LICENSE at commit edc2caf88617
}
OTHER_SYSTEMS = {"r-efi", "wasi", "wit-bindgen-rt"}  # crates for firmware and for WebAssembly: in the lists, never in the app
# The same as in taxfill_web/notices.py, which serves an installation without the app; this file cannot import it.
LICENCE_FILE = re.compile(r"(licen[cs]e|copying|notice|copyright|unlicense)([-_.].*)?", re.IGNORECASE)
CURL = ("curl", "-fsSL", "--retry", "3", "--proto", "=https")  # --proto holds for a redirect too
RUNNER = Path("/Users/runner")  # the home folder on GitHub's Macs, where several of the wheels were built too
MACH_O = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf", b"\xce\xfa\xed\xfe")


class BuildError(Exception):
    pass


class Crate(NamedTuple):
    name: str
    version: str
    licence: str
    repository: str
    folder: Path

    def texts(self) -> list[str]:
        return [_text(f) for f in sorted(self.folder.iterdir()) if f.is_file() and LICENCE_FILE.fullmatch(f.name)]


class Build:
    def __init__(self, work: Path) -> None:
        self.work = work
        self.src = work / "src"
        self.python = work / "python"
        self.exe = self.python / ("python.exe" if WINDOWS else "bin/python3")
        self.site = self.python / ("Lib/site-packages" if WINDOWS else "lib/python3.12/site-packages")
        self.dist = work / "dist"
        self.notices = work / "THIRD-PARTY-NOTICES.txt"
        self.guide = self.src / "desktop/shell/ui/guide.html"
        own = {"CARGO_HOME": "cargo", "CARGO_TARGET_DIR": "target", "npm_config_cache": "npm", "UV_CACHE_DIR": "uv"}
        # Nothing of Apple's notary service or of an updater key may reach the Tauri CLI.
        env = {k: v for k, v in os.environ.items() if not k.startswith(("APPLE_", "TAURI_", "PYTHON"))}
        self.env = {**{name: str(work / folder) for name, folder in own.items()}, **env}
        commit = subprocess.run(["git", "log", "-1", "--format=%ct"], cwd=REPO, capture_output=True, text=True, check=True)
        self.env |= {
            "SOURCE_DATE_EPOCH": commit.stdout.strip(), "ZERO_AR_DATE": "1", "PYTHONHASHSEED": "0",
            "MACOSX_DEPLOYMENT_TARGET": MACOS,
            # A Rust program keeps the paths of its sources, for its error messages. The last match counts.
            "CARGO_ENCODED_RUSTFLAGS": "\x1f".join(
                f"--remap-path-prefix={path}={name}" for path, name in (
                    (Path.home(), "/home"), (work, "/build"), (self.env["CARGO_TARGET_DIR"], "/build/target"),
                    (self.env["CARGO_HOME"], "/cargo"))),
        }

    def run(self, *command: object, cwd: Path | None = None, **more) -> subprocess.CompletedProcess:
        name, *rest = map(str, command)
        print("+", Path(name).name, *(a if len(a) < 100 else a[:97] + "..." for a in rest[:12]), flush=True)
        return subprocess.run([shutil.which(name) or name, *rest], cwd=cwd or self.work, env=self.env, check=True, **more)

    # ── 1. the page and the wheels ───────────────────────────────────────────

    def copy_source(self) -> None:
        listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=REPO,
                                capture_output=True, check=True).stdout.decode()
        shutil.rmtree(self.src, ignore_errors=True)
        for name in filter(None, set(listed.split("\0"))):
            if (REPO / name).is_file():
                (self.src / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO / name, self.src / name)

    def wheels(self) -> list[Path]:
        frontend = self.src / "packages/web/frontend"
        self.run("npm", "ci", cwd=frontend)
        self.run("npm", "run", "build", cwd=frontend)
        out = self.work / "wheels"
        shutil.rmtree(out, ignore_errors=True)
        for name in WHEELS:
            self.run("uv", "build", "--wheel", "--package", name, "--out-dir", out, "--python", sys.executable,
                     "--build-constraints", HERE / "build-backend.lock", "--require-hashes", "--quiet", cwd=self.src)
        return sorted(out.glob("*.whl"))

    # ── 2. Python ────────────────────────────────────────────────────────────

    def download(self, what: str) -> Path:
        lock = tomllib.loads((HERE / "python.lock").read_text(encoding="utf-8"))
        name, wanted = lock[TARGET][what]["name"], lock[TARGET][what]["sha256"]
        path = self.work / "downloads" / name
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(name + ".part")
            self.run(*CURL, "-o", part,
                     "https://github.com/astral-sh/python-build-standalone/releases/download/"
                     f"{lock['release']}/{name.replace('+', '%2B')}")
            part.replace(path)
        _check(path, wanted)
        return path

    def make_python(self, wheels: list[Path]) -> None:
        exported = subprocess.run([shutil.which("uv") or "uv", *EXPORT[1:]], cwd=self.src, env=self.env, check=True,
                                  capture_output=True, text=True, encoding="utf-8").stdout
        if exported != (HERE / "requirements.lock").read_text(encoding="utf-8"):
            raise BuildError("requirements.lock is not what uv.lock says; desktop/README.md has the command that renews it")
        shutil.rmtree(self.python, ignore_errors=True)
        with tarfile.open(self.download("archive")) as archive:
            archive.extractall(self.work, filter="data")  # its only folder is python/
        for pattern in UNUSED:
            for path in self.python.glob(pattern):
                shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
        if not WINDOWS:
            for path in list((self.python / "bin").iterdir()):
                if path.name != "python3.12":
                    path.unlink()
            (self.python / "bin/python3.12").rename(self.exe)
        self.install(wheels)
        for info in self.site.glob("*.dist-info"):
            if info.name.startswith("taxfill_"):  # our own wheels: a README and an address nobody needs in the app
                shutil.rmtree(info)
                continue
            for name in ("RECORD", "REQUESTED", "INSTALLER", "direct_url.json", "uv_cache.json"):  # paths of this computer
                (info / name).unlink(missing_ok=True)
        # Unchecked: Python never compares these with the sources, whose times change when the app is copied. (-I would
        # make it ignore PYTHONHASHSEED, on which the order inside some of these files depends.)
        self.run(self.exe, "-B", "-s", "-m", "compileall", "-q", "-f", "--invalidation-mode", "unchecked-hash",
                 "-s", self.python, self.python)

    def install(self, wheels: list[Path]) -> None:
        install = ("uv", "pip", "install", "--python", self.exe, "--target", self.site, "--python-platform", TARGET,
                   "--no-deps", "--only-binary", ":all:", "--link-mode", "copy", "--quiet")
        self.run(*install, "--require-hashes", "-r", HERE / "requirements.lock")
        # taxfill-mcp without `mcp`, which only its server needs: the service starts from its command line.
        self.run(*install, "--no-index", *wheels)
        shutil.rmtree(self.site / "bin", ignore_errors=True)
        (self.site / ".lock").unlink(missing_ok=True)  # uv's own, and everybody may write into it

    # ── 3. the shell ─────────────────────────────────────────────────────────

    def make_shell(self) -> Path:
        shell = self.src / "desktop/shell"
        self.guide.write_text(guide(self.src), encoding="utf-8", newline="\n")
        self.run("npm", "ci", "--ignore-scripts", cwd=shell)
        extra: tuple[object, ...] = ()
        if WINDOWS:  # the installer packs Python and the licences itself
            config = self.work / "windows.json"
            config.write_text(json.dumps({"bundle": {"resources": {
                f"{self.python.as_posix()}/": "python/", self.notices.as_posix(): self.notices.name}}}), encoding="utf-8")
            extra = ("--config", config)
        bundles = Path(self.env["CARGO_TARGET_DIR"]) / "release/bundle"
        shutil.rmtree(bundles, ignore_errors=True)
        self.run("node", "node_modules/@tauri-apps/cli/tauri.js", "build", "--ci", "--bundles", "nsis" if WINDOWS else "app",
                 *extra, "--", "--locked", cwd=shell)
        made = list(bundles.glob("nsis/*.exe" if WINDOWS else "macos/*.app"))
        if len(made) != 1:
            raise BuildError(f"the Tauri CLI made {made}")
        return made[0]

    # ── 4. the licences ──────────────────────────────────────────────────────

    def python_licences(self) -> Iterator[tuple[str, str, list[str]]]:
        """Python itself, with the libraries that are linked into the modules that stayed, and its packages."""
        folder = self.work / "python-licences"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
        tar = Path(os.environ["SystemRoot"], "System32/tar.exe") if WINDOWS else "/usr/bin/tar"  # these two read zstd
        self.run(tar, "-xf", self.download("licences"), "-C", folder, "python/PYTHON.json", "python/licenses")
        about = json.loads((folder / "python/PYTHON.json").read_text(encoding="utf-8"))
        used = {about["license_path"]}
        for variants in about["build_info"]["extensions"].values():
            for module in variants:
                file = module.get("shared_lib")
                if not file or (self.python / Path(file).relative_to("install")).exists():
                    used.update(module.get("license_paths") or ())
        for name in sorted(used, key=lambda name: ("cpython" not in name, name)):
            library = Path(name).name.removeprefix("LICENSE.").removesuffix(".txt")
            yield (f"Python {about['python_version']}" if library == "cpython" else f"{library} (inside Python)",
                   "https://github.com/astral-sh/python-build-standalone", [_text(folder / "python" / name)])
        for info in sorted(self.site.glob("*.dist-info"), key=lambda path: path.name.lower()):
            name, _, version = info.name.removesuffix(".dist-info").rpartition("-")
            files = [f for f in sorted(info.rglob("*")) if f.is_file() and (LICENCE_FILE.fullmatch(f.name) or
                     {"licenses", "license_files"} & {p.name for p in f.relative_to(info).parents})]
            yield f"{name} {version}", f"https://pypi.org/project/{name}/{version}/", [_text(f) for f in files]

    def page_licences(self) -> Iterator[tuple[str, str, list[str]]]:
        """The npm packages in the page, as its own build lists them (vite.config.ts)."""
        listed = (self.src / "packages/web/src/taxfill_web/static/notices-page.txt").read_text(encoding="utf-8")
        for part in re.split(r"^## ", listed, flags=re.MULTILINE)[1:]:
            title, _, text = part.partition("\n")
            name, _, version = title.partition(" (")[0].partition(" - ")
            source = f"https://www.npmjs.com/package/{name}/v/{version}" if version else "https://ui.shadcn.com"
            yield title, source, [text.strip("\n")] if text.strip() else []

    def shell_crates(self) -> list[Crate]:
        """What is linked into the shell. Crates that only run during the build are left out."""
        shell = self.src / "desktop/shell"
        about = json.loads(self.run("cargo", "metadata", "--locked", "--format-version", "1", "--filter-platform", TARGET,
                                    cwd=shell, stdout=subprocess.PIPE, text=True, encoding="utf-8").stdout)
        crates = {p["id"]: p for p in about["packages"]}
        nodes = {n["id"]: n for n in about["resolve"]["nodes"]}
        root = about["resolve"]["root"]
        waiting, seen = [root], set()
        while waiting:
            crate = waiting.pop()
            if crate not in seen and not any("proc-macro" in t["kind"] for t in crates[crate]["targets"]):
                seen.add(crate)
                waiting += [d["pkg"] for d in nodes[crate]["deps"] if any(k["kind"] is None for k in d["dep_kinds"])]
        return [Crate(c["name"], c["version"], c["license"] or "", c["repository"] or "", Path(c["manifest_path"]).parent)
                for c in map(crates.get, seen - {root})]

    def crates_in_python(self) -> list[Crate]:
        """A Python package written in Rust has a list of its crates (sboms/), with checksums, but not their licences."""
        listed = {(c["name"], c["version"]): c for file in self.site.glob("*.dist-info/sboms/*.json")
                  for c in json.loads(file.read_text(encoding="utf-8"))["components"]
                  if c["purl"].startswith("pkg:cargo/") and "file://" not in c["bom-ref"] and c.get("scope") != "excluded"
                  and c["name"] not in OTHER_SYSTEMS}
        folder, out, wanted = self.work / "crates", [], []
        (folder / "unpacked").mkdir(parents=True, exist_ok=True)
        for name, version in listed:
            if not (folder / f"{name}-{version}.crate").is_file():
                wanted += ["-o", folder / f"{name}-{version}.crate",
                           f"https://static.crates.io/crates/{name}/{name}-{version}.crate".replace("+", "%2B")]
        if wanted:
            self.run(*CURL, "--parallel", "--parallel-max", "4", *wanted)
        for (name, version), crate in listed.items():
            file = folder / f"{name}-{version}.crate"
            _check(file, next(h["content"] for h in crate["hashes"] if h["alg"] == "SHA-256"))
            with tarfile.open(file) as archive:
                archive.extractall(folder / "unpacked", filter="data")
            licence = " AND ".join(e.get("expression") or e["license"].get("id") or e["license"]["name"] for e in crate["licenses"])
            source = next((r["url"] for r in crate.get("externalReferences", ()) if r["type"] == "vcs"), "")
            out.append(Crate(name, version, licence, source, folder / "unpacked" / f"{name}-{version}"))
        return out

    def crate_licences(self, crates: list[Crate]) -> Iterator[tuple[str, str, list[str]]]:
        for crate in sorted(crates):
            texts, other = crate.texts(), LICENCE_FROM.get(crate.repository)
            if not texts and isinstance(other, Path) and "MIT" in crate.licence:
                texts = [_text(other)]
            elif not texts and other:
                texts = [t for c in crates if (c.name, c.licence) == (other, crate.licence) for t in c.texts()]
            yield f"{crate.name} {crate.version} ({crate.licence})", f"https://crates.io/crates/{crate.name}/{crate.version}", texts

    def rust_licences(self) -> Iterator[tuple[str, str, list[str]]]:
        yield from self.crate_licences(self.shell_crates())
        sysroot = Path(self.run("rustc", "--print", "sysroot", stdout=subprocess.PIPE, text=True).stdout.strip())
        folders = [sysroot, *(sysroot / "share/doc" / name for name in ("rust", "rustc", "rust/licenses"))]
        yield ("the standard library of Rust", "https://github.com/rust-lang/rust",
               [_text(f) for folder in folders if folder.is_dir() for f in sorted(folder.iterdir())
                if f.is_file() and re.match(r"(COPYRIGHT|LICENSE|MIT|Apache)", f.name) and f.suffix != ".html"])

    def write_notices(self) -> None:
        texts: dict[str, int] = {}
        out = ["TaxFill is made with the work of others. This file lists it, with the licenses.",
               "TaxFill 用到了其他人的作品。本文件列出这些作品和它们的许可证（许可证只有英文原文）。\n",
               "Parts under the Mozilla Public License 2.0 (MPL-2.0), certifi among them, are in the app unchanged. Their source",
               "code is at the address beside each of them.\n"]
        for title, parts in (("Python", self.python_licences()),
                             ("Inside the Python packages (Rust)", self.crate_licences(self.crates_in_python())),
                             ("The page (npm)", self.page_licences()), ("The window (Rust)", self.rust_licences())):
            out.append(f"\n== {title} ==\n")
            for name, source, found in parts:
                if not found:
                    raise BuildError(f"{name} has no licence text ({source}); see LICENCE_FROM in build.py")
                numbers = sorted({texts.setdefault(text, len(texts) + 1) for text in found})
                out.append(f"{name}\n    {source}\n    license text {', '.join(map(str, numbers))}")
        for text, number in texts.items():
            out.append(f"\n\n======== license text {number} ========\n\n{text}")
        self.notices.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
        print(f"  {len(texts)} different licence texts")

    # ── 5. the Mac app and its dmg ───────────────────────────────────────────

    def finish_mac(self, made: Path) -> None:
        app = self.dist / made.name
        shutil.copytree(made, app, symlinks=True)
        resources = app / "Contents/Resources"
        shutil.copytree(self.python, resources / "python", symlinks=True)
        shutil.copy2(self.notices, resources)
        self.no_own_paths(app)
        identity = os.environ.get("TAXFILL_SIGNING_IDENTITY") or "-"
        sign = ["codesign", "--force", "--sign", identity]
        sign += ["--timestamp=none"] if identity == "-" else ["--timestamp", "--options", "runtime"]
        self.run(*sign, *mach_o_files(resources), capture_output=True)  # a line for each on success
        self.run(*sign, app, capture_output=True)
        self.run("codesign", "--verify", "--deep", "--strict", app)

        version = json.loads(self.run("plutil", "-convert", "json", "-o", "-", app / "Contents/Info.plist",
                                      stdout=subprocess.PIPE).stdout)["CFBundleShortVersionString"]
        stage, dmg = self.work / "dmg", self.dist / f"TaxFill-{version}-arm64.dmg"
        shutil.rmtree(stage, ignore_errors=True)
        shutil.copytree(app, stage / app.name, symlinks=True)
        (stage / "Applications").symlink_to("/Applications")
        shutil.copy2(self.guide, stage / "使用说明 Guide.html")
        self.run("hdiutil", "create", "-quiet", "-volname", "TaxFill", "-fs", "HFS+", "-format", "ULMO", "-srcfolder", stage, dmg)
        shutil.rmtree(stage)
        if identity != "-":
            self.run("codesign", "--sign", identity, "--timestamp", dmg)

    def no_own_paths(self, app: Path) -> None:
        homes = {Path.home(), Path(f"~{getpass.getuser()}").expanduser()} - {RUNNER}  # $HOME can name another folder
        own = {str(p).encode() for p in (REPO, self.work, *homes, self.env["CARGO_HOME"], self.env["UV_CACHE_DIR"])}
        bad = [str(f.relative_to(app)) for f in files_of(app) if any(p in f.read_bytes() for p in own)]
        if bad:
            raise BuildError(f"these files have a path of this computer in them: {bad[:10]}")


def guide(repo: Path) -> str:
    """The one-page guide of docs/web-app, both languages in one page that stands alone."""
    page = (repo / "desktop/guide.html").read_text(encoding="utf-8")
    for name in ("GUIDE.zh-CN.md", "GUIDE.md"):
        page = page.replace(f"{{{name}}}", _html((repo / "docs/web-app" / name).read_text(encoding="utf-8")))
    return page


def _html(markdown: str) -> str:
    """The Markdown that the guide uses, and no more: headings, paragraphs, two kinds of list, bold, code and addresses."""
    out = []
    for block in markdown.strip().split("\n\n"):
        text = html.escape(block, quote=False)
        text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
        text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
        text = re.sub(r"&lt;(https://[^ ]+?)&gt;", r'<a href="\1">\1</a>', text)
        if heading := re.match(r"(#+) (.+)", text):
            out.append(f"<h{len(heading[1])}>{heading[2]}</h{len(heading[1])}>")
        elif first := re.match(r"- |\d\. ", text):
            kind = "ul" if first[0] == "- " else "ol"
            items = re.split(r"^(?:- |\d\. )", text, flags=re.MULTILINE)[1:]
            out.append(f"<{kind}>" + "".join(f"<li>{' '.join(item.split())}</li>" for item in items) + f"</{kind}>")
        else:
            out.append(f"<p>{text}</p>")
    return "\n".join(out)


def _check(path: Path, wanted: str) -> None:
    with path.open("rb") as file:
        found = hashlib.file_digest(file, "sha256").hexdigest()
    if found != wanted:
        path.unlink()
        raise BuildError(f"{path.name}: its sha256 is {found}, not {wanted}")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").strip("\n")


def files_of(folder: Path) -> Iterable[Path]:
    return (f for f in sorted(folder.rglob("*")) if f.is_file() and not f.is_symlink())


def mach_o_files(folder: Path) -> list[Path]:
    """The deepest first."""
    def is_program(path: Path) -> bool:
        with path.open("rb") as file:
            return file.read(4) in MACH_O
    return sorted(filter(is_program, files_of(folder)), key=lambda path: -len(path.parts))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--work", type=Path, default=HERE / "build", help="the folder for everything (default: desktop/build)")
    parser.add_argument("--only-python", action="store_true", help="stop when the Python folder is made")
    args = parser.parse_args()
    if not WINDOWS and (sys.platform, os.uname().machine) != ("darwin", "arm64"):
        parser.error("this builds on a Mac with Apple silicon, or on Windows")
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    build = Build(work)
    try:
        build.copy_source()
        build.make_python(build.wheels())
        if args.only_python:
            return 0
        build.write_notices()
        made = build.make_shell()
        shutil.rmtree(build.dist, ignore_errors=True)
        build.dist.mkdir()
        if WINDOWS:
            shutil.copy2(made, build.dist / f"{made.stem}-NOT-VERIFIED.exe")
        else:
            build.finish_mac(made)
    except (BuildError, subprocess.CalledProcessError) as error:
        print(f"desktop/build.py stopped: {error}", getattr(error, "stderr", None) or "", file=sys.stderr)
        return 1
    for path in sorted(build.dist.iterdir()):
        size = sum(f.stat().st_size for f in files_of(path)) if path.is_dir() else path.stat().st_size
        print(f"{path}  {size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
