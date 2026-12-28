#!/usr/bin/env python3
"""Audit: absolute machine paths live only in the pinned places.

The tracked tree's absolute-path surface was unpinned (found
2026-12-28): of 722 tracked files, a home-directory path appears
37 times in exactly fourteen -- the push helper twice, the seven
test/cli binary fixture pairs once each, and the last-run ledger
23 times.  A temporary-directory path appears 60 times in exactly
thirteen files (README examples carry 38 of them), a system-config
path 11 times in exactly four, and an optional-software path twice
in exactly two.  The macOS home, root home, variable-data, and
local-install spellings appear nowhere.  url_surface_audit pins
scheme-bearing links and address_surface_audit pins bare network
addresses, but a bare absolute path carries neither: a real home
or workspace path landing in own source or docs would carry this
machine's layout into the repository and break on any other
machine, and nothing pinned it, so it would surface only at
review, or at a real build behind the memory gate, later still.

The path spellings are assembled from fragments below so this
audit's own text carries none of them and the census can include
the audit itself without a self-exemption.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 723 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- home-directory paths in exactly the known fourteen files, with
  exact per-file counts, 37 in total;
- temporary-directory paths in exactly the known thirteen files,
  with exact per-file counts, 60 in total;
- system-config paths in exactly the known four files, 11 total;
- optional-software paths in exactly the known two files, 2 total;
- macOS-home, root-home, variable-data, and local-install
  spellings appear nowhere;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/absolute_path_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
SLASH = "/"
HOME = SLASH + "home" + SLASH
TEMP = SLASH + "tmp" + SLASH
ETC = SLASH + "etc" + SLASH
OPT = SLASH + "opt" + SLASH
ABSENT = [
    SLASH + "Users" + SLASH,
    SLASH + "root" + SLASH,
    SLASH + "var" + SLASH,
    SLASH + "usr" + SLASH + "local" + SLASH,
    SLASH + "mnt" + SLASH,
]
HOME_FILES = {
    "scripts/push_inc.py": 2,
    "test/cli/csv_sum.cmi": 1,
    "test/cli/csv_sum.cmo": 1,
    "test/cli/log_filter.cmi": 1,
    "test/cli/log_filter.cmo": 1,
    "test/cli/replace.cmi": 1,
    "test/cli/replace.cmo": 1,
    "test/cli/top_words.cmi": 1,
    "test/cli/top_words.cmo": 1,
    "test/cli/tree.cmi": 1,
    "test/cli/tree.cmo": 1,
    "test/cli/wc.cmi": 1,
    "test/cli/wc.cmo": 1,
    "test/last-run.txt": 23,
}
TEMP_FILES = {
    "CHANGELOG.md": 1,
    "README.md": 38,
    "bin/main.ml": 1,
    "docs/SA-NOTES.md": 6,
    "examples/project/main.ml": 1,
    "examples/sys_info.ml": 2,
    "scripts/probe_output_surface_audit.py": 2,
    "test/prefix_scope.py": 1,
    "test/run_tests.sh": 1,
    "test/unix_probes/fs.out": 3,
    "test/unix_probes/run.sh": 1,
    "test/unix_probes/run_gaps.sh": 1,
    "test/unix_probes/spawn2.out": 2,
}
ETC_FILES = {
    "bin/main.ml": 1,
    "scripts/setup-toolchain.sh": 1,
    "stdlib/unix.ml": 8,
    "test/snapshot/prog.sa.expected": 1,
}
OPT_FILES = {
    "scripts/github_release.py": 1,
    "test/unix/31_access_path.ml": 1,
}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()

check("tracked census at least 723", len(tracked) >= 723,
      "%d tracked" % len(tracked))

found = {HOME: {}, TEMP: {}, ETC: {}, OPT: {}}
absent = []
for path in tracked:
    text = read(path)
    for prefix in found:
        n = text.count(prefix)
        if n:
            found[prefix][path] = n
    for prefix in ABSENT:
        if prefix in text:
            absent.append((path, prefix))

check("home-directory paths are exactly the known fourteen",
      found[HOME] == HOME_FILES, str(found[HOME]))
check("home-directory occurrences total exactly 37",
      sum(found[HOME].values()) == 37, str(sum(found[HOME].values())))
check("temporary-directory paths are exactly the known thirteen",
      found[TEMP] == TEMP_FILES, str(found[TEMP]))
check("temporary-directory occurrences total exactly 60",
      sum(found[TEMP].values()) == 60, str(sum(found[TEMP].values())))
check("system-config paths are exactly the known four, 11 total",
      found[ETC] == ETC_FILES and sum(found[ETC].values()) == 11,
      str(found[ETC]))
check("optional-software paths are exactly the known two, 2 total",
      found[OPT] == OPT_FILES and sum(found[OPT].values()) == 2,
      str(found[OPT]))
check("foreign absolute-path spellings appear nowhere",
      absent == [], str(absent))
check("this audit itself is tracked",
      "scripts/absolute_path_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/absolute_path_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/absolute_path_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
