"""Integer minor-unit money. Float never touches it."""

from __future__ import annotations

from dataclasses import dataclass


class MoneyError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Money:
    minor_units: int
    currency: str

    def __post_init__(self) -> None:
        if type(self.minor_units) is bool or not isinstance(self.minor_units, int):
            raise MoneyError("minor_units must be int")
        # Runtime guard for untyped callers: the annotation is not enforced by the dataclass.
        if not isinstance(self.currency, str):
            raise MoneyError("currency must be a 3-letter ISO code")
        if len(self.currency) != 3 or not self.currency.isalpha():
            raise MoneyError("currency must be a 3-letter ISO code")
        object.__setattr__(self, "currency", self.currency.upper())

    def __add__(self, other: object) -> Money:
        if not isinstance(other, Money):
            return NotImplemented
        if self.currency != other.currency:
            raise MoneyError("cannot mix currencies")
        return Money(self.minor_units + other.minor_units, self.currency)

    def __sub__(self, other: object) -> Money:
        if not isinstance(other, Money):
            return NotImplemented
        if self.currency != other.currency:
            raise MoneyError("cannot mix currencies")
        return Money(self.minor_units - other.minor_units, self.currency)

    def __mul__(self, other: object) -> Money:
        if isinstance(other, bool) or not isinstance(other, int):
            raise MoneyError("money may only be scaled by int")
        return Money(self.minor_units * other, self.currency)

    def __rmul__(self, other: object) -> Money:
        return self.__mul__(other)
