# Agent guide

Instructions for AI coding agents working in this repository. Human contributors
may find it useful too.

## What this is

`dst-client` (import name `dst`, command `dst`) is a small, typed Python
wrapper around the Statistics Denmark (Danmarks Statistik) StatBank API
(`https://api.statbank.dk/v1`, documented at
<https://www.dst.dk/en/Statistik/hjaelp-til-statistikbanken/api>; an
interactive console is at `https://api.statbank.dk/console`). It has four
functions: `subjects`, `tables`, `tableinfo` and `data`. The client returns
typed models and the tidy long DataFrame shared with the author's other
wrappers (here with codes, labels, the time code, its date, value, unit and
status), with a wide pivot, streamed BULK pulls and downloads, CSV/Excel/Parquet
export, an optional on-disk cache and a python-fire CLI.

Layout:

- `src/dst/`: the package.
  - `client.py`: `DSTClient`, the HTTP and data layer (a subclass of
    wrapkit's `BaseClient`), plus the selection, tidy and wide helpers.
  - `parsing.py`: the JSON-stat and BULK parsers (no requests).
  - `periods.py`: StatBank time codes to dates (`period_start`).
  - `models.py`: frozen dataclasses `Subject`, `TableSummary`, `TableInfo`,
    `Variable`, `Value`.
  - `exceptions.py`: `DSTError` and its subclasses.
  - `cli.py`: the Fire CLI (`DSTCLI`; `main`, which returns the command's
    value for callers and tests; `cli`, the console-script entry point
    (`dst.cli:cli`), which returns `None` so a successful command exits 0 and
    switches piped output to UTF-8).
  - `__main__.py`: only runs `cli()`, for `python -m dst`.
  - `__init__.py`: re-exports the public API and defines `__version__`;
    `py.typed` marks the package typed. The User-Agent reads the installed
    distribution's version (wrapkit's `BaseClient`).
- `tests/`: network-mocked pytest suite; `tests/fixtures/` holds trimmed real
  answers recorded on 2026-12-11 (see its `NOTICE.md`). `tests/test_live.py`
  holds the two live tests, deselected unless `-m live`.
- `docs/`: the Sphinx site (built in CI, published to GitHub Pages).
- `examples/`: runnable examples (they call the live API).

Shared plumbing comes from [`wrapkit`](https://github.com/hmorao95/wrapkit),
from PyPI (`wrapkit>=0.11,<0.12` in `pyproject.toml`): the client base class
(`wrapkit.client.BaseClient`: the session, `close` and `with`, the
User-Agent, the base URL, the timeout, the throttle, the retries and the cache
settings), the package logger and CLI logging, the CLI runner
(`wrapkit.cli.run`), `resolve_out` and `set_parse_fns`, the disk cache, the
tidy shape's column order/dtypes/sort, polars conversion and every frame write
(`wrapkit.io.write_frame`). Fix shared bugs there, release it to PyPI, then
raise the bound here. These stay here: request building, the selection syntax,
the JSON-stat and BULK parsing, the time-code dates and `download()`'s raw
stream.

`DSTClient` declares its settings as `BaseClient` class attributes
(`force_user_agent` keeps its User-Agent over a caller's session) and
overrides three of its documented hooks: `_check` (the error mapping and the
HTML check below), `_announce` (the DEBUG request line, with the JSON body)
and `_repr_fields` (`repr` shows the language and the timeout).

## Setup

Managed with [uv](https://docs.astral.sh/uv/). One command:

```bash
uv sync
```

`.python-version` pins the local environment to Python 3.12, the minimum
supported version. CI sets `UV_PYTHON` for each job (3.12 for the checks,
3.12 and 3.13 for the tests). Keep that variable.

On Windows, deep checkout paths break mypy and deptry ("filename too long"):
run `git config core.longpaths true`, and if needed point uv at a short
environment path with `UV_PROJECT_ENVIRONMENT`.

Run anything through `uv run`:

```bash
uv run dst info FOLK1A
uv run python -m dst --help
```

The API is public: no API key or other secret is needed, for live use or for
the tests.

## Quality gate (must pass before every commit)

CI runs exactly these; run them locally first:

```bash
uv lock --check
uv run ruff check .
uv run ruff format --check .
uv run codespell src tests docs README.md CHANGELOG.md
uv run deptry src
uv run interrogate -c pyproject.toml src tests         # docstring coverage >= 95%
uv run mypy                                             # strict
uv run ty check
uv run pytest                                           # also checks pyproject == CITATION == README
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html   # docs build, warnings are errors
```

`uv run pytest` also enforces test coverage >= 95% (`fail_under` in
`[tool.coverage.report]`) and deselects the live tests. The docs build runs in
its own workflow (`.github/workflows/docs.yml`). `docs/usage.md` mirrors the
README from "Usage" to "Errors" (with `###` headings raised to `##`): keep them
in step when a feature changes.

The pre-commit hooks run most of these checks too. Run them with
`uvx pre-commit run --all-files`, or `uvx pre-commit install` once to run them
on every commit. Every hook is pinned to a commit SHA; ruff and codespell match
the versions in `uv.lock`. Besides ruff, codespell, mypy, ty and the file
checks, they run validate-pyproject, uv-lock (the lockfile is current), zizmor
and actionlint (workflow security and correctness) and check-github-workflows
(the workflow schema).

Do not weaken the gate to make it pass. Fix the code, or if a rule is genuinely
wrong for a case, add a narrowly-scoped ignore with a comment explaining why.
Danish words from the API that codespell mistakes for typos go in
`[tool.codespell] ignore-words-list`.

## Conventions

- **Docstrings**: Google style: a summary line, an explanatory paragraph where
  useful, then `Args:` / `Returns:` / `Raises:`. `interrogate` and the ruff
  `D`/`DOC` rules enforce this. Comment non-obvious lines.
- **Typing**: `mypy --strict` and `ty check` must pass; annotate everything.
  `from __future__ import annotations` is on.
- **Exceptions**: assign the message to a `msg` variable, then `raise` (ruff
  `EM`). Package errors derive from `DSTError`; `EXTRACT-NOTFOUND` is
  `NotFoundError`, `REQUEST-LIMIT` `CellLimitError`, any other refusal
  `DSTHTTPError` (with `error_code`); an HTML page is `BlockedError`; a
  malformed success answer or a bad argument is a `ValueError`.
- **HTTP**: every request goes through the single `DSTClient._post` choke
  point (`BaseClient._send`: the shared `Throttle` at `RATE_LIMIT`, one
  request per second, the retries, the cache, `_check`'s error mapping and
  HTML check; `stream=True` for `download()`). The body is UTF-8 JSON with
  `ensure_ascii=False`, sent as `data=` bytes with
  `Content-Type: application/json; charset=utf-8` (not `json=`, which would
  escape the Danish letters); `lang` is added to every body.
- **Cache**: off by default (`cache_dir=None`, the owner's choice). A caller
  opts in with a folder or wrapkit's `DEFAULT_CACHE_DIR` (`~/.cache/dst`);
  six-hour TTL. `_post` asks `_send` to cache every answer but a streamed
  one: wrapkit stores the answer, keyed by the URL and the body (`lang`
  included). `download()` never caches. Keep the default off.
- **Bot challenges**: never add code that tries to get past one; detect it
  (`_refuse_html`) and raise.
- **Secrets**: none are needed today. If credentials are ever required, read
  them from environment variables; never commit, log or cache them.
- **Personal data**: `tableinfo` answers name Statistics Denmark staff
  (`contacts`). The models drop them; fixtures replace them with a
  placeholder. Keep it that way.
- **Line length**: formatter targets 88; `E501` allows up to 150.
- **Imports**: fire is imported lazily (inside wrapkit's `run`) on purpose.

## Writing for human readers

Code comments, docstrings, the docs, changelog entries, commit messages and PR
descriptions are read later by someone who was not in the session that wrote
them. Write for that person.

- Base what you write on the final code and on facts you have checked. Start
  with the behaviour a user sees, or the problem being fixed, then explain the
  implementation. Use the real names of functions, files and parameters.
- Leave out discarded alternatives, intermediate edits, which tools or local
  commands were run, branch or draft status and the history of the session,
  unless the reader needs them.
- A PR description says what changed and why. Don't list the checks CI already
  runs; add what a reviewer cannot see in CI, such as a run against the live
  API or a decision about the data terms.
- Keep existing comments that are still useful; change them only when your
  change makes them wrong.
- Before finishing, reread each text you changed as someone without the
  session's context.

## Code review

- Be thorough. Report bugs, regressions, missing or weak tests, unclear code,
  needless complexity and departures from this guide.
- Number the findings, order them from most to least severe, give the file and
  line of each and mark each one blocking or non-blocking.
- Review the change: don't report unrelated problems that were already there.
  The rules in this guide that only concern an agent's workflow don't apply to
  human authors.

## The API, as found

Checked live on 11 December 2026 with 22 small, spaced requests (GET and
POST).

### Limits and terms

- **No published request limit.** The API page states only the cell limit.
  The client keeps to one request per second
  (`RATE_LIMIT = RateLimit(requests_per_second=1.0)`, throttle key
  `api.statbank.dk`), shared by all clients in the process. No 429 or bot
  challenge was seen.
- **Cell limit: 1,000,000 cells** for non-streaming formats (CSV, JSONSTAT,
  PX, XLSX, ...), since 27 May 2021 (500,000 and 160,000 before). Rows times
  columns, the columns being the variables plus the value; the check uses the
  selection's size ("up to N cells"), so missing cells still count. Above it:
  HTTP 400, `{"errorTypeCode": "REQUEST-LIMIT", "message": "The request of up
  to 91,211,400 cells is over the limit of max. 1,000,000 cells for this file
  format. Use BULK or other streaming format instead."}`.
- **Streaming formats** (`BULK`, `SDMXCOMPACT`, `SDMXGENERIC`) have no limit,
  but cannot eliminate a variable (an omitted one gives `EXTRACT-NOTALLOWED`
  "Values must be selected for variable: X"), drop combinations whose value is
  0 (the documentation: `suppressedDataValue` is the value of the rows left
  out; not every zero is left out, since the recorded NAN1 answer has a row with
  `0.0`), do not keep the request's row order and do not compute sums or
  percentages. `data(bulk=True, wide=True)` fills in the zeros
  (`_add_left_out`, `_to_wide`). Within the cell limit the table has every
  combination asked for; above it, only the series and periods that have a row,
  since the full table of a sparse one may not fit in memory.
- **Terms:** statistics on statbank.dk and dst.dk are free to use,
  commercially or not, with a source reference: CC BY 4.0. Credit Statistics
  Denmark with a link to StatBank or dst.dk; the logo may not be used
  (<https://www.dst.dk/en/Statistik/brug-statistikken/kildeangivelse>). Some
  tables carry another body's data: DNVALD's JSON-stat `source` is "Danmarks
  Nationalbank".
- TLS 1.2 or newer is required. A `catalogue` function (DCAT-AP XML) needs a
  key from Statistics Denmark; this client does not use it.

### Endpoints

- All four take GET (parameters in the query, URL-encoded) or POST (a JSON
  body); the documentation recommends POST. The client always POSTs to
  `https://api.statbank.dk/v1/<function>`. The default language is Danish;
  `lang` is `en` or `da`.
- **subjects**: `subjects` (list of codes), `includeTables`, `recursive`,
  `omitInactiveSubjects`. Answer: a list of `{id, description, active,
  hasSubjects, subjects, tables}`; subject ids are strings without leading
  zeros (`"2"`). A GET with `subjects=02` returned the top level, not subject
  2; POST with `["2"]` works.
- **tables**: `subjects`, `pastDays` (tables updated in the last N days),
  `includeInactive`. Answer: a list of `{id, text, unit, updated,
  firstPeriod, latestPeriod, active, variables}` where `variables` are names,
  not codes, and periods are spelled `2008Q1` (the data codes are `2008K1`).
  There is no text search; the client filters by words.
- **tableinfo**: `/tableinfo/{id}` (GET) or a `table` field (POST). Answer:
  `{id, text, description, unit, suppressedDataValue, updated, active,
  contacts, documentation {id, url}, footnote, variables}`; each variable is
  `{id, text, elimination, time, map?, values [{id, text}]}`. Variable ids hold
  Danish letters (`OMRÅDE`, `KØN`); the time variable is `Tid`.
- **data**: `table`, `format` and `variables` (`[{code, values}]`), plus
  `valuePresentation` (`Default`, `Code`, `Value`, `CodeAndValue`,
  `ValueAndCode`), `timeOrder`, and options for sums, percentages and PNG
  charts. Formats: `PX`, `CSV`, `JSONSTAT`, `DSTML`, `PNG`, `XLSX`, `HTML`
  (and `HTML5`, `HTML5InclNotes`), and the streamed `BULK`, `SDMXCOMPACT`,
  `SDMXGENERIC`. Answers carry `Transfer-Encoding: chunked` and a
  `Content-Disposition: attachment; filename=<TABLE>.<ext>`.
  - Value syntax: `*`, `*K1` (suffix wildcard), `>=2010K1<=2015K4` (one string;
    separate `>=` and `<=` selections each return all), `sum(...)`,
    `multiply`/`divide`/`subtract` (two codes), and nth rules on time: `(1)`
    newest, `(-n+3)` three newest, `-(-n+3)` three oldest. No time selection
    returns the latest period only.
  - `JSONSTAT`: `{"dataset": {dimension, label, source, updated, value,
    status?, extension}}` (JSON-stat 1.x layout). `dimension` has `id`, `size`
    and `role` (`time`, `metric`, sometimes `geo`); a `ContentsCode` metric
    dimension carries the unit (`category.unit.<code>.base`, `-` when it
    varies). Missing values are `null` in `value` with `".."` in `status`
    (keyed by cell position).
  - `CSV`: UTF-8 with a byte-order mark, `;`-separated, CRLF, labels by
    default, header `OMRÅDE;KØN;TID;INDHOLD` (time upper-cased, the value
    is `INDHOLD`).
  - `BULK`: like CSV without the BOM; with `valuePresentation=Code` codes
    only (`B1GQK;LAN_C;1966;159.0`), with `CodeAndValue` `000 All Denmark`.
    Missing values are `..`. With `lang=da` the decimal mark is a comma
    (`117,8`).
  - Time codes: `2024` (year), `2024K1` (quarter), `2024M01` (month),
    `2026M12D10` (day, DNVALD); half-years (`H`) and weeks (`U`) per the
    documentation. JSON-stat labels quarters `2024Q1`.
- Content types: `text/json; charset=utf-8` for JSON and JSON-stat,
  `text/csv; charset=utf-8` for CSV and BULK.

### Errors

- Every refusal seen was HTTP 400 with `application/json`
  `{"errorTypeCode", "message"}`, mirrored in a
  `StatbankAPI-Error-<code>` header (non-ASCII letters replaced by `_`
  there). Messages follow `lang`.
  - `EXTRACT-NOTFOUND`: "Table does not exist: NOPE99", "Can't find value: 999
    (OMRÅDE)", "Can't find variable: NOPE".
  - `EXTRACT-NOTALLOWED`: "Values must be selected for variable: ENHED".
  - `REQUEST-LIMIT`: over the cell limit (above).
  - `REQUEST-EMPTY`: a POST whose body is not valid UTF-8 JSON ("Supply valid
    JSON-object when posting"). Seen when a shell sent the body in cp1252.
- Every answer carries a `StatbankAPI-Request-Id` header.

## Tests

- Never hit the network. Register routes with `responses` through
  `tests/conftest.py`'s `add_json` (a JSON answer, optionally matching the exact
  body) and `add_body` (CSV, BULK, HTML or binary); `sent()` decodes the last
  request's body. Unregistered URLs fail the test.
- A test that needs another answer edits a `load()`ed fixture in memory; to
  add a fixture, record a small real answer, trim it, drop staff contacts and
  note the change in `tests/fixtures/NOTICE.md`.
- CLI tests drive `dst.cli.main([...])` with an argv list.
- `tests/conftest.py` loads `wrapkit.testing` (`pytest_plugins`). Its autouse
  fixtures record wrapkit's sleeps instead of sleeping (`sleeps`, from
  `wrapkit_sleeps`), reset the shared throttle (`wrapkit_fresh_throttles`),
  point the home directory (and so the default cache) at a temporary folder
  (`isolated_home`) and undo the CLI's logging setup. `wrapkit.testing`'s
  `FakeSession` records what a request sends.
- Add tests for every new behavior; keep coverage healthy.

## Dependencies

- Add runtime deps with `uv add <pkg>`; dev/typing deps go in the `dev`/`typing`
  groups in `pyproject.toml`.
- A dependency used only at runtime by pandas (e.g. `pyarrow`) must be added to
  `[tool.deptry.per_rule_ignores] DEP002`, since it is not imported directly.

## Citation and data terms

Keep `CITATION.cff` and the README citation in step with each release (the
author e-mail is the GitHub no-reply address), and keep the README "Data and
terms" section true: the MIT License covers the code only, StatBank data are
CC BY 4.0 with Statistics Denmark credited, and no data is shipped in the
package (the sdist and wheel leave `tests/` out).

## Git and releases

- Work on a branch (`feature/…`, `fix/…`, `chore/…`), open a PR, and squash-merge
  once CI is green. Reference issues with `Closes #N`.
- **Commit as the repo owner.** Do not skip hooks or bypass signing.
- **Releasing** (SemVer): after merging to `main`,
  1. move the `[Unreleased]` changelog items under a new `## [X.Y.Z] - <date>`
     section and update the compare links at the bottom;
  2. bump the version in **`pyproject.toml`**, **`CITATION.cff`** (`version` and
     `date-released`), **`src/dst/__init__.py`** (`__version__`), the README
     citation line, and **`uv.lock`** (`uv lock`);
  3. commit, push, wait for CI;
  4. `git tag -a vX.Y.Z` and `gh release create vX.Y.Z`.
- Releases publish to PyPI as `dst-client`: publishing a GitHub release runs
  `.github/workflows/publish.yml` (there is no manual trigger), which checks
  that the tag, `pyproject`, `CITATION` and `__version__` agree, then runs
  `uv build` and `uv publish` through PyPI Trusted Publishing (needs the
  Trusted Publisher and the `pypi` environment). Actions are pinned to commit
  SHAs; Dependabot keeps them current, proposing a release once it is seven
  days old (`cooldown` in `.github/dependabot.yml`).
