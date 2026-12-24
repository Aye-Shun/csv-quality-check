import json
from pathlib import Path
import subprocess
import sys
import tracemalloc

import pytest

from csvcheck import inspect_csv, is_date, main, parse_number

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def make(tmp_path):
    def make(content):
        file = tmp_path / "data.csv"
        file.write_bytes(content if isinstance(content, bytes) else content.encode())
        return file
    return make


def column(file, name="n", **options):
    return inspect_csv(file, **options)["columns"][name]


# The example files

def test_sales_example():
    """These keys and values are the version 1 report. New keys can be added beside them."""
    report = inspect_csv(ROOT / "examples/sales.csv")
    old_keys = ("missing", "numeric_count", "min", "max")
    assert {name: tuple(c[key] for key in old_keys) for name, c in report["columns"].items()} == {
        "product": (0, 0, None, None),
        "units": (1, 3, 2.0, 3.0),
        "price": (1, 3, 1.25, 4.5),
    }
    assert (report["rows"], report["valid_rows"], report["duplicate_rows"]) == (4, 4, 1)
    assert report["malformed_rows"] == []
    assert report["has_issues"] is True
    assert report["columns"]["units"]["missing_lines"] == [3]
    assert report["columns"]["price"]["missing_lines"] == [5]
    assert report["duplicate_lines"] == [4]


def test_customers_example(capsys):
    assert main([str(ROOT / "examples/customers.csv"), "--require", "phone"]) == 0
    assert capsys.readouterr().out == """\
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
"""


def test_clean_example(capsys):
    assert main([str(ROOT / "examples/clean.csv"), "--fail-on-issues"]) == 0
    assert capsys.readouterr().out.endswith("\n\nNo quality issues found\n")


# Reading the file

def test_quoted_commas_quotes_and_newlines(make):
    report = inspect_csv(make('name,note\n"Park, K","said ""hi"""\r\nLee,"two\nlines"\n'))
    assert (report["rows"], report["malformed_rows"], report["has_issues"]) == (2, [], False)


def test_line_numbers_point_to_where_the_row_starts(make):
    report = inspect_csv(make('a,b\n"x\ny\nz",\n"only\none"\n1,2\n1,2\n'))
    assert report["columns"]["b"]["missing_lines"] == [2]
    assert report["malformed_rows"] == [{"line": 5, "expected": 2, "actual": 1}]
    assert report["duplicate_lines"] == [8]


def test_malformed_rows_are_left_out_of_the_columns(make):
    report = inspect_csv(make("a,b\n1\n2,3,4\n\n5,6\n"))
    assert [(row["line"], row["actual"]) for row in report["malformed_rows"]] == [(2, 1), (3, 3), (4, 0)]
    assert report["valid_rows"] == 1
    assert (report["columns"]["a"]["min"], report["columns"]["a"]["missing"]) == (5, 0)


def test_header_only_and_no_final_newline(make):
    assert inspect_csv(make("a,b\n"))["rows"] == 0
    assert inspect_csv(make("a,b\n1,2"))["valid_rows"] == 1


@pytest.mark.parametrize("content", [
    "n,b\n1,é\n", "\ufeffn,b\n1,é\n", '\ufeff"n",b\n1,é\n', "n,b\r\n1,é\r\n", "n,b\r1,é\r",
])
def test_utf8_with_and_without_a_bom_and_any_line_ending(make, content):
    assert column(make(content))["max"] == 1


@pytest.mark.parametrize("encoding", ["cp1252", "utf-16"])
def test_other_encodings_have_to_be_named(make, capsys, encoding):
    file = make("name\ncafé\n".encode(encoding))
    assert main([str(file)]) == 2
    assert "--encoding" in capsys.readouterr().err
    assert main([str(file), "--encoding", encoding, "--fail-on-issues"]) == 0


@pytest.mark.parametrize(("character", "argument"), [(";", ";"), ("\t", "tab"), ("\t", r"\t"), ("|", "|")])
def test_other_delimiters_are_refused_until_named(make, capsys, character, argument):
    file = make(f"item{character}n\npen{character}\n")
    assert main([str(file)]) == 2
    assert "--delimiter" in capsys.readouterr().err
    assert main([str(file), "--delimiter", argument, "--fail-on-issues"]) == 1


def test_a_single_column_with_an_odd_name_can_still_be_checked(make):
    assert main([str(make("a;b\n1\n")), "--delimiter", ","]) == 0


@pytest.mark.parametrize(("content", "message"), [
    ("", "header"), ("\na,b\n", "header"), ("a, \n", "header"), ("a, a\n", "unique"),
    ('a,b\n1,2\n"never closed,1\n3,4\n', "line 3"),
    ('a,b\n"x"y,1\n', "line 2"),
    ("a\n" + "x" * 200_000, "field limit"),
])
def test_unusable_files_exit_2_with_a_reason(make, capsys, content, message):
    assert main([str(make(content))]) == 2
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("Error: ") and message in err


def test_missing_file_and_folder_exit_2(tmp_path):
    assert main([str(tmp_path / "nope.csv")]) == main([str(tmp_path)]) == 2


# Types

@pytest.mark.parametrize(("text", "number"), [
    ("42", 42), ("-7", -7), ("+1.5", 1.5), (".5", 0.5), ("2.", 2), ("1e3", 1000), ("007", 7),
    ("1_000", None), ("1,000", None), ("$5", None), ("NaN", None), ("inf", None), ("1e999", None),
    ("٣", None), ("0x10", None), ("1.2.3", None), ("-", None), (".", None),
])
def test_parse_number(text, number):
    assert parse_number(text) == number


@pytest.mark.parametrize(("text", "result"), [
    ("2026-02-28", True), ("2024-02-29", True), ("2026-02-29", False), ("2026-13-01", False),
    ("20260228", False), ("02/28/2026", False), ("2026-2-8", False), ("2026-02-28T10:00", False),
])
def test_is_date(text, result):
    assert is_date(text) is result


@pytest.mark.parametrize(("cells", "kind", "wrong"), [
    (["1", "2", "3", "4", "x"], "number", 1),  # 80% agree
    (["1", "2", "3", "x"], "text", 0),  # 75% agree
    (["2026-01-01"] * 4 + ["2026-02-30"], "date", 1),
    (["2026-01-01", "5"], "text", 0),
    (["1", " ", " ", " "], "number", 0),  # missing cells don't vote
    ([" ", " "], "empty", 0),
])
def test_column_type(make, cells, kind, wrong):
    result = column(make("n,other\n" + "".join(f"{cell},x\n" for cell in cells)))
    assert (result["type"], result["wrong_type"]) == (kind, wrong)


def test_guesses_are_shown_but_do_not_fail_the_check(make, capsys):
    file = make("n\n1\n2\n3\n4\n 5\nN/A\n")
    assert main([str(file), "--fail-on-issues"]) == 0
    out = capsys.readouterr().out
    assert "n: 1 not a number (line 7)" in out
    assert "n: 1 with spaces around the value (line 6)" in out


def test_long_numbers_are_printed_in_full(make, capsys):
    main([str(make("n\n1234567\n12345678.25\n"))])
    assert "1234567 to 12345678.25" in capsys.readouterr().out


# Duplicates and size

def test_duplicates_compare_cells_exactly(make):
    report = inspect_csv(make('a,b\n1,2\n1, 2\n1,2.0\n"1",2\n"x,y",z\nx,"y,z"\n'))
    assert report["duplicate_lines"] == [5]


def test_memory_does_not_grow_with_row_length(tmp_path):
    file = tmp_path / "wide.csv"
    with file.open("w") as handle:
        handle.write("id,text\n")
        handle.writelines(f"{n},{'x' * 2000}\n" for n in range(10_000))  # about 20 MB
    tracemalloc.start()
    try:
        assert inspect_csv(file)["duplicate_rows"] == 0
        assert tracemalloc.get_traced_memory()[1] < 4_000_000
    finally:
        tracemalloc.stop()


def test_long_lists_are_cut_short_in_text_but_counted(make, capsys):
    file = make("a,b\n" + ",1\n" * 9 + "1\n" * 8)
    main([str(file)])
    out = capsys.readouterr().out
    assert "a: 9 missing (lines 2, 3, 4, 5, 6 and 4 more)" in out
    assert "3 more rows with the wrong number of fields" in out
    assert len(inspect_csv(file)["malformed_rows"]) == 8


# The command

def test_exit_codes(make):
    file = str(make("id,name\n1,\n"))
    assert main([file]) == 0
    assert main([file, "--fail-on-issues"]) == 1


def test_required_columns(make, capsys):
    file = str(make('id,"Last, First"\n1,a\n'))
    assert main([file, "--fail-on-issues", "--require", "id", "--require", "Last, First"]) == 0
    capsys.readouterr()
    assert main([file, "--fail-on-issues", "--json", "--require", "email", "--require", "email"]) == 1
    assert json.loads(capsys.readouterr().out)["missing_columns"] == ["email"]


@pytest.mark.parametrize("options", [
    ["--delimiter", "ab"], ["--delimiter", '"'], ["--delimiter", ""], ["--encoding", "nope"],
    ["--encoding", "hex"],
])
def test_bad_options_exit_2(make, options):
    with pytest.raises(SystemExit) as stopped:
        main([str(make("a\n1\n")), *options])
    assert stopped.value.code == 2


def test_script_can_be_cut_off_by_head(make):
    """Close the pipe early, like `csvcheck.py FILE --json | head -1`."""
    file = make("a,b\n" + "1\n" * 5000)
    process = subprocess.Popen([sys.executable, str(ROOT / "csvcheck.py"), str(file), "--json"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert process.stdout.readline().strip() == b"{"
    process.stdout.close()
    error = process.stderr.read()
    process.stderr.close()
    assert (process.wait(), error) == (0, b"")


def test_script_survives_a_terminal_that_cannot_show_a_name(make):
    result = subprocess.run([sys.executable, str(ROOT / "csvcheck.py"), str(make("café\n1\n"))],
                            capture_output=True, text=True, env={"PYTHONIOENCODING": "ascii"})
    assert (result.returncode, result.stderr) == (0, "")
    assert r"caf\xe9" in result.stdout
