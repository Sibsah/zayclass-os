"""Colour arithmetic for branding themes.

These tests are database-free: the module is pure, so they belong with the foundation tests. They pin
the two properties the theme wiring depends on: a derived token is always a canonical ``#rrggbb``, and a
readable foreground is chosen to fit the school's colour rather than the colour being changed to fit.
"""

from __future__ import annotations

import pytest

from domains.organization.colours import (
    InvalidColourError,
    contrast_ratio,
    readable_foreground,
    shade,
)

TEAL = "#0f766e"
INK = "#10201f"


def test_shade_darkens_toward_black_and_lightens_toward_white() -> None:
    assert shade("#ffffff", 0.5) == "#808080"
    assert shade("#000000", 0.5) == "#000000"
    assert shade("#ffffff", 1.5) == "#ffffff"
    assert shade("#000000", 2.0) == "#ffffff"


def test_shade_always_returns_a_canonical_colour() -> None:
    for factor in (0.2, 0.78, 1.0, 1.4):
        for colour in (TEAL, INK, "#be029d", "#abcdef"):
            result = shade(colour, factor)
            assert len(result) == 7 and result.startswith("#")
            assert result == shade(colour, factor).lower()


def test_shade_refuses_a_colour_that_is_not_canonical() -> None:
    with pytest.raises(InvalidColourError):
        shade("teal", 0.8)


def test_contrast_ratio_matches_the_known_extremes() -> None:
    assert contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0, rel=1e-3)
    assert contrast_ratio(TEAL, TEAL) == pytest.approx(1.0, rel=1e-6)


def test_readable_foreground_fits_the_colour_without_changing_it() -> None:
    assert readable_foreground("#000000") == "#ffffff"
    assert readable_foreground("#ffffff") == INK
    # A mid magenta is legible on white, so white is chosen rather than the stored colour being altered.
    assert readable_foreground("#be029d") == "#ffffff"
    for colour in (TEAL, INK, "#be029d", "#abcdef"):
        assert contrast_ratio(colour, readable_foreground(colour)) >= 4.5
