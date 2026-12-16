"""Tests for the library's logging."""

from __future__ import annotations

import logging

import responses

from tests.conftest import BASE, add_json


def test_library_is_silent_by_default():
    """Importing the package only attaches a NullHandler to its logger."""
    log = logging.getLogger("dst")
    assert any(isinstance(h, logging.NullHandler) for h in log.handlers)


@responses.activate
def test_requests_and_summaries_are_logged(client, caplog):
    """Each POST logs its body at DEBUG; each fetch a summary at INFO."""
    add_json("data", "data_folk1a")
    with caplog.at_level(logging.DEBUG, logger="dst"):
        client.data("FOLK1A", {"OMRÅDE": "000,101", "KØN": "1,2", "Tid": "2024K1"})

    assert 'POST data {"format": "JSONSTAT", "table": "FOLK1A"' in caplog.text
    assert "HTTP 200 for data" in caplog.text
    info = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert info == ["Fetched 4 observations from FOLK1A"]


@responses.activate
def test_cache_hits_are_logged(tmp_path, caplog):
    """A cache hit is logged at DEBUG."""
    from dst import DSTClient

    add_json("subjects", "subjects")
    client = DSTClient(cache_dir=tmp_path)
    with caplog.at_level(logging.DEBUG, logger="dst"):
        client.subjects()
        client.subjects()
    assert f"Cache hit: {BASE}/subjects" in caplog.text
