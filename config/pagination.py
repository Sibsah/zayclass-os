"""Shared pagination contract. Every collection endpoint must use this."""

from __future__ import annotations

from typing import TypeVar

from ninja import Schema

T = TypeVar("T")

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


class PageQuery(Schema):
    page: int = 1
    page_size: int = DEFAULT_PAGE_SIZE

    def bounded_size(self) -> int:
        if self.page_size < 1:
            return DEFAULT_PAGE_SIZE
        return min(self.page_size, MAX_PAGE_SIZE)
