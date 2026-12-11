# dst-client

A typed Python wrapper around the Statistics Denmark (Danmarks Statistik)
[StatBank API](https://www.dst.dk/en/Statistik/hjaelp-til-statistikbanken/api).

It browses the subject tree and the table list, reads a table's variables and
values, and fetches any selection as tidy [pandas](https://pandas.pydata.org/)
DataFrames (codes, labels, the time code and its date, value, unit and status),
with a wide pivot, streamed BULK downloads for pulls over the cell limit,
CSV/Excel/Parquet export, an optional on-disk cache and a
[python-fire](https://github.com/google/python-fire) command line. Labels come
in English or Danish. No API key is required.

```python
from dst import DSTClient

with DSTClient(lang="en") as client:
    client.tables(search="population quarter")
    client.data("FOLK1A", {"OMRÅDE": "000,101", "Tid": "2024K1,2024K2"})
```

The import name is `dst`; the distribution is `dst-client`.

```{toctree}
:maxdepth: 2
:caption: Guide

installation
usage
```

```{toctree}
:maxdepth: 2
:caption: Reference

api
glossary
changelog
```
