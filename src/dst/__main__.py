"""This module runs the ``dst`` command-line interface with ``python -m dst``."""

from __future__ import annotations  # For postponed evaluation of annotations

from dst.cli import cli  # For running the command line

if __name__ == "__main__":
    cli()
