"""This module tests the JSON-stat and BULK parsers."""

from __future__ import annotations  # For postponed evaluation of annotations

import pytest  # For raises

from dst.parsing import parse_bulk, parse_jsonstat  # For the parsers under test
from tests.conftest import load, raw  # For recorded answers


def test_jsonstat_flattens_row_major():
    """This function checks that cells follow the dimensions in row-major order."""
    stat = parse_jsonstat(load("data_folk1a"))
    assert stat.dimensions == ["OMRÅDE", "KØN", "ContentsCode", "Tid"]
    assert stat.time == "Tid"
    assert stat.metric == "ContentsCode"
    assert stat.units == {"FOLK1A": "Number"}
    assert stat.source == "Statistics Denmark"
    assert stat.names["OMRÅDE"] == "region"
    assert stat.frame[["OMRÅDE", "KØN"]].to_numpy().tolist() == [
        ["000", "1"],
        ["000", "2"],
        ["101", "1"],
        ["101", "2"],
    ]


def test_jsonstat_other_source():
    """This function checks that DNVALD names Danmarks Nationalbank as its source."""
    assert parse_jsonstat(load("data_dnvald")).source == "Danmarks Nationalbank"


def test_jsonstat_list_index_sparse_values_and_bare_dataset():
    """This function checks that a list index, sparse values and status, and a bare dataset are read."""
    dataset = {
        "dimension": {
            "id": ["A", "Tid"],
            "size": [2, 1],
            "A": {"category": {"index": ["x", "y"]}},
            "Tid": {"category": {"label": {"2024": "2024"}}},
            "role": {"time": ["Tid"]},
        },
        "value": {"1": 5},
        "status": "..",
    }
    stat = parse_jsonstat(dataset)
    assert stat.labels["A"] == {"x": "x", "y": "y"}
    assert stat.frame["value"].isna().tolist() == [True, False]
    assert stat.frame["status"].tolist() == ["..", ".."]
    assert stat.metric is None


def test_jsonstat_errors():
    """This function checks that a non-dataset, wrong sizes and a short value array are errors."""
    with pytest.raises(ValueError, match="not a JSON-stat dataset"):
        parse_jsonstat([1])
    payload = load("data_folk1a")
    payload["dataset"]["dimension"]["size"] = [9, 2, 1, 1]
    with pytest.raises(ValueError, match="do not match"):
        parse_jsonstat(payload)
    payload = load("data_folk1a")
    payload["dataset"]["value"] = [1]
    with pytest.raises(ValueError, match="1 entries for 4 cells"):
        parse_jsonstat(payload)


def test_bulk_danish_decimal_comma():
    """This function checks that Danish BULK answers use a decimal comma."""
    frame = parse_bulk(raw("bulk_pris111_da.csv").decode("utf-8"), decimal_comma=True)
    assert frame.columns.tolist() == ["VAREGR", "ENHED", "TID", "value", "status"]
    assert frame["value"].tolist() == [117.8, 0.9, 1.2]
    assert frame["status"].isna().all()


def test_bulk_bad_header():
    """This function checks that a text without INDHOLD last is not a BULK answer."""
    with pytest.raises(ValueError, match="INDHOLD"):
        parse_bulk("A;B\n1;2\n")
    with pytest.raises(ValueError, match="INDHOLD"):
        parse_bulk("")


def test_bulk_header_only():
    """This function checks that a BULK answer with no rows is an empty frame."""
    frame = parse_bulk("\ufeffA;TID;INDHOLD\r\n")
    assert frame.empty
    assert frame.columns.tolist() == ["A", "TID", "value", "status"]
