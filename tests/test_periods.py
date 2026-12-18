"""This module tests the StatBank time codes."""

from __future__ import annotations  # For postponed evaluation of annotations

import pandas as pd  # For expected timestamps
import pytest  # For parametrised cases

from dst import period_start  # For the single-code helper
from dst.periods import period_starts  # For the series helper


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("2024", "2024-01-01"),
        ("2024K1", "2024-01-01"),
        ("2024K4", "2024-10-01"),
        ("2024Q2", "2024-04-01"),
        ("2024H2", "2024-07-01"),
        ("2024M01", "2024-01-01"),
        ("2024M12", "2024-12-01"),
        ("2026M12D10", "2026-12-10"),
        ("2024U01", "2024-01-01"),
        ("2020U53", "2020-12-28"),
        (" 2024k3 ", "2024-07-01"),
    ],
)
def test_period_start(code, expected):
    """This function checks that each time code form starts on its first day."""
    assert period_start(code) == pd.Timestamp(expected)


@pytest.mark.parametrize(
    "code", ["2023/2024", "2024M13", "2024M02D30", "2021U53", "", "abc"]
)
def test_period_start_unknown(code):
    """This function checks that other forms and impossible dates give None."""
    assert period_start(code) is None


def test_period_starts_series():
    """This function checks that unknown codes become NaT in a datetime64 series."""
    series = period_starts(["2024K1", "x", "2024K1"])
    assert series.dtype == "datetime64[ns]"
    assert series.isna().tolist() == [False, True, False]
