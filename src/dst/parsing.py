"""
This module parses the StatBank ``data`` answers into long frames.

Two formats are read:

* ``JSONSTAT``: a JSON-stat dataset (``{"dataset": {...}}``) with the codes
  and labels of every dimension, the values in row-major order, ``null`` for
  a missing value and its symbol (``..``) in ``status``.
* ``BULK``: the streamed format, semicolon-separated text with a header of
  variable codes (upper-cased: ``TID`` for ``Tid``) and ``INDHOLD`` (the value)
  last. Asked with ``valuePresentation=Code`` it holds codes only; a missing
  value is ``..``; in Danish (``lang=da``) the decimal mark is a comma.

Both give the same long frame: one ``<code>`` column per variable (and the
time code), ``value`` as text, ``status`` and ``unit``. :mod:`dst.client` adds
the labels, dates and the tidy order.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import csv  # For reading BULK answers
import io  # For reading text as a file
import itertools  # For the cells of the dimension cube
import math  # For the number of cells
from typing import Any  # For loose JSON types

import pandas as pd  # For the long frames built here

__all__ = ["JsonStat", "parse_bulk", "parse_jsonstat"]

#: The column of a BULK answer that holds the value.
BULK_VALUE_COLUMN = "INDHOLD"

# A unit of "-" means "it varies"; it carries no information.
_NO_UNIT = {"", "-"}


class JsonStat:
    """
    This class is a decoded JSON-stat dataset, flattened to one row per cell.

    Attributes:
        dimensions: The dimension ids in order (``ContentsCode`` included).
        labels: For each dimension, its codes mapped to their labels.
        names: For each dimension, its label (``region``, ``time``).
        time: The id of the time dimension, or ``None``.
        metric: The id of the contents (metric) dimension, or ``None``.
        units: The unit of each contents code (``base``; ``-`` dropped).
        source: The dataset's ``source`` (``Statistics Denmark`` or another
            body, such as ``Danmarks Nationalbank``).
        updated: The dataset's ``updated`` timestamp text.
        frame: One row per cell: a column per dimension (codes), ``value``
            (float, NaN when missing) and ``status`` (the symbol or ``None``).
    """

    def __init__(self, payload: Any) -> None:
        """
        This method flattens a decoded JSON-stat answer.

        Args:
            payload: The decoded JSON (``{"dataset": {...}}`` or the bare
                dataset).

        Raises:
            ValueError: If the payload is not a JSON-stat dataset, or its
                values do not fill its dimensions.
        """
        dataset = payload.get("dataset", payload) if isinstance(payload, dict) else None
        if not isinstance(dataset, dict) or "dimension" not in dataset:
            msg = "Unexpected StatBank answer: not a JSON-stat dataset."
            raise ValueError(msg)
        dimension: dict[str, Any] = dataset["dimension"]
        ids = [str(i) for i in dimension.get("id") or ()]
        sizes = [int(s) for s in dimension.get("size") or ()]
        role = dimension.get("role") or {}
        self.dimensions = ids
        self.time = next(iter(role.get("time") or ()), None)
        self.metric = next(iter(role.get("metric") or ()), None)
        self.names: dict[str, str] = {}
        self.labels: dict[str, dict[str, str]] = {}
        codes: list[list[str]] = []
        for dim_id in ids:
            category = dimension[dim_id].get("category") or {}
            ordered = _ordered_codes(category)
            names = category.get("label") or {}
            self.names[dim_id] = str(dimension[dim_id].get("label") or dim_id)
            self.labels[dim_id] = {c: str(names.get(c, c)) for c in ordered}
            codes.append(ordered)
        if [len(c) for c in codes] != sizes:
            msg = f"JSON-stat sizes {sizes} do not match the categories."
            raise ValueError(msg)
        self.units = self._units(dimension)
        self.source = str(dataset.get("source") or "")
        self.updated = str(dataset.get("updated") or "")
        self.frame = _cells(dataset, ids, codes)

    def _units(self, dimension: dict[str, Any]) -> dict[str, str | None]:
        """
        This method reads the unit of each contents code.

        Args:
            dimension: The dataset's ``dimension`` object.

        Returns:
            Contents code to its unit (``None`` for ``-`` or none); empty
            without a metric dimension.
        """
        if self.metric is None:
            return {}
        units = (dimension[self.metric].get("category") or {}).get("unit") or {}
        found: dict[str, str | None] = {}
        for code in self.labels[self.metric]:
            base = str((units.get(code) or {}).get("base") or "").strip()
            found[code] = None if base in _NO_UNIT else base
        return found


def _cells(
    dataset: dict[str, Any], ids: list[str], codes: list[list[str]]
) -> pd.DataFrame:
    """
    This function builds one row per cell of a JSON-stat dataset.

    Args:
        dataset: The dataset.
        ids: The dimension ids, in order.
        codes: Each dimension's codes, in order.

    Returns:
        A column per dimension, ``value`` and ``status``, in row-major order
        (the last dimension varies fastest), as JSON-stat stores values.
    """
    total = math.prod(len(c) for c in codes) if codes else 0
    values = _dense(dataset.get("value"), total, "value")
    status = _dense(dataset.get("status"), total, "status")
    rows = list(itertools.product(*codes)) if total else []
    frame = pd.DataFrame(rows, columns=ids, dtype="object")
    frame["value"] = pd.to_numeric(pd.Series(values, dtype="object"), errors="coerce")
    frame["status"] = pd.Series(
        [None if s is None else str(s) for s in status], dtype="object"
    )
    return frame


def _ordered_codes(category: dict[str, Any]) -> list[str]:
    """
    This function returns a category's codes in their ``index`` order.

    Args:
        category: A JSON-stat ``category`` object.

    Returns:
        The codes. ``index`` may be a list or a code-to-position object; with
        neither, the ``label`` keys in their order.
    """
    index = category.get("index")
    if isinstance(index, list):
        return [str(c) for c in index]
    if isinstance(index, dict):
        return [str(c) for c, _ in sorted(index.items(), key=lambda kv: int(kv[1]))]
    return [str(c) for c in category.get("label") or {}]


def _dense(raw: Any, total: int, name: str) -> list[Any]:
    """
    This function expands a JSON-stat ``value`` or ``status`` into one entry per cell.

    Args:
        raw: An array, a position-to-entry object (sparse), one string for
            every cell, or ``None``.
        total: The number of cells.
        name: The field's name, for the error message.

    Returns:
        ``total`` entries, ``None`` where nothing is given.

    Raises:
        ValueError: If an array has the wrong length.
    """
    if raw is None:
        return [None] * total
    if isinstance(raw, str):
        return [raw] * total
    if isinstance(raw, dict):
        dense: list[Any] = [None] * total
        for position, entry in raw.items():
            dense[int(position)] = entry
        return dense
    entries = list(raw)
    if len(entries) != total:
        msg = f"JSON-stat {name} has {len(entries)} entries for {total} cells."
        raise ValueError(msg)
    return entries


def parse_jsonstat(payload: Any) -> JsonStat:
    """
    This function flattens a decoded JSON-stat answer of the ``data`` function.

    Args:
        payload: The decoded JSON.

    Returns:
        The flattened dataset.
    """
    return JsonStat(payload)


def parse_bulk(text: str, *, decimal_comma: bool = False) -> pd.DataFrame:
    """
    This function reads a BULK answer (codes only) into a frame of text.

    Args:
        text: The answer.
        decimal_comma: Whether values use a decimal comma (``lang=da``).

    Returns:
        One column per header field (variable codes as sent, upper-cased,
        then ``value``) and ``status`` (``..`` and the like where the value is
        not a number, else ``None``); ``value`` is a float, NaN when missing.

    Raises:
        ValueError: If the answer has no ``INDHOLD`` column.
    """
    reader = csv.reader(io.StringIO(text.lstrip("﻿")), delimiter=";")
    header = next(reader, None)
    if not header or header[-1].strip().upper() != BULK_VALUE_COLUMN:
        msg = f"Unexpected BULK answer: the last column is not {BULK_VALUE_COLUMN}."
        raise ValueError(msg)
    columns = [h.strip() for h in header[:-1]]
    rows = [row for row in reader if row]
    frame = pd.DataFrame([row[:-1] for row in rows], columns=columns, dtype="object")
    raw = pd.Series([row[-1].strip() for row in rows], dtype="object")
    numbers = raw.str.replace(",", ".", regex=False) if decimal_comma else raw
    frame["value"] = pd.to_numeric(numbers, errors="coerce")
    frame["status"] = raw.where(frame["value"].isna() & raw.ne(""), None)
    return frame
