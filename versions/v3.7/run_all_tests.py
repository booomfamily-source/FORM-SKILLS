#!/usr/bin/env python3
"""Пуска всички набори от тестове на v3.7 и казва честно какво е минало и какво е пропуснато."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITES = [
    ("наследена регресия v3.5 (profile, section, project)", "regression_test.py"),
    ("наследено търсене на форма v3.6", "test_shape_search.py"),
    ("ново: brief_check", "test_brief_check.py"),
    ("ново: screen_check", "test_screen_check.py"),
]
failed = False
for title, name in SUITES:
    p = subprocess.run([sys.executable, str(HERE / name)], capture_output=True, text=True, cwd=str(HERE))
    out = (p.stdout + p.stderr).strip().splitlines()
    tail = [l for l in out if l.strip()][-4:]
    skipped = any("skipped" in l for l in tail)
    state = "НЕУСПЕХ" if p.returncode else ("МИНАВА, С ПРОПУСНАТИ" if skipped else "МИНАВА")
    failed |= bool(p.returncode)
    print("%-55s %s" % (title, state))
    for l in tail:
        print("    " + l)
sys.exit(1 if failed else 0)
