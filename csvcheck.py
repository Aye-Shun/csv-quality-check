"""Inspect a CSV for common data-quality problems using only the Python standard library."""

import argparse
import csv
from datetime import date
import json
import math
from pathlib import Path
import re
import sys

EXAMPLES = 5  # How many example cells to keep per problem and column.
INTEGER = re.compile(r"[+-]?\d+")
FLOAT = re.compile(r"[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?")
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
KINDS = ("integer", "float", "boolean", "date", "text")


def classify(value: str) -> str:
    """Return the kind of one non-empty, already-trimmed cell."""
    if INTEGER.fullmatch(value):
        return "integer"
    if FLOAT.fullmatch(value):
        return "float"
    if value.lower() in {"true", "false"}:
        return "boolean"
    if ISO_DATE.fullmatch(value):
        try:
            date.fromisoformat(value)
            return "date"
        except ValueError:
            pass
    return "text"


def infer_type(counts: dict[str, int]) -> str:
    """A column gets a type when more than half of its filled cells have it; otherwise text."""
    filled = sum(counts.values())
    numbers = counts["integer"] + counts["float"]
    if numbers * 2 > filled:
        return "float" if counts["float"] else "integer"
    for kind in ("boolean", "date"):
        if counts[kind] * 2 > filled:
            return kind
    return "text"


def matches(kind: str, column_type: str) -> bool:
    if column_type == "text":
        return True
    if column_type == "float":
        return kind in {"integer", "float"}
    return kind == column_type


def _read_header(reader) -> list[str]:
    header = next(reader, None)
    if not header or any(not name.strip() for name in header):
        raise ValueError("CSV must have a non-empty header for every column")
    header = [name.strip() for name in header]
    if len(set(header)) != len(header):
        raise ValueError("CSV column names must be unique")
    return header


def inspect_csv(path: str | Path, required: list[str] | tuple[str, ...] = ()) -> dict:
    """Read the file once and return a JSON-serializable report."""
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        header = _read_header(reader)
        columns = {
            name: {
                "type": "text",
                "missing": 0,
                "whitespace": 0,
                "type_mismatches": 0,
                "numeric_count": 0,
                "min": None,
                "max": None,
                "whitespace_examples": [],
                "mismatch_examples": [],
            }
            for name in header
        }
        kind_counts = {name: dict.fromkeys(KINDS, 0) for name in header}
        kind_examples = {name: {kind: [] for kind in KINDS} for name in header}
        seen = set()
        duplicates = 0
        rows = 0
        malformed = []
        for row in reader:
            rows += 1
            line = reader.line_num
            if len(row) != len(header):
                malformed.append({"line": line, "expected": len(header), "actual": len(row)})
                continue
            key = tuple(row)
            duplicates += key in seen
            seen.add(key)
            for name, raw in zip(header, row, strict=True):
                stat = columns[name]
                value = raw.strip()
                if not value:
                    stat["missing"] += 1
                    continue
                if value != raw:
                    stat["whitespace"] += 1
                    if len(stat["whitespace_examples"]) < EXAMPLES:
                        stat["whitespace_examples"].append({"line": line, "value": raw})
                kind = classify(value)
                kind_counts[name][kind] += 1
                if len(kind_examples[name][kind]) < EXAMPLES:
                    kind_examples[name][kind].append({"line": line, "value": value})
                if kind in {"integer", "float"}:
                    number = float(value)
                    if not math.isfinite(number):  # e.g. 1e999
                        continue
                    stat["numeric_count"] += 1
                    stat["min"] = number if stat["min"] is None else min(stat["min"], number)
                    stat["max"] = number if stat["max"] is None else max(stat["max"], number)

    for name, stat in columns.items():
        column_type = infer_type(kind_counts[name])
        stat["type"] = column_type
        wrong = [kind for kind in KINDS if not matches(kind, column_type)]
        stat["type_mismatches"] = sum(kind_counts[name][kind] for kind in wrong)
        examples = [cell for kind in wrong for cell in kind_examples[name][kind]]
        stat["mismatch_examples"] = sorted(examples, key=lambda cell: cell["line"])[:EXAMPLES]

    missing_columns = [name for name in dict.fromkeys(required) if name not in columns]
    issue_count = (
        duplicates
        + len(malformed)
        + len(missing_columns)
        + sum(s["missing"] + s["whitespace"] + s["type_mismatches"] for s in columns.values())
    )
    return {
        "rows": rows,
        "valid_rows": rows - len(malformed),
        "duplicate_rows": duplicates,
        "malformed_rows": malformed,
        "missing_columns": missing_columns,
        "columns": columns,
        "issue_count": issue_count,
        "has_issues": issue_count > 0,
    }


def _number(value: float | None) -> str:
    return "-" if value is None else f"{value:g}"


def _lines(examples: list[dict], total: int) -> str:
    shown = ", ".join(str(cell["line"]) for cell in examples)
    return f"{shown}, ..." if total > len(examples) else shown


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def format_text(report: dict, path: str | Path) -> str:
    """A human-readable summary: totals, a table per column, then each issue."""
    out = [
        str(path),
        f"  {_plural(report['rows'], 'row')} ({report['valid_rows']} valid), "
        f"{_plural(report['duplicate_rows'], 'duplicate')}, "
        f"{len(report['malformed_rows'])} malformed",
        "",
    ]
    headings = ["column", "type", "missing", "whitespace", "wrong type", "range"]
    table = [headings]
    for name, stat in report["columns"].items():
        numeric = stat["type"] in {"integer", "float"} and stat["numeric_count"]
        span = f"{_number(stat['min'])}..{_number(stat['max'])}" if numeric else "-"
        table.append(
            [name, stat["type"], stat["missing"], stat["whitespace"], stat["type_mismatches"], span]
        )
    widths = [max(len(str(row[i])) for row in table) for i in range(len(headings))]
    for row in table:
        cells = [str(cell).ljust(width) for cell, width in zip(row, widths, strict=True)]
        out.append(("  " + "  ".join(cells)).rstrip())

    issues = [f"Missing required column: {name}" for name in report["missing_columns"]]
    issues += [
        f"Line {row['line']}: expected {row['expected']} fields, got {row['actual']}"
        for row in report["malformed_rows"]
    ]
    if report["duplicate_rows"]:
        count = report["duplicate_rows"]
        verb = "row repeats" if count == 1 else "rows repeat"
        issues.append(f"{count} {verb} an earlier row exactly")
    for name, stat in report["columns"].items():
        if stat["missing"]:
            issues.append(f"{name}: {_plural(stat['missing'], 'empty cell')}")
        if stat["whitespace"]:
            lines = _lines(stat["whitespace_examples"], stat["whitespace"])
            issues.append(
                f"{name}: {_plural(stat['whitespace'], 'cell')} with leading or trailing spaces"
                f" (line {lines})"
            )
        if stat["type_mismatches"]:
            shown = ", ".join(
                f"line {cell['line']} {cell['value']!r}" for cell in stat["mismatch_examples"]
            )
            more = ", ..." if stat["type_mismatches"] > len(stat["mismatch_examples"]) else ""
            issues.append(
                f"{name}: {_plural(stat['type_mismatches'], 'cell')} not {stat['type']}"
                f" ({shown}{more})"
            )

    out.append("")
    if issues:
        out.append("Issues")
        out += [f"  - {issue}" for issue in issues]
        out.append("")
        out.append(f"{_plural(report['issue_count'], 'issue')} found")
    else:
        out.append("No quality issues found")
    return "\n".join(out)


def _names(text: str) -> list[str]:
    return [name.strip() for name in text.split(",") if name.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="csvcheck",
        description=__doc__,
        epilog="Exit codes: 0 done (or issues without --fail-on-issues), "
        "1 issues found with --fail-on-issues, 2 the file couldn't be read or parsed.",
    )
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--format", choices=["text", "json"], default="text", help="Output format (default: text)"
    )
    parser.add_argument(
        "--json", action="store_const", const="json", dest="format", help="Same as --format json"
    )
    parser.add_argument(
        "--require",
        action="append",
        type=_names,
        default=[],
        metavar="COLUMNS",
        help="Columns that must exist, comma-separated; can be repeated",
    )
    parser.add_argument(
        "--fail-on-issues", action="store_true", help="Exit 1 when any issue is found"
    )
    args = parser.parse_args(argv)
    required = [name for group in args.require for name in group]
    try:
        report = inspect_csv(args.file, required)
    except (OSError, UnicodeError, ValueError, csv.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print(format_text(report, args.file))
    return int(args.fail_on_issues and report["has_issues"])


if __name__ == "__main__":
    raise SystemExit(main())
