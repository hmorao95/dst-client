"""
This module provides the HTTP client for the Statistics Denmark StatBank API.

The public entry point is :class:`DSTClient`. It wraps the four functions
under ``https://api.statbank.dk/v1``: ``subjects`` (the subject tree),
``tables`` (the table list), ``tableinfo`` (a table's variables and values)
and ``data``, and returns typed models or tidy :class:`pandas.DataFrame`
objects. Every request is a POST with a JSON body, as the API documentation
recommends.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import json  # For the JSON request bodies and answers
import math  # For missing values and the number of cells
import os  # For telling Windows apart
import secrets  # For the name of the folder a download is written in
import shutil  # For removing that folder
from pathlib import Path  # For the paths of written files
from typing import (
    TYPE_CHECKING,  # For the type-checking guard
    Any,  # For loose JSON types
    Literal,  # For the as_polars overloads
    overload,  # For typing pandas and polars results apart
    override,  # For marking overridden base-client methods
)

import pandas as pd  # For the frames the client returns
from wrapkit.client import BaseClient  # For the shared HTTP client base
from wrapkit.frames import as_polars as _to_polars  # For converting results to polars
from wrapkit.frames import (
    empty_tidy,  # For an empty tidy frame
    tidy_frame,  # For the shared tidy shape
)
from wrapkit.http import (
    RateLimit,  # For the API's rate limit
    RetryPolicy,  # For the default retry policy
)
from wrapkit.io import write_frame  # For writing CSV files
from wrapkit.log import package_logger  # For the package logger

from dst.exceptions import (
    BlockedError,  # For refusing HTML pages
    CellLimitError,  # For selections over the cell limit
    DSTError,  # For the package's base error
    DSTHTTPError,  # For other refusals
    NotFoundError,  # For unknown tables, variables and values
)
from dst.models import (
    Subject,  # For the subject tree
    TableInfo,  # For a table's metadata
    TableSummary,  # For the table list
)
from dst.parsing import (
    parse_bulk,  # For parsing BULK answers
    parse_jsonstat,  # For parsing JSON-stat answers
)
from dst.periods import period_starts  # For dating the periods

if TYPE_CHECKING:
    from collections.abc import (
        Iterable,  # For annotating code and subject iterables
        Iterator,  # For annotating the subject walk
        Mapping,  # For annotating variable mappings
    )

    import polars as pl  # For annotating polars results
    import requests  # For annotating the session and responses
    from wrapkit.cache import CacheDir  # For annotating the cache folder option

    from dst.models import Variable  # For annotating a table's variables

DEFAULT_BASE_URL = "https://api.statbank.dk/v1"
# Streamed BULK answers of large tables take a while to arrive.
DEFAULT_TIMEOUT = 120.0
# Cached answers stay fresh for six hours: StatBank tables are updated at
# 08:00 on working days.
DEFAULT_CACHE_TTL = 6 * 3600.0

#: The languages the API answers in (``lang``).
LANGUAGES = ("en", "da")

#: The most cells a non-streaming data format (CSV, JSON-stat, PX, XLSX, ...)
#: returns; above it the API refuses with ``REQUEST-LIMIT``. Rows times
#: columns, the columns being the variables plus the value.
CELL_LIMIT = 1_000_000

#: Data formats that are streamed, with no cell limit. They cannot eliminate a
#: variable: every variable needs a selection.
STREAMING_FORMATS = ("BULK", "SDMXCOMPACT", "SDMXGENERIC")

#: The formats of the ``data`` function, besides the streamed ones.
DATA_FORMATS = (
    "CSV",
    "JSONSTAT",
    "PX",
    "DSTML",
    "XLSX",
    "HTML",
    "HTML5",
    "HTML5INCLNOTES",
    "PNG",
    *STREAMING_FORMATS,
)

# Formats that are not text: data_raw refuses them, download writes them.
_BINARY_FORMATS = ("XLSX", "PNG")

# Statistics Denmark publishes no request limit (the API page names only the
# cell limit, read 2026-12-11), so the client keeps to one request per second.
# Every client of the same host shares this budget in the process.
RATE_LIMIT = RateLimit(
    requests_per_second=1.0,
    source=(
        "no published limit; client default (none is stated at "
        "https://www.dst.dk/en/Statistik/hjaelp-til-statistikbanken/api, "
        "read 2026-12-11)"
    ),
)

# Retries for transient failures (429, 5xx, dropped connections). A numeric
# Retry-After is honoured in full up to two minutes; every attempt waits on
# the throttle.
RETRY_POLICY = RetryPolicy()

#: The columns after the variables in :meth:`DSTClient.data`'s long shape.
PERIOD_COLUMN = "period"

# The package logger. As a library it only emits records; its NullHandler keeps
# them silent until an application (or the CLI, see ``dst.cli``) attaches
# a handler. The API is public and keyless, so there is nothing to redact.
_log = package_logger("dst")

# A unit of "-" means "it varies"; it carries no information.
_NO_UNIT = {"", "-"}

# Sent on every request: the API requires UTF-8; variable codes hold Danish
# letters.
_HEADERS = {"Content-Type": "application/json; charset=utf-8"}


class DSTClient(BaseClient):
    """
    This class is a thin, typed wrapper over the Statistics Denmark StatBank API.

    Example:
        >>> client = DSTClient()
        >>> df = client.data("FOLK1A", {"OMRÅDE": "000,101", "Tid": "2024K1"})
        >>> df.columns.tolist()
        ['date', 'OMRÅDE', 'OMRÅDE_label', 'period', 'value', 'unit', 'status']

    The client can be used as a context manager to ensure the underlying HTTP
    session is closed::

        with DSTClient(lang="da") as client:
            tables = client.tables(search="befolkning")
    """

    distribution = "dst-client"
    project_url = "https://github.com/hmorao95/dst-client"
    default_base_url = DEFAULT_BASE_URL
    default_timeout = DEFAULT_TIMEOUT
    rate_limit = RATE_LIMIT
    retry_policy = RETRY_POLICY
    logger = _log
    error_class = DSTError
    default_cache_ttl = DEFAULT_CACHE_TTL
    # The client's User-Agent replaces the one of a session passed in.
    force_user_agent = True

    def __init__(  # ruff: ignore[too-many-parameters] - keyword-only configuration
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        lang: str = "en",
        timeout: float = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
        requests_per_second: float | None = None,
        cache_dir: CacheDir = None,
        cache_ttl: float = DEFAULT_CACHE_TTL,
    ) -> None:
        """
        This method configures the client.

        Args:
            base_url: Root URL of the API, version included.
            lang: Language of labels and metadata, ``"en"`` (default) or
                ``"da"`` (case-insensitive).
            timeout: Per-request timeout in seconds.
            session: An existing :class:`requests.Session` to reuse. When
                omitted, the client creates and owns one.
            requests_per_second: Request rate. ``None`` (default) or ``0``
                means :data:`RATE_LIMIT`, one request per second; a slower rate
                is allowed. Every client of the same host shares one budget.
            cache_dir: Directory of an on-disk answer cache. Off by default
                (``None``): every call asks the API. Pass a folder, or
                :data:`wrapkit.cache.DEFAULT_CACHE_DIR` for ``~/.cache/dst``.
            cache_ttl: Seconds a cached answer stays fresh (six hours by
                default); ``0`` always asks the API again.

        Raises:
            ValueError: If ``lang`` is not ``"en"`` or ``"da"``.
            RateLimitError: If ``requests_per_second`` is faster than
                :data:`RATE_LIMIT` (``wrapkit.http.RateLimitError``).
        """  # ruff: ignore[extraneous-docstring-exception] - RateLimitError propagates from wrapkit Throttle
        language = str(lang).strip().lower()
        if language not in LANGUAGES:
            msg = f"lang must be one of {', '.join(LANGUAGES)}, got {lang!r}."
            raise ValueError(msg)
        self.lang = language
        # BaseClient owns the session (closed by close() and ``with`` when it
        # created it), the User-Agent, the cache and the throttle: one per
        # host, shared by every client in the process, gating every network
        # request (retries included, cache hits excluded).
        super().__init__(
            # The base_url attribute is kept without a trailing slash.
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            session=session,
            requests_per_second=requests_per_second,
            cache_dir=cache_dir,
            cache_ttl=cache_ttl,
        )
        # tableinfo answers, kept for the life of the client (BULK labels).
        self._info: dict[str, TableInfo] = {}

    @override
    def _repr_fields(self) -> dict[str, object]:
        """
        This method shows the language and the timeout in ``repr``.

        Returns:
            ``lang``, then BaseClient's fields (``timeout``).
        """
        return {"lang": self.lang, **super()._repr_fields()}

    # -- low-level ---------------------------------------------------------

    @override
    def _announce(
        self,
        method: str,
        label: str,
        pairs: list[tuple[str, Any]],
        body: object = None,
    ) -> None:
        """
        This method logs a request at DEBUG with its JSON body (the API is keyless).

        Args:
            method: The HTTP method.
            label: The API function.
            pairs: The query parameters (none: the body carries everything).
            body: The UTF-8 JSON body.
        """
        del pairs
        text = body.decode("utf-8") if isinstance(body, bytes) else body
        self.logger.debug("%s %s %s", method, label, text)

    @override
    def _check(self, resp: requests.Response, label: str) -> None:
        """
        This method turns an error answer or an HTML page into the package's exception.

        Args:
            resp: The answer.
            label: The API function.

        Raises:
            NotFoundError: If a table, variable or value does not exist.
            CellLimitError: If the selection is over the format's cell limit.
            DSTHTTPError: If the API refuses the request for another reason.
            BlockedError: If the API answers with an HTML page.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _raise_for_error and _refuse_html
        del label
        if not resp.ok:
            _raise_for_error(resp)
        _refuse_html(resp)

    def _post(
        self, function: str, body: dict[str, Any], *, stream: bool = False
    ) -> requests.Response:
        """
        This method sends one POST request and checks its answer.

        The body is sent as UTF-8 JSON with the Danish letters unescaped. An
        answer that is not streamed goes through the cache, if the client has
        one (keyed by the function and the body, ``lang`` included).

        Args:
            function: ``subjects``, ``tables``, ``tableinfo`` or ``data``.
            body: The JSON body (``lang`` is added).
            stream: Leave the body unread, to stream it to a file.

        Returns:
            The successful answer.

        Raises:
            NotFoundError: If a table, variable or value does not exist.
            CellLimitError: If the selection is over the format's cell limit.
            DSTHTTPError: If the API refuses the request for another reason.
            BlockedError: If the API answers with an HTML page.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _check
        text = json.dumps({**body, "lang": self.lang}, ensure_ascii=False)
        # Encoded here, not passed as json=: requests would escape the Danish
        # letters and drop the charset from the Content-Type.
        return self._send(
            "POST",
            function,
            data=text.encode("utf-8"),
            headers=_HEADERS,
            label=function,
            cache=not stream,
            stream=stream,
        )

    def _text(self, function: str, body: dict[str, Any]) -> str:
        """
        This method sends a request (or reads the cache) and returns the answer's text.

        Args:
            function: The API function.
            body: The JSON body.

        Returns:
            The answer, decoded as UTF-8, without a byte-order mark.
        """
        # BaseClient decodes the answer as UTF-8 (response_encoding), so
        # Danish letters never depend on guessing. CSV answers start with a
        # byte-order mark.
        return self._post(function, body).text.lstrip("﻿")

    def _json(self, function: str, body: dict[str, Any]) -> Any:
        """
        This method sends a request (or reads the cache) and decodes the JSON answer.

        Args:
            function: The API function.
            body: The JSON body (``format`` is set to ``JSON`` unless given).

        Returns:
            The decoded payload.

        Raises:
            ValueError: If the answer is not JSON.
        """
        text = self._text(function, {"format": "JSON", **body})
        try:
            return json.loads(text)
        except ValueError as exc:
            msg = f"StatBank answered {function} with a body that is not JSON."
            raise ValueError(msg) from exc

    # -- subjects and tables -----------------------------------------------

    def subjects(
        self,
        subjects: str | Iterable[str] | None = None,
        *,
        recursive: bool = False,
        include_tables: bool = False,
        omit_inactive: bool = False,
    ) -> list[Subject]:
        """
        This method fetches the subject tree (the ``subjects`` function).

        Args:
            subjects: Subject codes to start from (``"2"``, ``["2", "3"]``, or
                ``"2,3"``); ``None`` for the top level.
            recursive: Fill in every level below (``hasSubjects`` nodes).
            include_tables: List each leaf subject's tables.
            omit_inactive: Leave out subjects that are no longer updated.

        Returns:
            The subjects, as the API orders them.
        """
        body: dict[str, Any] = {
            "recursive": recursive,
            "includeTables": include_tables,
            "omitInactiveSubjects": omit_inactive,
        }
        if subjects is not None:
            body["subjects"] = _codes(subjects)
        payload = self._json("subjects", body)
        return [Subject.from_dict(item) for item in _as_list(payload)]

    def subjects_frame(
        self,
        subjects: str | Iterable[str] | None = None,
        *,
        recursive: bool = False,
        omit_inactive: bool = False,
    ) -> pd.DataFrame:
        """
        This method fetches the subject tree as a flat DataFrame, parents before children.

        Args:
            subjects: Subject codes to start from (see :meth:`subjects`).
            recursive: Include every level below.
            omit_inactive: Leave out subjects that are no longer updated.

        Returns:
            Columns ``id``, ``description``, ``parent`` (``<NA>`` at the
            top), ``level`` (0 at the top), ``active`` and ``has_subjects``.
        """
        tree = self.subjects(subjects, recursive=recursive, omit_inactive=omit_inactive)
        rows = [
            {
                "id": node.id,
                "description": node.description,
                "parent": parent,
                "level": level,
                "active": node.active,
                "has_subjects": node.has_subjects,
            }
            for node, parent, level in _walk(tree, None, 0)
        ]
        columns = ["id", "description", "parent", "level", "active", "has_subjects"]
        frame = pd.DataFrame(rows, columns=columns)
        return frame.astype(
            {"id": "string", "description": "string", "parent": "string"}
        )

    def table_list(
        self,
        subjects: str | Iterable[str] | None = None,
        *,
        past_days: int | None = None,
        include_inactive: bool = False,
    ) -> list[TableSummary]:
        """
        This method fetches the list of tables (the ``tables`` function) as models.

        Args:
            subjects: Only the tables under these subject codes.
            past_days: Only the tables updated in the last ``past_days`` days.
            include_inactive: Also list tables that are no longer updated.

        Returns:
            One :class:`TableSummary` per table.

        Raises:
            ValueError: If ``past_days`` is not a positive whole number.
        """
        body: dict[str, Any] = {"includeInactive": include_inactive}
        if subjects is not None:
            body["subjects"] = _codes(subjects)
        if past_days is not None:
            if (
                isinstance(past_days, bool)
                or not isinstance(past_days, int)
                or past_days < 1
            ):
                msg = f"past_days must be a whole number of days, 1 or more, got {past_days!r}."
                raise ValueError(msg)
            body["pastDays"] = past_days
        payload = self._json("tables", body)
        return [TableSummary.from_dict(item) for item in _as_list(payload)]

    def tables(
        self,
        subjects: str | Iterable[str] | None = None,
        *,
        search: str | None = None,
        past_days: int | None = None,
        include_inactive: bool = False,
    ) -> pd.DataFrame:
        """
        This method lists tables as a DataFrame, optionally searched and filtered.

        The API has no text search: ``search`` filters the list here, so one
        request is sent whatever it holds.

        Args:
            subjects: Only the tables under these subject codes.
            search: Keep tables whose code or title holds every word of it
                (words are separated by spaces or commas), ignoring case
                (``"population quarter"``).
            past_days: Only the tables updated in the last ``past_days`` days.
            include_inactive: Also list tables that are no longer updated.

        Returns:
            Columns ``id``, ``text``, ``unit``, ``updated``, ``first_period``,
            ``latest_period``, ``active`` and ``variables`` (the variable
            names, joined by ``", "``), in the API's order.
        """
        summaries = self.table_list(
            subjects, past_days=past_days, include_inactive=include_inactive
        )
        if search:
            # Commas separate words too: "demand, supply".
            words = search.casefold().replace(",", " ").split()
            summaries = [
                t
                for t in summaries
                if all(w in f"{t.id} {t.text}".casefold() for w in words)
            ]
        frame = pd.DataFrame(
            {
                "id": [t.id for t in summaries],
                "text": [t.text for t in summaries],
                "unit": [t.unit for t in summaries],
                "updated": pd.to_datetime(
                    pd.Series([t.updated for t in summaries], dtype="object")
                ).astype("datetime64[ns]"),
                "first_period": [t.first_period for t in summaries],
                "latest_period": [t.latest_period for t in summaries],
                "active": pd.Series([t.active for t in summaries], dtype="bool"),
                "variables": [", ".join(t.variables) for t in summaries],
            }
        )
        text_columns = [
            "id",
            "text",
            "unit",
            "first_period",
            "latest_period",
            "variables",
        ]
        return frame.astype(dict.fromkeys(text_columns, "string"))

    # -- table metadata ----------------------------------------------------

    def tableinfo(self, table: str) -> TableInfo:
        """
        This method fetches a table's metadata: its variables and their values.

        The answer is kept for the life of the client, so asking again (or a
        ``bulk=True`` :meth:`data` call, which needs the labels) sends no
        second request.

        Args:
            table: The table code (``FOLK1A``), case-insensitive.

        Returns:
            The metadata.

        Raises:
            NotFoundError: If the table does not exist.
            ValueError: If the answer is not a JSON object.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _post
        table_id = _table_id(table)
        if table_id not in self._info:
            payload = self._json("tableinfo", {"table": table_id})
            if not isinstance(payload, dict):
                msg = "Unexpected StatBank tableinfo answer: not an object."
                raise ValueError(msg)
            self._info[table_id] = TableInfo.from_dict(payload)
        return self._info[table_id]

    def variables(self, table: str) -> pd.DataFrame:
        """
        This method lists a table's variables.

        Args:
            table: The table code.

        Returns:
            Columns ``id`` (the code used in selections), ``text``,
            ``elimination`` (may be left out of a selection), ``time``,
            ``map`` and ``n_values``.
        """
        info = self.tableinfo(table)
        frame = pd.DataFrame(
            {
                "id": [v.id for v in info.variables],
                "text": [v.text for v in info.variables],
                "elimination": pd.Series(
                    [v.elimination for v in info.variables], dtype="bool"
                ),
                "time": pd.Series([v.time for v in info.variables], dtype="bool"),
                "map": [v.map for v in info.variables],
                "n_values": pd.Series(
                    [len(v.values) for v in info.variables], dtype="int64"
                ),
            }
        )
        return frame.astype({"id": "string", "text": "string", "map": "string"})

    def values(self, table: str, variable: str) -> pd.DataFrame:
        """
        This method lists the values of one variable of a table.

        Args:
            table: The table code.
            variable: The variable code, case-insensitive (``Tid``, ``OMRÅDE``).

        Returns:
            Columns ``id`` (the code to select) and ``text``, in the table's
            order.

        Raises:
            ValueError: If the table has no such variable.
        """
        try:
            found = self.tableinfo(table).variable(str(variable))
        except KeyError as exc:
            raise ValueError(exc.args[0]) from exc
        # Variable.values (the model's tuple), not pandas' .values.
        entries = found.values  # ruff: ignore[pandas-use-of-dot-values] - a dataclass field
        return pd.DataFrame(
            {
                "id": pd.Series([v.id for v in entries], dtype="string"),
                "text": pd.Series([v.text for v in entries], dtype="string"),
            }
        )

    # -- data --------------------------------------------------------------

    @overload
    def data(
        self,
        table: str,
        variables: Mapping[str, Any] | None = ...,
        *,
        bulk: bool = ...,
        wide: bool = ...,
        labels: bool = ...,
        as_polars: Literal[False] = ...,
    ) -> pd.DataFrame: ...

    @overload
    def data(
        self,
        table: str,
        variables: Mapping[str, Any] | None = ...,
        *,
        bulk: bool = ...,
        wide: bool = ...,
        labels: bool = ...,
        as_polars: Literal[True],
    ) -> pl.DataFrame: ...

    def data(
        self,
        table: str,
        variables: Mapping[str, Any] | None = None,
        *,
        bulk: bool = False,
        wide: bool = False,
        labels: bool = True,
        as_polars: bool = False,
    ) -> pd.DataFrame | pl.DataFrame:
        """
        This method fetches data from a table as a tidy DataFrame.

        By default one ``JSONSTAT`` request: it carries the codes and labels
        of every variable, and is limited to :data:`CELL_LIMIT` cells. A
        variable left out of ``variables`` is eliminated (the API sums over it
        or shows its total) when the table allows it; leave out the time
        variable and only the latest period comes back.

        With ``bulk=True`` the streamed ``BULK`` format is used instead: no
        cell limit, but every variable needs a selection (``"*"`` for all), a
        combination the API leaves out means 0, and the labels come from one
        :meth:`tableinfo` request. With ``wide=True`` as well, those zeros are
        filled in and NaN is a missing cell, as without ``bulk``. Two
        exceptions: a value of a variable that is 0 throughout, such as a
        period, is added only if it was chosen by code or ``"*"`` (with an
        expression nothing says that it is absent), and a table that would be
        over :data:`CELL_LIMIT` cells holds only the series and periods that
        have a row in the answer (a warning in the log counts the others, which
        are 0 throughout).

        Args:
            table: The table code (``FOLK1A``), case-insensitive.
            variables: Variable code to its values: a code (``"101"``), a list
                of codes, or a string of comma-separated codes and expressions:
                ``"*"`` (all values), ``"*K1"`` (codes ending in ``K1``),
                ``">=2020K1<=2024K4"`` (a range), ``"(1)"`` (the latest
                period) or ``"(-n+3)"`` (the three latest), ``"sum(0-4;5-9)"``.
                Codes are case-sensitive; variable codes are spelled as in
                :meth:`variables` (``OMRÅDE``, ``Tid``).
            bulk: Use the streamed ``BULK`` format (for pulls over the cell
                limit).
            wide: Pivot to ``date`` and ``period`` plus one column per
                combination of the other variables' codes (joined by ``.``).
            labels: Add a ``<code>_label`` column after each variable.
            as_polars: Return a :class:`polars.DataFrame` (requires the
                ``polars`` extra).

        Returns:
            The tidy long shape: ``date`` (``datetime64[ns]``, the first day of
            the period; ``NaT`` for a time code in another form), one column
            per selected variable with its codes (and ``<code>_label``),
            ``period`` (the time code, ``2024K1``), ``value`` (``float64``,
            NaN when missing), ``unit`` and ``status`` (the API's symbol for a
            missing value, such as ``..``), sorted by the variables, then
            date. With ``wide=True``, one column per series.

        Raises:
            ValueError: If a selection is empty or names a variable twice, or
                with ``bulk=True`` a variable has none.
            NotFoundError: If the table, a variable or a value does not exist.
            CellLimitError: If the selection is over :data:`CELL_LIMIT` cells
                (use ``bulk=True``).
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _post
        table_id = _table_id(table)
        selection = _selection(variables)
        if bulk:
            long, dims = self._bulk_long(table_id, selection)
        else:
            long, dims = self._jsonstat_long(table_id, selection)
        _log.info("Fetched %d observations from %s", len(long), table_id)
        left_out = math.nan
        if bulk and wide:
            info = self.tableinfo(table_id)
            left_out = _left_out_value(info)
            long = _add_left_out(long, info, selection, left_out)
        frame = _tidy(long, dims, labels=labels)
        if wide:
            frame = _to_wide(frame, dims, left_out)
        return _to_polars(frame, "dst-client") if as_polars else frame

    def _jsonstat_long(
        self, table_id: str, selection: list[tuple[str, list[str]]]
    ) -> tuple[pd.DataFrame, list[tuple[str, dict[str, str]]]]:
        """
        This method fetches a selection as JSON-stat and flattens it.

        Args:
            table_id: The table code.
            selection: The normalised selection.

        Returns:
            The long frame (variable codes, ``period``, ``value``, ``unit``,
            ``status``) and each variable with its code-to-label map.
        """
        body = _data_body(table_id, selection, "JSONSTAT")
        stat = parse_jsonstat(self._json("data", body))
        source = stat.frame
        dims = [
            (d, stat.labels[d])
            for d in stat.dimensions
            if d != stat.time and not (d == stat.metric and len(stat.labels[d]) == 1)
        ]
        long = pd.DataFrame({d: source[d] for d, _ in dims})
        long[PERIOD_COLUMN] = source[stat.time] if stat.time else pd.NA
        long["value"] = source["value"]
        long["unit"] = source[stat.metric].map(stat.units) if stat.metric else None
        long["status"] = source["status"]
        if stat.time is None or not any(
            c.casefold() == stat.time.casefold() for c, _ in selection
        ):
            _log.debug(
                "No time selection for %s: the API returns the latest period", table_id
            )
        return long, dims

    def _bulk_long(
        self, table_id: str, selection: list[tuple[str, list[str]]]
    ) -> tuple[pd.DataFrame, list[tuple[str, dict[str, str]]]]:
        """
        This method fetches a selection in the streamed BULK format and flattens it.

        Args:
            table_id: The table code.
            selection: The normalised selection.

        Returns:
            As :meth:`_jsonstat_long`.

        Raises:
            ValueError: If a variable has no selection (BULK cannot eliminate
                one), or the answer has a column the table does not.
        """
        info = self.tableinfo(table_id)
        chosen = {code.casefold() for code, _ in selection}
        missing = [v.id for v in info.variables if v.id.casefold() not in chosen]
        if missing:
            msg = (
                f"bulk=True needs a selection for every variable of {table_id}; "
                f"missing: {', '.join(missing)} (use '*' for all values)."
            )
            raise ValueError(msg)
        body = _data_body(table_id, selection, "BULK", valuePresentation="Code")
        raw = parse_bulk(self._text("data", body), decimal_comma=self.lang == "da")
        by_header = {v.id.upper(): v for v in info.variables}
        long = pd.DataFrame(index=raw.index)
        dims: list[tuple[str, dict[str, str]]] = []
        period: pd.Series = pd.Series(pd.NA, index=raw.index, dtype="object")
        for header in raw.columns[:-2]:
            variable = by_header.get(header.upper())
            if variable is None:
                msg = f"BULK answer for {table_id} has an unknown column {header!r}."
                raise ValueError(msg)
            if variable.time:
                period = raw[header]
                continue
            long[variable.id] = raw[header]
            dims.append((variable.id, variable.labels()))
        long[PERIOD_COLUMN] = period
        long["value"] = raw["value"]
        long["unit"] = None if info.unit.strip() in _NO_UNIT else info.unit
        long["status"] = raw["status"]
        return long, dims

    def data_raw(
        self,
        table: str,
        variables: Mapping[str, Any] | None = None,
        *,
        fmt: str = "CSV",
        value_presentation: str | None = None,
        time_order: str | None = None,
    ) -> str:
        """
        This method fetches data in one of the API's text formats, unparsed.

        Args:
            table: The table code.
            variables: The selection (see :meth:`data`).
            fmt: A text format: ``CSV`` (default), ``JSONSTAT``, ``PX``,
                ``DSTML``, ``HTML``, ``BULK``, ``SDMXCOMPACT``, ...
            value_presentation: ``Default``, ``Code``, ``Value``,
                ``CodeAndValue`` or ``ValueAndCode``.
            time_order: ``Ascending`` or ``Descending``.

        Returns:
            The answer's text (without a byte-order mark).

        Raises:
            ValueError: If ``fmt`` is unknown or binary (use :meth:`download`).
        """
        kind = _format(fmt)
        if kind in _BINARY_FORMATS:
            msg = f"{kind} is not a text format; use download() to save it to a file."
            raise ValueError(msg)
        body = _data_body(
            _table_id(table),
            _selection(variables),
            kind,
            valuePresentation=value_presentation,
            timeOrder=time_order,
        )
        return self._text("data", body)

    def download(
        self,
        path: str | Path,
        table: str,
        variables: Mapping[str, Any] | None = None,
        *,
        fmt: str = "BULK",
        value_presentation: str | None = None,
        time_order: str | None = None,
    ) -> Path:
        """
        This method streams data in any of the API's formats straight to a file.

        Meant for large pulls: with ``BULK`` (the default) the answer is
        written as it arrives, with no cell limit and nothing held in memory.
        The cache is not used.

        The answer is written in a temporary folder beside ``path`` and moved
        there once it is complete. If the connection drops on the way, the
        error is raised, without another attempt, and an earlier file is left
        as it was. If ``path`` is a link, the file it points to is replaced. A
        pipe or a device (``/dev/stdout``) gets the answer as it arrives.

        Args:
            path: The destination file.
            table: The table code.
            variables: The selection (see :meth:`data`; ``BULK`` needs every
                variable).
            fmt: Any data format (see :data:`DATA_FORMATS`).
            value_presentation: ``Default``, ``Code``, ``Value``,
                ``CodeAndValue`` or ``ValueAndCode``.
            time_order: ``Ascending`` or ``Descending``.

        Returns:
            The path written.

        Raises:
            ValueError: If the answer is empty or shorter than announced.
            OSError: If the file cannot be written.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by open, mkdir and _save_answer
        target = Path(path)
        body = _data_body(
            _table_id(table),
            _selection(variables),
            _format(fmt),
            valuePresentation=value_presentation,
            timeOrder=time_order,
        )
        if target.is_file() or target.is_dir():
            # A folder, or a file that is locked or read-only, is refused now
            # and not once the download is complete. Nothing is written.
            with target.open("ab"):
                pass
        elif target.exists():
            # A pipe or a device holds nothing to keep.
            size = self._save_answer(body, target, target)
            _log.info("Wrote %d bytes to %s", size, target)
            return target
        # A link keeps pointing at its file, which gets the new content.
        real = target.resolve() if target.is_symlink() else target
        # Not tempfile: on Windows its folder is private, and so is a file moved
        # out of it; where no file may be added, it tries names without end.
        folder = real.with_name(f".dst-{secrets.token_hex(8)}")
        try:
            folder.mkdir(mode=0o777 if os.name == "nt" else 0o700)
        except OSError as error:
            # Name the destination's folder, not the one it does not take.
            error.filename = str(folder.parent)
            raise
        try:
            whole = folder / real.name
            size = self._save_answer(body, whole, target)
            whole.replace(real)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        _log.info("Wrote %d bytes to %s", size, target)
        return target

    def _save_answer(self, body: dict[str, Any], path: Path, target: Path) -> int:
        """
        This method streams the answer of a ``data`` request to a new file.

        Args:
            body: The JSON body of the request.
            path: The file to write.
            target: The file it is meant for, named in the error.

        Returns:
            The number of bytes written.

        Raises:
            ValueError: If the answer is empty or shorter than announced.
        """
        response = self._post("data", body, stream=True)
        size = 0
        try:
            with path.open("wb") as stream:
                for chunk in response.iter_content(chunk_size=1 << 16):
                    stream.write(chunk)
                    size += len(chunk)
        finally:
            response.close()
        expected = _least_size(response)
        if size < expected:
            msg = (
                f"StatBank's answer has {size} bytes instead of at least "
                f"{expected}; {target} was not written."
            )
            raise ValueError(msg)
        return size

    # -- files -------------------------------------------------------------

    def to_csv(
        self,
        path: str | Path,
        table: str,
        variables: Mapping[str, Any] | None = None,
        *,
        bulk: bool = False,
        wide: bool = False,
    ) -> int:
        """
        This method fetches data and writes the tidy frame to a CSV file.

        Args:
            path: Destination CSV path.
            table: The table code.
            variables: The selection (see :meth:`data`).
            bulk: Use the streamed ``BULK`` format.
            wide: Write one column per series.

        Returns:
            The number of rows written.
        """
        frame = self.data(table, variables, bulk=bulk, wide=wide)
        write_frame(frame, path, "csv")
        _log.info("Wrote %d rows to %s", len(frame), path)
        return len(frame)

    def to_excel(
        self,
        path: str | Path,
        table: str,
        variables: Mapping[str, Any] | None = None,
        *,
        bulk: bool = False,
        wide: bool = False,
    ) -> int:
        """
        This method fetches data and writes it to an Excel workbook (sheet ``data``).

        Args:
            path: Destination ``.xlsx`` path.
            table: The table code.
            variables: The selection (see :meth:`data`).
            bulk: Use the streamed ``BULK`` format.
            wide: Write one column per series.

        Returns:
            The number of rows written.
        """
        frame = self.data(table, variables, bulk=bulk, wide=wide)
        write_frame(frame, path, "excel")
        _log.info("Wrote %d rows to %s", len(frame), path)
        return len(frame)

    def to_parquet(
        self,
        path: str | Path,
        table: str,
        variables: Mapping[str, Any] | None = None,
        *,
        bulk: bool = False,
        wide: bool = False,
    ) -> Path:
        """
        This method fetches data and writes it to a Parquet file.

        Args:
            path: Destination ``.parquet`` path.
            table: The table code.
            variables: The selection (see :meth:`data`).
            bulk: Use the streamed ``BULK`` format.
            wide: Write one column per series.

        Returns:
            The path that was written.
        """
        frame = self.data(table, variables, bulk=bulk, wide=wide)
        written = write_frame(frame, path, "parquet")
        _log.info("Wrote %d rows to %s", len(frame), written)
        return written


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _raise_for_error(response: requests.Response) -> None:
    """
    This function turns a non-success answer into the package's exception.

    The API answers a refused request with HTTP 400 and a JSON body
    ``{"errorTypeCode": ..., "message": ...}`` (the same text is in a
    ``StatbankAPI-Error-<code>`` header).

    Args:
        response: The failed response.

    Raises:
        NotFoundError: For ``EXTRACT-NOTFOUND`` (table, variable or value).
        CellLimitError: For ``REQUEST-LIMIT``.
        DSTHTTPError: Otherwise.
    """  # ruff: ignore[extraneous-docstring-exception] - raised by _refuse_html
    _refuse_html(response)
    code = ""
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        code = str(body.get("errorTypeCode") or "")
        detail = str(body.get("message") or "")
    else:
        # Not the API's JSON: keep a short slice, the rest is noise.
        detail = " ".join(response.text.split())[:200]
    error: type[DSTHTTPError] = DSTHTTPError
    if code == "EXTRACT-NOTFOUND":
        error = NotFoundError
    elif code == "REQUEST-LIMIT":
        error = CellLimitError
    raise error(response.status_code, response.url, detail, code)


def _least_size(response: requests.Response) -> int:
    """
    This function returns the fewest bytes a complete answer can have.

    urllib3 raises when a body stops before its ``Content-Length`` only from
    version 2 on.

    Args:
        response: The answer.

    Returns:
        The announced length, or 1 when there is none or it is that of the
        compressed body.
    """
    announced = response.headers.get("Content-Length", "")
    if "Content-Encoding" in response.headers or not announced.isdigit():
        return 1
    return max(int(announced), 1)


def _refuse_html(response: requests.Response) -> None:
    """
    This function raises when an answer is an HTML page rather than the API's data.

    The API itself never answers in HTML unless the ``HTML`` formats are
    asked for; a page is a bot challenge, a maintenance notice or a proxy
    error, and is never worked around.

    Args:
        response: The answer.

    Raises:
        BlockedError: If the answer is an HTML page the request did not ask
            for.
    """
    kind = response.headers.get("Content-Type", "").lower()
    if "text/html" not in kind:
        return
    sent = response.request.body if response.request is not None else None
    asked = sent.decode("utf-8") if isinstance(sent, bytes) else str(sent or "")
    if response.ok and '"format": "HTML' in asked:
        return
    msg = (
        f"StatBank answered {response.url} with an HTML page (HTTP "
        f"{response.status_code}) instead of data: a bot challenge, a "
        "maintenance page or a proxy error. Try again later."
    )
    raise BlockedError(msg)


def _as_list(payload: Any) -> list[dict[str, Any]]:
    """
    This function checks that a success payload is a list of objects.

    Args:
        payload: The decoded JSON.

    Returns:
        The payload, typed as a list of objects.

    Raises:
        ValueError: If it is not a list of objects.
    """
    if isinstance(payload, list) and all(isinstance(i, dict) for i in payload):
        return payload
    msg = f"Unexpected StatBank answer: expected a list of objects, got {type(payload).__name__}."
    raise ValueError(msg)


def _walk(
    nodes: Iterable[Subject], parent: str | None, level: int
) -> Iterator[tuple[Subject, str | None, int]]:
    """
    This function walks a subject tree depth-first, parents before children.

    Args:
        nodes: The subjects at this level.
        parent: Their parent's code, or ``None`` at the top.
        level: Their depth.

    Yields:
        Each subject with its parent's code and its depth.
    """
    for node in nodes:
        yield node, parent, level
        yield from _walk(node.subjects, node.id, level + 1)


def _codes(values: str | Iterable[str]) -> list[str]:
    """
    This function turns a code argument into a list of distinct codes.

    Args:
        values: One code, a comma-separated string, or an iterable of codes.

    Returns:
        The codes, stripped, without duplicates, in their first order.

    Raises:
        ValueError: If no code is given.
    """
    raw = values.split(",") if isinstance(values, str) else [str(v) for v in values]
    codes = list(dict.fromkeys(c.strip() for c in raw if c.strip()))
    if not codes:
        msg = "Give at least one code."
        raise ValueError(msg)
    return codes


def _table_id(table: str) -> str:
    """
    This function validates a table code.

    Args:
        table: The code, any case.

    Returns:
        The code, stripped and upper-cased (the API's spelling).

    Raises:
        ValueError: If it is blank.
    """
    text = str(table).strip().upper()
    if not text:
        msg = "Give a StatBank table code, such as FOLK1A."
        raise ValueError(msg)
    return text


def _format(fmt: str) -> str:
    """
    This function validates a data format.

    Args:
        fmt: The format, any case.

    Returns:
        The format, upper-cased.

    Raises:
        ValueError: If it is not one of :data:`DATA_FORMATS`.
    """
    text = str(fmt).strip().upper()
    if text not in DATA_FORMATS:
        msg = f"fmt must be one of {', '.join(DATA_FORMATS)}, got {fmt!r}."
        raise ValueError(msg)
    return text


def split_values(text: str) -> list[str]:
    """
    This function splits a comma-separated selection, keeping commas inside brackets.

    ``"000,101"`` is two codes; ``"sum(0-4,5-9)"`` (a sum whose parts are
    separated by commas) is one expression.

    Args:
        text: The selection text.

    Returns:
        The non-blank parts, stripped.
    """
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    for char in text:
        if char in "([":
            depth += 1
        elif char in ")]":
            depth = max(depth - 1, 0)
        if char == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return [p.strip() for p in parts if p.strip()]


def _selection(variables: Mapping[str, Any] | None) -> list[tuple[str, list[str]]]:
    """
    This function normalises a ``variables`` argument.

    Args:
        variables: Variable code to a value, a comma-separated string or an
            iterable of values; ``None`` for no selection.

    Returns:
        ``(code, values)`` pairs, in the given order.

    Raises:
        ValueError: If a variable has no value, or is named twice in two
            spellings (``Tid`` and ``TID``).
    """
    pairs: list[tuple[str, list[str]]] = []
    spelled: dict[str, str] = {}
    for code, raw in (variables or {}).items():
        first = spelled.setdefault(str(code).strip().casefold(), code)
        if first != code:
            msg = (
                f"The selection names a variable twice: {first!r} and {code!r}; "
                "give all its values under one code."
            )
            raise ValueError(msg)
        values = (
            split_values(str(raw))
            if isinstance(raw, (str, int))
            else [str(v).strip() for v in raw if str(v).strip()]
        )
        if not values:
            msg = f"Variable {code!r} has an empty selection."
            raise ValueError(msg)
        pairs.append((str(code).strip(), values))
    return pairs


def _data_body(
    table_id: str,
    selection: list[tuple[str, list[str]]],
    fmt: str,
    **options: str | None,
) -> dict[str, Any]:
    """
    This function builds the JSON body of a ``data`` request.

    Args:
        table_id: The table code.
        selection: The normalised selection.
        fmt: The data format.
        **options: Extra fields (``valuePresentation``, ``timeOrder``);
            ``None`` ones are left out.

    Returns:
        The body.
    """
    body: dict[str, Any] = {
        "table": table_id,
        "format": fmt,
        "variables": [{"code": code, "values": values} for code, values in selection],
    }
    body.update({k: v for k, v in options.items() if v is not None})
    return body


def _left_out_value(info: TableInfo) -> float:
    """
    This function returns the value of the cells that a BULK answer leaves out.

    Args:
        info: The table's metadata.

    Returns:
        The table's ``suppressedDataValue``: 0 when it names none, NaN when it
        is a symbol such as ``..``.
    """
    try:
        return float((info.suppressed_data_value or "0").replace(",", "."))
    except ValueError:
        return math.nan


def _asked_codes(variable: Variable, values: list[str], found: pd.Series) -> list[str]:
    """
    This function lists the codes of a variable that a selection asks for.

    Args:
        variable: The variable.
        values: Its selection.
        found: The codes in the answer.

    Returns:
        The codes chosen by ``*`` or by code, and those in the answer. Only the
        API can read an expression (``*K1``, ``(-n+3)``), so the codes it stands
        for are those in the answer.
    """
    known = variable.labels()
    asked = known if "*" in values else [v for v in values if v in known]
    return list(dict.fromkeys([*asked, *found.unique()]))


def _add_left_out(
    long: pd.DataFrame,
    info: TableInfo,
    selection: list[tuple[str, list[str]]],
    value: float,
) -> pd.DataFrame:
    """
    This function adds the cells asked for that a BULK answer leaves out.

    Only a table within :data:`CELL_LIMIT`, which the API would also give
    without BULK, is completed. A larger one can have far more empty
    combinations than memory holds, so it is returned as it is.

    Args:
        long: The long frame of the answer.
        info: The table's metadata.
        selection: The normalised selection.
        value: The value of the cells left out.

    Returns:
        The long frame, with a row for every combination asked for if the
        table is within the limit.
    """
    chosen = {code.casefold(): values for code, values in selection}
    asked: dict[str, list[str]] = {}
    for variable in info.variables:
        column = PERIOD_COLUMN if variable.time else variable.id
        values = chosen[variable.id.casefold()]
        asked[column] = _asked_codes(variable, values, long[column])
    # The API counts cells as rows times columns: the variables and the value.
    if math.prod(map(len, asked.values())) * (len(asked) + 1) > CELL_LIMIT:
        periods = len(asked.pop(PERIOD_COLUMN, []))
        series = math.prod(map(len, asked.values()))
        with_row = len(long[list(asked)].drop_duplicates())
        periods_with_row = long[PERIOD_COLUMN].nunique()
        if (with_row, periods_with_row) != (series, periods):
            _log.warning(
                "%s: %d of the %d series and %d of the %d periods have a row in "
                "the BULK answer. The others are %g throughout and are not in the "
                "wide table: with them it would be over %d cells.",
                info.id,
                with_row,
                series,
                periods_with_row,
                periods,
                value,
                CELL_LIMIT,
            )
        return long
    grid = pd.MultiIndex.from_product(list(asked.values()), names=list(asked))
    left_out = grid[~grid.isin(pd.MultiIndex.from_frame(long[list(asked)]))]
    if left_out.empty:
        return long
    added = left_out.to_frame(index=False).reindex(columns=long.columns)
    added["value"] = value
    return added if long.empty else pd.concat([long, added], ignore_index=True)


def _tidy(
    long: pd.DataFrame, dims: list[tuple[str, dict[str, str]]], *, labels: bool
) -> pd.DataFrame:
    """
    This function puts a long frame into the tidy shape.

    Args:
        long: Variable codes, ``period``, ``value``, ``unit`` and ``status``.
        dims: Each variable with its code-to-label map.
        labels: Add a ``<code>_label`` column after each variable.

    Returns:
        ``date``, the variables (and labels), ``period``, ``value``, ``unit``
        and ``status``, sorted by the variables, then date.
    """
    columns: list[str] = []
    frame = pd.DataFrame(index=long.index)
    for code, names in dims:
        frame[code] = long[code]
        columns.append(code)
        if labels:
            frame[f"{code}_label"] = long[code].map(names)
            columns.append(f"{code}_label")
    tidy_dims = [*columns, PERIOD_COLUMN]
    if long.empty:
        empty = empty_tidy(tidy_dims)
        empty["status"] = pd.Series(dtype="string")
        return empty
    frame[PERIOD_COLUMN] = long[PERIOD_COLUMN]
    frame["date"] = period_starts(long[PERIOD_COLUMN].astype("string").fillna(""))
    frame["value"] = long["value"]
    frame["unit"] = long["unit"]
    frame["status"] = long["status"]
    # wrapkit applies the shared column order, dtypes and the sort by the
    # dimensions, then date; it drops other columns. Sorting the same way
    # first (stably) keeps the rows in step, so status can be put back.
    frame = frame.sort_values([*tidy_dims, "date"], kind="stable").reset_index(
        drop=True
    )
    tidy = tidy_frame(frame, tidy_dims)
    tidy["status"] = frame["status"].astype("string")
    return tidy


def _to_wide(
    frame: pd.DataFrame,
    dims: list[tuple[str, dict[str, str]]],
    left_out: float = math.nan,
) -> pd.DataFrame:
    """
    This function pivots a tidy frame to ``date`` and ``period`` plus one column per series.

    Args:
        frame: A tidy frame from :func:`_tidy`.
        dims: The variables (their codes name the columns).
        left_out: The value of a cell that has no row in ``frame``. A row
            without a value stays NaN.

    Returns:
        The wide frame, sorted by date. A series is named by its variables'
        codes joined by ``.`` (``000.1``); with no variable left, the single
        column is ``value``.
    """
    codes = [code for code, _ in dims]
    if frame.empty:
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                PERIOD_COLUMN: pd.Series(dtype="string"),
            }
        )
    if not codes:
        return (
            frame[["date", PERIOD_COLUMN, "value"]]
            .sort_values("date")
            .reset_index(drop=True)
        )
    names = frame[codes].astype(str)
    keyed = frame.assign(_series=names[codes[0]].str.cat(names[codes[1:]], sep="."))
    # Each (date, period, series) is one cell, so unstack needs no aggregation
    # and, unlike pivot_table(dropna=False), adds no date/period combinations.
    # fill_value is for the cells without a row; pandas-stubs leaves out floats.
    cells = keyed.set_index(["date", PERIOD_COLUMN, "_series"])["value"]
    wide = cells.unstack(  # ruff: ignore[pandas-use-of-dot-pivot-or-unstack] - see above
        "_series",
        fill_value=left_out,  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    )
    wide.columns = [str(c) for c in wide.columns]
    return (
        wide.reset_index().sort_values(["date", PERIOD_COLUMN]).reset_index(drop=True)
    )
