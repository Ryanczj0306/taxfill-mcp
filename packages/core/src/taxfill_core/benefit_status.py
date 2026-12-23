"""Who is paid the refunded part of the credits (pitfall P-023; Schedule 3-A; Treas. Reg. 1.32-4, T.D. 10064), read off
the profile for the estimate.

The rule pays a U.S. citizen, a U.S. national or a qualified alien (all of 8 U.S.C. 1641), judged "on the date the
taxpayer files the taxpayer's return for the taxable year that first claims the section 32 credit" (1.32-4(e)). So:

* The recorded ``qualified_alien_status`` decides, then ``us_person`` True, then the green-card start and the visa timeline.
* Of the timeline only what is in force on that day counts: begun by now, and not over before the return can be filed.
* A status is free text. Whole expressions are matched against closed lists; words that fit none settle nothing.
* What nothing settles stays open. With any recorded fact against the money the answer is 'doubtful', and the estimate
  then counts on the figure without it. 'unknown' is a person about whom nothing is recorded.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel

from taxfill_core.schemas.profile import Profile

__all__ = ["BenefitStatus", "benefit_answer", "benefit_people", "benefit_view", "read_status", "refunded_part"]

_LIST = "the list of 8 U.S.C. 1641"
# The profile's own values in plain words.
_ON_THE_LIST = {
    "us_citizen": "a U.S. citizen", "us_national": "a U.S. national", "lpr": "a green-card holder",
    "asylee": "a person granted asylum", "refugee": "a refugee",
    "parolee_1yr": "a person paroled into the U.S. for at least one year",
    "deportation_withheld": "a person whose deportation or removal is withheld",
    "conditional_entrant": "a conditional entrant", "cuban_haitian_entrant": "a Cuban or Haitian entrant",
    "cofa_resident": "a citizen of Micronesia, the Marshall Islands or Palau living here under the Compact",
    "t_nonimmigrant": "a person with T status or a pending application for it",
}

# ── reading one recorded status ──────────────────────────────────────────────
_CARD = r"GREEN[ -]?CARD|LPR|PERMANENT RESIDEN\w+"
_LISTED = (
    (re.compile(r"(?:CONDITIONAL )?(?:LPR|GREEN[ -]?CARD(?: HOLDER)?|(?:(?:LAWFUL|LEGAL) )?PERMANENT RESIDENT)"
                r"(?: \((?:CONDITIONAL|LPR|GREEN CARD)\))?"), "(b)(1)"),
    (re.compile(r"ASYLEE|ASYLUM GRANTED|GRANTED ASYLUM"), "(b)(2)"),
    (re.compile(r"REFUGEE"), "(b)(3)"),
    (re.compile(r"T ?-? ?[1-6](?: (?:NONIMMIGRANT|VISA|STATUS))*"), "(c)(4)"),
)
# The other nonimmigrant classes, each with the numbers it has (8 CFR 214.1(a)(2); 22 CFR 41.12): U4U and E11 are none.
_CLASSES = "|".join(f"{letters} ?-? ?[{numbers}]" for letters, numbers in {
    "A": "1-3", "B": "12", "C": "1-4", "D": "1-3", "E": "1-3", "F": "1-3", "G": "1-5", "H": "1-4", "J": "12", "K": "1-4",
    "L": "12", "M": "1-3", "N": "89", "O": "1-3", "P": "1-4", "Q": "1-3", "R": "12", "S": "5-7", "U": "1-5", "V": "1-3",
    "CW": "12", "NATO": "1-7"}.items())
_UNLISTED = re.compile(
    rf"(?:(?:{_CLASSES})(?: ?-? ?(?:B1|[A-DRS]))?|T[ND](?: ?-? ?[12])?|WB|WT|ESTA|VWP|(?:STEM )?OPT|CPT|CAP[ -]GAP"
    r"|I(?: VISA)?$|UNDOCUMENTED|(?:NO|WITHOUT)(?: LAWFUL| LEGAL| IMMIGRATION)* STATUS|OUT OF STATUS|OVERSTAY(?:ED)?)"
    r"(?![A-Z0-9])")
_BESIDE = re.compile(r"(?:TPS|TEMPORARY PROTECTED STATUS|DACA)(?![A-Z0-9])")
# An application gives no status yet: the law says "granted asylum" and "lawfully admitted for permanent residence".
_APPLIED = re.compile(r"\b(?:PENDING|APPL(?:IED|YING|ICANT|ICATION)|FILED|PETITION|IN PRO(?:CESS|GRESS)|PROCESSING|SEEKER)\b")
_ASYLUM = re.compile(r"\b(?:ASYLUM|I ?-? ?589)\b")
_CARD_CASE = re.compile(rf"\b(?:{_CARD}|AOS|ADJUSTMENT|I ?-? ?(?:130|140|485))\b")
_FORM_ONLY = re.compile(r"AOS|ADJUSTMENT(?: OF STATUS)?|(?:FORM )?I ?-? ?(?:130|140|485|589)")
# Words for another group on the list, or for a decision: only the person's own answer settles those.
_ASK = re.compile(
    r"\b(?:GRANTED|PAROLE\w*|ASYLEE|REFUGEE|WITHH\w+|VAWA|BATTERED|I ?-? ?(?:360|914)|T ?-? ?(?:[1-6]|VISA|STATUS)"
    r"|CUBAN|HAITIAN|ENTRANT|COFA|COMPACT)\b")


def read_status(text: str) -> tuple[Literal["listed", "unlisted", "beside", "asylum", "unclear"], str]:
    """(what a recorded status is against 8 U.S.C. 1641, the paragraph of a listed one).

    'beside' (TPS, DACA, a green card applied for) is no status that ends an earlier one. 'asylum' is asylum applied for.
    'unclear' is whatever the closed lists do not hold."""
    words = " ".join(text.upper().replace("_", " ").split())
    for pattern, paragraph in _LISTED:
        if pattern.fullmatch(words):
            return "listed", paragraph
    beside = _BESIDE.match(words)
    begins = beside or _UNLISTED.match(words)
    rest = words[begins.end():] if begins else words
    applied = _APPLIED.search(rest) and "APPROVED" not in rest
    if _ASK.search(rest):
        return "unclear", ""
    if begins:
        if not applied and re.search(rf"\b(?:{_CARD})\b", rest):  # "H-1B, green card since 2026"
            return "unclear", ""
        return "asylum" if applied and _ASYLUM.search(rest) else "beside" if beside else "unlisted", ""
    if applied or _FORM_ONLY.fullmatch(words):
        if _ASYLUM.search(words):
            return "asylum", ""
        if _CARD_CASE.search(words):
            return "beside", ""
    return "unclear", ""


# ── one person ───────────────────────────────────────────────────────────────
class BenefitStatus(BaseModel):
    """One person's Schedule 3-A answer as the profile reads. kind: qualified / not_listed (8 U.S.C. 1641 does not name
    the recorded status) / agency_decides (a battered alien: the IRS decides the case) / doubtful (not settled, and a
    recorded fact speaks against it) / unknown (nothing is recorded)."""

    kind: Literal["qualified", "not_listed", "agency_decides", "doubtful", "unknown"]
    why: str


class _Period(NamedTuple):
    start: date
    end: date | None
    text: str
    kind: str
    paragraph: str


def _value(answer: Any) -> Any:
    return answer.value if answer is not None else None


# 1641(b)(7) cites section 501(e) of Pub. L. 96-422: nationals of Cuba or Haiti who were paroled, have an asylum application
# pending or are in removal proceedings. (b)(8): the three Compact states.
_BY_CITIZENSHIP = (
    (re.compile(r"CUBA|HAITI|^(?:CU|HT)$"), "a Cuban or Haitian entrant"),
    (re.compile(r"MICRONESIA|MARSHALL|PALAU|^(?:FM|MH|PW)$"), "a resident under a Compact of Free Association"),
)


def _from_facts(are: str, your: str, person: Any, immigration: Any, today: date, filing_from: date) -> BenefitStatus:
    """The answer without ``qualified_alien_status``. ``are`` / ``your``: 'you are' and 'your', or the spouse's words."""
    us, card = _value(getattr(person, "us_person", None)), _value(getattr(person, "lpr_start", None))
    if us and (card is None or card <= today):
        return BenefitStatus(kind="qualified", why=f"{are} recorded as a U.S. citizen or green-card holder")
    periods = [_Period(p.start, p.end, p.status.strip(), *read_status(p.status))
               for p in (immigration.visa_timeline if immigration is not None else ())]
    if card is not None:
        periods.append(_Period(card, None, "green card", "listed", "(b)(1)"))
    if not periods:
        if us is None:
            return BenefitStatus(
                kind="unknown", why=f"whether {are} a U.S. citizen, a U.S. national or a qualified alien is not recorded")
        return BenefitStatus(kind="doubtful", why=(
            f"{are} recorded as neither a U.S. citizen nor a green-card holder, and whether {are} in another group on "
            f"{_LIST} is not recorded"))
    periods.sort(key=lambda p: p.start)
    ahead = [p for p in periods if p.end is None or p.end >= filing_from]
    if not ahead:
        last = max(periods, key=lambda p: p.end)
        return BenefitStatus(kind="doubtful", why=(
            f"{your} last recorded status, '{last.text}', ends on {last.end}, and none is recorded for the day you file"))
    listed = next((p for p in reversed(ahead) if p.kind == "listed" and p.start <= today), None)
    if listed is not None:
        # A visa that began later takes the place of a status left without an end date; TPS or an application does not.
        against = [p for p in ahead if listed.start <= p.start <= today and p.kind not in ("listed", "beside")]
        if against:
            return BenefitStatus(kind="doubtful", why=(
                f"{your} status '{listed.text}' is on {_LIST}, but '{against[-1].text}' is recorded from "
                f"{against[-1].start} on"))
        until = f", recorded until {listed.end}" if listed.end else ""
        return BenefitStatus(
            kind="qualified", why=f"{your} recorded status is '{listed.text}' (8 U.S.C. 1641{listed.paragraph}){until}")
    coming = next((p for p in ahead if p.kind == "listed"), None)
    if coming is not None:
        return BenefitStatus(kind="doubtful", why=(
            f"{your} status '{coming.text}' starts on {coming.start} and counts only if it has begun on the day you file"))
    unclear = next((p for p in reversed(ahead) if p.kind == "unclear"), None)
    if unclear is not None:
        return BenefitStatus(
            kind="doubtful", why=f"{your} recorded status, '{unclear.text}', does not say whether {are} on {_LIST}")
    no = f"{your} recorded status, '{ahead[-1].text}', is not on {_LIST}"
    country = str(_value(getattr(person, "citizenship_country", None)) or "").strip()
    group = next((g for pattern, g in _BY_CITIZENSHIP if pattern.search(country.upper())), None)
    if group is not None:
        return BenefitStatus(
            kind="doubtful", why=f"{no}, but the recorded citizenship, {country}, may count: {group} is on it")
    if not country and any(p.kind == "asylum" for p in ahead):
        return BenefitStatus(kind="doubtful", why=(
            f"{no}, but with an asylum application a citizen of Cuba or Haiti can be, and the citizenship is not recorded"))
    return BenefitStatus(kind="not_listed", why=no)


def _person(are: str, your: str, person: Any, immigration: Any, today: date, filing_from: date) -> BenefitStatus:
    said = _value(getattr(person, "qualified_alien_status", None))
    if said in _ON_THE_LIST:
        return BenefitStatus(kind="qualified", why=f"{are} recorded as {_ON_THE_LIST[said]}")
    facts = _from_facts(are, your, person, immigration, today, filing_from)
    if said == "battered_alien" and facts.kind != "qualified":
        return BenefitStatus(kind="agency_decides", why=(
            f"{are} recorded as a battered alien, which counts only if the IRS finds \"a substantial connection between "
            f"such battery or cruelty and the need for the benefits\" (8 U.S.C. 1641(c))"))
    if said == "none_of_these":
        if facts.kind == "qualified":
            return BenefitStatus(kind="doubtful", why=(
                f"{your} recorded answers contradict each other: none of the groups on {_LIST}, but also that {facts.why}"))
        return BenefitStatus(
            kind="not_listed", why=f"{are} recorded as not a U.S. citizen, a U.S. national or a qualified alien")
    return facts


def benefit_view(profile: Profile, year: int, today: date) -> tuple[BenefitStatus, BenefitStatus]:
    """(taxpayer, spouse) on the day the ``year`` return can first be filed; a spouse not in the profile is unknown."""
    filing_from = max(today, date(year + 1, 1, 1))
    ident = profile.identity
    spouse = profile.household.spouse if profile.household is not None else None
    return (
        _person("you are", "your", ident, profile.immigration, today, filing_from),
        _person("your spouse is", "your spouse's", spouse, getattr(spouse, "immigration", None), today, filing_from),
    )


# ── one return ───────────────────────────────────────────────────────────────
def refunded_part(credits: int, total_tax: int, outside_tax: int) -> int:
    """The federal public benefit (1.32-4(c)(2)): the refundable amounts of the four credits together, over "the tax
    imposed on the taxpayer by subtitle A" after the nonrefundable credits. ``outside_tax`` (Schedule 2 Section B) is the
    share of the total tax that other subtitles impose."""
    return max(0, credits - max(0, total_tax - outside_tax))


def benefit_people(status: str, tp: BenefitStatus, sp: BenefitStatus) -> tuple[BenefitStatus, ...]:
    """Whose answers count: both spouses' on a joint return, else the filer's own."""
    return (tp, sp) if status == "married_filing_jointly" else (tp,)


def benefit_answer(status: str, tp: BenefitStatus, sp: BenefitStatus) -> str:
    """Schedule 3-A's answer for one return. On a joint return "if one spouse is a U.S. citizen, U.S. national, or
    qualified alien, then the other spouse will be treated as a qualified alien" (1.32-4(b)(4)): one yes is enough, and
    it takes two to be a no. One recorded no beside a spouse who is not recorded is 'doubtful'."""
    kinds = {p.kind for p in benefit_people(status, tp, sp)}
    for kind in ("qualified", "agency_decides"):
        if kind in kinds:
            return kind
    return kinds.pop() if len(kinds) == 1 else "doubtful"
