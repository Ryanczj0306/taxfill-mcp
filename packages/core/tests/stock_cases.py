"""The hand-worked sales of shares from an employer, ``data/hand_cases_stock/``, put into a workspace as a person would: the Forms W-2, 1099-B, 3921 and 3922 as documents, and each question answered only once it is asked, from the page that has
the answer (the broker's supplement, the list of vestings).

They were worked from the official texts by someone who had not seen the calculator (ADR-0003). ``rules.yaml`` has the rules with
their sources. cs01 to cs12 have every line of the return and the papers in words; from cs13 on the papers stand box by box, with
the answers about each sale in ``about_the_sales``, and only the lines that the shares move. cs61 to cs77 were worked by hand from
the same texts too, but by somebody who knew the calculator."""
from __future__ import annotations

import copy
import re
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

import hand_cases
from hand_cases import _a, _Case, _money, _period, amounts
from taxfill_core.compute.lines import form_of
from taxfill_core.compute_return import FactsResult, facts_from_workspace
from taxfill_core.entered_documents import create_document
from taxfill_core.workspace import Workspace

DATA = Path(__file__).parent / "data" / "hand_cases_stock"
PLANS = {"RSU": "rsu", "ESPP": "espp", "NQSO": "option", "ISO": "incentive_option"}
# Told in every case, and said to the calculator by another fact or by none.
_ALWAYS = {"digital_assets": False, "foreign_accounts": False, "estimated_tax_paid": 0, "can_be_claimed_as_dependent": False}
_READ_HERE = re.compile(r"incentive_shares_kept|itemize.*|cash_gifts_to_charity|return_already_sent|other_income|days_in_the_us_\d+|tax_home|treaty_with.*|"
                        r"changed_by.*|amended_before|day_of_the_amended.*|itemized.*|worked_outside.*|discount_is_in_box_1.*|incentive_option_shares.*|other_shares_of_the_same.*")


def ids() -> list[str]:
    """The cases with every line."""
    return [i for i in _all() if "about_the_sales" not in load(i)["facts"]]


def people() -> list[str]:
    """Those with the lines that matter, or with the reason why there is no figure."""
    return [i for i in _all() if "about_the_sales" in load(i)["facts"]]


def _all() -> list[str]:
    return sorted(p.stem for p in DATA.glob("cs*.yaml"))


def load(id_: str) -> dict[str, Any]:
    case = yaml.safe_load((DATA / f"{id_}.yaml").read_text(encoding="utf-8"))
    if isinstance(case["facts"].get("documents"), str):  # "the same as in cs09"
        other = load(case["facts"]["documents"].rpartition(" ")[2])["facts"]
        case["facts"] |= {"documents": other["documents"], "people": other["people"],
                          "answers": {**other["answers"], **case["facts"]["answers"]}}
    return case


class _Stock(_Case):
    def __init__(self, case: dict[str, Any]):
        case = copy.deepcopy(case)
        facts = case["facts"]
        self.lots: list[dict[str, Any]] = []      # rows of the supplement, and of the list of vestings
        self.sold: list[dict[str, Any]] = []      # what the answers about each Form 1099-B are read from, in their order
        self.carried: list[int] = []
        answers = facts["answers"]
        assert all(k in _ALWAYS or _READ_HERE.fullmatch(k) for k in answers), set(answers)
        assert all(answers.get(k, v) == v for k, v in _ALWAYS.items())
        self.all_told = answers
        facts["answers"] = {k: v for k, v in _ALWAYS.items() if k != "foreign_accounts"} | {"foreign_accounts": False}
        self.itin = [i for i, p in enumerate(facts["people"]) if "ITIN" in p["ssn"]]
        for person in facts["people"]:
            person["status"] = _status(person["status"])
            person["citizen_and_resident_of"] = "Brazil"  # without a treaty, as in cs09; the others name no country
        facts["filing_status"] = facts["filing_status"].replace("_", " ")
        super().__init__(case)
        self.answers_of = [dict(a) for a in facts["about_the_sales"]] if "about_the_sales" in facts else self._given()

    def _document(self, d: dict[str, Any]) -> None:
        kind = d["form"]
        if "boxes" in d:
            self.payers.append(d["from"])
            self.documents.append((kind, self._owner(d["for"]), d["boxes"]))
        elif kind.startswith("supplement") and isinstance(d["rows"][0], list):  # cs08: forty lots
            self.lots += [dict(zip(d["row_is"], row)) for row in d["rows"]]
        elif kind.startswith("supplement"):
            self.lots += d["rows"]
        elif kind.startswith("list of vestings"):
            pass  # what is in it stands in the answer about other shares
        elif kind == "return of 2024":
            worked = d["schedule_d"]
            self.carried = [1500, 7800]  # its Capital Loss Carryover Worksheet, lines 8 and 13
            assert (worked["7"], worked["15"]) == (-4500, -7800)
        elif "sections" in d:
            for section in d["sections"]:
                self._sale(d, section, section["8949_box"], {
                    "2_short_term" if section["8949_box"] in "AB" else "2_long_term": True, "1b": "VARIOUS", "1c": "VARIOUS"})
        elif kind == "1099-B":
            self._sale(d, d, None, {f"2_{d['term']}_term": True, "1b": d["box_1b"], "1c": d["box_1c"]})
        else:
            boxes = {}
            labels = d.pop("box_14", None) or d.pop("box_14a", None)
            if labels:
                boxes["14a"] = "; ".join(f"{label} {amount}" for label, amount in labels.items())
            for key, (code, amount) in zip("abcd", (d.pop("box_12", None) or {}).items()):
                boxes[f"12{key}"] = f"{code} {_money(amount)}"
            as_typed = str if kind in ("3921", "3922") else lambda v: v if isinstance(v, str) else _money(v)
            boxes |= {k.removeprefix("box_"): as_typed(v) for k, v in d.items() if k.startswith("box_") and v is not None}
            if kind == "1099-DIV":
                self.payers.append("Sample Fund (invented)")
            else:
                self.payers.append(None)
            self.documents.append((kind, self._owner(d.get("for")), boxes))

    def _sale(self, d: dict[str, Any], row: dict[str, Any], letter: str | None, boxes: dict[str, Any]) -> None:
        name, _, rest = d["box_1a"].partition(" (fictional")
        boxes |= {"1a": name} | {b: _money(row[f"box_{b}"]) for b in ("1d", "1e", "1g") if row.get(f"box_{b}") is not None}
        if row["basis_reported_to_irs"]:
            boxes["12"] = True
        if d.get("box_5_noncovered") or letter in ("B", "E"):
            boxes["5"] = True
        self.payers.append(d["issuer"].partition(" (")[0])
        self.documents.append(("1099-B", "taxpayer", boxes))
        self.sold.append({"own": "bought with own money" in rest, "letter": letter, "name": name, **boxes})

    # ── what a person reads off the papers when asked ────────────────────────
    def _given(self) -> list[dict[str, Any]]:
        out = []
        others = next((v for k, v in self.all_told.items() if k.startswith("other_shares_of_the_same")), None)
        for sale in self.sold:
            if sale["own"]:
                out.append({"share_source": "own_money"})
                continue
            rows = [r for r in self.lots if (
                r["8949_box"] == sale["letter"] if sale["letter"] else sale["1c"] == r["sold"] and sale["1b"] in map(str, r.values()))]
            here: dict[str, Any] = {
                "small_company_shares": False, "loss_in_a_lot": any(r["proceeds"] < r["adjusted_cost"] for r in rows) if rows else None,
                "replacement_shares": _by_day(others), "share_split": 1, "replacement_in_ira": False,
                "grant_work_abroad": next((v for k, v in self.all_told.items() if k.startswith("worked_outside")), False)}
            if rows:
                adjusted = sum(Decimal(str(r["adjusted_cost"])) for r in rows)
                paid = sum(Decimal(str(r.get("paid_per_share", 0))) * r["shares"] for r in rows)
                here |= {"share_source": PLANS[rows[0]["plan"]], "adjusted_cost": _money(adjusted), "taxed_as_pay": _money(adjusted - paid)}
            elif self.all_told.get("discount_is_in_box_1_of_a_W-2") is False:
                here["taxed_as_pay"] = "0"
            out.append({k: v for k, v in here.items() if v is not None})
        return out

    def _profile(self) -> tuple[dict[str, Any], dict[str, Any]]:
        profile, interview = super()._profile()
        if self.itin == [1]:
            spouse = profile["household"]["spouse"]
            spouse |= {"tax_id": _a("999-88-0002"), "us_person": _a(False),
                       "immigration": {"visa_timeline": [_period("H-4", "2020-10-01")]}}
        if self.carried:
            interview["return_answers"] |= dict(zip(
                ("taxpayer.capital_loss_carryover_short", "taxpayer.capital_loss_carryover_long"), map(str, self.carried)))
            interview["return_answers"]["taxpayer.other_items"] = ["capital_loss_carryover"]
        return profile, interview


def _by_day(others: Any) -> dict[str, int] | None:
    """"40 shares on 2025-05-15 (vesting), still held ...": a day and its shares. False: none came."""
    if not others:
        return {} if others is False else None
    found = re.match(r"([0-9]+) shares on ([0-9-]{10})\b", str(others))
    return {found[2]: int(found[1])}


def lots(by_day: Any) -> list[dict[str, str]]:
    """The answer about other shares. 0 stands for none, as a person would say it."""
    return [{"day": str(day), "shares": str(n)} for day, n in (by_day or {}).items()]


def _status(words: str) -> str:
    if words.startswith("lawful permanent resident"):
        return "green card since 2020"
    if found := re.search(r"(F-1|H-1B|H-4)[a-z ]* since ([0-9-]{10})", words):
        return f"{found[1]} since {found[2]}"
    assert words.startswith("U.S. citizen"), words
    return words


def settle(
    case: dict[str, Any], root: Path, *, instead: dict[str, Any] | None = None, change: Callable[[Any], None] | None = None,
) -> tuple[FactsResult, set[str], Workspace]:
    """The case as the calculator sees it: (what came of it, the questions about shares that were asked, the workspace).
    ``instead``: other answers, by question, None for "I don't know". ``change``: something done to the papers before."""
    read = _Stock(case)
    if change is not None:
        change(read)
    ws = Workspace.open(root, read.year)
    profile, interview = read._profile()
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    entered = [create_document(ws, kind=kind, owner=owner, payer=payer or f"Example Payer {i}", boxes=boxes).id
               for i, ((kind, owner, boxes), payer) in enumerate(zip(read.documents, read.payers), 1)]
    sales = [id_ for id_, (kind, *_) in zip(entered, read.documents) if kind == "1099-B"]
    answers = {f"{id_}.{q}": lots(v) if q in ("replacement_shares", "taken_last_year") and v is not None else v for id_, given in zip(sales, read.answers_of)
               for q, v in {"split_in_the_year": False, "taken_last_year": 0, "wash_sale_in_cost": 0, **given, **(instead or {})}.items()}
    about_all = {**hand_cases.ORDINARY, "sold_employer_stock": True, "tax_home_in_us": True, "stay_over_a_year": True,
                 "incentive_shares_kept": case["facts"]["answers"].get("incentive_shares_kept", False), **(instead or {})}
    asked_of_shares: set[str] = set()
    done: set[str] = set()
    while True:
        result = facts_from_workspace(ws, today=hand_cases.DAY[read.year])
        asked = {(p.params["person"], p.params["question"]) for p in result.problems if p.code == "question_open"}
        # two sections of one statement can have the same total
        new = {f"{p.params['person']}.same_document": "different" for p in result.problems if p.code == "possible_duplicate_document"}
        unknown: list[str] = []
        for person, question in sorted(asked):
            key = f"{person}.{question}"
            if person in sales or question in ("sold_employer_stock", "incentive_shares_kept", "stay_over_a_year"):
                asked_of_shares.add(question if person not in sales else f"{sales.index(person) + 1}.{question}")
            source = answers if person in sales else {key: about_all[question]} if question in about_all else {}
            if key in done or key not in source:
                continue
            done.add(key)
            if source[key] is None:
                unknown.append(key)
            else:
                new[key] = source[key]
        if not new and not unknown:
            return result, asked_of_shares, ws
        saved = ws.load_interview()
        saved["return_answers"] |= new
        saved["unknown"] = [*(saved.get("unknown") or []), *unknown]
        ws.save_answers(profile=ws.load_profile(), interview=saved, expected_revision=None)


# ── the keys in the words of hand_cases.compare ──────────────────────────────


def rows_of(done: Any) -> dict[str, dict[str, Any]]:
    """Form 8949 by the letter of its box: the amounts and the texts of its one row, and its totals."""
    out = {}
    for form, ticked in ((f, t) for f in done.forms if form_of(f) == "f8949" for t in done.boxes[f]):
        lines, words = amounts(done, form), done.entries.get(form, {})
        part, _, letter = ticked.partition(".box.")
        assert len({n.split(".")[2] for n in lines if n.startswith(f"{part}.1.")}) == 1
        out[letter.upper()] = {
            **{f"1({n[-1]})": a for n, a in {**lines, **words}.items() if n.startswith(f"{part}.1.")},
            **{f"2({n[-1]})": a for n, a in lines.items() if n.startswith(f"{part}.2.")}}
    return out
