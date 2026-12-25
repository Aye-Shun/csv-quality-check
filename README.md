# CSV Quality Check

A Python script that reads a CSV file and points to the lines with problems: empty cells, repeated rows, and rows with too many or too few fields. It needs Python 3.11 or newer and no packages.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/example-dark.svg"><img src="docs/example-light.svg" alt="The example file with its problems marked: units is missing on line 3, line 4 repeats line 2, and price is missing on line 5."></picture>

The report for that file:

```
$ python3 csvcheck.py examples/sales.csv
Rows: 4 | Valid: 4 | Duplicates: 1

column   type    range
product  text    -
units    number  2 to 3
price    number  1.25 to 4.5

Issues
  units: 1 missing (line 3)
  price: 1 missing (line 5)
  duplicate rows: 1 (line 4)

Quality issues found
```

Lines are counted in the file, so the header is line 1. If a quoted cell contains line breaks, you get the line where its row starts.

## Options

| Option | What it does |
|---|---|
| `--json` | Prints the report as JSON. |
| `--fail-on-issues` | Exits with 1 if there are issues, for use in scripts. |
| `--require COLUMN` | Reports an issue if the header has no such column. Can be repeated. |
| `--delimiter ";"` | Reads files that separate cells with something other than a comma. Use `tab` for tabs. |
| `--encoding cp1252` | Reads files that aren't UTF-8. |

Without `--fail-on-issues`, the exit code is 0 whenever the file could be checked. It's 2 if the file can't be read, for example because a quote is never closed or two columns share a name.

A file separated by semicolons looks like one wide column to a comma parser, so empty cells in it would be missed. If the only column name contains a semicolon, tab or `|`, the script stops with 2 and asks for `--delimiter`.

If you'd like a `csvcheck` command, run `pip install .` in a virtual environment.

## Issues and guesses

An empty cell is a fact about the file. A column's type is a guess, so I keep the two apart. The second example has both:

```
$ python3 csvcheck.py examples/customers.csv --require phone
Rows: 7 | Valid: 6 | Duplicates: 0

column       type    range
id           number  1 to 7
name         text    -
email        text    -
signup_date  date    -
orders       number  1 to 5

Issues
  required column phone isn't there
  email: 1 missing (line 5)
  line 6: expected 5 fields, got 4

Worth a look
  name: 1 with spaces around the value (line 3)
  signup_date: 1 not a date (line 4)
  orders: 1 not a number (line 3)

Quality issues found
```

A column is called a number or date column when at least 80% of its filled cells are one. The cells that don't fit go under "Worth a look", which never affects the exit code. The 80% is my choice and small files can land on the wrong side of it. Dates have to be real days written like `2026-01-31`. ZIP codes and other numeric IDs will be called numbers.

## Finding repeated rows without keeping them

To know whether a row has appeared before, the script has to remember every row so far. The simple way is a set of whole rows, and memory then grows with the size of the file. I store a 16-byte BLAKE2 hash of each row instead.

Peak memory and CPU time for both, measured on generated files:

| File | Whole rows | Hashes |
|---|---|---|
| 1,000,000 rows, 6 columns, 62 MB | 500 MB, 7 s | 150 MB, 8 s |
| 200,000 rows, 20 columns, 84 MB | 330 MB, 3.7 s | 50 MB, 4.1 s |

Hashing costs some time, and memory still grows with the number of rows. Two different rows could in theory get the same hash and be counted as a duplicate. With 128 bits and a million rows, the odds of that are below 1 in 10^26. Python's built-in `hash()` would use less memory, but it has at most 64 bits.

`test_memory_does_not_grow_with_row_length` checks a 20 MB file and fails if the script uses more than 4 MB for it.

## Limits

- Rows count as duplicates only if every cell matches exactly, so `2` and `2.0` differ.
- `N/A` and similar markers count as text. They aren't reported as missing.
- A blank line counts as a row with 0 fields.
- Numbers are handled as floats, so integers above about 9 quadrillion can lose their last digits.
- A cell can hold up to 131,072 characters, the limit in Python's `csv` module.
- The JSON report lists every row with the wrong number of fields, so it can get long. Other findings list their first five lines.

## Tests

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
```

The tests also run on GitHub Actions with Python 3.11, 3.13 and 3.14. They cover odd quoting, encodings, exit codes, the exact output of the customers example, and what happens when `head` closes the pipe early.

[MIT](LICENSE)
