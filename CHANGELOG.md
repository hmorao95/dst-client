# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- `data(..., bulk=True, wide=True)` shows a value of 0 as 0. BULK can leave such a
  value out of its answer, and the wide table had `NaN` in its place, the same as
  for a missing or confidential value; a series that was 0 in every period had no
  column, and a period that was 0 in every series had no row. The table is now
  the same as without `bulk`, with two exceptions. A period that is 0 in every
  series is not added when the periods are chosen by a rule or a range, such as
  `(-n+12)`. A table that would be over 1,000,000 cells holds only the series and
  periods that have a row in the answer, with their zeros, and a warning counts
  the others. The value filled in is the one that the table's metadata give for
  rows left out (`suppressed_data_value`), normally 0. The long table is as
  before: a combination without a row means 0.
  **Fetch again every wide file made with `bulk=True`** (`to_csv()`,
  `to_excel()`, `to_parquet()`, or `dst data ... --bulk --wide`, with `--out` or
  redirected), in every version so far. An empty cell in such a file is either a
  0 or a missing value, and the file does not say which; a file without empty
  cells can still lack a series or a period. Files in the long shape, and files
  made without `bulk`, are right.
- `download()` and `dst download` keep the earlier file until the new one is
  complete. They emptied it before the answer arrived, so a connection that
  dropped on the way left a cut or empty file under its name, along with the
  error. An empty answer, or one shorter than announced, is now an error too
  (with urllib3 before version 2 a cut answer could pass without one). The new
  file is first written in a folder beside the destination, so you need the right
  to add files there, not only to change them, and on Windows no other program may
  have the earlier file open. **Fetch again a file whose download ended with an
  error**, in every version so far. Such a file is empty, or stops early, often in
  the middle of a line.
- A variable given twice on the command line, such as `dst data FOLK1A
  OMRÅDE=000 OMRÅDE=101 ...`, is an error that shows how to write it
  (`OMRÅDE=000,101`). Only the last values were asked for, without a message.
  In Python, two spellings of one variable in a selection (`Tid` and `TID`)
  raise `ValueError` before any request. **Fetch again a file made with a
  variable given twice**: it holds only the values of the last argument.
- Tables printed on the command line have no blank lines when redirected to a
  file on Windows, and none at the end. Every row was followed by an empty one
  for programs that do not skip them, such as Python's `csv` module. No value
  was lost, and files written with `--out` were right.
- The examples for the latest periods use FOLK1A, which is still updated. They
  used PRIS111 and called it the last 12 months of the consumer price index, but
  that table ended in December 2025. **A price series built from the example**
  stops there: `client.tables(search="price index")` lists the tables still
  updated, whose variables and codes can differ.

## [0.2.1] - 2026-12-24

### Fixed

- `dst tables 3,4` and `dst subjects 3,4` failed with HTTP 400, because the CLI
  sent the two subject codes as one (`3,4`). They now ask for both subjects, as
  `dst tables 3 4` and `client.tables("3,4")` already did.

### Changed

- Require wrapkit 0.11 (`wrapkit>=0.11,<0.12`). Nothing changes for users of this package: 0.11 adds a shared update engine (`wrapkit.incremental.update_frame`) that a later release may use.
- Require wrapkit 0.10 (`wrapkit>=0.10,<0.11`). Every answer the client receives is now recorded with its time and hashes, the client can record and replay snapshots, and files written through `wrapkit.io.write_frame` are now the same bytes on every run and OS (CSV with `\n` line endings).
- The README and the test-fixture notice give Statistics Denmark's wording
  for processed data: "Own calculations based on data from Statistics
  Denmark".

## [0.2.0] - 2026-12-18

### Changed

- Require wrapkit 0.9 (`wrapkit>=0.9,<0.10`).
- Require wrapkit 0.8 (`wrapkit>=0.8,<0.9`).
- `DSTClient` is now built on wrapkit's `BaseClient` (`wrapkit.client`), which
  supplies the session handling, the User-Agent, the throttle, the retries and
  the cache; the hand-written POST adapter is gone. This needs wrapkit 0.7
  (`wrapkit>=0.7,<0.8`). Requests, answers, errors and the constructor are
  unchanged. Small differences:
  - a retried request is logged as `Retrying POST ...` (it said `GET`);
  - a connection error is re-raised as the same `requests` exception type,
    without the original chained to it;
  - `repr(client)` reads `DSTClient(lang='en', timeout=120.0)`, and a client
    has a `session` property;
  - the cache stores answers in wrapkit's format under new file names, so
    entries written by 0.1.0 are not read (the answer is fetched again); a
    cache hit is logged with the URL (`Cache hit: https://api.statbank.dk/v1/subjects`)
    after the request's `POST` line.
- Require wrapkit 0.6 (`wrapkit>=0.6,<0.7`), whose `write_frame`
  refuses Excel output to a `.xls` name instead of writing an `.xlsx`
  workbook under it.
- The documentation is published to GitHub Pages, at
  <https://hmorao95.github.io/dst-client/>: the Docs workflow deploys the site
  on pushes to `main` instead of keeping it as a run artifact.
- Code moved to the standard wrapper layout (`cli.py`, `client.py`,
  `exceptions.py`, `models.py`, `parsing.py`, `periods.py`): the Fire CLI
  (`DSTCLI`, `main`, `cli`) moved from `__main__.py` to `cli.py`; the console
  script now targets `dst.cli:cli`. The parser tests are split into
  `test_parsing.py`, `test_periods.py` and `test_models.py`. Public imports
  from `dst` are unchanged.
- Pre-commit hooks are pinned to commit SHAs (ruff and codespell at the
  versions in `uv.lock`) and now also run validate-pyproject, uv-lock, zizmor,
  actionlint and check-github-workflows.
- `.gitattributes` stores text files with LF endings (the recorded CSV
  fixtures keep their CRLF bytes); an `.editorconfig` and a pull request
  template were added.
- Every import carries a comment on what the module uses it for, and every
  docstring summary starts with "This module", "This class", "This method" or
  "This function".

### Security

- The workflows no longer keep the GitHub token in the checkout
  (`persist-credentials: false`), and Dependabot waits seven days after a
  release before proposing it (`cooldown`).

## [0.1.0] - 2026-12-11

### Added

- `DSTClient`, a typed wrapper over the Statistics Denmark StatBank API
  (`https://api.statbank.dk/v1`), in English or Danish (`lang="en"` or
  `"da"`), usable as a context manager. Every request is a POST with a UTF-8
  JSON body, as the API documentation recommends.
- `subjects()` and `subjects_frame()`: the subject tree, optionally recursive
  and with each leaf's tables.
- `tables()` and `table_list()`: the table list, by subject, recently updated
  (`past_days`) or searched by words in the code or title (`search`).
- `tableinfo()`, `variables()` and `values()`: a table's metadata, its
  variables (with whether each can be eliminated) and their values. Staff
  contact details in the answer are not kept.
- `data()`: any selection, including `*`, wildcards (`*K1`), ranges
  (`>=2020K1<=2024K4`), nth rules on time (`(-n+3)`) and sums, as a tidy
  frame with codes, labels, the time code, its start date (years, quarters
  `2024K1`, half-years, months `2024M01`, weeks `2024U05` and days
  `2024M01D15`), value, unit and the API's status symbol (`..`); `wide=True`,
  `labels=False` and `as_polars=True`. JSON-stat by default (limited to
  1,000,000 cells); `bulk=True` uses the streamed BULK format, with no limit.
- `data_raw()` (any text format, unparsed) and `download()` (any format,
  BULK by default, streamed straight to a file).
- `to_csv()`, `to_excel()` and `to_parquet()`, written through
  `wrapkit.io.write_frame`.
- `DSTError`, `DSTHTTPError`, `NotFoundError`, `CellLimitError` and
  `BlockedError` (an HTML page instead of data, such as a bot challenge).
- Optional on-disk cache (off by default; six hours), retries with backoff,
  and a one-request-per-second throttle (`RATE_LIMIT`; no published limit).
- The `dst` command line (python-fire): `subjects`, `tables`, `info`,
  `variables`, `values`, `data` (one `CODE=values` argument per variable) and
  `download`, with `--out`, `--lang`, `--log-level`, `--log-file`,
  `--requests-per-second`, `--cache-dir` and `--no-cache`.
- Network-free test suite on trimmed real answers, one opt-in live smoke test,
  Sphinx docs, CI, docs and release-triggered publish workflows.

[Unreleased]: https://github.com/hmorao95/dst-client/compare/v0.2.1...HEAD
[0.2.1]: https://github.com/hmorao95/dst-client/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/hmorao95/dst-client/compare/637ec28842bf...v0.2.0
[0.1.0]: https://github.com/hmorao95/dst-client/tree/637ec28842bf
