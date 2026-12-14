# CSV Quality Check

[![Tests](https://github.com/Aye-Shun/csv-quality-check/actions/workflows/test.yml/badge.svg)](https://github.com/Aye-Shun/csv-quality-check/actions/workflows/test.yml)
![Python 3.11–3.13](https://img.shields.io/badge/python-3.11%E2%80%933.13-blue)
![No dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A command-line tool for a first look at a CSV before you load it anywhere. It reports missing cells,
repeated rows, rows with the wrong number of fields, cells that don't match their column's type, cells
with stray spaces, and required columns that aren't there. It prints a readable summary or a JSON
report, and it only uses the Python standard library.

## Sample output

`examples/customers.csv` has one of each problem:

```
$ csvcheck examples/customers.csv --require id,email,phone
examples/customers.csv
  6 rows (5 valid), 1 duplicate, 1 malformed

  column       type     missing  whitespace  wrong type  range
  id           integer  0        0           0           1..4
  customer     text     0        1           0           -
  email        text     1        0           0           -
  signup_date  date     0        0           2           -
  orders       integer  0        0           1           2..5
  active       boolean  0        0           1           -

Issues
  - Missing required column: phone
  - Line 6: expected 6 fields, got 5
  - 1 row repeats an earlier row exactly
  - customer: 1 cell with leading or trailing spaces (line 3)
  - email: 1 empty cell
  - signup_date: 2 cells not date (line 4 '2026-13-01', line 7 '2026-13-01')
  - orders: 1 cell not integer (line 3 'N/A')
  - active: 1 cell not boolean (line 5 'yes')

9 issues found
```

Line numbers are lines in the file, so the header is line 1.

## Install

Python 3.11+. Install the `csvcheck` command from a clone:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install .
```

Or skip installing and run the script directly: `python3 csvcheck.py FILE`.

## Usage

```sh
csvcheck examples/sales.csv                          # summary table and issues
csvcheck examples/sales.csv --format json            # the full report as JSON (--json also works)
csvcheck examples/customers.csv --require id,email   # these columns must exist
csvcheck examples/clean.csv --fail-on-issues         # exit 1 if anything is found
```

`--require` takes a comma-separated list and can be repeated. The JSON report has the totals, the
malformed rows, the missing required columns and, for each column, its type, counts for each check,
the numeric range, and up to five example cells (line and value) for type mismatches and stray spaces.
`issue_count` adds everything up and `has_issues` is true when it's above zero.

## Checks

| Check | What counts |
|---|---|
| Missing cells | Empty or whitespace-only cells. |
| Duplicate rows | A row that repeats an earlier row exactly, compared as the original strings. |
| Malformed rows | A row with more or fewer fields than the header. It's reported and left out of every other check. |
| Column types | Each filled cell is an integer, a float, `true`/`false`, an ISO date (`2026-01-31`) or text. A column gets a type when more than half of its filled cells have it (integers count toward float); otherwise it's text. Cells that don't fit a typed column are mismatches. Text columns have none. |
| Stray spaces | A cell with leading or trailing spaces. The trimmed value is still used for the type and range. |
| Required columns | Names given with `--require` that aren't in the header. |
| Numeric range | Min and max over the cells that are numbers. `NaN`, `inf` and values like `1_000` aren't numbers here. |

A few things it doesn't do: it won't guess a schema beyond those five types, it treats markers like
`N/A` as values (so they show up as type mismatches, not missing cells), and it doesn't check that a
column is unique.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | The file was checked. Issues don't change this unless you pass `--fail-on-issues`. |
| 1 | Issues were found and `--fail-on-issues` was given. |
| 2 | The file couldn't be read or parsed: missing file, not UTF-8, a broken quote, or an empty, blank or repeated header name. Bad arguments also exit 2. |

## File format

Files need a header and UTF-8 encoding; a BOM is accepted. Header names are trimmed and must be unique
and nonempty. Parsing uses Python's `csv` module in strict mode. The tool reads the file once, but it
keeps every distinct row in memory to find duplicates, so it's meant for small and medium files.

## Tests

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
ruff check . && ruff format --check .
```

The tests cover type detection, each check, required columns, the text and JSON output, the example
files and the exit codes. GitHub Actions runs them on Python 3.11, 3.12 and 3.13, along with Ruff and
a check that the installed `csvcheck` command works.

[MIT](LICENSE)
