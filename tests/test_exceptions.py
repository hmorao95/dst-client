"""This module tests the exception classes."""

from __future__ import annotations  # For postponed evaluation of annotations

from dst.exceptions import (
    BlockedError,  # For checking the blocked-answer error
    CellLimitError,  # For checking the cell-limit error
    DSTError,  # For checking the base error
    DSTHTTPError,  # For checking the HTTP error
    NotFoundError,  # For checking the not-found error
)


def test_hierarchy():
    """This function checks that every package error derives from DSTError; API refusals are HTTP errors."""
    assert issubclass(DSTHTTPError, DSTError)
    assert issubclass(NotFoundError, DSTHTTPError)
    assert issubclass(CellLimitError, DSTHTTPError)
    assert issubclass(BlockedError, DSTError)
    assert not issubclass(BlockedError, DSTHTTPError)


def test_http_error_message_and_attributes():
    """This function checks that the status, URL, detail and API error code are kept and shown."""
    error = DSTHTTPError(400, "https://example.org/x", "No table", "EXTRACT-NOTFOUND")
    assert (error.status_code, error.url, error.detail, error.error_code) == (
        400,
        "https://example.org/x",
        "No table",
        "EXTRACT-NOTFOUND",
    )
    assert str(error) == (
        "StatBank request to https://example.org/x failed [400 EXTRACT-NOTFOUND]: No table"
    )


def test_http_error_without_detail_or_code():
    """This function checks that an empty detail or code leaves no dangling separator."""
    assert str(DSTHTTPError(502, "https://example.org/x")) == (
        "StatBank request to https://example.org/x failed [502]"
    )
