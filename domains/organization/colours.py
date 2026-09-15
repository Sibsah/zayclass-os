"""Canonical colour validation for school branding.

``SCHOOL_BRAND.primary_colour`` and ``secondary_colour`` are persisted only as canonical ``#rrggbb``:
a leading ``#`` and six lowercase hexadecimal digits. Arbitrary CSS is never stored, because the
frontend resolves a token rather than receiving a stylesheet, so a colour that is not canonical is
refused at the boundary instead of being sanitised into something a renderer might reinterpret.

Normalisation is deliberately strict. It accepts surrounding whitespace and uppercase hex, because a
human typing a colour should not have to know the storage form, and folds to lowercase so two spellings
cannot persist as two unequal colours. It rejects everything else -- named colours, ``rgb()``,
three-digit shorthand, ``#rrggbbaa`` and CSS expressions -- because accepting any of them would widen
the value a renderer sees beyond the contract.
"""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError  # type: ignore[import-untyped]

CANONICAL_COLOUR = re.compile(r"^#[0-9a-f]{6}$")


class InvalidColourError(ValueError):
    """A colour is not a canonical ``#rrggbb`` value."""


def normalise_colour(value: str) -> str:
    """Return the canonical lowercase ``#rrggbb`` form, or raise ``InvalidColourError``.

    The empty string is not a colour and is rejected here; callers treat "no colour configured" as an
    absent field rather than as a value to normalise.
    """
    candidate = value.strip().lower()
    if not CANONICAL_COLOUR.match(candidate):
        raise InvalidColourError("colour must be canonical #rrggbb")
    return candidate


def validate_colour(value: str) -> None:
    """Field validator adapter so ``full_clean`` enforces the same rule."""
    if not value:
        return
    try:
        normalise_colour(value)
    except InvalidColourError as exc:
        raise ValidationError(str(exc), code="invalid_colour") from exc
