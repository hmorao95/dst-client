"""
This module provides shared pytest fixtures for the dst test-suite.

The files in ``tests/fixtures`` are real answers of the StatBank API, recorded
on 2026-12-11 and trimmed (see ``tests/fixtures/NOTICE.md``). The mocked
routes serve them as the API does: every function is a POST to
``https://api.statbank.dk/v1/<function>``.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import copy  # For fresh copies of recorded answers
import json  # For reading recorded answers and request bodies
from pathlib import Path  # For the fixtures folder
from typing import TYPE_CHECKING, Any  # For the type-checking guard and loose types

import pytest  # For fixtures
import responses  # For mocking the HTTP API
from responses import matchers  # For matching request bodies
from wrapkit.testing import cli_logger_fixture  # For resetting the CLI log handlers

from dst import DSTClient  # For the client fixture
from dst.cli import _CLI_HANDLER_FLAG  # For the flag the CLI marks its handlers with

if TYPE_CHECKING:
    from collections.abc import Iterator  # For annotating the client fixture

# wrapkit's fixtures: a fresh throttle history, recorded sleeps, a fake home.
pytest_plugins = ["wrapkit.testing"]

# Root URL every mocked ``responses`` route is registered against.
BASE = "https://api.statbank.dk/v1"

# Where the recorded answers live.
FIXTURES = Path(__file__).parent / "fixtures"

_CACHE: dict[str, Any] = {}


def load(name: str) -> Any:
    """
    This function returns a fresh copy of a recorded JSON answer.

    Args:
        name: The fixture's file name without ``.json``.

    Returns:
        The decoded JSON.
    """
    if name not in _CACHE:
        _CACHE[name] = json.loads((FIXTURES / f"{name}.json").read_text("utf-8"))
    return copy.deepcopy(_CACHE[name])


def raw(name: str) -> bytes:
    """
    This function returns a recorded answer's bytes as served.

    Args:
        name: The fixture's file name, extension included.

    Returns:
        The bytes.
    """
    return (FIXTURES / name).read_bytes()


def add_json(
    function: str,
    payload: Any,
    *,
    body: dict[str, Any] | None = None,
    status: int = 200,
) -> None:
    """
    This function registers a JSON answer of one API function.

    Args:
        function: ``subjects``, ``tables``, ``tableinfo`` or ``data``.
        payload: The JSON to serve (or a fixture name as ``str``).
        body: When given, the route only matches a request with exactly this
            JSON body.
        status: The HTTP status.
    """
    data = load(payload) if isinstance(payload, str) else payload
    match = [matchers.json_params_matcher(body)] if body is not None else []
    responses.add(
        responses.POST,
        f"{BASE}/{function}",
        body=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        status=status,
        content_type="text/json; charset=utf-8",
        match=match,
    )


def add_body(
    function: str,
    content: bytes,
    *,
    content_type: str = "text/csv; charset=utf-8",
    status: int = 200,
) -> None:
    """
    This function registers a non-JSON answer.

    Args:
        function: The API function.
        content: The bytes to serve.
        content_type: The answer's content type.
        status: The HTTP status.
    """
    responses.add(
        responses.POST,
        f"{BASE}/{function}",
        body=content,
        status=status,
        content_type=content_type,
    )


def sent(index: int = -1) -> dict[str, Any]:
    """
    This function returns the decoded JSON body of a request the mock received.

    Args:
        index: Which call (the last by default).

    Returns:
        The body.
    """
    body = responses.calls[index].request.body
    assert isinstance(body, bytes)
    decoded = json.loads(body.decode("utf-8"))
    assert isinstance(decoded, dict)
    return decoded


@pytest.fixture
def client() -> Iterator[DSTClient]:
    """This function returns a client without an on-disk cache."""
    with DSTClient(cache_dir=None) as instance:
        yield instance


@pytest.fixture(autouse=True)
def _home(isolated_home: Path) -> None:
    """
    This function points the home directory at a temporary folder.

    ``DEFAULT_CACHE_DIR`` means ``~/.cache/dst``; a test that opts in to it
    must not touch the real home directory.
    """


# Undo any CLI logging setup a test made, so tests stay independent.
_reset_package_logger = cli_logger_fixture("dst", _CLI_HANDLER_FLAG)


@pytest.fixture(autouse=True)
def sleeps(wrapkit_fresh_throttles: None, wrapkit_sleeps: list[float]) -> list[float]:
    """
    This function records wrapkit's throttle and retry sleeps instead of sleeping.

    The throttle's request history is shared per host across clients, so it
    is also cleared, letting each test start with a fresh budget.

    Returns:
        The seconds each sleep asked for, in order.
    """
    return wrapkit_sleeps
