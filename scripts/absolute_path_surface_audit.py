#!/usr/bin/env python3
"""Audit: absolute machine paths live only in the pinned places.

The tracked tree's absolute-path surface was unpinned (found
2026-12-28): of 1084 tracked files, a home-directory path
appears 112 times in exactly 23 files -- the push helper twice,
the seven test/cli binary fixture pairs once each, the last-run
ledger 23 times, and the wasm harness fixtures carrying the
rest.  A temporary-directory path appears 181 times in exactly
17 files (README examples 38, the wasm-ci host test 103), a
system-config path 22 times in exactly ten, and an
optional-software path twice in exactly two.  The macOS home,
variable-data, and local-install spellings appear nowhere, and
the root-home spelling appears exactly once, inside a forestry
word list.  url_surface_audit pins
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
- tracked census at least 1084 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- home-directory paths in exactly the known 23 files, with
  exact per-file counts, 112 in total;
- temporary-directory paths in exactly the known 17 files,
  with exact per-file counts, 181 in total;
- system-config paths in exactly the known ten files, 22 total;
- optional-software paths in exactly the known two files, 2 total;
- macOS-home, variable-data, and local-install spellings appear
  nowhere, root-home exactly once in the forestry word list;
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
    "scripts/ocaml_demography_library_surface_audit.py": 1,
    "scripts/push_inc.py": 2,
    "scripts/push_inc_surface_audit.py": 2,
    "scripts/release_tools_surface_audit.py": 1,
    "scripts/wasm-browser/host-glue.test.mjs": 1,
    "scripts/wasm-browser/opfs-fs.mjs": 2,
    "scripts/wasm-browser/opfs-fs.test.mjs": 61,
    "scripts/wasm-browser/worker-run.mjs": 2,
    "scripts/wasm-browser/worker-run.test.mjs": 1,
    "scripts/wasm-ci/host.test.mjs": 4,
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
    "scripts/prefix_scope_surface_audit.py": 1,
    "scripts/probe_output_surface_audit.py": 2,
    "scripts/wasm-browser/opfs-fs.test.mjs": 14,
    "scripts/wasm-ci/host.test.mjs": 103,
    "scripts/wasm-ci/run-mem-lib.test.mjs": 3,
    "test/prefix_scope.py": 1,
    "test/run_tests.sh": 1,
    "test/unix_probes/fs.out": 3,
    "test/unix_probes/run.sh": 1,
    "test/unix_probes/run_gaps.sh": 1,
    "test/unix_probes/spawn2.out": 2,
}
ETC_FILES = {
    "bin/main.ml": 1,
    "scripts/dns_resolve_contract_audit.py": 3,
    "scripts/setup-toolchain.sh": 1,
    "scripts/setup_toolchain_sh_surface_audit.py": 1,
    "scripts/time_contract_audit.py": 2,
    "scripts/wasm-browser/opfs-fs.mjs": 1,
    "scripts/wasm-ci/host.mjs": 1,
    "scripts/wasm-ci/host.test.mjs": 3,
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

check("tracked census at least 1084", len(tracked) >= 1084,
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

check("home-directory paths are exactly the known 23",
      found[HOME] == HOME_FILES, str(found[HOME]))
check("home-directory occurrences total exactly 112",
      sum(found[HOME].values()) == 112, str(sum(found[HOME].values())))
check("temporary-directory paths are exactly the known 17",
      found[TEMP] == TEMP_FILES, str(found[TEMP]))
check("temporary-directory occurrences total exactly 181",
      sum(found[TEMP].values()) == 181, str(sum(found[TEMP].values())))
check("system-config paths are exactly the known ten, 22 total",
      found[ETC] == ETC_FILES and sum(found[ETC].values()) == 22,
      str(found[ETC]))
check("optional-software paths are exactly the known two, 2 total",
      found[OPT] == OPT_FILES and sum(found[OPT].values()) == 2,
      str(found[OPT]))
check("foreign absolute-path spellings are exactly the "
      "forestry word-list root-home",
      absent == [("scripts/ocaml_forestry_library_"
                  "surface_audit.py", ABSENT[1])], str(absent))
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
