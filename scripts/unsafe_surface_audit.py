#!/usr/bin/env python3
"""Audit: the unsafe surface stays exactly where it is known.

The tracked tree's unsafe surface was unpinned (found
2026-12-28): of 730 tracked files, the type-unsafe cast spelling
appears 31 times in exactly ten files (the frontend entry, two
upstream stdlib files, seven test files), unchecked-access
spellings in the frontend's own two .ml files total 206 (the DCE
pass carries 203 of them, the entry 3), the raw field-mutation
spelling sits in exactly the frontend entry plus the sweep
probe, three further mutation spellings live only in that probe,
two more appear nowhere, and warning-suppression attributes
appear exactly six times, once in each of six test files.  debug_surface pins debug residue and
debt_marker pins debt words, but the unsafe surface was
unpinned: one casual cast or unchecked access slipped into the
frontend to get past the type checker or a bounds check quietly
breaks the representation and GC invariants the whole emission
relies on, and surfaces only as a crash at a real run -- later
still behind the memory gate.

The spellings are assembled from fragments below so this audit's
own text carries none of them and the census can include the
audit itself without a self-exemption.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 731, tracked .ml census at least 443
  (index paths, so an untracked scratch file cannot pad or trip
  the counts);
- the type-unsafe cast spelling is exactly the known 31 across
  ten files, per file;
- unchecked-access spellings in bin/*.ml are exactly the known
  203 plus 3, per file;
- the raw field-mutation spelling is exactly the known six
  across three files, the three probe-only mutation spellings are
  exactly two each in the sweep probe, and the two remaining
  mutation spellings appear in no tracked UTF-8 file;
- warning-suppression attributes are exactly the known six,
  one in each of six test files;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/unsafe_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
OBJ = "Ob" + "j"
CAST_PAT = re.compile(r"\b%s\.%s\b" % (OBJ, "ma" + "gic"))
CAST_EXPECTED = {
    "bin/main.ml": 2,
    "stdlib/ephemeron.ml": 1,
    "stdlib/printexc.ml": 5,
    "test/stdlib_sweep.py": 2,
    "test/unix/01_error_shapes.ml": 2,
    "test/unix/05_select.ml": 1,
    "test/unix/10_cloexec.ml": 3,
    "test/unix/27_descriptors.ml": 13,
    "test/unix/30_spawn_stdio_edges.ml": 1,
    "test/unix/32_socket_cloexec.ml": 1,
}
UNCHECKED_PAT = re.compile(r"\b\w+\.%s_\w+" % ("uns" + "afe"))
UNCHECKED_EXPECTED = {"bin/dce.ml": 203, "bin/main.ml": 3}
SET_FIELD_PAT = re.compile(r"\b%s\.%s\b" % (OBJ, "set" + "_field"))
SET_FIELD_EXPECTED = {"bin/main.ml": 2,
                      "scripts/ocaml_runtime_surface_audit.py": 1,
                      "test/stdlib_sweep.py": 3}
PROBE = "test/stdlib_sweep.py"
MUTATION_EXPECTED = {
    "set" + "_tag": {PROBE: 2},
    "set" + "_raw_field": {PROBE: 2},
    "trun" + "cate": {PROBE: 2},
    "set" + "_double_field": {},
    "update" + "_dummy": {},
}
WARNING_PAT = re.compile(r"\[@{1,3}%s\b" % ("warn" + "ing"))
WARNING_EXPECTED = {
    "test/corpus/101_sa_volume.ml": 1,
    "test/corpus/96_scanf_buffers.ml": 1,
    "test/io/53_scanf_stdin.ml": 1,
    "test/io/54_scanf_file.ml": 1,
    "test/scanf_matrix.py": 1,
    "test/stdlib_sweep.py": 1,
}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_bytes(rel):
    with open(os.path.join(ROOT, rel), "rb") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 731", len(tracked) >= 731,
      "%d tracked" % len(tracked))
ml_files = [p for p in tracked if p.endswith(".ml")]
check("tracked .ml census at least 443", len(ml_files) >= 443,
      "%d ml" % len(ml_files))

texts = {}
for path in tracked:
    try:
        texts[path] = read_bytes(path).decode("utf-8")
    except (UnicodeDecodeError, OSError):
        continue


def census(pat, paths=None):
    hits = {}
    for path in (paths if paths is not None else texts):
        if path not in texts:
            continue
        n = len(pat.findall(texts[path]))
        if n:
            hits[path] = n
    return hits


cast_hits = census(CAST_PAT)
check("type-unsafe cast is exactly the known 31 in ten files",
      cast_hits == CAST_EXPECTED, str(cast_hits))
bin_ml = [p for p in ml_files if p.startswith("bin/")]
unchecked_hits = census(UNCHECKED_PAT, bin_ml)
check("unchecked access in bin/*.ml is exactly the known 206",
      unchecked_hits == UNCHECKED_EXPECTED, str(unchecked_hits))
set_field_hits = census(SET_FIELD_PAT)
check("raw field mutation is exactly the known six in three files",
      set_field_hits == SET_FIELD_EXPECTED, str(set_field_hits))
mutation_hits = {}
for name in MUTATION_EXPECTED:
    pat = re.compile(r"\b%s\.%s\b" % (OBJ, re.escape(name)))
    mutation_hits[name] = census(pat)
check("other mutation spellings stay probe-only or absent",
      mutation_hits == MUTATION_EXPECTED, str(mutation_hits))
warning_hits = census(WARNING_PAT)
check("warning-suppression attributes are exactly the known six",
      warning_hits == WARNING_EXPECTED, str(warning_hits))

readme = read_bytes("README.md").decode("utf-8", "ignore")
ci = read_bytes(".github/workflows/ci.yml").decode("utf-8", "ignore")
check("README scripts index lists this audit",
      "scripts/unsafe_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/unsafe_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
