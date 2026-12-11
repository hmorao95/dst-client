"""Tests for the JSON-stat and BULK parsers and the time codes."""

from __future__ import annotations

import pandas as pd
import pytest

from dst import period_start
from dst.models import TableInfo, TableSummary, api_datetime
from dst.parsing import parse_bulk, parse_jsonstat
from dst.periods import period_starts
from tests.conftest import load, raw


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
    """Each time code form starts on its first day."""
    assert period_start(code) == pd.Timestamp(expected)


@pytest.mark.parametrize(
    "code", ["2023/2024", "2024M13", "2024M02D30", "2021U53", "", "abc"]
)
def test_period_start_unknown(code):
    """Other forms and impossible dates give None."""
    assert period_start(code) is None


def test_period_starts_series():
    """Unknown codes become NaT in a datetime64 series."""
    series = period_starts(["2024K1", "x", "2024K1"])
    assert series.dtype == "datetime64[ns]"
    assert series.isna().tolist() == [False, True, False]


def test_jsonstat_flattens_row_major():
    """Cells follow the dimensions in row-major order."""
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
    """DNVALD names Danmarks Nationalbank as its source."""
    assert parse_jsonstat(load("data_dnvald")).source == "Danmarks Nationalbank"


def test_jsonstat_list_index_sparse_values_and_bare_dataset():
    """A list index, sparse values and status, and a bare dataset are read."""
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
    """A non-dataset, wrong sizes and a short value array are errors."""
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
    """Danish BULK answers use a decimal comma."""
    frame = parse_bulk(raw("bulk_pris111_da.csv").decode("utf-8"), decimal_comma=True)
    assert frame.columns.tolist() == ["VAREGR", "ENHED", "TID", "value", "status"]
    assert frame["value"].tolist() == [117.8, 0.9, 1.2]
    assert frame["status"].isna().all()


def test_bulk_bad_header():
    """A text without INDHOLD last is not a BULK answer."""
    with pytest.raises(ValueError, match="INDHOLD"):
        parse_bulk("A;B\n1;2\n")
    with pytest.raises(ValueError, match="INDHOLD"):
        parse_bulk("")


def test_bulk_header_only():
    """A BULK answer with no rows is an empty frame."""
    frame = parse_bulk("\ufeffA;TID;INDHOLD\r\n")
    assert frame.empty
    assert frame.columns.tolist() == ["A", "TID", "value", "status"]


def test_models_tolerate_odd_fields():
    """Missing or odd metadata fields fall back to empty values."""
    assert api_datetime("not a date") is None
    assert api_datetime(None) is None
    summary = TableSummary.from_dict({"id": "X"})
    assert summary.updated is None
    assert summary.variables == ()
    info = TableInfo.from_dict(
        {"id": "X", "footnote": {"text": "Note"}, "documentation": None}
    )
    assert info.footnote == "Note"
    assert info.documentation_url is None
    assert info.suppressed_data_value is None
    assert info.time_variable is None
