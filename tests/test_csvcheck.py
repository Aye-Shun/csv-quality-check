import json
import subprocess
import sys
from pathlib import Path
import pytest
from csvcheck import inspect_csv


def make(tmp_path, text):
    file = tmp_path / 'data.csv'
    file.write_text(text, encoding='utf-8')
    return file


def test_missing_duplicate_and_numeric(tmp_path):
    report = inspect_csv(make(tmp_path, 'name,value\na,2\nb,\na,2\nc,-4\n'))
    assert report['rows'] == 4
    assert report['duplicate_rows'] == 1
    assert report['columns']['value'] == {'missing': 1, 'numeric_count': 3, 'min': -4.0, 'max': 2.0}


def test_malformed_rows_do_not_pollute_stats(tmp_path):
    report = inspect_csv(make(tmp_path, 'a,b\n1\n2,3,4\n5,6\n'))
    assert report['valid_rows'] == 1
    assert len(report['malformed_rows']) == 2
    assert report['columns']['a']['min'] == 5


@pytest.mark.parametrize('text', ['', 'a,a\n', 'a, \n'])
def test_invalid_header(tmp_path, text):
    with pytest.raises(ValueError):
        inspect_csv(make(tmp_path, text))


def test_bom_quotes_and_nonfinite(tmp_path):
    report = inspect_csv(make(tmp_path, '\ufeffname,value\n"a,b",NaN\nc,inf\nd,3\n'))
    assert report['columns']['value']['numeric_count'] == 1
    assert not report['has_issues']
    json.dumps(report, allow_nan=False)


def test_header_only(tmp_path):
    assert inspect_csv(make(tmp_path, 'a,b\n'))['rows'] == 0


def test_cli_exit_codes(tmp_path):
    script = Path(__file__).resolve().parents[1] / 'csvcheck.py'
    file = make(tmp_path, 'a,b\nx,\n')
    result = subprocess.run([sys.executable, str(script), str(file), '--json', '--fail-on-issues'], capture_output=True, text=True)
    assert result.returncode == 1
    assert json.loads(result.stdout)['has_issues']
    result = subprocess.run([sys.executable, str(script), str(tmp_path / 'missing.csv')], capture_output=True)
    assert result.returncode == 2
