# Glossary

```{glossary}
StatBank
  Statistics Denmark's database of published tables (statbank.dk), which the
  API at `https://api.statbank.dk/v1` serves.

table code
  The identifier of a StatBank table, for example `FOLK1A` (population at the
  first day of the quarter). The client upper-cases it. See
  {py:meth}`~dst.DSTClient.tables`.

subject
  A node of the StatBank subject tree, such as `2` (Labour and income). See
  {py:meth}`~dst.DSTClient.subjects`.

variable
  A dimension of a table, such as `OMRÅDE` (region) or `Tid` (time). Its code
  may hold Danish letters. See {py:meth}`~dst.DSTClient.variables`.

elimination
  Whether a variable may be left out of a data request; the API then shows
  its total or sums over it. Streamed formats cannot eliminate.

selection
  The values asked for each variable: codes, `*`, wildcards (`*K1`), ranges
  (`>=2020K1<=2024K4`), nth rules on time (`(1)`, `(-n+3)`) or sums. See
  {py:meth}`~dst.DSTClient.data`.

time code
  A value of the time variable: `2024`, `2024H1`, `2024K1` (quarter),
  `2024M01`, `2024U05` (week) or `2024M01D15`. See {py:func}`~dst.period_start`.

cell limit
  The most cells a non-streaming format returns: 1,000,000. See
  {py:data}`~dst.CELL_LIMIT` and {py:class}`~dst.CellLimitError`.

BULK
  The streamed, semicolon-separated format with no cell limit. See the
  `bulk` option of {py:meth}`~dst.DSTClient.data` and
  {py:meth}`~dst.DSTClient.download`.

JSON-stat
  The JSON format the client reads by default: codes, labels, values and
  status symbols in one answer.
