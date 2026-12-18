"""This module holds one live smoke test of the real StatBank API (opt in with ``-m live``)."""

from __future__ import annotations  # For postponed evaluation of annotations

import pandas as pd  # For the expected first date
import pytest  # For the live marker

from dst import DSTClient  # For the client under test


@pytest.mark.live
def test_live_tableinfo_and_data():
    """This function checks, live, FOLK1A's metadata, then two quarters for two regions (2 requests)."""
    with DSTClient() as client:
        info = client.tableinfo("FOLK1A")
        assert info.time_variable is not None
        frame = client.data("FOLK1A", {"OMRÅDE": "000,101", "Tid": "2024K1,2024K2"})
        assert len(frame) == 4
        assert frame["date"].min() == pd.Timestamp("2024-01-01")
        assert frame["value"].gt(0).all()
