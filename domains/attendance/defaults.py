"""Provisioning defaults for the attendance states a school starts with.

``docs/product/WORKFLOWS.md`` section 13 makes attendance states school configuration seeded with
defaults; they are not code constants. This tuple is the *provisioning seed* a school begins with, kept
here so a new school and the data migration that seeds existing schools agree. Business logic reads the
``attendance_state`` rows, never these names, so a school that renames or adds states is not fighting the
code. Each entry is ``(code, label, order_index, counts_as_present, is_absent)``.
"""

from __future__ import annotations

DEFAULT_ATTENDANCE_STATES: tuple[tuple[str, str, int, bool, bool], ...] = (
    ("present", "Present", 10, True, False),
    ("late", "Late", 20, True, False),
    ("excused", "Excused", 30, False, False),
    ("absent", "Absent", 40, False, True),
)
