"""One live smoke test of the real StatBank API (opt in with ``-m live``)."""

from __future__ import annotations

import pandas as pd
import pytest

from dst import DSTClient


@pytest.mark.live
def test_live_tableinfo_and_data():
    """Live: FOLK1A's metadata, then two quarters for two regions (2 requests)."""
    with DSTClient() as client:
        info = client.tableinfo("FOLK1A")
        assert info.time_variable is not None
        frame = client.data("FOLK1A", {"OMRÅDE": "000,101", "Tid": "2024K1,2024K2"})
        assert len(frame) == 4
        assert frame["date"].min() == pd.Timestamp("2024-01-01")
        assert frame["value"].gt(0).all()
