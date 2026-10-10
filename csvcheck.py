"""Inspect a CSV using only the Python standard library."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys


def inspect_csv(path: str | Path) -> dict:
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        header = next(reader, None)
        if not header or any(not name.strip() for name in header):
            raise ValueError("CSV must have a non-empty header for every column")
        header = [name.strip() for name in header]
        if len(set(header)) != len(header):
            raise ValueError("CSV column names must be unique")
        columns = {name: {'missing': 0, 'numeric_count': 0, 'min': None, 'max': None}
                   for name in header}
        seen = set()
        duplicates = 0
        rows = 0
        malformed = []
        for row in reader:
            rows += 1
            if len(row) != len(header):
                malformed.append({'line': reader.line_num, 'expected': len(header), 'actual': len(row)})
                continue
            key = tuple(row)
            duplicates += key in seen
            seen.add(key)
            for name, raw in zip(header, row):
                stat = columns[name]
                value = raw.strip()
                if not value:
                    stat['missing'] += 1
                    continue
                try:
                    number = float(value)
                except ValueError:
                    continue
                if not math.isfinite(number):
                    continue
                stat['numeric_count'] += 1
                stat['min'] = number if stat['min'] is None else min(stat['min'], number)
                stat['max'] = number if stat['max'] is None else max(stat['max'], number)
        issues = bool(duplicates or malformed or any(s['missing'] for s in columns.values()))
        return {'rows': rows, 'valid_rows': rows - len(malformed),
                'duplicate_rows': duplicates, 'malformed_rows': malformed,
                'columns': columns, 'has_issues': issues}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--json', action='store_true', help='Print a machine-readable report')
    parser.add_argument('--fail-on-issues', action='store_true', help='Exit 1 for data-quality issues')
    args = parser.parse_args(argv)
    try:
        report = inspect_csv(args.file)
    except (OSError, UnicodeError, ValueError, csv.Error) as error:
        print(f'Error: {error}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print(f"Rows: {report['rows']} | Valid: {report['valid_rows']} | Duplicates: {report['duplicate_rows']}")
        for name, stat in report['columns'].items():
            print(f"{name}: missing={stat['missing']}, numeric={stat['numeric_count']}, range={stat['min']}..{stat['max']}")
        for row in report['malformed_rows']:
            print(f"Line {row['line']}: expected {row['expected']} fields, got {row['actual']}")
        print('Quality issues found' if report['has_issues'] else 'No quality issues found')
    return int(args.fail_on_issues and report['has_issues'])


if __name__ == '__main__':
    raise SystemExit(main())
