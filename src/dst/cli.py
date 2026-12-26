"""
This module provides the command-line interface for the :mod:`dst` package, powered by python-fire.

`Fire <https://github.com/google/python-fire>`_ turns the :class:`DSTCLI`
class into a CLI: each public method becomes a subcommand and its parameters
become flags. ``--lang``, ``--log-level``, ``--log-file``,
``--requests-per-second``, ``--cache-dir`` and ``--no-cache`` are constructor
flags shared by every subcommand.

Tables print as CSV, or go to a file with ``--out`` (CSV, Excel, Parquet or
JSON, by extension). A bare file name such as ``folk.csv`` is written under
``outputs/``.

Examples:
    Browse the subject tree and find tables::

        dst subjects
        dst subjects 2 --recursive
        dst tables --search "population quarter"
        dst tables 3 --past-days 7

    A table's variables and the values of one::

        dst variables FOLK1A
        dst values FOLK1A OMRÅDE

    Data, one ``CODE=values`` argument per variable::

        dst data FOLK1A "OMRÅDE=000,101" "KØN=*" "Tid=2024K1,2024K2"
        dst data PRIS111 VAREGR=000000 ENHED=100 "Tid=(-n+12)" --wide
        dst data FOLK1A "OMRÅDE=*" "KØN=*" "ALDER=*" "CIVILSTAND=*" "Tid=2024K1" --bulk --out folk.parquet

    The raw answer of any format, streamed to a file::

        dst download folk.csv FOLK1A "OMRÅDE=*" "KØN=*" "ALDER=*" "CIVILSTAND=*" "Tid=*"

    Danish labels, progress on stderr and a full debug log::

        dst --lang da data FOLK1A "Tid=(1)" --log-level info --log-file dst.log
"""

from __future__ import annotations  # For postponed evaluation of annotations

import io  # For telling redirected text streams
import sys  # For the standard streams
from typing import TYPE_CHECKING, Any  # For the type-checking guard and loose types

import requests  # For catching request errors as expected failures
from wrapkit.cli import (
    resolve_out,  # For resolving output paths
    run,  # For the shared Fire runner
    set_parse_fns,  # For keeping text arguments as text
)
from wrapkit.io import write_frame  # For writing a frame by its file suffix
from wrapkit.log import (
    configure_logging,  # For the CLI's logging set-up
    package_logger,  # For the package logger
)

from dst.client import DSTClient  # For the client the commands build
from dst.exceptions import DSTError  # For the package's errors as expected failures

if TYPE_CHECKING:
    import pandas as pd  # For annotating the frames the commands print
    from wrapkit.cache import CacheDir  # For annotating the cache folder option

# The package logger (the client logs to it); the CLI attaches its handlers here.
_log = package_logger("dst")

# Marks the handlers the CLI installs, so reconfiguring replaces them instead of
# stacking duplicates.
_CLI_HANDLER_FLAG = "_dst_cli_handler"

# Boolean flags, pinned to ``True`` so a bare flag works in any position
# (``dst data --wide FOLK1A ...``, ``dst --no-cache tables``).
_BOOL_FLAGS = (
    "no_cache",
    "recursive",
    "omit_inactive",
    "include_inactive",
    "bulk",
    "wide",
    "no_labels",
)

# Parameters taken as typed, never parsed by Fire: a search such as
# ``population, quarter`` would otherwise become a tuple.
_TEXT_PARAMS = ("table", "variable", "search", "out", "output", "fmt")


def _flatten(values: tuple[Any, ...]) -> list[str]:
    """
    This function flattens positional arguments Fire may have parsed into tuples or lists.

    Args:
        values: The positional arguments.

    Returns:
        Each as text; a tuple or list (Fire's reading of ``A,B``) is joined
        back with commas.
    """
    return [
        ",".join(str(v) for v in value)
        if isinstance(value, (tuple, list))
        else str(value)
        for value in values
    ]


def _selection(args: tuple[Any, ...]) -> dict[str, str]:
    """
    This function parses ``CODE=values`` arguments into a selection.

    Args:
        args: The positional arguments after the table code.

    Returns:
        Variable code to its values text (see :meth:`dst.DSTClient.data`).

    Raises:
        ValueError: If an argument has no ``=`` or an empty side, or a
            variable is given twice.
    """
    selection: dict[str, str] = {}
    for arg in _flatten(args):
        code, sep, values = arg.partition("=")
        if not sep or not code.strip() or not values.strip():
            msg = f"Selections are CODE=values (such as Tid=2024K1), got {arg!r}."
            raise ValueError(msg)
        code, values = code.strip(), values.strip()
        for known, first in selection.items():
            if known.casefold() == code.casefold():
                msg = (
                    f"{known} is given twice; give all its values in one argument, "
                    f"separated by commas: {known}={first},{values}"
                )
                raise ValueError(msg)
        selection[code] = values
    return selection


def _whole(value: Any, flag: str) -> int:
    """
    This function validates a whole-number flag.

    Args:
        value: What Fire parsed.
        flag: The flag's name, for the message.

    Returns:
        The number.

    Raises:
        ValueError: If ``value`` is not a whole number.
    """
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    msg = f"--{flag} must be a whole number, got {value!r}."
    raise ValueError(msg)


def _emit(frame: pd.DataFrame, out: str | None) -> str:
    """
    This function returns a frame as CSV text, or writes it to ``out``.

    Args:
        frame: The table.
        out: A destination file (format by extension), or ``None``.

    Returns:
        The CSV text, without a line end after the last row, or a status line
        naming the file written.
    """
    if out is None:
        # Plain line ends: Windows adds its own to redirected output, and
        # Fire ends the last line.
        text = frame.to_csv(index=False, date_format="%Y-%m-%d", lineterminator="\n")
        return text.removesuffix("\n")
    path = write_frame(frame, resolve_out(out))
    return f"Wrote {len(frame)} rows to {path}"


class DSTCLI:
    """This class queries the Statistics Denmark StatBank API from the command line."""

    def __init__(
        self,
        lang: str = "en",
        log_level: str = "WARNING",
        log_file: str | None = None,
        requests_per_second: float | None = None,
        cache_dir: str | None = None,
        no_cache: bool = False,
    ) -> None:
        """
        This method captures options shared by every subcommand and sets up logging.

        Args:
            lang: Language of labels and metadata (``en`` or ``da``).
            log_level: Console log threshold: ``DEBUG``, ``INFO``, ``WARNING``
                (default, quiet) or ``ERROR``. Log lines go to stderr, so command
                output on stdout stays clean.
            log_file: Append a full DEBUG log with timestamps to this file.
            requests_per_second: Request rate; default one per second, the
                most allowed. A slower rate is fine; a faster one is an error.
            cache_dir: Cache answers in this directory (off by default).
            no_cache: Do not use a cache, even with ``--cache-dir``.
        """
        configure_logging(
            _log, log_level, str(log_file) if log_file else None, flag=_CLI_HANDLER_FLAG
        )
        # Stored privately so Fire does not expose them as their own subcommands.
        self._lang = str(lang)
        self._requests_per_second = requests_per_second
        self._cache_dir = cache_dir
        self._no_cache = no_cache

    def _client(self) -> DSTClient:
        """
        This method builds a client configured with the shared options.

        Returns:
            A new :class:`DSTClient`.
        """
        cache_dir: CacheDir = None
        if self._cache_dir and not self._no_cache:
            cache_dir = str(self._cache_dir)
        return DSTClient(
            lang=self._lang,
            requests_per_second=self._requests_per_second,
            cache_dir=cache_dir,
        )

    def subjects(
        self,
        *ids: str,
        recursive: bool = False,
        omit_inactive: bool = False,
        out: str | None = None,
    ) -> str:
        """
        This method lists the subject tree (``dst subjects [IDS...]``).

        Args:
            *ids: Subject codes to start from, separated by spaces or commas;
                the top level when none.
            recursive: Include every level below.
            omit_inactive: Leave out subjects that are no longer updated.
            out: Write to this file instead of printing CSV.

        Returns:
            The subjects (id, description, parent, level, active,
            has_subjects) as CSV text, or a status line.
        """
        # One comma-separated text: the client splits it into codes, while it
        # takes each item of a list as one code.
        wanted = ",".join(_flatten(ids)) if ids else None
        with self._client() as client:
            frame = client.subjects_frame(
                wanted, recursive=recursive, omit_inactive=omit_inactive
            )
        return _emit(frame, out)

    def tables(
        self,
        *subjects: str,
        search: str | None = None,
        past_days: int | None = None,
        include_inactive: bool = False,
        out: str | None = None,
    ) -> str:
        """
        This method lists tables (``dst tables [SUBJECTS...]``), searched or filtered.

        Args:
            *subjects: Only tables under these subject codes, separated by
                spaces or commas.
            search: Keep tables whose code or title holds every word.
            past_days: Only tables updated in the last N days.
            include_inactive: Also list tables no longer updated.
            out: Write to this file instead of printing CSV.

        Returns:
            The tables as CSV text, or a status line.
        """
        # One comma-separated text, as in ``subjects``.
        wanted = ",".join(_flatten(subjects)) if subjects else None
        days = None if past_days is None else _whole(past_days, "past-days")
        with self._client() as client:
            frame = client.tables(
                wanted,
                search=search,
                past_days=days,
                include_inactive=include_inactive,
            )
        return _emit(frame, out)

    def info(self, table: str) -> dict[str, str]:
        """
        This method shows a table's metadata in brief (``dst info FOLK1A``).

        Args:
            table: The table code.

        Returns:
            Its title, unit, last update, documentation link and one line per
            variable (code: name, number of values, whether it can be left
            out).
        """
        with self._client() as client:
            meta = client.tableinfo(table)
        summary = {
            "id": meta.id,
            "text": meta.text,
            "unit": meta.unit,
            "updated": meta.updated.isoformat() if meta.updated else "",
            "documentation": meta.documentation_url or "",
        }
        for variable in meta.variables:
            kind = (
                "time"
                if variable.time
                else ("optional" if variable.elimination else "required")
            )
            summary[variable.id] = (
                f"{variable.text} ({len(variable.values)} values; {kind})"
            )
        return summary

    def variables(self, table: str, out: str | None = None) -> str:
        """
        This method lists a table's variables (``dst variables FOLK1A``).

        Args:
            table: The table code.
            out: Write to this file instead of printing CSV.

        Returns:
            The variables as CSV text, or a status line.
        """
        with self._client() as client:
            frame = client.variables(table)
        return _emit(frame, out)

    def values(self, table: str, variable: str, out: str | None = None) -> str:
        """
        This method lists a variable's values (``dst values FOLK1A OMRÅDE``).

        Args:
            table: The table code.
            variable: The variable code.
            out: Write to this file instead of printing CSV.

        Returns:
            The values (id, text) as CSV text, or a status line.
        """
        with self._client() as client:
            frame = client.values(table, variable)
        return _emit(frame, out)

    def data(
        self,
        table: str,
        *selection: str,
        bulk: bool = False,
        wide: bool = False,
        no_labels: bool = False,
        out: str | None = None,
    ) -> str:
        """
        This method fetches data (``dst data TABLE CODE=values ...``) as tidy CSV.

        Args:
            table: The table code.
            *selection: One ``CODE=values`` per variable, such as
                ``OMRÅDE=000,101``, ``KØN=*`` or ``Tid=(-n+4)``.
            bulk: Use the streamed BULK format (no cell limit; every
                variable needs a selection).
            wide: One column per series.
            no_labels: Leave out the ``<code>_label`` columns.
            out: Write to this file instead of printing CSV.

        Returns:
            The data as CSV text, or a status line.
        """
        chosen = _selection(selection)
        with self._client() as client:
            frame = client.data(
                table, chosen, bulk=bulk, wide=wide, labels=not no_labels
            )
        return _emit(frame, out)

    def download(
        self,
        output: str,
        table: str,
        *selection: str,
        fmt: str = "BULK",
    ) -> str:
        """
        This method streams the raw answer of any format to a file.

        ``dst download PATH TABLE CODE=values ...``.

        Args:
            output: The destination file (written as given).
            table: The table code.
            *selection: One ``CODE=values`` per variable.
            fmt: The API format: ``BULK`` (default), ``CSV``, ``JSONSTAT``,
                ``PX``, ``XLSX``, ``SDMXCOMPACT``, ...

        Returns:
            A status line naming the file written.
        """
        chosen = _selection(selection)
        with self._client() as client:
            path = client.download(resolve_out(output), table, chosen, fmt=fmt)
        return f"Wrote {path.stat().st_size} bytes to {path}"


# Fire reads these parameters as typed text (see _TEXT_PARAMS).
set_parse_fns(DSTCLI, dict.fromkeys(_TEXT_PARAMS, str))


def main(argv: list[str] | None = None) -> Any:
    """
    This function is the entry point for the ``dst`` console script.

    Args:
        argv: Optional argument list; defaults to ``sys.argv`` when ``None``.
            Passing a list lets tests drive the CLI without touching argv.

    Returns:
        Whatever the invoked subcommand returns (also printed by Fire).

    Raises:
        SystemExit: With code 1 after printing a concise message for an expected
            error (API refusal, network failure, unknown table, variable or
            value, invalid arguments, an output path that cannot be written).
    """  # ruff: ignore[extraneous-docstring-exception] - raised by wrapkit's run
    return run(
        DSTCLI,
        name="dst",
        logger=_log,
        expected=(DSTError, ValueError, requests.RequestException, OSError),
        argv=argv,
        bool_flags=_BOOL_FLAGS,
    )


def _utf8_pipes() -> None:
    """
    This function writes UTF-8 to stdout and stderr when they are pipes or files.

    On Windows, Python writes to a pipe or a file in the ANSI code page
    (cp1252), so Danish text piped to another program or redirected to a
    file arrives garbled. An interactive console is left alone: Python
    already writes Unicode to it. The original streams are changed, as
    colorama (imported with colorlog) wraps ``sys.stdout`` on Windows and
    writes through to them.
    """
    for stream in (sys.__stdout__, sys.__stderr__):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


def cli() -> None:
    """
    This function runs the ``dst`` console script (and ``python -m dst``).

    The console-script wrapper passes the entry point's return value to
    ``sys.exit``, which would print a command's output a second time, to
    stderr, and exit with status 1. Fire has already printed it, so it is
    dropped here and a successful command exits 0. Piped output is UTF-8.
    """
    _utf8_pipes()
    main()
