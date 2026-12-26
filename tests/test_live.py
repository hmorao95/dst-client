"""This module holds the live tests of the real StatBank API (opt in with ``-m live``)."""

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


@pytest.mark.live
def test_live_bulk_leaves_out_zeros():
    """This function checks, live, that BULK leaves out zeros and a wide table shows them (4 requests)."""
    # Nobody is married at the age of 0 or 1.
    asked = {
        "OMRÅDE": "000,101",
        "KØN": "1,2",
        "ALDER": "0,1",
        "CIVILSTAND": "U,G",
        "Tid": "2024K1,2024K2",
    }
    with DSTClient() as client:
        plain = client.data("FOLK1A", asked, wide=True)
        assert plain["000.1.0.G"].tolist() == [0, 0]
        assert len(client.data("FOLK1A", asked, bulk=True)) == 16
        wide = client.data("FOLK1A", asked, bulk=True, wide=True)
        pd.testing.assert_frame_equal(wide, plain)
