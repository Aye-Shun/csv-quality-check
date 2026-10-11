# CSV Quality Check

A Python script for spotting missing cells, repeated rows, and rows with the wrong number of fields. It also prints numeric counts and ranges for each column.

Python 3.11+, no packages needed to run it:

```sh
python3 csvcheck.py examples/sales.csv
python3 csvcheck.py examples/sales.csv --json
python3 csvcheck.py examples/clean.csv --fail-on-issues
```

The sales example has four rows, one duplicate, and missing values in `units` and `price`. The clean example should pass.

By default, finding issues still exits with 0. Add `--fail-on-issues` to return 1 for missing cells, duplicates, or malformed rows. Unreadable files, invalid headers, and parse errors return 2.

## What counts

Files need a header and UTF-8 encoding; a BOM is accepted. Header names are trimmed and must be unique and nonempty. Empty or whitespace-only cells count as missing. Duplicate rows match the original strings exactly.

Malformed rows are reported but left out of column statistics. Text, NaN, and infinity don't contribute to numeric ranges. This doesn't check a schema or decide a column's type.

`csvcheck.py` uses Python's `csv` module. It keeps distinct rows in memory, so use small datasets. Numeric ranges use floating-point values.

To run tests:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
```

[MIT](LICENSE)
