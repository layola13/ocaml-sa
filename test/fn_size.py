#!/usr/bin/env python3
"""Single-function size gate over every .sa the test run generated.

sci warns past 2000 lines in one function and refuses past 5000,
on purpose, and staying under it is the frontend's job: this
compiler splits initialization by unit and outlines expressions
and match cases past a line budget. The gate checks the result
rather than trusting the mechanism, because a shape the splitter
does not know should turn the suite red, not hand the backend a
function it must reject.
"""
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIMIT = 2000


def functions(path):
    cur, n, out = None, 0, []
    for line in open(path):
        if line.startswith(("@const", "@extern")):
            if cur:
                out.append((n, cur))
            cur = None
            continue
        m = re.match(r"^@([A-Za-z0-9_]+)\(", line)
        if m:
            if cur:
                out.append((n, cur))
            cur, n = m.group(1), 1
        elif cur and line.strip() and not line.strip().startswith("//"):
            n += 1
    if cur:
        out.append((n, cur))
    return out


def main():
    paths = sorted(glob.glob(os.path.join(HERE, "test", "_work", "**", "*.sa"),
                             recursive=True))
    worst = (0, "", "")
    over = []
    total = 0
    for path in paths:
        for n, name in functions(path):
            total += 1
            if n > worst[0]:
                worst = (n, name, os.path.relpath(path, HERE))
            if n > LIMIT:
                over.append((n, name, os.path.relpath(path, HERE)))
    for n, name, path in sorted(over, reverse=True):
        print(f"  over: {name} has {n} lines in {path}")
    print(f"fn-size: {total} functions in {len(paths)} files, "
          f"largest {worst[1]} at {worst[0]} lines ({worst[2]}), "
          f"limit {LIMIT}")
    if not paths or not total:
        print("fn-size: FAIL no generated .sa functions found "
              "under test/_work; the gate checked nothing")
        return 1
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
