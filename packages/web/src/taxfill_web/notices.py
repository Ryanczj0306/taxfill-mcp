"""The licenses of the work of others in the app: the packages in the page, and the Python packages."""
from __future__ import annotations

import re
import sys
from importlib.metadata import distributions
from pathlib import Path

PAGE_NOTICES = "notices-page.txt"  # `npm run build` writes it into static/
APP_NOTICES = "THIRD-PARTY-NOTICES.txt"  # the desktop app has one file for everything, beside its Python folder
# The same as in desktop/build.py, which makes the app's file.
_LICENSE = re.compile(r"(licen[cs]e|copying|notice|copyright|unlicense)([-_.].*)?", re.IGNORECASE)


def _python() -> list[str]:
    """Of each package installed here beside TaxFill, the license files that came with it."""
    out = {}
    for package in distributions():
        name = str(package.metadata["Name"])
        if name.startswith("taxfill"):
            continue
        texts = []
        for file in package.files or ():
            if ".dist-info" in file.parts[0] and (_LICENSE.fullmatch(file.name) or "licenses" in file.parts[1:-1]):
                try:
                    texts.append(file.read_text(encoding="utf-8").strip())
                except (OSError, ValueError):
                    pass
        named = package.metadata.get("License-Expression") or package.metadata.get("License") or ""
        title = f"## {name} - {package.version}" + (f" ({named})" if 0 < len(named) < 60 else "")
        out[name.lower()] = "\n\n".join([title, *texts])
    return [out[name] for name in sorted(out)]


def notices(static_dir: Path) -> str:
    try:
        return (Path(sys.prefix).parent / APP_NOTICES).read_text(encoding="utf-8")
    except (OSError, ValueError):
        pass
    try:
        page = (static_dir / PAGE_NOTICES).read_text(encoding="utf-8").strip()
    except OSError:
        page = ""
    return "\n\n".join(filter(None, [page, "# Python packages", *_python()])) + "\n"
