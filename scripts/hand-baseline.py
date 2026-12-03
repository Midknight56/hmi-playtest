# SPDX-License-Identifier: Apache-2.0
"""Count what a person types by hand to write the 8 replay tests. Method: evidence/baseline/METHOD.md"""
from pathlib import Path
import re
import sys

folder = Path(sys.argv[1] if len(sys.argv) > 1 else "evidence/packages/8-G/generated")
files = sorted(folder.glob("test_*.py"))
if len(files) != 8:
    raise SystemExit(f"FAIL expected 8 tests, found {len(files)}")
lines = inputs = points = 0
for path in files:
    text = path.read_text(encoding="utf-8")
    actions = re.findall(r"Action\(InputKind\.\w+, (\d+), (\d+),", text)
    n_lines = len(text.splitlines())
    n_points = len(set(actions))
    lines, inputs, points = lines + n_lines, inputs + len(actions), points + n_points
    print(f"{path.name}: {n_lines} lines, {len(actions)} inputs, {n_points} screen points")
print(f"By hand: {lines} lines, {inputs} inputs and {points} screen points ({2 * points} numbers) for 8 bugs.")
print("With the agent: 0 lines, 0 screen points, 1 command.")
