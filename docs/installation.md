# Installation

Requires Python 3.12 or newer.

```bash
uv add dst-client
# or
pip install dst-client
```

To work on the package itself, clone it and let uv create the environment:

```bash
git clone https://github.com/hmorao95/dst-client.git
cd dst-client
uv sync
uv run dst tables --search population
```

## Optional extras

`as_polars=True` needs [polars](https://pola.rs/), an optional extra:

```bash
uv add "dst-client[polars]"
# or
pip install "dst-client[polars]"
```

`pyarrow` (Parquet export) is a regular dependency; Excel export uses
`openpyxl`, which comes with `wrapkit`.

## No API key

The StatBank API is public: no key or other secret is needed, for live use or
for the test suite.

## Building these docs

```bash
uv run --group docs sphinx-build docs docs/_build/html
```

Then open `docs/_build/html/index.html`.
