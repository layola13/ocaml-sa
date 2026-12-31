#!/usr/bin/env python3
"""Audit: the executable bit lives only on the known entry points.

The tracked tree's executable surface was unpinned (found
2026-12-28): 1084 tracked files, exactly 51 carrying the executable
bit in the index -- all seven .sh files and 44 .py files
(scripts 41, test 4, patches 3, test/unix_probes 2, root 1) -- and
1033 plain 100644. tracked_path pins the mode set and that
executables are only .sh/.py with at least 19 of them, and
script_surface pins that every .sh is executable and an executable
.py has a shebang, but neither pins the exact set: an ordinary
audit or helper quietly gaining the executable bit, or a real entry
point losing it while another file gains one to keep the count,
surfaces only at review or when a reader runs it -- behind the
memory gate, later still. The bit is part of the supply surface:
what a fresh clone invites you to run directly should change only
on purpose.

Pinned, 2026-12-28:
- tracked census at least the current 1084 (index entries, so an
  untracked scratch file cannot pad or trip the counts);
- index modes are exactly 100644 and 100755, with at least the
  current 1033 plain files;
- the executable set is exactly the current 51, member for member;
- executables split exactly .sh 7 / .py 44, by directory exactly
  scripts 41, test 4, patches 3, test/unix_probes 2, root 1;
- every tracked .sh is executable, and no non-script file is;
- every executable's shebang matches its extension (bash spellings
  for .sh, python3 for .py);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_executable_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
EXECUTABLES = [
    "compile.sh",
    "patches/catalog-raw-194.py",
    "patches/flatten-ococ192.sh",
    "patches/flatten-ococ194.sh",
    "scripts/bundle_overlap_surface_audit.py",
    "scripts/changelog_audit.py",
    "scripts/chunk_identity_surface_audit.py",
    "scripts/comdat_guard_surface_audit.py",
    "scripts/compile_perf_surface_audit.py",
    "scripts/content_digest_surface_audit.py",
    "scripts/dep_order_surface_audit.py",
    "scripts/dune_surface_audit.py",
    "scripts/fixture_pair_surface_audit.py",
    "scripts/fork_spawn_pipe_close_contract_audit.py",
    "scripts/gil_release_contract_audit.py",
    "scripts/markdown_surface_audit.py",
    "scripts/mem_block_contract_audit.py",
    "scripts/mli_interface_surface_audit.py",
    "scripts/ocaml_agriculture_library_surface_audit.py",
    "scripts/ocaml_environment_library_surface_audit.py",
    "scripts/ocaml_music_library_surface_audit.py",
    "scripts/ocaml_observability_library_surface_audit.py",
    "scripts/ocaml_ppx_camlp4_surface_audit.py",
    "scripts/ocaml_publishing_library_surface_audit.py",
    "scripts/ocaml_sports_fitness_library_surface_audit.py",
    "scripts/ocaml_video_library_surface_audit.py",
    "scripts/param_name_contract_audit.py",
    "scripts/patch_surface_audit.py",
    "scripts/probe_output_surface_audit.py",
    "scripts/push_inc.py",
    "scripts/push_inc_surface_audit.py",
    "scripts/readings_account_wiring_audit.py",
    "scripts/release_tools_surface_audit.py",
    "scripts/reload_pass_surface_audit.py",
    "scripts/run_io_surface_audit.py",
    "scripts/run_unix_surface_audit.py",
    "scripts/scanf_matrix_surface_audit.py",
    "scripts/seplink_surface_audit.py",
    "scripts/setup-toolchain.sh",
    "scripts/socket_materialize_contract_audit.py",
    "scripts/split_units.py",
    "scripts/tracked_basename_surface_audit.py",
    "scripts/tracked_duplicate_surface_audit.py",
    "scripts/version_stamp.py",
    "scripts/workflow_surface_audit.py",
    "test/run_io.py",
    "test/run_tests.sh",
    "test/run_unix.py",
    "test/seplink.py",
    "test/unix_probes/run.sh",
    "test/unix_probes/run_gaps.sh",
]
BY_DIR = {".": 1, "patches": 3, "scripts": 41, "test": 4,
          "test/unix_probes": 2}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


out = subprocess.check_output(["git", "ls-files", "-s"], cwd=ROOT,
                              text=True)
entries = []
for line in out.splitlines():
    meta, path = line.split("\t", 1)
    entries.append((meta.split()[0], path))
tracked = [p for _, p in entries]
modes = collections.Counter(m for m, _ in entries)
execs = sorted(p for m, p in entries if m == "100755")

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
check("index modes are exactly 100644/100755, plain at least 1033",
      sorted(modes) == ["100644", "100755"] and modes["100644"] >= 1033,
      str(dict(modes)))
check("executable set is exactly the known 51, member for member",
      execs == sorted(EXECUTABLES),
      "extra %s missing %s" % (sorted(set(execs) - set(EXECUTABLES)),
                               sorted(set(EXECUTABLES) - set(execs))))
by_ext = collections.Counter(os.path.splitext(p)[1] for p in execs)
check("executables split exactly .sh 7 / .py 44",
      dict(by_ext) == {".sh": 7, ".py": 44}, str(dict(by_ext)))
by_dir = collections.Counter(os.path.dirname(p) or "." for p in execs)
check("executables by directory are exactly the known split",
      dict(by_dir) == BY_DIR, str(dict(by_dir)))
shell = [p for p in tracked if p.endswith(".sh")]
check("every tracked .sh is executable",
      sorted(shell) == sorted(p for p in execs if p.endswith(".sh")),
      str(sorted(set(shell) - set(execs))))
check("no non-script file is executable",
      all(p.endswith((".sh", ".py")) for p in execs),
      str([p for p in execs if not p.endswith((".sh", ".py"))]))
bad = []
for p in execs:
    first = read(p).splitlines()[0].strip() if read(p) else ""
    want = ("#!/bin/bash", "#!/usr/bin/env bash") \
        if p.endswith(".sh") else ("#!/usr/bin/env python3",)
    if first not in want:
        bad.append((p, first))
check("every executable shebang matches its extension",
      not bad, str(bad))
check("this audit itself is tracked plain, not executable",
      "scripts/tracked_executable_surface_audit.py" in tracked
      and "scripts/tracked_executable_surface_audit.py" not in execs)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_executable_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_executable_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
