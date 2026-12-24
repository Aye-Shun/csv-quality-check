"""Check a CSV file for missing cells, repeated rows and other common problems."""
import argparse
import csv
from datetime import date
from hashlib import blake2b
import json
import math
import os
from pathlib import Path
import re
import sys

SHOWN = 5  # line numbers kept for each finding
TYPE_PERCENT = 80  # share of a column's filled cells that must agree before it gets a type

# float() alone would also accept 1_000, nan, infinity and digits from other scripts.
NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?", re.ASCII)
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)


def parse_number(text):
    if NUMBER.fullmatch(text) and math.isfinite(number := float(text)):
        return number
    return None


def is_date(text):
    if not ISO_DATE.fullmatch(text):
        return False
    try:
        date.fromisoformat(text)
    except ValueError:  # the right shape, but no such day
        return False
    return True


class Tally:
    """A count, plus the first few line numbers so the cells can be found."""

    def __init__(self):
        self.count = 0
        self.lines = []

    def add(self, line):
        self.count += 1
        if len(self.lines) < SHOWN:
            self.lines.append(line)


class Column:
    def __init__(self):
        self.missing = Tally()
        self.padded = Tally()
        self.kinds = {"number": Tally(), "date": Tally(), "text": Tally()}
        self.min = self.max = None

    def add(self, line, raw):
        value = raw.strip()
        if not value:
            self.missing.add(line)
            return
        if value != raw:
            self.padded.add(line)
        number = parse_number(value)
        if number is not None:
            self.kinds["number"].add(line)
            self.min = number if self.min is None else min(self.min, number)
            self.max = number if self.max is None else max(self.max, number)
        else:
            self.kinds["date" if is_date(value) else "text"].add(line)

    def type(self):
        filled = sum(tally.count for tally in self.kinds.values())
        if not filled:
            return "empty"
        for kind in ("number", "date"):
            if self.kinds[kind].count * 100 >= filled * TYPE_PERCENT:
                return kind
        return "text"

    def report(self):
        kind = self.type()
        # Anything can be text, so only number and date columns have cells of the wrong type.
        wrong = [] if kind in ("text", "empty") else [t for k, t in self.kinds.items() if k != kind]
        return {
            "missing": self.missing.count,
            "numeric_count": self.kinds["number"].count,
            "min": self.min,
            "max": self.max,
            "type": kind,
            "wrong_type": sum(tally.count for tally in wrong),
            "padded": self.padded.count,
            "missing_lines": self.missing.lines,
            "wrong_type_lines": sorted(line for tally in wrong for line in tally.lines)[:SHOWN],
            "padded_lines": self.padded.lines,
        }


def read_rows(reader):
    """Yield each row with the line it starts on. A quoted cell can run over several lines."""
    while True:
        line = reader.line_num + 1
        try:
            row = next(reader)
        except StopIteration:
            return
        except csv.Error as error:
            raise ValueError(f"row starting on line {line}: {error}") from None
        yield line, row


def read_header(rows, delimiter):
    _, header = next(rows, (1, []))
    header = [name.strip() for name in header]
    if not header or not all(header):
        raise ValueError("CSV must have a non-empty header for every column")
    if len(set(header)) != len(header):
        raise ValueError("CSV column names must be unique")
    if delimiter is None and len(header) == 1:
        for other in ";\t|":
            if other in header[0]:
                raise ValueError(f"the header is one column containing {other!r}. "
                                 "Use --delimiter to say what separates the cells")
    return header


def inspect_csv(path, required=(), delimiter=None, encoding="utf-8-sig"):
    """Read the file once and return a report that can be printed as JSON."""
    with Path(path).open(encoding=encoding, newline="") as handle:
        rows = read_rows(csv.reader(handle, strict=True, delimiter=delimiter or ","))
        header = read_header(rows, delimiter)
        columns = [Column() for _ in header]
        count = 0
        malformed = []
        seen = set()
        duplicates = Tally()
        for line, row in rows:
            count += 1
            if len(row) != len(header):
                malformed.append({"line": line, "expected": len(header), "actual": len(row)})
                continue
            # A 16-byte digest stands in for the row, so memory doesn't grow with row length.
            digest = blake2b(repr(row).encode(), digest_size=16).digest()
            if digest in seen:
                duplicates.add(line)
            seen.add(digest)
            for column, cell in zip(columns, row):
                column.add(line, cell)

    missing_columns = [name for name in dict.fromkeys(required) if name not in header]
    has_missing_cells = any(column.missing.count for column in columns)
    return {
        "rows": count,
        "valid_rows": count - len(malformed),
        "duplicate_rows": duplicates.count,
        "malformed_rows": malformed,
        "columns": {name: column.report() for name, column in zip(header, columns)},
        "has_issues": bool(duplicates.count or malformed or missing_columns or has_missing_cells),
        "duplicate_lines": duplicates.lines,
        "missing_columns": missing_columns,
    }


def where(count, lines):
    """Turn (7, [2, 3, 5, 8, 9]) into "lines 2, 3, 5, 8, 9 and 2 more"."""
    text = f"line{'s' if count > 1 else ''} " + ", ".join(map(str, lines))
    return text + (f" and {count - len(lines)} more" if count > len(lines) else "")


def plain(number):
    return str(number).removesuffix(".0")


def format_text(report):
    names = {name: " ".join(name.split()) for name in report["columns"]}  # keep a name on one line
    table = [("column", "type", "range")]
    issues = [f"required column {name} isn't there" for name in report["missing_columns"]]
    warnings = []
    for name, column in report["columns"].items():
        number = column["type"] == "number"
        span = f"{plain(column['min'])} to {plain(column['max'])}" if number else "-"
        table.append((names[name], column["type"], span))
        if column["missing"]:
            issues.append(f"{names[name]}: {column['missing']} missing "
                          f"({where(column['missing'], column['missing_lines'])})")
        if column["wrong_type"]:
            warnings.append(f"{names[name]}: {column['wrong_type']} not a {column['type']} "
                            f"({where(column['wrong_type'], column['wrong_type_lines'])})")
        if column["padded"]:
            warnings.append(f"{names[name]}: {column['padded']} with spaces around the value "
                            f"({where(column['padded'], column['padded_lines'])})")
    if report["duplicate_rows"]:
        issues.append(f"duplicate rows: {report['duplicate_rows']} "
                      f"({where(report['duplicate_rows'], report['duplicate_lines'])})")
    malformed = report["malformed_rows"]
    issues += [f"line {row['line']}: expected {row['expected']} fields, got {row['actual']}"
               for row in malformed[:SHOWN]]
    if len(malformed) > SHOWN:
        issues.append(f"{len(malformed) - SHOWN} more rows with the wrong number of fields")

    widths = [max(len(row[i]) for row in table) for i in range(2)]
    out = [f"Rows: {report['rows']} | Valid: {report['valid_rows']} | "
           f"Duplicates: {report['duplicate_rows']}", ""]
    out += [f"{name:{widths[0]}}  {kind:{widths[1]}}  {span}" for name, kind, span in table]
    for title, lines in (("Issues", issues), ("Worth a look", warnings)):
        if lines:
            out += ["", title] + [f"  {line}" for line in lines]
    out += ["", "Quality issues found" if report["has_issues"] else "No quality issues found"]
    return "\n".join(out)


def delimiter_argument(text):
    text = {"tab": "\t", r"\t": "\t"}.get(text, text)
    if len(text) != 1 or text in '"\r\n':
        raise argparse.ArgumentTypeError("must be one character, or the word tab")
    return text


def encoding_argument(name):
    try:
        "".encode(name)
    except LookupError:
        raise argparse.ArgumentTypeError(f"Python has no text encoding called {name!r}") from None
    return name


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="csvcheck", description=__doc__,
        epilog="Exits with 0 when the file was checked, 1 when --fail-on-issues is given and "
               "there are issues, and 2 when the file can't be read.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--json", action="store_true", help="print a machine-readable report")
    parser.add_argument("--fail-on-issues", action="store_true", help="exit with 1 if there are issues")
    parser.add_argument("--require", action="append", default=[], metavar="COLUMN",
                        help="a column that has to be in the header (can be repeated)")
    parser.add_argument("--delimiter", type=delimiter_argument, metavar="CHAR",
                        help="what separates the cells: one character or tab (default: comma)")
    parser.add_argument("--encoding", type=encoding_argument, default="utf-8-sig",
                        help="the file's text encoding (default: UTF-8, with or without a BOM)")
    args = parser.parse_args(argv)
    try:
        report = inspect_csv(args.file, args.require, args.delimiter, args.encoding)
    except UnicodeError:
        print(f"Error: {args.file} isn't valid {args.encoding}. Use --encoding to say how it was "
              "saved, for example --encoding cp1252", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    # A column name may not exist in the terminal's encoding. Escape it instead of crashing.
    sys.stdout.reconfigure(errors="backslashreplace")
    try:
        text = json.dumps(report, indent=2, allow_nan=False) if args.json else format_text(report)
        print(text, flush=True)
    except BrokenPipeError:
        # Something like `head` stopped reading. Python flushes again on exit, so give it
        # somewhere to write.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return int(args.fail_on_issues and report["has_issues"])


if __name__ == "__main__":
    raise SystemExit(main())
