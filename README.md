# dst-client
*This project is independent and not affiliated with or endorsed by Statistics Denmark.*
*It was built to make research data extraction from Statistics Denmark less burdensome and more reproducible: every request is rate-limited, logged and recorded with its provenance.*

[![Tests](https://github.com/hmorao95/dst-client/actions/workflows/ci.yml/badge.svg)](https://github.com/hmorao95/dst-client/actions/workflows/ci.yml)
[![Docs](https://github.com/hmorao95/dst-client/actions/workflows/docs.yml/badge.svg)](https://github.com/hmorao95/dst-client/actions/workflows/docs.yml)
[![PyPI](https://img.shields.io/pypi/v/dst-client.svg)](https://pypi.org/project/dst-client/)
[![Downloads](https://static.pepy.tech/badge/dst-client/month)](https://pepy.tech/projects/dst-client)
[![GitHub release](https://img.shields.io/github/v/release/hmorao95/dst-client)](https://github.com/hmorao95/dst-client/releases)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-checked-2a6db2.svg)](https://mypy-lang.org/)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit)](https://github.com/pre-commit/pre-commit)
[![zizmor](https://img.shields.io/badge/%F0%9F%8C%88-zizmor-white?labelColor=white)](https://zizmor.sh/)
![Keep a Changelog](https://img.shields.io/badge/changelog-Keep%20a%20Changelog-orange.svg)
![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)

A typed Python wrapper around the Statistics Denmark (Danmarks Statistik)
[StatBank API](https://www.dst.dk/en/Statistik/hjaelp-til-statistikbanken/api).

StatBank holds every table Statistics Denmark publishes: population, prices,
national accounts, labour market, trade and much more. The API has four
functions: the subject tree, the table list, a table's metadata and its data.
This wrapper:

- Browses the subject tree (`subjects`, `subjects_frame`) and the table list
  (`tables`), by subject, by words in the title, or recently updated
  (`past_days`).
- Reads a table's variables and their values (`tableinfo`, `variables`,
  `values`), including which variables may be left out of a query.
- Fetches any selection (`data`) as a tidy frame with codes **and** labels,
  the time code and its start date, value, unit and the API's symbol for a
  missing value, or as a wide pivot.
- Handles the selection syntax: `*`, wildcards (`*K1`), ranges
  (`>=2020K1<=2024K4`), the latest periods (`(1)`, `(-n+3)`) and sums.
- Gets **large pulls** through the streamed `BULK` format (`bulk=True`, or
  `download()` straight to a file); the other formats stop at 1,000,000 cells.
- Exports to CSV, Excel or Parquet.
- Retries transient failures, keeps to a polite request rate and can cache
  answers on disk (off by default).
- English or Danish labels (`lang="en"` or `"da"`).
- Is fully typed (strict `mypy` and `ty`, PEP 561 `py.typed`).

No API key required; the data is open (CC BY 4.0, credit Statistics Denmark).

## Installation

Python 3.12 or newer is required.

```bash
uv add dst-client
# or
pip install dst-client
```

Try it: find the population tables, look at one, then fetch two quarters.

```bash
dst tables --search "population quarter"
dst info FOLK1A
dst data FOLK1A "OMRÅDE=000,101" "Tid=2024K1,2024K2"
```

## Usage

```python
from dst import DSTClient

# Use as a context manager so the HTTP session is closed for you.
with DSTClient(lang="en") as client:
    # The subject tree and the table list.
    client.subjects_frame()  # top level: People, Labour and income, ...
    client.subjects_frame("2", recursive=True)  # everything under subject 2
    client.tables(search="population quarter")
    client.tables("3")  # the tables under subject 3 (Economy)
    client.tables(past_days=1)  # updated in the last day

    # A table's variables and the values of one.
    client.variables("FOLK1A")  # OMRÅDE, KØN, ALDER, CIVILSTAND, Tid
    client.values("FOLK1A", "OMRÅDE")  # 000 All Denmark, 101 Copenhagen, ...
    info = client.tableinfo("FOLK1A")  # the same as a typed model

    # Data in the tidy shape: two regions, both sexes, two quarters.
    client.data(
        "FOLK1A",
        {"OMRÅDE": "000,101", "KØN": "1,2", "Tid": "2024K1,2024K2"},
    )

    # Men and women in all of Denmark, the last 12 quarters, one column per series.
    client.data(
        "FOLK1A",
        {"OMRÅDE": "000", "KØN": "1,2", "Tid": "(-n+12)"},
        wide=True,
    )

    # A pull over the cell limit: streamed BULK, every variable selected.
    client.data(
        "FOLK1A",
        {"OMRÅDE": "*", "KØN": "*", "ALDER": "*", "CIVILSTAND": "*", "Tid": "2024K1"},
        bulk=True,
    )

    # One-liners to files, and any raw format streamed to disk.
    client.to_csv("folk.csv", "FOLK1A", {"OMRÅDE": "*", "Tid": "*"})
    # PRIS111 is a consumer price index that ended in December 2025;
    # tables(search="price index") lists the ones still updated.
    client.to_parquet(
        "cpi.parquet", "PRIS111", {"VAREGR": "*", "ENHED": "100", "Tid": "*"}
    )
    client.download(
        "nan1.px", "NAN1", {"TRANSAKT": "*", "PRISENHED": "*", "Tid": "*"}, fmt="PX"
    )
```

What the selections mean:

- `variables` maps each variable code to its values. Codes are spelled as
  `variables()` lists them, Danish letters included (`OMRÅDE`, `KØN`); the
  time variable is usually `Tid`. Value codes are case-sensitive.
- A value is a code (`"101"`), a list of codes, or a string of
  comma-separated codes and expressions: `"*"` (all values), `"*K1"` (codes
  ending in `K1`), `">=2020K1<=2024K4"` (a range, in one string), `"(1)"`
  (the latest period), `"(-n+3)"` (the three latest), `"-(-n+3)"` (the three
  oldest), `"sum(0-4;5-9)"` (a sum). A comma inside brackets does not split.
- A variable **left out** is eliminated when the table allows it (the
  `elimination` column of `variables()`): the API shows its total or sums
  over it. Leave out the time variable and only the **latest period** comes
  back. A table may require a variable (`EXTRACT-NOTALLOWED`: "Values must be
  selected for variable: ENHED").
- `lang` selects the language of labels and metadata, `"en"` (default) or
  `"da"`.

### Time codes

The time variable's codes depend on the table's frequency. `data()` keeps the
code in `period` and adds its first day in `date`:

| Code | Period | `date` |
|---|---|---|
| `2024` | year | 2024-01-01 |
| `2024H2` | half-year | 2024-07-01 |
| `2024K3` | quarter (*kvartal*) | 2024-07-01 |
| `2024M06` | month | 2024-06-01 |
| `2024U05` | ISO week (*uge*) | its Monday, 2024-01-29 |
| `2024M06D14` | day | 2024-06-14 |

A code in another form (some tables use spans such as `2023/2024`) keeps its
`period` and gets `NaT`. The table list spells quarters `2024Q1`;
`period_start()` takes both.

### The cell limit and `bulk=True`

Non-streaming formats (JSON-stat, CSV, PX, XLSX, ...) return at most
**1,000,000 cells** (rows times columns, the columns being the variables plus
the value); above it the API refuses with `REQUEST-LIMIT`, raised as
`dst.CellLimitError`. The streamed formats (`BULK`, `SDMXCOMPACT`,
`SDMXGENERIC`) have no limit, but:

- every variable needs a selection (`"*"` for all values): streamed formats
  cannot eliminate a variable, so `data(..., bulk=True)` names the missing
  ones before sending anything;
- a combination the API leaves out of a BULK answer means 0. The long table has
  no row for it; `wide=True` fills in the 0, so that `NaN` is a missing value, as
  without `bulk`. This is Statistics Denmark's rule: nothing in the answer tells
  a 0 from a combination that cannot occur;
- sums and percentages are not available.

`data(..., bulk=True)` asks for codes only and takes the labels from one
`tableinfo` request.

With `bulk=True, wide=True` a series or a period that is 0 throughout has no row
in the answer. It is still in the table, with two exceptions:

- Values chosen by an expression (`"*K1"`, a range, `"(-n+12)"`) are those of the
  answer, since only the API can read the expression: a period that is 0 in every
  series is not added, and no warning can say so. Choose the values by code or
  `"*"` to have them all.
- A table that would be over 1,000,000 cells, most of them often empty, holds only
  the series and periods that have a row in the answer. A warning in the log
  counts the others (the log is silent until you attach a handler, see "Logging"
  below). A table that grows past the limit therefore loses the columns that are 0
  throughout.

`download()` streams any format to a file without holding it in memory.

## Tidy output

`data()` returns one row per cell:

| Column | Content |
|---|---|
| `date` | `datetime64[ns]`: the first day of the period (see the time codes); `NaT` for a code in another form |
| `<VARIABLE>` | One column per selected variable (not time), with its value codes (string), named by the variable code |
| `<VARIABLE>_label` | The value's label in the client's language (left out with `labels=False`) |
| `period` | The time code, as the API spells it (`2024K1`) |
| `value` | `float64`; `NaN` where the API has no value |
| `unit` | The table's unit (`Number`); `<NA>` when it varies by series (the API's `-`) |
| `status` | The API's symbol for a missing value (`..`), else `<NA>` |

Rows are sorted by the variables, then `date`. `wide=True` gives `date` and
`period` plus one column per series, named by its variables' codes joined
with dots (`000.1`). `as_polars=True` returns a `polars.DataFrame` (install
the `polars` extra: `pip install "dst-client[polars]"`).

## Cache

There is no cache by default: every call asks the API, so you always get
StatBank's current data. To keep answers on disk for six hours
(`cache_ttl=6 * 3600`), pass a folder with `cache_dir="..."` (CLI
`--cache-dir`), or `cache_dir=wrapkit.cache.DEFAULT_CACHE_DIR` for
`~/.cache/dst`. Only successful answers are stored, unaltered; `download()`
never caches. Within one client, `tableinfo` answers are kept in memory.

## Request limits

Statistics Denmark publishes no request limit: its API page (read 11 December
2026) states only the cell limit above. This client therefore sends at most
**one request per second** (`dst.RATE_LIMIT`). Every request waits its turn,
retries included; cache hits do not. All clients in one Python process share
the budget; separate processes are not coordinated.

Failed requests (HTTP 429 and 5xx, dropped connections) are retried up to four
times with a growing pause; a numeric `Retry-After` is waited out in full, up
to two minutes. The body of a `download()` is not asked for again: if the
connection drops on the way, the error is raised and an earlier file of that name
stays as it was. An HTML page instead of data (a bot challenge, maintenance or
a proxy error) raises `dst.BlockedError` and is never worked around.

To go slower, pass a lower rate; asking for more than one per second raises
`wrapkit.http.RateLimitError` (a `ValueError`), and `None` or `0` means the
default:

```python
DSTClient(requests_per_second=0.5)  # one request every 2 s
```

## Command line

The CLI is generated from the library with
[python-fire](https://github.com/google/python-fire). Run `dst --help` to see
every subcommand (`python -m dst` works too; inside a uv project, prefix with
`uv run`). Tables print as CSV, or go to a file with `--out` (CSV, Excel,
Parquet or JSON by extension; a bare file name is written under `outputs/`).

```bash
# Subjects and tables
dst subjects
dst subjects 2 --recursive
dst tables --search "population quarter"
dst tables 3,4 --past-days 7 --out economy.xlsx

# A table's metadata, variables and the values of one
dst info FOLK1A
dst variables FOLK1A
dst values FOLK1A OMRÅDE

# Data: one CODE=values argument per variable, never two for the same one
# (quote * and brackets)
dst data FOLK1A "OMRÅDE=000,101" "KØN=*" "Tid=2024K1,2024K2"
dst data FOLK1A OMRÅDE=000 "KØN=1,2" "Tid=(-n+12)" --wide
dst data FOLK1A "OMRÅDE=*" "KØN=*" "ALDER=*" "CIVILSTAND=*" Tid=2024K1 --bulk --out folk.parquet

# Any raw format, streamed to a file (BULK by default)
dst download folk.csv FOLK1A "OMRÅDE=*" "KØN=*" "ALDER=*" "CIVILSTAND=*" "Tid=*"
dst download nan1.px NAN1 "TRANSAKT=*" "PRISENHED=*" "Tid=*" --fmt PX

# Danish labels, progress on stderr and a full debug log
dst --lang da data FOLK1A "Tid=(1)" --log-level info --log-file dst.log
```

An unknown table, variable or value, an API refusal or an invalid argument
prints a one-line `Error: ...` message and exits with status 1; the traceback
goes to the log. Output piped or redirected on Windows is written as UTF-8.

## Logging

The library logs to the `dst` logger and stays silent until you attach a
handler: each request (its JSON body, HTTP status and time) and cache hits at
`DEBUG`, one summary per fetch, export or download at `INFO`, and what a wide
`BULK` table leaves out at `WARNING`.

```python
import logging

logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("dst").setLevel(logging.INFO)
```

## Errors

Every package error derives from `dst.DSTError`. The API refuses a request
with HTTP 400 and an error code: `EXTRACT-NOTFOUND` (unknown table, variable
or value) raises `dst.NotFoundError`, `REQUEST-LIMIT` (over the cell limit)
raises `dst.CellLimitError`, anything else `dst.DSTHTTPError`; each carries
`status_code`, `url`, the API's message in `detail` and its code in
`error_code`. An HTML page instead of data raises `dst.BlockedError`.

## Documentation

A Sphinx site (installation, usage guide, API reference, glossary and
changelog) lives in `docs/`. Build it with
`uv run --group docs sphinx-build docs docs/_build/html`, then open
`docs/_build/html/index.html`. CI builds it on every push and pull request,
with warnings as errors and publishes it to
<https://hmorao95.github.io/dst-client/> from `main`.

## Development

See AGENTS.md for the conventions and the full quality gate, which CI runs on
every push and pull request:

```bash
uv sync                                                 # .venv with the dev + typing groups
uv lock --check                                         # the lockfile is current
uv run ruff check .                                     # lint
uv run ruff format --check .                            # formatting
uv run codespell src tests docs README.md CHANGELOG.md  # spelling
uv run deptry src                                       # dependency hygiene
uv run interrogate -c pyproject.toml src tests          # docstring coverage >= 95%
uv run mypy                                             # strict type checking
uv run ty check                                         # second type checker
uv run pytest                                           # tests + coverage >= 95%
uv run --group docs sphinx-build -W -b html docs docs/_build/html  # docs site
```

The tests never touch the network: they stub HTTP with
[`responses`](https://github.com/getsentry/responses) and serve small, trimmed
real answers recorded from the API (`tests/fixtures`, see its `NOTICE.md`).
Two live tests (six requests) run only on demand: `uv run pytest -m live`.

In a clone, `uv sync` uses Python 3.12, set in `.python-version`.

## Citation

If you use this package, please cite it (see CITATION.cff):

> Morão, H. (2026). *dst-client* (version 0.2.1). https://github.com/hmorao95/dst-client

Please also credit the underlying data source, Statistics Denmark.

## Data and terms

The MIT License covers this code only, not the data. The data come from
Statistics Denmark's StatBank. Statistics Denmark lets anyone use the
statistics on statbank.dk and dst.dk free of charge, commercially or not, on
condition that the source is credited; this corresponds to the Creative
Commons Attribution 4.0 licence (CC BY 4.0). The source reference should
link to StatBank or dst.dk, and Statistics Denmark's logo may not be used.
See <https://www.dst.dk/en/Statistik/brug-statistikken/kildeangivelse> and
the API page <https://www.dst.dk/en/Statistik/hjaelp-til-statistikbanken/api>
(both read 11 December 2026). A few tables carry another body's data (the
JSON-stat `source` of DNVALD, the daily exchange rates, is Danmarks
Nationalbank); credit that source too.

For example: "Source: Statistics Denmark, StatBank table FOLK1A,
https://www.statbank.dk/FOLK1A". If you process the data, say so, as
Statistics Denmark asks, for example: "Source: Own calculations based on data
from Statistics Denmark". The package ships no data; the test fixtures
are a few trimmed answers of the API (credited in `tests/fixtures/NOTICE.md`),
kept for the tests and left out of the published package. Not affiliated with
or endorsed by Statistics Denmark.
