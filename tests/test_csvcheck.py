import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from csvcheck import classify, format_text, infer_type, inspect_csv, main


def make(tmp_path, text):
    file = tmp_path / "data.csv"
    file.write_text(text, encoding="utf-8")
    return file


def test_missing_duplicate_and_numeric(tmp_path):
    report = inspect_csv(make(tmp_path, "name,value\na,2\nb,\na,2\nc,-4\n"))
    assert report["rows"] == 4
    assert report["duplicate_rows"] == 1
    value = report["columns"]["value"]
    assert (value["missing"], value["numeric_count"], value["min"], value["max"]) == (
        1,
        3,
        -4.0,
        2.0,
    )


def test_malformed_rows_do_not_pollute_stats(tmp_path):
    report = inspect_csv(make(tmp_path, "a,b\n1\n2,3,4\n5,6\n"))
    assert report["valid_rows"] == 1
    assert len(report["malformed_rows"]) == 2
    assert report["columns"]["a"]["min"] == 5


@pytest.mark.parametrize("text", ["", "a,a\n", "a, \n"])
def test_invalid_header(tmp_path, text):
    with pytest.raises(ValueError):
        inspect_csv(make(tmp_path, text))


def test_bom_quotes_and_nonfinite(tmp_path):
    report = inspect_csv(make(tmp_path, '\ufeffname,value\n"a,b",NaN\nc,inf\nd,3\n'))
    assert report["columns"]["value"]["numeric_count"] == 1
    assert not report["has_issues"]
    json.dumps(report, allow_nan=False)


def test_header_only(tmp_path):
    assert inspect_csv(make(tmp_path, "a,b\n"))["rows"] == 0


def test_cli_exit_codes(tmp_path):
    script = Path(__file__).resolve().parents[1] / "csvcheck.py"
    file = make(tmp_path, "a,b\nx,\n")
    result = subprocess.run(
        [sys.executable, str(script), str(file), "--json", "--fail-on-issues"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert json.loads(result.stdout)["has_issues"]
    result = subprocess.run(
        [sys.executable, str(script), str(tmp_path / "missing.csv")], capture_output=True
    )
    assert result.returncode == 2


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        ("42", "integer"),
        ("-7", "integer"),
        ("007", "integer"),
        ("3.14", "float"),
        (".5", "float"),
        ("1e6", "float"),
        ("-2.5E-3", "float"),
        ("true", "boolean"),
        ("FALSE", "boolean"),
        ("2026-02-28", "date"),
        ("2026-02-30", "text"),
        ("20260228", "integer"),
        ("NaN", "text"),
        ("inf", "text"),
        ("1_000", "text"),
        ("yes", "text"),
        ("$5", "text"),
    ],
)
def test_classify(value, kind):
    assert classify(value) == kind


def test_infer_type_needs_a_majority():
    counts = dict.fromkeys(["integer", "float", "boolean", "date", "text"], 0)
    assert infer_type({**counts, "integer": 3, "text": 1}) == "integer"
    assert infer_type({**counts, "integer": 2, "float": 1}) == "float"
    assert infer_type({**counts, "integer": 1, "text": 1}) == "text"
    assert infer_type({**counts, "date": 2, "text": 1}) == "date"
    assert infer_type(counts) == "text"


def test_type_mismatches_are_reported_with_lines(tmp_path):
    report = inspect_csv(make(tmp_path, "n\n1\n2\nN/A\n4\nunknown\n"))
    column = report["columns"]["n"]
    assert column["type"] == "integer"
    assert column["type_mismatches"] == 2
    assert column["mismatch_examples"] == [
        {"line": 4, "value": "N/A"},
        {"line": 6, "value": "unknown"},
    ]
    assert report["has_issues"]


def test_integers_in_a_float_column_are_fine(tmp_path):
    column = inspect_csv(make(tmp_path, "price\n1\n2.50\n3\n"))["columns"]["price"]
    assert (column["type"], column["type_mismatches"]) == ("float", 0)


def test_text_column_never_mismatches(tmp_path):
    report = inspect_csv(make(tmp_path, "note\nhello\n12\nworld\n"))
    assert report["columns"]["note"]["type"] == "text"
    assert not report["has_issues"]


def test_date_and_boolean_columns(tmp_path):
    report = inspect_csv(
        make(tmp_path, "day,ok\n2026-01-01,true\n2026-01-02,false\n2026-02-31,maybe\n")
    )
    assert report["columns"]["day"]["type"] == "date"
    assert report["columns"]["day"]["mismatch_examples"] == [{"line": 4, "value": "2026-02-31"}]
    assert report["columns"]["ok"]["type_mismatches"] == 1


def test_mismatch_examples_are_capped(tmp_path):
    rows = "".join(f"{i}\n" for i in range(20)) + "".join(f"x{i}\n" for i in range(8))
    column = inspect_csv(make(tmp_path, "n\n" + rows))["columns"]["n"]
    assert column["type_mismatches"] == 8
    assert len(column["mismatch_examples"]) == 5


def test_whitespace_cells(tmp_path):
    report = inspect_csv(make(tmp_path, "name,city\n Ann,Newark\nBo ,Camden\nCy,Trenton\n"))
    name = report["columns"]["name"]
    assert name["whitespace"] == 2
    assert name["whitespace_examples"] == [
        {"line": 2, "value": " Ann"},
        {"line": 3, "value": "Bo "},
    ]
    assert report["columns"]["city"]["whitespace"] == 0
    assert report["issue_count"] == 2


def test_whitespace_does_not_hide_the_type(tmp_path):
    column = inspect_csv(make(tmp_path, "n\n 1\n2\n3 \n"))["columns"]["n"]
    assert (column["type"], column["whitespace"], column["type_mismatches"]) == ("integer", 2, 0)
    assert (column["min"], column["max"]) == (1.0, 3.0)


def test_blank_cells_count_as_missing_not_whitespace(tmp_path):
    column = inspect_csv(make(tmp_path, "a,b\n   ,1\n"))["columns"]["a"]
    assert (column["missing"], column["whitespace"]) == (1, 0)


def test_required_columns(tmp_path):
    file = make(tmp_path, "id,name\n1,a\n")
    assert inspect_csv(file, ["id", "name"])["missing_columns"] == []
    report = inspect_csv(file, ["id", "email", "email"])
    assert report["missing_columns"] == ["email"]
    assert report["issue_count"] == 1


def test_require_flag_accepts_commas_and_repeats(tmp_path, capsys):
    file = make(tmp_path, "id,name\n1,a\n")
    assert (
        main([str(file), "--require", "id, email", "--require", "phone", "--format", "json"]) == 0
    )
    assert json.loads(capsys.readouterr().out)["missing_columns"] == ["email", "phone"]
    assert main([str(file), "--require", "id,name", "--fail-on-issues"]) == 0
    assert main([str(file), "--require", "zip", "--fail-on-issues"]) == 1


def test_text_format_lists_each_issue(tmp_path, capsys):
    file = make(tmp_path, "id,qty\n1, 2\n2,lots\n3,4\n3,4\n")
    assert main([str(file), "--require", "sku"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"qty +integer +0 +1 +1 +2\.\.4", out)
    assert "- Missing required column: sku" in out
    assert "- 1 row repeats an earlier row exactly" in out
    assert "- qty: 1 cell not integer (line 3 'lots')" in out
    assert "- qty: 1 cell with leading or trailing spaces (line 2)" in out
    assert out.rstrip().endswith("4 issues found")


def test_text_format_clean_file(capsys):
    assert main([str(EXAMPLES / "clean.csv"), "--fail-on-issues"]) == 0
    out = capsys.readouterr().out
    assert "price    float    0        0           0           1.25..4.5" in out
    assert out.rstrip().endswith("No quality issues found")


def test_json_flag_and_format_json_match(tmp_path, capsys):
    file = EXAMPLES / "sales.csv"
    main([str(file), "--json"])
    first = capsys.readouterr().out
    main([str(file), "--format", "json"])
    assert capsys.readouterr().out == first
    assert json.loads(first)["duplicate_rows"] == 1


def test_customers_example(capsys):
    report = inspect_csv(EXAMPLES / "customers.csv", ["id", "email", "phone"])
    assert report["missing_columns"] == ["phone"]
    assert report["columns"]["signup_date"]["type_mismatches"] == 2
    assert report["columns"]["active"]["mismatch_examples"] == [{"line": 5, "value": "yes"}]
    assert report["issue_count"] == 9


def test_parse_error_exits_2(tmp_path, capsys):
    file = make(tmp_path, 'a,b\n"unclosed,1\n')
    assert main([str(file)]) == 2
    assert capsys.readouterr().err.startswith("Error:")


def test_non_utf8_exits_2(tmp_path):
    file = tmp_path / "latin1.csv"
    file.write_bytes("name\ncaf\xe9\n".encode("latin-1"))
    assert main([str(file)]) == 2


def test_bad_format_is_a_usage_error(tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        main([str(make(tmp_path, "a\n1\n")), "--format", "xml"])
    assert exit_info.value.code == 2


def test_format_text_handles_header_only(tmp_path):
    text = format_text(inspect_csv(make(tmp_path, "a,b\n")), "empty.csv")
    assert text.startswith("empty.csv\n  0 rows (0 valid), 0 duplicates, 0 malformed")
    assert text.endswith("No quality issues found")
