"""The calculator settles residency in core, the residency page in the web app. On any facts they must agree."""
import random
from datetime import date

from test_web_interview import random_profile

from taxfill_core.compute.residence import settle
from taxfill_web.conclusion import conclude
from taxfill_web.interview import _refresh, count_days, days_onward
from taxfill_web.questions import Extra, Facts

TODAY = date(2026, 12, 22)


def both(facts, stored=None):
    """The page's conclusion on ``facts``, and the calculator's on the same profile and questionnaire file."""
    found = conclude(facts, facts.model(), "taxpayer")
    interview = facts.extra.model_dump(mode="json") if stored is None else stored
    residency, problems, _ = settle(facts.model(), interview, facts.year, TODAY)
    return found, residency, problems


def agree(found, residency, problems, seen):
    left = "left_before_year_end" in found.codes
    seen.add("left" if left and found.definitive else found.status)
    if found.definitive and not left and "section_6013_election_recorded" not in found.codes:
        assert residency is not None, (found.codes, problems)
        assert residency.status == found.status
    else:
        assert residency is None and problems, (found.codes, residency)


def test_on_recorded_facts():
    rnd, seen = random.Random(7), set()
    for _ in range(1500):
        agree(*both(Facts(2025, TODAY, random_profile(rnd, 2025), Extra())), seen)
    assert {"resident", "nonresident", "dual_status", "undetermined"} <= seen


def test_on_typed_trips():
    rnd, seen = random.Random(8), set()
    for _ in range(600):
        profile = random_profile(rnd, 2025)
        profile["residency_facts"] = {}
        status = rnd.choice(["citizen", "green_card", "neither", "neither", "neither"])
        profile["identity"]["us_person"] = {"value": status != "neither", "provenance": {"kind": "user_stated"}}
        left = date(2025, rnd.randint(1, 12), rnd.randint(1, 28))
        back = rnd.choice([None, date(2026, rnd.randint(1, 6), 5)])
        trips = rnd.choice([[], [{"left": left.isoformat(), "returned": back and back.isoformat()}]])
        extra = Extra(us_status={"taxpayer": status}, presence={"taxpayer": {"trips": trips, "no_trips": not trips}})
        facts = Facts(2025, TODAY, profile, extra)
        if _refresh(facts):  # trips that contradict the first entry: the page keeps the old counts, the calculator refuses
            assert settle(facts.model(), facts.extra.model_dump(mode="json"), 2025, TODAY)[1]
            continue
        facts.stays = {"taxpayer": count_days(facts, "taxpayer")[0].stays}
        facts.onward = {"taxpayer": days_onward(facts, "taxpayer")}
        agree(*both(facts), seen)
    assert {"resident", "nonresident", "dual_status", "undetermined", "left"} <= seen


def test_every_country_of_the_questionnaire_can_be_read_back():
    """The reader's closed list of country names (``taxfill_core.countries``) and the questionnaire's table."""
    from taxfill_core.countries import is_countries
    from taxfill_web.countries import COUNTRIES

    assert [name for name in COUNTRIES.values() if not is_countries(name)] == []
