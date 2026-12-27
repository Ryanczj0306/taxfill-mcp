"""A return with shares from an employer, from its forms to the file and the steps after it. All data is invented."""
from __future__ import annotations

import io
import re

from forms_client import shares_from_an_employer
from pypdf import PdfReader


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_the_file_says_what_the_pages_say(tmp_path):
    story = shares_from_an_employer(tmp_path)
    story.answer_the_paper()
    view = story.check_all()
    assert "list_of_lots" in [entry["code"] for entry in view["by_hand"] if entry["needed"]]
    cells = {f"{sheet}.{cell['line']}": cell["value"] for sheet, listed in view["cells"].items() for cell in listed}
    # The broker reported the cost of the ten, so it stands as printed: (g) = 2,005 - 2,010 + 5 = 0 (Instructions for Form 8949).
    assert [cells[f"f8949.short_term.1.row01.{column}"] for column in "defgh"] == ["1960.00", "2005.00", "BW", "0.00", "-45.00"]
    assert [cells[f"f8949_2.short_term.1.row01.{column}"] for column in "defgh"] == ["23000.00", "21000.00", "BM", "0.00", "2000.00"]
    assert cells["sched_d.7"] == "1955.00"

    made = story.export(view)
    assert made.status_code == 200, made.text
    reader = PdfReader(io.BytesIO(made.content))
    pages = [flat(page.extract_text()) for page in reader.pages]
    own = next(page for page in pages if "Explanation of the Cost of Shares from an Employer" in page)
    [statement] = view["statements"]
    for text in statement["text"]:
        assert flat(text) in own
    assert own == pages[-1]  # supporting statements go last: Instructions for Form 1040 (2025), p. 67
    ten, lots = (page for page in pages if "Sales and Other Dispositions of Capital Assets" in page and "Short-Term" in page)
    for page, all_printed in ((ten, ("10 sh Example Systems", "1960", "2005", "BW", "(45)")),
                              (lots, ("Example Broker, see attached statement", "23000", "21000", "BM", "2000"))):
        for printed in all_printed:
            assert printed in page, printed

    after = story.steps("file").json()
    [efile] = [step for part in after.values() if isinstance(part, list) for step in part if isinstance(step, dict) and step.get("code") == "efile_lots"]
    assert efile["params"]["url"].startswith("https://www.irs.gov/") and not efile["needed"]
