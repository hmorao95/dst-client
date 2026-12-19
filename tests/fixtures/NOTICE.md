# Test fixtures

The files in this folder are real answers of the Statistics Denmark StatBank
API, `https://api.statbank.dk/v1`, recorded on 11 December 2026. They are used
only by the offline test suite and are not part of the published package.

Source: Statistics Denmark (Danmarks Statistik), StatBank,
<https://www.statbank.dk> (tables FOLK1A, NAN1, PRIS111 and the subject and
table lists). The daily exchange rates of table DNVALD
(`data_dnvald.json`) name Danmarks Nationalbank as their source. Statistics
Denmark lets anyone use its statistics, commercially or not, free of charge,
with a source reference; this corresponds to Creative Commons Attribution 4.0
(CC BY 4.0). See <https://www.dst.dk/en/Statistik/brug-statistikken/kildeangivelse>
and <https://www.dst.dk/en/Statistik/hjaelp-til-statistikbanken/api>.

The files that were cut or shortened (see "Changes" below) are processed data,
so they carry the credit Statistics Denmark asks for in that case: "Source: Own
calculations based on data from Statistics Denmark".

Changes:

- `subjects_tree_2.json`: each level of the tree was cut to its first two
  subjects and each leaf to its first two tables.
- `tables_past_days.json` and `tables_subject_3.json`: cut to their first
  four and three tables.
- `tableinfo_folk1a.json` and `tableinfo_nan1.json`: the `contacts` (names,
  phone numbers and e-mail addresses of Statistics Denmark staff) were
  replaced by a placeholder; some value lists were shortened (FOLK1A's
  `OMRÅDE`, `ALDER` and `Tid`, NAN1's `Tid`).
- The JSON files were re-indented and their byte-order marks dropped. The
  CSV files are as served.

The data were not otherwise altered. Not affiliated with or endorsed by
Statistics Denmark.
