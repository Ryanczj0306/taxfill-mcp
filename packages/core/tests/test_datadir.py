"""datadir resolver tests — the layer that makes an installed wheel self-contained."""
from __future__ import annotations

import importlib

import yaml

import taxfill_core.datadir as dd


def test_env_override_wins(tmp_path, monkeypatch):
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "formpacks").mkdir()
    monkeypatch.setenv(dd.DATA_DIR_ENV, str(tmp_path))
    assert dd.data_root() == tmp_path
    assert dd.knowledge_dir() == tmp_path / "knowledge"
    assert dd.formpacks_dir() == tmp_path / "formpacks"


def test_checkout_resolution_finds_repo_root(monkeypatch):
    # With no override, a dev checkout resolves to the repo root holding both trees.
    monkeypatch.delenv(dd.DATA_DIR_ENV, raising=False)
    root = dd.data_root()
    assert (root / "knowledge").is_dir() and (root / "formpacks").is_dir()


def test_module_reimport_is_stable(monkeypatch):
    monkeypatch.delenv(dd.DATA_DIR_ENV, raising=False)
    importlib.reload(dd)
    assert (dd.data_root() / "knowledge").is_dir()


def _same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return list(a) == list(b) and all(type(x) is type(y) and _same(a[x], b[y]) for x, y in zip(a, b))
    return len(a) == len(b) and all(map(_same, a, b)) if isinstance(a, list) else a == b


def test_read_yaml_gives_the_data_of_pyyamls_own_loader(monkeypatch):
    # Numbers, dates, yes/no words, folded text, order of keys: the figures of the tax years must not depend on the parser.
    files = [*sorted((dd.knowledge_dir() / "federal").glob("*.yaml")), dd.knowledge_dir() / "states" / "ca" / "2025.yaml",
             *sorted((dd.formpacks_dir() / "federal" / "2025").glob("*/pack.yaml"))]
    assert len(files) > 30
    fast = {path: dd.read_yaml(path) for path in files}
    monkeypatch.delattr(yaml, "CSafeLoader", raising=False)
    for path, data in fast.items():
        assert _same(data, dd.read_yaml(path)), path.name
