# CLAUDE.md

This project's agent instructions live in [AGENTS.md](AGENTS.md). Read and follow
them.

@AGENTS.md

Key reminders for this repo:

- Run the full quality gate before committing (see AGENTS.md): ruff,
  ruff-format, codespell, deptry, interrogate, mypy, ty, pytest (pytest also
  checks the version agrees across pyproject, CITATION and the README), the
  docs build and `uv lock --check`.
- Branch, open a PR, squash-merge when CI is green.
- Commit as the repository owner.
- Tests never hit the StatBank API: stub HTTP with `responses`, serving the
  trimmed answers in `tests/fixtures`. The one live test is opt-in
  (`uv run pytest -m live`).
- The API needs no key. Never commit secrets; any future credential comes
  from an environment variable.
- Releases bump the version in `pyproject.toml`, `CITATION.cff`,
  `src/dst/__init__.py`, the README citation and `uv.lock` together.
- Citation and data terms: keep `CITATION.cff`, the README citation and the
  README "Data and terms" section up to date; StatBank data are CC BY 4.0 and
  must name Statistics Denmark as the source.
