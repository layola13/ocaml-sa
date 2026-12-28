#!/usr/bin/env python3
"""Audit: every test on disk is in the gate, or manual on purpose.

test/comdat_guard.py landed 2026-12-26 with the COMDAT guard fix
and was never wired into test/run_tests.sh: five cases, 0.17s,
and a guard regression could land green because nothing ran it.
Found 2026-12-28 by listing test/*.py against the gate script.

Some tests are manual on purpose and say so in their own text:
dce_scale.py is a readings script, cyclic_probes do not belong
in the gate yet, unix_probes are backend probes run by hand.
Those stay out -- but the decision is pinned here, with the
marker sentence checked in the file, so "manual" cannot quietly
become the default for a test nobody wired.

Pinned, 2026-12-28:
- every test/*.py is named in test/run_tests.sh, or listed in
  MANUAL_PY with its marker still present in the file;
- every test/ subdirectory is named in the gate, referenced by
  a gate test (its cases live there), or listed in MANUAL_DIR
  with its marker still present;
- every test the gate names exists on disk;
- no stale MANUAL entry: listed paths exist and are not also
  in the gate (a wired test leaves the manual list).

Run: python3 scripts/gate_coverage_audit.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []

# path -> (marker file, marker text, why manual)
MANUAL_PY = {
    "dce_scale.py": ("test/dce_scale.py", "not a gate",
                     "scale readings, run when the DCE analysis changes"),
}
MANUAL_DIR = {
    "cyclic_probes": ("test/cyclic_probes/README.md",
                      "do not belong in the gate",
                      "unrun probes; stock behaviour first, corpus after"),
    "unix_probes": ("test/unix_probes/run.sh",
                    "Build and run the Unix backend probes",
                    "backend probes run by hand as nobody"),
}


def check(name, ok, detail=""):
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


def main():
    gate = read("test/run_tests.sh")
    test_pys = sorted(os.path.basename(p) for p in
                      glob.glob(os.path.join(ROOT, "test", "*.py")))
    gate_pys = [n for n in test_pys if n in gate]
    check("gate names tests", bool(gate_pys), "none found")

    for name in test_pys:
        if name in gate:
            check("test/%s in gate" % name, name not in MANUAL_PY,
                  "wired but still listed manual")
        elif name in MANUAL_PY:
            marker_file, marker, _why = MANUAL_PY[name]
            check("test/%s manual, marker present" % name,
                  marker in read(marker_file),
                  "%r not in %s" % (marker, marker_file))
        else:
            check("test/%s in gate or manual" % name, False,
                  "on disk, not in run_tests.sh, not listed manual")
    for name in MANUAL_PY:
        check("manual test/%s exists" % name, name in test_pys)
    for name in sorted(set(re.findall(r"test/([A-Za-z0-9_]+\.py)", gate))):
        check("gate-named test/%s exists" % name, name in test_pys)

    # Corpus for case-directory references: the gate, the gate
    # tests, and the run.py of gate-named case directories.
    corpus = [gate] + [read("test/" + n) for n in gate_pys]
    for run_py in sorted(glob.glob(os.path.join(ROOT, "test", "*",
                                                "run.py"))):
        rel = os.path.relpath(run_py, ROOT)
        if rel in gate:
            corpus.append(read(rel))
    corpus = "\n".join(corpus)

    dirs = sorted(d for d in os.listdir(os.path.join(ROOT, "test"))
                  if os.path.isdir(os.path.join(ROOT, "test", d))
                  and d not in ("_work", "__pycache__"))
    for d in dirs:
        referenced = bool(
            re.search(r"test/" + re.escape(d) + r"(?![A-Za-z0-9_])",
                      corpus)
            or re.search(r'"test",\s*"' + re.escape(d) + r'"', corpus))
        if referenced:
            check("test/%s/ reached by gate" % d, d not in MANUAL_DIR,
                  "reached but still listed manual")
        elif d in MANUAL_DIR:
            marker_file, marker, _why = MANUAL_DIR[d]
            check("test/%s/ manual, marker present" % d,
                  marker in read(marker_file),
                  "%r not in %s" % (marker, marker_file))
        else:
            check("test/%s/ reached by gate or manual" % d, False,
                  "on disk, nothing in the gate reaches it")
    for d in MANUAL_DIR:
        check("manual test/%s/ exists" % d, d in dirs)

    print("gate_coverage_audit: %s" %
          ("all PASS" if not FAILS else "%d FAIL" % len(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
