"""Fail a CI run if any test was skipped (or none ran).

Usage: python scripts/ci_no_skips.py junit.xml

A skipped test usually means "the database was not there", which silently turns the
important tests into no-ops. In CI nothing may be skipped.
"""
import sys
import xml.etree.ElementTree as ET


def check(path: str) -> int:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    total = sum(int(s.get("tests", 0)) for s in suites)
    skipped = sum(int(s.get("skipped", 0)) for s in suites)
    if total == 0:
        print("ci: no tests ran", file=sys.stderr)
        return 1
    if skipped:
        names = [f"{c.get('classname')}::{c.get('name')}" for c in root.iter("testcase")
                 if c.find("skipped") is not None]
        print(f"ci: {skipped} test(s) were skipped, nothing may be skipped in CI:", file=sys.stderr)
        for name in names[:20]:
            print(f"  - {name}", file=sys.stderr)
        return 1
    print(f"ci: {total} tests ran, none skipped")
    return 0


if __name__ == "__main__":
    sys.exit(check(sys.argv[1]) if len(sys.argv) == 2 else 2)
