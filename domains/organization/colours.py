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


def _channels(colour: str) -> tuple[int, int, int]:
    canonical = normalise_colour(colour)
    return int(canonical[1:3], 16), int(canonical[3:5], 16), int(canonical[5:7], 16)


def _from_channels(red: float, green: float, blue: float) -> str:
    def clamp(value: float) -> int:
        return min(255, max(0, round(value)))

    return f"#{clamp(red):02x}{clamp(green):02x}{clamp(blue):02x}"


def shade(colour: str, factor: float) -> str:
    """A derived variant of a canonical colour, for a computed theme token.

    A factor below one darkens (a pressed or hover state) and above one lightens and is blended toward
    white, so the result stays a canonical ``#rrggbb``. This value is presentation-only and is never
    stored; the school's chosen colour is what is persisted and never rewritten here.
    """
    red, green, blue = _channels(colour)
    if factor > 1:
        return _from_channels(
            red + (255 - red) * (factor - 1),
            green + (255 - green) * (factor - 1),
            blue + (255 - blue) * (factor - 1),
        )
    return _from_channels(red * factor, green * factor, blue * factor)


def relative_luminance(colour: str) -> float:
    """The WCAG relative luminance of a canonical colour."""

    def linearise(component: int) -> float:
        value = component / 255
        if value <= 0.03928:
            return value / 12.92
        return float(((value + 0.055) / 1.055) ** 2.4)

    red, green, blue = _channels(colour)
    return 0.2126 * linearise(red) + 0.7152 * linearise(green) + 0.0722 * linearise(blue)


def contrast_ratio(first: str, second: str) -> float:
    """The WCAG contrast ratio between two canonical colours, at least 1."""
    lighter, darker = sorted((relative_luminance(first), relative_luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def readable_foreground(colour: str, *, light: str = "#ffffff", dark: str = "#10201f") -> str:
    """Whichever of the two foregrounds contrasts more strongly against ``colour``.

    The stored colour is never altered to pass a check; the foreground is chosen to fit it, so a school
    can pick any canonical colour and still receive legible text on it.
    """
    return light if contrast_ratio(colour, light) >= contrast_ratio(colour, dark) else dark


def darken_until_readable(
    colour: str,
    *,
    background: str = "#ffffff",
    target: float = 4.5,
    floor: float = 0.1,
    step: float = 0.06,
) -> str:
    """A darkened form of ``colour`` that reaches ``target`` contrast against a light surface.

    The school's saved colour is never changed; this derives a separate ink for text and links, so a
    very light brand colour still yields legible copy. A colour already meeting the target is returned
    unchanged, and the darkening stops at ``floor`` even if the target cannot be reached.
    """
    factor = 1.0
    candidate = colour
    while contrast_ratio(candidate, background) < target and factor > floor:
        factor = round(factor - step, 4)
        candidate = shade(colour, factor)
    return candidate
