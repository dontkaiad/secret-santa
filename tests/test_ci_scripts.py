import subprocess
import sys
from pathlib import Path

import pytest

from scripts.ci_no_skips import check

ROOT = Path(__file__).resolve().parent.parent


def junit(tmp_path, tests, skipped=0, names=()):
    cases = "".join(f'<testcase classname="t.mod" name="{n}"><skipped message="x"/></testcase>' for n in names)
    path = tmp_path / "junit.xml"
    path.write_text(f'<?xml version="1.0"?><testsuites><testsuite name="pytest" tests="{tests}" '
                    f'skipped="{skipped}" errors="0" failures="0">{cases}</testsuite></testsuites>')
    return str(path)


def test_passes_when_tests_ran_and_none_were_skipped(tmp_path, capsys):
    assert check(junit(tmp_path, 120)) == 0
    assert "120 tests ran, none skipped" in capsys.readouterr().out


def test_fails_and_names_the_skipped_tests(tmp_path, capsys):
    assert check(junit(tmp_path, 120, 2, ["test_a", "test_b"])) == 1
    err = capsys.readouterr().err
    assert "2 test(s) were skipped" in err and "t.mod::test_a" in err and "t.mod::test_b" in err


def test_fails_when_nothing_ran(tmp_path):
    assert check(junit(tmp_path, 0)) == 1


def test_works_on_a_bare_testsuite_root(tmp_path):
    p = tmp_path / "j.xml"
    p.write_text('<testsuite tests="3" skipped="0" errors="0" failures="0"/>')
    assert check(str(p)) == 0


def test_cli_needs_exactly_one_argument():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ci_no_skips.py")], capture_output=True)
    assert r.returncode == 2


def test_the_skip_guard_would_really_catch_a_skipped_db_test(tmp_path):
    """End to end: a test that skips (no database) makes the guard fail."""
    t = tmp_path / "test_x.py"
    t.write_text("import pytest\n\n@pytest.mark.skip(reason='no db')\ndef test_db(): pass\n\ndef test_ok(): pass\n")
    xml = tmp_path / "junit.xml"
    subprocess.run([sys.executable, "-m", "pytest", "-q", str(t), f"--junitxml={xml}", "-p", "no:cacheprovider",
                    "--rootdir", str(tmp_path)], capture_output=True, cwd=tmp_path)
    assert check(str(xml)) == 1
