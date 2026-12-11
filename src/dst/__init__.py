"""A typed Python wrapper for the Statistics Denmark (Danmarks Statistik) StatBank API."""

from __future__ import annotations

# Re-export the public surface so callers can do `from dst import DSTClient`
# without reaching into the private submodules.
from dst.client import CELL_LIMIT, RATE_LIMIT, DSTClient
from dst.exceptions import (
    BlockedError,
    CellLimitError,
    DSTError,
    DSTHTTPError,
    NotFoundError,
)
from dst.models import Subject, TableInfo, TableSummary, Value, Variable
from dst.periods import period_start

# Keep in sync with [project.version] in pyproject.toml and CITATION.cff. The
# client reads it (when a client is built) for its User-Agent.
__version__ = "0.1.0"

# __all__ defines the supported API and what `from dst import *` exposes.
__all__ = [
    "CELL_LIMIT",
    "RATE_LIMIT",
    "BlockedError",
    "CellLimitError",
    "DSTClient",
    "DSTError",
    "DSTHTTPError",
    "NotFoundError",
    "Subject",
    "TableInfo",
    "TableSummary",
    "Value",
    "Variable",
    "__version__",
    "period_start",
]
