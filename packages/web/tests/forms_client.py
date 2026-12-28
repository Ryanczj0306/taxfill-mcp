"""The forms over HTTP, the way the page does it. All people and numbers are invented."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from checkup_client import ABROAD, FROM_OCTOBER, GATE, SENT, W2, Checkup, a_couple, answer_rest

SSN, ACCOUNT, STREET, PHONE, EMAIL = "999-88-4586", "0099417722", "77 Quagmire Row", "555-0142", "quillon@example.com"
PERSONAL = {
    "people": {"taxpayer": {"first": "Quillon", "last": "Zyzzyva", "tax_id": SSN, "occupation": "Beekeeper", "ip_pin": ""}},
    "address": {"street": STREET, "city": "Springfield", "state": "IL", "zip": "62704"}, "phone": PHONE, "email": EMAIL,
    "bank": {"routing": "123456780", "account": ACCOUNT, "kind": "checking"}}
# What must not be found anywhere afterwards. The name stands in the questionnaire, where the person typed it.
SECRETS = (SSN, SSN.replace("-", ""), ACCOUNT, STREET, PHONE, EMAIL, "Beekeeper", "123456780")
# An ordinary answer to each question of the paper.
ORDINARY: dict[str, Any] = {
    "digital_assets": False, "main_home_in_us": True, "separated_from_spouse": False, "spouse_has_tax_id": True, "citizenship": "NP",
    "spouse_died_on": "2025-05-05", "relationship_word": "Cousin", "full_time_student": False, "permanently_disabled": False,
    "foreign_account_countries": [{"country": "CN"}],
    "schools": [{"name": "Example University", "address": "1 College Way, Springfield, IL 62704", "form_1098t": True, "form_1098t_before": False}],
    "tax_residence": "CN", "green_card_applied": False, "us_citizen_before": False, "green_card_before": False,
    "visa_on_last_day": "F-1", "visa_changes": [], "visits": [{"entered": "2023-08-15"}], "last_return": [],
    "treaty_taxed_abroad": False, "treaty_competent_authority": False, "last_entry": [{"visa": "F-1", "entered": "2023-08-15"}],
    "passport_country": "CN", "green_card_steps": False, "arrived_to_study_on": "2023-08-15", "treaty_claimed_before": False,
    "school": [{"name": "Example University", "address": "1 College Way, Springfield, IL 62704", "phone": "555-0100"}],
    "program_director": [{"name": "Pat Example", "address": "1 College Way, Springfield, IL 62704", "phone": "555-0101"}],
    "services_described": "Teaching assistant in a laboratory course", "dependents_changed": False,
    "change_reason": "I copied the wrong amount of tax withheld.", "treaty_months_claimed": [{"article": "20", "months": 24}],
}


class Forms(Checkup):
    """``kind`` "new" by default. ``goal`` None is that of the kind."""

    def __init__(self, root: Path, client=None, kind: str = "new", year: int = 2025) -> None:
        super().__init__(root, client, kind, year)

    def forms(self, goal: str | None = None) -> dict:
        """Skipped where the official blanks are not cached, as on a new clone."""
        path = f"forms{f'?goal={goal}' if goal else ''}"
        response = self.send("GET", path)
        if response.status_code == 422 and response.json()["error"]["code"] == "blank_needed":
            pytest.skip(f"not cached: {response.json()['error']['params']['forms']}")
        return self.get(path)

    def picture(self, view: dict, sheet: str, page: int = 1, **query: Any):
        query = {"goal": view["goal"], "figures": view["figures"], **query}
        return self.client.get(f"{self.url}/forms/{sheet}/{page}", params=query)

    def mark(self, view: dict, items: list[dict], checked: bool = True, **more: Any):
        return self.send("PUT", "forms/checked", {
            "goal": view["goal"], "items": items, "checked": checked, "revision": view["revision"], **more})

    def reply(self, question: str, value: Any = None, *, person: str = "taxpayer", state: str = "answered", goal: str | None = None,
              revision: str | None = None):
        revision = revision or self.get(f"paper-questions{f'?goal={goal}' if goal else ''}")["revision"]
        return self.send("PUT", "paper-answers", {
            "question": question, "person": person, "state": state, "goal": goal, "revision": revision,
            **({"value": value} if state == "answered" else {})})

    def answer_the_paper(self, goal: str | None = None, **said: Any) -> dict:
        page, asked = self.get(f"paper-questions{f'?goal={goal}' if goal else ''}"), []
        while left := [q for q in page["questions"] if q["state"] == "open" and not q["optional"]]:
            q = left[0]
            assert q["id"] not in asked[-1:], f"the answer to {q['id']} does not fit"
            asked.append(q["id"])
            response = self.reply(q["id"], {**ORDINARY, **said}[q["id"]], person=q["person"], goal=goal, revision=page["revision"])
            assert response.status_code == 200, (q, response.text)
            page = response.json()
        return page

    def check_all(self, goal: str | None = None) -> dict:
        view = self.forms(goal)
        response = self.mark(view, items(view))
        assert response.status_code == 200, response.text
        return response.json()

    def export(self, view: dict, personal: Any = PERSONAL, acknowledged: list[dict] | None = None, **more: Any):
        said = [{name: entry[name] for name in ("code", "params")} for entry in (view["by_hand"] if acknowledged is None else acknowledged)]
        return self.send("POST", "export", {
            "goal": view["goal"], "personal": personal, "acknowledged": said, "revision": view["revision"], **more})

    def steps(self, goal: str, **more: Any):
        return self.send("POST", "filing-steps", {
            "goal": goal, "state": "IL", "foreign": False, "paid_online": False, "deposit": True, **more})


def items(view: dict, *states: str) -> list[dict]:
    """What is to be looked at, statements as a whole."""
    states = states or ("open", "changed")
    return [{"sheet": sheet, "line": cell["line"]} for sheet, cells in view["cells"].items() for cell in cells
            if cell["state"] in states] + [
        {"sheet": code, "line": "text"} for code in dict.fromkeys(p["code"] for p in view["statements"] if p["state"] in states)]


def working(root: Path, client=None, *, boxes: dict[str, Any] = W2) -> Forms:
    """A citizen with one Form W-2: Form 1040 alone."""
    story = Forms(root, client)
    story.say("us_status", "citizen")
    story.household()
    story.document(boxes)
    story.finish()
    return story


def investing(root: Path, client=None) -> Forms:
    """Eight sheets: wages of two jobs over 200,000, interest and dividends, and a sale."""
    story = Forms(root, client)
    story.say("us_status", "citizen")
    story.household()
    story.document({"1": "150000", "2": "30000", "3": "150000", "4": "9300", "5": "150000", "6": "2175"})
    story.document({"1": "90000", "2": "15000", "3": "90000", "4": "5580", "5": "90000", "6": "1305"}, payer="Second Example")
    story.document({"1": "4000"}, "1099-INT", payer="Example Bank")
    story.document({"1a": "2600", "1b": "2000", "7": "40"}, "1099-DIV", payer="Example Fund")
    story.document({"1a": "10 sh Example", "1b": "01/05/2023", "1c": "03/04/2025", "1d": "9000", "1e": "7000", "2_long_term": True, "12": False},
                   "1099-B", payer="Example Broker")
    story.finish()
    return story


RSU_LOTS = {"1a": "Example Systems", "1b": "VARIOUS", "1c": "VARIOUS", "1d": "23000", "1e": "0", "2_short_term": True, "5": True}
LOSS = {"1a": "10 sh Example Systems", "1b": "02/14/2025", "1c": "06/03/2025", "1d": "1960", "1e": "2005", "1g": "45", "2_short_term": True, "12": True}


def shares_from_an_employer(root: Path, client=None) -> Forms:
    """A total of many lots of RSU, 23,000 with a cost of 21,000, and 10 restricted shares, bought for 2,005 and sold at a loss:
    1,960 - 2,010 = -50. One of the ten was replaced, so 5 of the loss does not count. The broker took the price for the cost, and
    has 45 in box 1g."""
    story = Forms(root, client)
    story.say("us_status", "citizen")
    story.household()
    story.document({"1": "110000", "2": "15000", "14a": "RSU 23010"})
    lots, loss = (story.document(boxes, "1099-B", payer="Example Broker")["id"] for boxes in (RSU_LOTS, LOSS))
    story.answer("sold_employer_stock", True)
    for sale, plan, cost in ((lots, "rsu", "21000"), (loss, "restricted_stock", "2010")):
        story.answer("share_source", plan, person=sale)
        story.answer("adjusted_cost", cost, person=sale)
    story.finish(loss_in_a_lot=False, section_83b_copy="no", share_price_paid="2005", replacement_shares=[{"day": "2025-05-20", "shares": "1"}], replacement_in_ira=False)
    return story


def student(root: Path, client=None) -> Forms:
    """On F-1 since 2023: Form 1040-NR with Schedule OI and Form 8843."""
    story = Forms(root, client)
    story.stay("F-1", "2023-08-15", "student", country="BR")
    story.household()
    story.document({"1": "24000", "2": "2600", "17": "700"})
    story.finish()
    return story


def by_choice(root: Path, first: dict[str, Any], *first_year: str) -> Forms:
    """A couple with one Form W-2 that chooses the joint return. ``first_year``: who makes a First-Year Choice for it."""
    story = a_couple(root, first, of=Forms)
    for person in ("taxpayer", "spouse"):
        story.answer("joint_choice", "choose", person=person)
    for person in first_year:
        story.answer("first_year_choice", "make", person=person)
    return answer_rest(story)


def spouse_abroad(root: Path) -> Forms:
    """Section 6013(g): the wife has never been in the United States and has no number."""
    return by_choice(root, ABROAD)


def both_from_october(root: Path) -> Forms:
    """Section 6013(h), on March 1: both make a First-Year Choice, which has to wait until June."""
    return by_choice(root, FROM_OCTOBER, "taxpayer", "spouse")


def filed_wrong(root: Path, kind: str = "checkup", client=None) -> Forms:
    """The gate story: 6,200 on the return and 6,800 on the Form W-2, so 385 back in place of 215 owed."""
    story = Forms(root, client, kind)
    story.say("us_status", "citizen")
    story.household()
    story.document(W2)
    # The lines that an amended return needs are typed as empty, not left out: ``typed`` does that.
    story.file(GATE)
    story.history(**{**SENT, "payments": [{"kind": "with_return", "amount": "215", "paid_on": "2026-04-10"}]})
    story.finish()
    return story


def treaty_student(root: Path, client=None) -> Forms:
    """From China, on F-1 until September and then on H-1B, with the days known as totals alone. The paper asks for the most
    here: every control but none twice for the same reason."""
    story = Forms(root, client)
    story.household()
    story.say("us_status", "neither")
    story.say("citizenship", "CN")
    story.say("visa_periods", [{"status": "B-1/B-2", "activity": None, "start": "2019-07-10", "end": "2019-08-01"},
                               {"status": "F-1", "activity": "student", "start": "2022-08-15", "end": "2025-09-30"},
                               {"status": "H-1B", "activity": None, "start": "2025-10-01", "end": None}])
    story.say("first_entry", "2019-07-10")
    story.say("presence", {"trips": [], "no_trips": False, "day_counts": {"2025": 340, "2024": 350, "2023": 350, "2022": 130}})
    story.document({"1": "52000", "2": "5200", "16": "52000", "17": "1800"})
    story.settle(treaty_exemption="claim", wages_while_student="52000", student_arrival_in_time=True)
    return story


BANK = {"country": "CN", "currency": "CNY", "interest": "4562.56", "highest_balance": "276000"}
BANK_ABROAD = "Foreign bank interest"
ENTERED = {"foreign_account_products": "bank_interest", "foreign_accounts_all_entered": True}
# Over the limits of Form 8938 on December 31: 420,000 / 6.998 and 1,700,000 / 89.854 are 60,018 and 18,920 dollars.
SAVINGS = (("Example Bank of Hangzhou", {"country": "CN", "currency": "CNY", "interest": "7129", "highest_balance": "420000", "balance_december_31": "420000"}),
           ("Example Bank of Pune", {"country": "IN", "currency": "INR", "interest": "87133", "highest_balance": "1800000", "balance_december_31": "1700000"}))


def banks_abroad(root: Path, banks=(("Example Bank of Hangzhou", BANK),), client=None, **said: Any) -> Forms:
    """A citizen with one Form W-2 and accounts abroad, all of them entered."""
    story = Forms(root, client)
    story.say("us_status", "citizen")
    story.household()
    story.document(W2)
    for payer, boxes in banks:
        story.document(boxes, BANK_ABROAD, payer=payer)
    story.finish(**{**ENTERED, **said})
    return story
