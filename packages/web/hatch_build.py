"""Hatchling build hook: no taxfill-web distribution without the built frontend.

The build is git-ignored, so a forgotten `npm run build` would otherwise give a wheel with no page in it. An editable
install (`uv sync`) is left alone: the app then says that its page is not built.
"""
from __future__ import annotations

import re
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if version == "editable":
            return
        static = Path(self.root) / "src" / "taxfill_web" / "static"
        index = static / "index.html"
        named = re.findall(r'(?:src|href)="/([^"]+)"', index.read_text(encoding="utf-8")) if index.is_file() else []
        missing = [name for name in named if not (static / name).is_file()]
        if not named or missing:
            raise RuntimeError(
                f"build aborted: the taxfill-web page is not built (static/ lacks {missing or 'index.html'}); run "
                "`npm ci && npm run build` in packages/web/frontend"
            )
