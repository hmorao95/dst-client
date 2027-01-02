"""
This module provides typed models of the StatBank API's metadata answers.

The models are frozen dataclasses built from the decoded JSON of the
``subjects``, ``tables`` and ``tableinfo`` functions. The ``contacts`` of a
table (names, phone numbers and e-mail addresses of Statistics Denmark staff)
are deliberately not kept.
"""

from __future__ import annotations  # For postponed evaluation of annotations

from dataclasses import dataclass  # For the frozen models
from datetime import datetime  # For the parsed ``updated`` timestamps
from typing import Any  # For loose JSON types


def api_datetime(text: Any) -> datetime | None:
    """
    This function parses the API's ``updated`` timestamps (``2026-11-10T08:00:00``).

    Args:
        text: The field's value, or ``None``.

    Returns:
        The naive local (Copenhagen) timestamp, or ``None`` when the field is
        missing or not a timestamp.
    """
    if not isinstance(text, str) or not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


@dataclass(frozen=True)
class TableSummary:
    """
    This class is one table as the ``tables`` and ``subjects`` functions list it.

    Attributes:
        id: The table code, for example ``FOLK1A``.
        text: The table's title.
        unit: Its unit (``-`` when it varies by series).
        updated: When the table was last updated.
        first_period: The first time code, as the API spells it in lists
            (``2008Q1``, ``1977M01D03``).
        latest_period: The latest time code.
        active: Whether the table is still updated.
        variables: The names (not codes) of its variables.
    """

    id: str
    text: str
    unit: str
    updated: datetime | None
    first_period: str
    latest_period: str
    active: bool
    variables: tuple[str, ...]

    @classmethod
    def from_dict(cls, item: dict[str, Any]) -> TableSummary:
        """
        This method builds a summary from one decoded table object.

        Args:
            item: The object.

        Returns:
            The summary.
        """
        return cls(
            id=str(item.get("id", "")),
            text=str(item.get("text", "")),
            unit=str(item.get("unit") or ""),
            updated=api_datetime(item.get("updated")),
            first_period=str(item.get("firstPeriod") or ""),
            latest_period=str(item.get("latestPeriod") or ""),
            active=bool(item.get("active", True)),
            variables=tuple(str(v) for v in item.get("variables") or ()),
        )


@dataclass(frozen=True)
class Subject:
    """
    This class is a node of the StatBank subject tree.

    Attributes:
        id: The subject code (``"2"``, ``"3429"``).
        description: Its name.
        active: Whether it is still updated.
        has_subjects: Whether it has sub-subjects (they are only filled in
            with ``recursive=True``).
        subjects: Its sub-subjects, as returned.
        tables: Its tables (only with ``include_tables=True``, and only on the
            leaves).
    """

    id: str
    description: str
    active: bool
    has_subjects: bool
    subjects: tuple[Subject, ...]
    tables: tuple[TableSummary, ...]

    @classmethod
    def from_dict(cls, item: dict[str, Any]) -> Subject:
        """
        This method builds a subject, and its children, from one decoded object.

        Args:
            item: The object.

        Returns:
            The subject.
        """
        return cls(
            id=str(item.get("id", "")),
            description=str(item.get("description", "")),
            active=bool(item.get("active", True)),
            has_subjects=bool(item.get("hasSubjects")),
            subjects=tuple(cls.from_dict(s) for s in item.get("subjects") or ()),
            tables=tuple(TableSummary.from_dict(t) for t in item.get("tables") or ()),
        )


@dataclass(frozen=True)
class Value:
    """
    This class is one value (category) of a variable.

    Attributes:
        id: The code sent in a data request (``101``, ``2024K1``).
        text: Its label in the client's language.
    """

    id: str
    text: str


@dataclass(frozen=True)
class Variable:
    """
    This class is a variable of a table.

    Attributes:
        id: The code used in data requests (``OMRÅDE``, ``Tid``); it may hold
            Danish letters.
        text: Its name in the client's language.
        elimination: Whether it may be left out of a data request (the table
            is then summed over it, or shows its total).
        time: Whether it is the time variable.
        map: The name of the map the variable can be drawn on, if any.
        values: Its values, in the table's order.
    """

    id: str
    text: str
    elimination: bool
    time: bool
    map: str | None
    values: tuple[Value, ...]

    @classmethod
    def from_dict(cls, item: dict[str, Any]) -> Variable:
        """
        This method builds a variable from one decoded ``tableinfo`` variable.

        Args:
            item: The object.

        Returns:
            The variable.
        """
        return cls(
            id=str(item.get("id", "")),
            text=str(item.get("text", "")),
            elimination=bool(item.get("elimination")),
            time=bool(item.get("time")),
            map=str(item["map"]) if item.get("map") else None,
            values=tuple(
                Value(str(v.get("id", "")), str(v.get("text", "")))
                for v in item.get("values") or ()
            ),
        )

    def labels(self) -> dict[str, str]:
        """
        This method returns the value codes mapped to their labels.

        Returns:
            Code to label, in the table's order.
        """
        return {v.id: v.text for v in self.values}


@dataclass(frozen=True)
class TableInfo:
    """
    This class is the metadata of a table (the ``tableinfo`` function).

    Attributes:
        id: The table code.
        text: Its title.
        description: Its longer description ("... by region, sex and time").
        unit: Its unit.
        suppressed_data_value: The value of the cells that a streamed answer
            (``BULK``) leaves out (``"0"``).
        updated: When it was last updated.
        active: Whether it is still updated.
        documentation_url: The statistic's documentation page, if any.
        footnote: The table's footnote text, if any.
        variables: Its variables, in the table's order.
    """

    id: str
    text: str
    description: str
    unit: str
    suppressed_data_value: str | None
    updated: datetime | None
    active: bool
    documentation_url: str | None
    footnote: str | None
    variables: tuple[Variable, ...]

    @classmethod
    def from_dict(cls, item: dict[str, Any]) -> TableInfo:
        """
        This method builds the metadata from the decoded ``tableinfo`` answer.

        Args:
            item: The answer.

        Returns:
            The metadata (the staff ``contacts`` are left out).
        """
        documentation = item.get("documentation")
        footnote = item.get("footnote")
        if isinstance(footnote, dict):
            footnote = footnote.get("text")
        suppressed = item.get("suppressedDataValue")
        return cls(
            id=str(item.get("id", "")),
            text=str(item.get("text", "")),
            description=str(item.get("description", "")),
            unit=str(item.get("unit") or ""),
            suppressed_data_value=None if suppressed is None else str(suppressed),
            updated=api_datetime(item.get("updated")),
            active=bool(item.get("active", True)),
            documentation_url=(
                str(documentation["url"])
                if isinstance(documentation, dict) and documentation.get("url")
                else None
            ),
            footnote=str(footnote) if footnote else None,
            variables=tuple(Variable.from_dict(v) for v in item.get("variables") or ()),
        )

    @property
    def time_variable(self) -> Variable | None:
        """This method returns the table's time variable (``Tid``), if it has one."""
        return next((v for v in self.variables if v.time), None)

    def variable(self, code: str) -> Variable:
        """
        This method looks up a variable by its code, ignoring case.

        Args:
            code: The variable code (``omrÅde`` finds ``OMRÅDE``).

        Returns:
            The variable.

        Raises:
            KeyError: If the table has no such variable.
        """
        wanted = code.casefold()
        for variable in self.variables:
            if variable.id.casefold() == wanted:
                return variable
        known = ", ".join(v.id for v in self.variables)
        msg = f"Table {self.id} has no variable {code!r} (it has {known})."
        raise KeyError(msg)
