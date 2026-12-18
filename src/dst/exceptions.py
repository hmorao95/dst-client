"""This module defines the exception types raised by the :mod:`dst` package."""

from __future__ import annotations  # For postponed evaluation of annotations


class DSTError(Exception):
    """This class is the base class for all errors raised by this package."""


class DSTHTTPError(DSTError):
    """
    This class is raised when the StatBank API answers with a non-success status code.

    The API answers every refused request with HTTP 400 and a JSON body
    ``{"errorTypeCode": ..., "message": ...}``; the code is kept in
    :attr:`error_code` so callers can branch on it.
    """

    def __init__(
        self, status_code: int, url: str, message: str = "", error_code: str = ""
    ) -> None:
        """
        This method stores request context alongside the human-readable message.

        Args:
            status_code: HTTP status code returned by the API.
            url: URL that produced the error.
            message: The API's ``message``, or a short slice of the body.
            error_code: The API's ``errorTypeCode`` (for example
                ``EXTRACT-NOTFOUND`` or ``REQUEST-LIMIT``), or ``""``.
        """
        # Kept as attributes so callers can branch on them programmatically
        # instead of parsing the formatted message.
        self.status_code = status_code
        self.url = url
        self.detail = message
        self.error_code = error_code
        code = f" {error_code}" if error_code else ""
        detail = f": {message}" if message else ""
        super().__init__(
            f"StatBank request to {url} failed [{status_code}{code}]{detail}"
        )


class NotFoundError(DSTHTTPError):
    """This class is raised when a table, variable or value does not exist (``EXTRACT-NOTFOUND``)."""


class CellLimitError(DSTHTTPError):
    """
    This class is raised when a selection is over the cell limit of its format (``REQUEST-LIMIT``).

    Non-streaming formats (CSV, JSON-stat, PX, XLSX, ...) stop at 1,000,000
    cells. Ask again with ``bulk=True`` (the streamed ``BULK`` format, which
    has no limit) or select fewer values.
    """


class BlockedError(DSTError):
    """
    This class is raised when the API answers with an HTML page instead of data.

    That is a bot challenge, a maintenance page or a proxy error; the client
    never tries to get past it.
    """
