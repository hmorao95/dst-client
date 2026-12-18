"""
This module maps StatBank time codes to the dates they start on.

The time variable (``Tid``) of a StatBank table uses codes such as ``2024``
(year), ``2024K1`` (quarter, *kvartal*), ``2024H1`` (half-year), ``2024M01``
(month), ``2024U05`` (week, *uge*) and ``2024M01D15`` (day). Lists of tables
spell quarters ``2024Q1``, which is accepted too.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import re  # For the time-code patterns
from datetime import date  # For the first day of each period
from typing import TYPE_CHECKING  # For the type-checking guard

import pandas as pd  # For timestamps and date series

if TYPE_CHECKING:
    from collections.abc import (
        Callable,  # For annotating the date rules
        Iterable,  # For annotating the code iterables
    )

__all__ = ["period_start", "period_starts"]

# Each form of time code, with the (year, month, day) of its first day. A
# week's first day is its ISO Monday.
_RULES: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], date]], ...] = (
    (re.compile(r"^(\d{4})$"), lambda m: date(int(m[1]), 1, 1)),
    (
        re.compile(r"^(\d{4})[KQ]([1-4])$", re.IGNORECASE),
        lambda m: date(int(m[1]), 3 * int(m[2]) - 2, 1),
    ),
    (
        re.compile(r"^(\d{4})H([12])$", re.IGNORECASE),
        lambda m: date(int(m[1]), 6 * int(m[2]) - 5, 1),
    ),
    (
        re.compile(r"^(\d{4})M(0[1-9]|1[0-2])$", re.IGNORECASE),
        lambda m: date(int(m[1]), int(m[2]), 1),
    ),
    (
        re.compile(r"^(\d{4})M(0[1-9]|1[0-2])D(0[1-9]|[12]\d|3[01])$", re.IGNORECASE),
        lambda m: date(int(m[1]), int(m[2]), int(m[3])),
    ),
    (
        re.compile(r"^(\d{4})[UW](0[1-9]|[1-4]\d|5[0-3])$", re.IGNORECASE),
        lambda m: date.fromisocalendar(int(m[1]), int(m[2]), 1),
    ),
)


def period_start(code: str) -> pd.Timestamp | None:
    """
    This function returns the first day of a StatBank time code.

    Args:
        code: A time code: ``2024``, ``2024K1`` (or ``2024Q1``), ``2024H2``,
            ``2024M01``, ``2024U05`` (ISO week; its Monday) or ``2024M01D15``.

    Returns:
        The first day of the period, or ``None`` for a code in another form
        (some tables use spans such as ``2023/2024``) or an impossible date.
    """
    text = str(code).strip()
    for pattern, first_day in _RULES:
        if match := pattern.match(text):
            try:
                return pd.Timestamp(first_day(match))
            except ValueError:
                # 2024M02D30, or week 53 of a year that has 52.
                return None
    return None


def period_starts(codes: Iterable[str]) -> pd.Series:
    """
    This function returns the first day of each time code.

    Args:
        codes: Time codes (see :func:`period_start`).

    Returns:
        A ``datetime64[ns]`` series, ``NaT`` where a code is not understood.
    """
    texts = [str(c) for c in codes]
    starts = {c: period_start(c) for c in dict.fromkeys(texts)}
    return (
        pd.Series([starts[c] for c in texts], dtype="object")
        .pipe(pd.to_datetime)
        .astype("datetime64[ns]")
    )
