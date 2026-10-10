# CSV Quality Check

A dependency-free **Python** command-line tool that checks small CSV datasets before an import or analysis. It reports missing values, duplicate records, inconsistent row widths, and numeric ranges.

## Quick start

Requires Python 3.11 or newer. No runtime packages to install.

```bash
python3 csvcheck.py examples/sales.csv
```

```text
Rows: 4 | Valid: 4 | Duplicates: 1
product: missing=0, numeric=0, range=None..None
units: missing=1, numeric=3, range=2.0..3.0
price: missing=1, numeric=3, range=1.25..4.5
Quality issues found
```

## Machine-readable output

```bash
python3 csvcheck.py examples/sales.csv --json
python3 csvcheck.py examples/clean.csv --fail-on-issues
```

The JSON report includes total rows, valid rows, duplicates, malformed-row locations, and per-column missing counts and numeric min/max values. `--fail-on-issues` is useful in an import script or CI job.

| Exit code | Meaning |
| --- | --- |
| 0 | Read successfully; or no issues when strict mode is enabled |
| 1 | Quality issues found with `--fail-on-issues` |
| 2 | Invalid input, missing file, encoding problem, or argument error |

## How it works

The parser reads UTF-8 CSVs, including a UTF-8 byte-order mark, with Python's `csv` module. Headers are trimmed and must be unique and non-empty. Missing values are empty or whitespace-only cells. Duplicates match the original cell strings exactly, and count repeated occurrences after the first.

Malformed rows contribute to the total row count but are excluded from duplicate detection and column statistics. Their line number is the physical line where the record ends, which matters for quoted multiline fields. Numeric statistics use finite floating-point values; text, `NaN`, and infinity are ignored. This does not validate a schema or infer a whole column's type.

The parser streams records, but stores unique rows for duplicate detection: memory usage grows with the number of distinct records. It is intended for small datasets. Numeric ranges use floating-point precision rather than exact decimal arithmetic.

## Tests

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
```

Tests cover missing cells, duplicate rows, malformed widths, invalid headers, BOM/quoted fields, non-finite values, and CLI exit codes. GitHub Actions runs on Python 3.11 and 3.14.

## Project layout

```text
csvcheck.py       Parser and CLI
examples/        Clean and intentionally imperfect datasets
tests/           Parser and subprocess tests
```

Possible extensions: configurable delimiters, schema checks, and an HTML report.

## License

MIT — see [LICENSE](LICENSE).
