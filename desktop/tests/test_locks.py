"""The locks of the desktop build are up to date, and what the build and the workflow promise is still in them. Needs git and
uv, but no built app."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tomllib
from pathlib import Path

import desktop_build as build
import pytest

from taxfill_web import notices

DESKTOP = Path(__file__).resolve().parents[1]
PYTHON = tomllib.loads((DESKTOP / "python.lock").read_text(encoding="utf-8"))
ARCHIVES = [PYTHON[target][what] for target in ("aarch64-apple-darwin", "x86_64-pc-windows-msvc") for what in ("archive", "licences")]


def test_requirements_lock_is_what_uv_lock_says():
    said = subprocess.run(build.EXPORT, cwd=DESKTOP.parent, capture_output=True, text=True, check=True).stdout
    assert (DESKTOP / "requirements.lock").read_text(encoding="utf-8") == said, "desktop/README.md says how to renew it"


# ── every download is checked ────────────────────────────────────────────────


@pytest.fixture
def maker(tmp_path, monkeypatch):
    """The build, with its commands noted and not run. A download gets some other file."""
    made = build.Build(tmp_path)
    made.commands = []

    def run(*command, **_):
        made.commands.append([str(part) for part in command])
        for option, path in zip(command, command[1:]):
            if option == "-o":
                Path(path).write_bytes(b"another file")

    monkeypatch.setattr(made, "run", run)
    return made


def test_a_file_with_another_checksum_stops_the_build_and_does_not_stay(tmp_path):
    file = tmp_path / "file"
    file.write_bytes(b"right")
    build._check(file, hashlib.sha256(b"right").hexdigest())
    assert file.is_file()
    with pytest.raises(build.BuildError, match="sha256"):
        build._check(file, hashlib.sha256(b"wrong").hexdigest())
    assert not file.exists()


@pytest.mark.parametrize("what", ["archive", "licences"])
def test_python_is_checked(maker, what):
    with pytest.raises(build.BuildError, match="sha256"):
        maker.download(what)
    assert not list((maker.work / "downloads").iterdir())
    command, = maker.commands
    assert command[:command.index("-o")] == ["curl", "-fsSL", "--retry", "3", "--proto", "=https"]
    assert command[-1].startswith("https://github.com/astral-sh/python-build-standalone/releases/download/")


def test_the_crates_in_a_python_package_are_checked(maker):
    lists = maker.site / "some-1.dist-info/sboms"
    lists.mkdir(parents=True)
    (lists / "some.json").write_text(json.dumps({"components": [{
        "name": "a", "version": "1.0.0", "purl": "pkg:cargo/a@1.0.0", "bom-ref": "a", "licenses": [{"expression": "MIT"}],
        "hashes": [{"alg": "SHA-256", "content": "0" * 64}]}]}), encoding="utf-8")
    with pytest.raises(build.BuildError, match="sha256"):
        maker.crates_in_python()
    command, = maker.commands
    assert tuple(command[:len(build.CURL)]) == build.CURL and command[-1].startswith("https://static.crates.io/")


def test_the_packages_are_installed_by_their_hashes_only(maker):
    maker.site.mkdir(parents=True)
    maker.install([Path("own.whl")])
    locked, own = maker.commands
    assert locked[-3:] == ["--require-hashes", "-r", str(DESKTOP / "requirements.lock")]
    assert "--no-index" in own and own[-1] == "own.whl"
    maker.commands.clear()
    maker.wheels()
    builds = [command for command in maker.commands if command[:2] == ["uv", "build"]]
    assert len(builds) == 3 and all(
        "--require-hashes" in command and command[command.index("--build-constraints") + 1] == str(DESKTOP / "build-backend.lock")
        for command in builds)
    needed = re.split(r"\n(?=\S)", (DESKTOP / "build-backend.lock").read_text(encoding="utf-8").strip())
    assert needed and all(re.match(r"\S+==\S+[^\n]*\\\n.*--hash=sha256:[0-9a-f]{64}", one, re.DOTALL) for one in needed)


def test_a_path_of_this_computer_stops_the_build(maker, tmp_path):
    app = tmp_path / "TaxFill.app"
    app.mkdir()
    (app / "clean").write_bytes(b"/usr/lib/libSystem.B.dylib")
    maker.no_own_paths(app)
    (app / "file").write_bytes(b"\0" + str(DESKTOP.parent / "x.py").encode())
    with pytest.raises(build.BuildError, match="file"):
        maker.no_own_paths(app)


def test_the_two_searches_for_license_files_are_the_same():
    assert notices._LICENSE.pattern == build.LICENCE_FILE.pattern and notices._LICENSE.flags == build.LICENCE_FILE.flags


# ── the workflow ─────────────────────────────────────────────────────────────


def test_the_workflow_uses_what_the_others_use_starts_by_hand_and_publishes_nothing():
    folder = DESKTOP.parent / ".github/workflows"
    text, others = (folder / "desktop.yml").read_text(encoding="utf-8"), "".join(
        (folder / name).read_text(encoding="utf-8") for name in ("ci.yml", "release.yml"))
    pins = re.findall(r"uses: .+|(?:node-)?version: \"[\d.]+\"", text)
    assert len(pins) == 14 and not [pin for pin in pins if pin not in others]
    assert "\non:\n  workflow_dispatch:\n\npermissions:\n  contents: read\n" in text and text.count("permissions:") == 1
    assert text.count("persist-credentials: false") == text.count("actions/checkout@") == 2 == text.count("persist-credentials")
    # Every command, so that one that publishes something cannot come in unseen.
    assert re.findall(r"^ +(?:- )?run: (.*)", text, re.MULTILINE) == [
        'rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal',
        "uv run --no-project python desktop/build.py",
        "uv sync && uv run pytest desktop/tests",
        "git config --global core.autocrlf false",
        "rustup toolchain install $env:RUSTUP_TOOLCHAIN --profile minimal",
        "uv run --no-project python desktop/build.py",
    ]
    assert sorted(re.findall(r"uses: ([\w-]+/[\w-]+)@", text)) == [
        "actions/checkout", "actions/checkout", "actions/setup-node", "actions/setup-node", "actions/upload-artifact",
        "actions/upload-artifact", "astral-sh/setup-uv", "astral-sh/setup-uv"]
    assert "secrets." not in text and "github.token" not in text


def test_the_installer_for_windows_says_that_nobody_has_tried_it():
    text = (DESKTOP.parent / ".github/workflows/desktop.yml").read_text(encoding="utf-8")
    assert "not verified: nobody has run it on Windows" in text and "name: TaxFill-Windows-NOT-VERIFIED\n" in text
    assert 'f"{made.stem}-NOT-VERIFIED.exe"' in (DESKTOP / "build.py").read_text(encoding="utf-8")


# ── the shell, in what no test without a visible window can show ─────────────


def test_a_file_can_be_dropped_on_the_page():
    """Tauri's own handler would take it and do nothing. Both windows are made in one place."""
    shell = (DESKTOP / "shell/src/main.rs").read_text(encoding="utf-8")
    assert shell.count("WebviewWindowBuilder::new(") == 1 == shell.count(".disable_drag_drop_handler()")


@pytest.mark.network
def test_python_lock_has_the_checksums_that_its_makers_publish():
    address = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PYTHON['release']}/SHA256SUMS"
    said = subprocess.run(["curl", "-fsSL", address], capture_output=True, text=True, check=True).stdout.splitlines()
    for archive in ARCHIVES:
        assert f"{archive['sha256']}  {archive['name']}" in said
        assert f"cpython-{PYTHON['version']}+{PYTHON['release']}-" in archive["name"]
