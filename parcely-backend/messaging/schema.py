import re
from typing import Annotated

from django.core.exceptions import ValidationError
from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError as PydanticValidationError

from store.blocks.schema import FONT_FAMILIES

# No alpha, unlike the storefront's HexColor: email clients ignore or misread it.
EmailColor = Annotated[str, Field(pattern=r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")]


class EmailStyle(BaseModel):
    model_config = ConfigDict(extra='forbid')
    background_color: EmailColor = "#ffffff"
    font_color: EmailColor = "#1c1917"
    accent_color: EmailColor = "#1c1917"
    font_family: FONT_FAMILIES = "Inter"


def default_email_style():
    return EmailStyle().model_dump()


def validate_email_style(value):
    try:
        EmailStyle.model_validate(value)
    except PydanticValidationError as e:
        raise ValidationError([
            f"{'.'.join(str(p) for p in err['loc']) or '<root>'}: {err['msg']}"
            for err in e.errors()
        ])


def _opaque(color):
    return color[: {5: 4, 9: 7}.get(len(color), len(color))]


def style_from_storefront(storefront):
    """What a new email starts from, and what a plain direct message is dressed in."""
    style = storefront.style
    return {
        "background_color": _opaque(style["background_color"]),
        "font_color": _opaque(style["font_color"]),
        "accent_color": _opaque(style["font_color"]),
        "font_family": style["font_family"],
    }


PLACEHOLDER = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")
PLACEHOLDERS = frozenset({"first_name", "store_name"})
# Only a purchase has a product to name.
PURCHASE_PLACEHOLDERS = PLACEHOLDERS | {"product_name"}


def placeholders_in(*texts):
    return {name for text in texts for name in PLACEHOLDER.findall(text)}


def check_placeholders(subject, body, allowed=PURCHASE_PLACEHOLDERS):
    unknown = placeholders_in(subject, body) - allowed
    if not unknown:
        return
    named = ", ".join("{{%s}}" % name for name in sorted(unknown))
    if unknown <= PURCHASE_PLACEHOLDERS:
        raise ValidationError(f"{named} only works in an email sent on purchase.")
    raise ValidationError(f"Unknown placeholder: {named}")
