"""The details typed for one file: looked at before anything is printed, and refused by their names, never with a value.

Only the shape is checked. Nobody is asked whether a number exists, and what is left empty is written by hand."""
from __future__ import annotations

import re
from typing import Any

from pydantic import ValidationError

from taxfill_core.packet_models import Address, Personal
from taxfill_core.packet_pdf import half_width, has_plain_form, unprintable
from taxfill_web.countries import COUNTRIES
from taxfill_web.errors import ApiError
from taxfill_web.questions import STATES

FIELD = "body.personal"
MOST = 200  # letters. What a cell holds is for the paper to say
ADDRESS_STATES = {*STATES, "AA", "AE", "AP"} - {"ABROAD"}


def read(raw: Any) -> Personal:
    """422 ``invalid_request`` with the name of every wrong detail, as ``Blank.field`` has it: "body.personal.taxpayer.tax_id"."""
    plain: set[str] = set()  # wrong only by letters that have a plain form
    try:
        personal = Personal.model_validate(_half_width(raw))
    except ValidationError as error:
        wrong = {".".join([FIELD, *(str(part) for part in e["loc"] if part != "people")]) for e in error.errors(include_input=False)}
    else:
        wrong = {f"{FIELD}.{name}" for name in _wrong(personal)}
        plain = {f"{FIELD}.{name}" for name, text in _texts(personal).items() if unprintable(text) and has_plain_form(text)}
    if wrong:  # raised out here, so that nothing about what was typed travels along
        raise ApiError(422, "invalid_request", fields=sorted(wrong), **({"plain": sorted(plain)} if plain else {}))
    if country := personal.address.foreign_country:  # the page sends a code, the paper has the English name
        personal.address.foreign_country = COUNTRIES[country]
    return personal


def _half_width(raw: Any) -> Any:
    """What a Chinese keyboard types in full width as the paper has it, as in every other text of the person."""
    if isinstance(raw, dict):
        return {name: _half_width(value) for name, value in raw.items()}
    return half_width(raw) if isinstance(raw, str) else raw


def _texts(personal: Personal) -> dict[str, str]:
    texts = {f"{person}.{name}": value for person, line in personal.people.items() for name, value in line}
    texts |= {f"address.{name}": value for name, value in personal.address}
    texts |= {"home_address": personal.home_address, "spouse_address": personal.spouse_address, "phone": personal.phone, "email": personal.email,
              "bank.routing": personal.bank.routing, "bank.account": personal.bank.account}
    return texts


def _wrong(personal: Personal) -> set[str]:
    wrong = {name for name, text in _texts(personal).items() if len(text) > MOST or unprintable(text)}
    seen: set[str] = set()
    for person, line in personal.people.items():
        number = _digits(line.tax_id)
        if line.tax_id.strip() and (not _tax_id(number) or number in seen):  # two people never have one number
            wrong.add(f"{person}.tax_id")
        seen.add(number)
        if line.ip_pin.strip() and not re.fullmatch(r"[0-9]{6}", line.ip_pin.strip()):
            wrong.add(f"{person}.ip_pin")
    address, bank = personal.address, personal.bank
    if address.foreign_country:
        wrong |= {f"address.{name}" for name in ("state", "zip") if getattr(address, name).strip()}  # of the United States alone
        if address.foreign_country not in COUNTRIES or address.foreign_country == "US":
            wrong.add("address.foreign_country")
    else:
        if address.state.strip() and address.state not in ADDRESS_STATES:
            wrong.add("address.state")
        if address.zip.strip() and not re.fullmatch(r"[0-9]{5}(-?[0-9]{4})?", address.zip.strip()):
            wrong.add("address.zip")
        wrong |= {f"address.{name}" for name in ("foreign_province", "foreign_postal") if getattr(address, name).strip()}
    if personal.email.strip() and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", personal.email.strip()):
        wrong.add("email")
    if bank.routing.strip() and not _routing(_digits(bank.routing)):
        wrong.add("bank.routing")
    # "The account number can be up to 17 characters (both numbers and letters). Include hyphens but omit spaces and special
    # symbols." (i1040gi (2025) p. 63, line 35d)
    if bank.account.strip() and not re.fullmatch(r"[A-Za-z0-9-]{1,17}", "".join(bank.account.split())):
        wrong.add("bank.account")
    return wrong


_ADDRESS = tuple(f"address.{part}" for part in Address.model_fields)


def inputs(field: str) -> tuple[str, ...]:
    """What a person types for one detail of the paper (:class:`Personal` lists them), as this module's errors name it."""
    owner, _, part = field.rpartition(".")
    if owner == "couple":  # the spouse's name stands on the front of a joint return, as a detail of its own
        return "taxpayer.first", "taxpayer.last"
    if part == "full":
        return f"{owner}.first", f"{owner}.last"
    if field in ("address.line", "address.us_line"):
        return _ADDRESS
    return ("bank.kind",) if field in ("bank.checking", "bank.savings") else (field,)


def _digits(text: str) -> str:
    """Without the spaces and hyphens people type. Anything else stays, and is then no number."""
    return re.sub(r"[\s-]", "", text)


def _tax_id(number: str) -> bool:
    """The form of an SSN (no area 000, 666 or 900 to 999, no group 00, no serial 0000), or of a number that begins with 9:
    an ITIN has 50 to 65, 70 to 88, 90 to 92 or 94 to 99 in the middle (Pub. 1915), and a child's adoption number 93."""
    found = re.fullmatch(r"([0-9]{3})([0-9]{2})([0-9]{4})", number)
    if found is None:
        return False
    area, group, serial = found.groups()
    if area[0] == "9":
        return 50 <= int(group) <= 65 or 70 <= int(group) <= 88 or 90 <= int(group) <= 99
    return area not in ("000", "666") and group != "00" and serial != "0000"


def _routing(number: str) -> bool:
    """"The routing number must be nine digits. The first two digits must be 01 through 12 or 21 through 32." (i1040gi (2025)
    p. 63, line 35b) The ninth is a check digit."""
    if not re.fullmatch(r"(0[1-9]|1[0-2]|2[1-9]|3[0-2])[0-9]{7}", number):
        return False
    return sum(int(digit) * weight for digit, weight in zip(number, (3, 7, 1) * 3)) % 10 == 0
