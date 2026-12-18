"""This module tests the metadata dataclasses."""

from __future__ import annotations  # For postponed evaluation of annotations

from dst.models import (
    TableInfo,  # For the table metadata model
    TableSummary,  # For the table summary model
    api_datetime,  # For the timestamp parser
)


def test_models_tolerate_odd_fields():
    """This function checks that missing or odd metadata fields fall back to empty values."""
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
