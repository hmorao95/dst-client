"""This module is a typed Python wrapper for the Statistics Denmark (Danmarks Statistik) StatBank API."""

from __future__ import annotations  # For postponed evaluation of annotations

# Re-export the public surface so callers can do `from dst import DSTClient`
# without reaching into the private submodules.
from dst.client import (
    CELL_LIMIT,  # For re-exporting the cell limit
    RATE_LIMIT,  # For re-exporting the rate limit
    DSTClient,  # For re-exporting the client
)
from dst.exceptions import (
    BlockedError,  # For re-exporting the blocked-answer error
    CellLimitError,  # For re-exporting the cell-limit error
    DSTError,  # For re-exporting the base error
    DSTHTTPError,  # For re-exporting the HTTP error
    NotFoundError,  # For re-exporting the not-found error
)
from dst.models import (
    Subject,  # For re-exporting the subject model
    TableInfo,  # For re-exporting the table metadata model
    TableSummary,  # For re-exporting the table summary model
    Value,  # For re-exporting the value model
    Variable,  # For re-exporting the variable model
)
from dst.periods import period_start  # For re-exporting the period-start helper

# Keep in sync with [project.version] in pyproject.toml and CITATION.cff.
__version__ = "0.2.1"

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
