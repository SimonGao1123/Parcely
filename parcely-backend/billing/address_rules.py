"""What makes a shipping address acceptable, with no database or HTTP in sight.

The browser form is Stripe's Address Element, which validates per country, but anything
checked in a browser can be skipped, so this runs again on every save.

Only US and Canadian addresses get format rules. Elsewhere the formats vary enough that a
strict rule would refuse real addresses, so those need just a name, a street and a country.
Nothing here proves an address exists.
"""

import re

from django.core.exceptions import ValidationError

from store.constants import SHIPPING_COUNTRIES

ADDRESS_FIELDS = (
    "name", "line1", "line2", "city", "state", "postal_code", "country", "phone",
)

_US_STATES = frozenset("""
    AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV
    NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY
    AS GU MP PR VI UM FM MH PW AA AE AP
""".split())
_CA_PROVINCES = frozenset("AB BC MB NB NL NS NT NU ON PE QC SK YT".split())

_US_ZIP = re.compile(r"\d{5}(-\d{4})?")
_CA_POSTAL = re.compile(r"[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z] \d[ABCEGHJ-NPRSTV-Z]\d")


def normalize_address(fields: dict) -> dict:
    """The address trimmed and in canonical form, or a ValidationError naming each field."""
    address = {f: (fields.get(f) or "").strip() for f in ADDRESS_FIELDS}
    address["country"] = address["country"].upper()
    country = address["country"]

    required = ["name", "line1", "country"]
    if country in ("US", "CA"):
        required += ["city", "state", "postal_code"]
        address["state"] = address["state"].upper()
        address["postal_code"] = address["postal_code"].upper()
    if country == "CA":
        compact = re.sub(r"[\s-]", "", address["postal_code"])
        address["postal_code"] = f"{compact[:3]} {compact[3:]}".strip()

    errors = {f: "This field is required." for f in required if not address[f]}

    if country and country not in SHIPPING_COUNTRIES:
        errors["country"] = "Unknown country."
    elif country == "US":
        if address["state"] and address["state"] not in _US_STATES:
            errors["state"] = "Unknown state."
        if address["postal_code"] and not _US_ZIP.fullmatch(address["postal_code"]):
            errors["postal_code"] = "Enter a valid ZIP code."
    elif country == "CA":
        if address["state"] and address["state"] not in _CA_PROVINCES:
            errors["state"] = "Unknown province."
        if address["postal_code"] and not _CA_POSTAL.fullmatch(address["postal_code"]):
            errors["postal_code"] = "Enter a valid postal code."

    if errors:
        raise ValidationError(errors)
    return address
