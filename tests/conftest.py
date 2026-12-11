"""Shared pytest fixtures for the dst test-suite.

The files in ``tests/fixtures`` are real answers of the StatBank API, recorded
on 2026-12-11 and trimmed (see ``tests/fixtures/NOTICE.md``). The mocked
routes serve them as the API does: every function is a POST to
``https://api.statbank.dk/v1/<function>``.
"""

from __future__ import annotations

import copy
import json
import logging
import time
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
import responses
import wrapkit.http
from responses import matchers

from dst import DSTClient
from dst.__main__ import _CLI_HANDLER_FLAG

if TYPE_CHECKING:
    from collections.abc import Iterator

# Root URL every mocked ``responses`` route is registered against.
BASE = "https://api.statbank.dk/v1"

# Where the recorded answers live.
FIXTURES = Path(__file__).parent / "fixtures"

_CACHE: dict[str, Any] = {}


def load(name: str) -> Any:
    """Return a fresh copy of a recorded JSON answer.

    Args:
        name: The fixture's file name without ``.json``.

    Returns:
        The decoded JSON.
    """
    if name not in _CACHE:
        _CACHE[name] = json.loads((FIXTURES / f"{name}.json").read_text("utf-8"))
    return copy.deepcopy(_CACHE[name])


def raw(name: str) -> bytes:
    """Return a recorded answer's bytes as served.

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
    """Register a JSON answer of one API function.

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
    """Register a non-JSON answer.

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
    """Return the decoded JSON body of a request the mock received.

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
    """Return a client without an on-disk cache."""
    with DSTClient(cache_dir=None) as instance:
        yield instance


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the home directory at a temporary folder.

    ``DEFAULT_CACHE_DIR`` means ``~/.cache/dst``; a test that opts in to it
    must not touch the real home directory.
    """
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))


@pytest.fixture(autouse=True)
def _reset_package_logger() -> Iterator[None]:
    """Undo any CLI logging setup a test made, so tests stay independent."""
    yield
    log = logging.getLogger("dst")
    for handler in list(log.handlers):
        if getattr(handler, _CLI_HANDLER_FLAG, False):
            log.removeHandler(handler)
            handler.close()
    log.setLevel(logging.NOTSET)


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record wrapkit's throttle and retry sleeps instead of sleeping.

    The throttle's request history is shared per host across clients, so it
    is also cleared, letting each test start with a fresh budget.

    Returns:
        The seconds each sleep asked for, in order.
    """
    recorded: list[float] = []
    fake_time = SimpleNamespace(
        sleep=recorded.append, monotonic=time.monotonic, time=time.time
    )
    monkeypatch.setattr(wrapkit.http, "time", fake_time)
    monkeypatch.setattr(wrapkit.http, "_SHARED", {})
    return recorded
