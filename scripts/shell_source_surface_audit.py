#!/usr/bin/env python3
"""Audit: the tracked shell source surface keeps its shape.

Seven tracked .sh files (found 2026-12-28): compile.sh at the
root, the two ococ flatten helpers under patches, the toolchain
installer under scripts, and three test runners under test.
script_surface pins shebangs, executable bits and bash -n, but
the shell surface itself was unpinned. The set discipline is
deliberately two-tier: the four build/install scripts run
set -euo pipefail and die on the first failure, while the three
test runners run set -uo pipefail without -e because they count
failures themselves and must not stop at the first one.
compile.sh drops -e exactly once, around the frontend-cache
probe whose exit code it reads, and restores it right after.
No script evals or fetches (no eval/curl/wget), every rm -rf
target is a quoted variable, and sudo appears only in the
toolchain installer. An eighth .sh, a runner quietly gaining
-e, an unrestored set +e, or an unquoted rm -rf would each
surface only when the script next ran -- later still under
the memory gate.

Pinned, 2026-12-28:
- the tracked .sh set is exactly the seven known scripts,
  spread root 1, patches 2, scripts 1, test 3;
- every stem is lowercase with single - or _ separators, the
  hyphenated stems exactly the two flatten helpers and the
  toolchain installer;
- the four build/install scripts carry set -euo pipefail
  exactly once; the three test runners carry set -uo pipefail
  and no set -e anywhere;
- set +e appears only in compile.sh, exactly once, with
  set -e restored after it;
- no eval/curl/wget anywhere; rm -rf occurs exactly nine
  times and every target is quoted; sudo only in
  scripts/setup-toolchain.sh;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/shell_source_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
KNOWN = ["compile.sh",
         "patches/flatten-ococ192.sh",
         "patches/flatten-ococ194.sh",
         "scripts/setup-toolchain.sh",
         "test/run_tests.sh",
         "test/unix_probes/run.sh",
         "test/unix_probes/run_gaps.sh"]
STRICT = KNOWN[:4]
RUNNERS = KNOWN[4:]
HYPHEN = {"flatten-ococ192", "flatten-ococ194", "setup-toolchain"}
STEM = re.compile(r"^[a-z0-9]+([-_][a-z0-9]+)*$")
SETLINE = re.compile(r"^\s*set\s+([-+][a-z]+)(\s|$)")
RM_RF = re.compile(r'rm -rf((?:\s+"[^"]+")+)\s*$')


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
sh = sorted(p for p in tracked if p.endswith(".sh"))
check("tracked .sh set is exactly the seven known scripts",
      sh == KNOWN, str(sh))
trees = {}
for rel in sh:
    trees[rel.split("/")[0] if "/" in rel else "."] = \
        trees.get(rel.split("/")[0] if "/" in rel else ".", 0) + 1
check("spread is root 1, patches 2, scripts 1, test 3",
      trees == {".": 1, "patches": 2, "scripts": 1, "test": 3},
      str(trees))

stems = [os.path.splitext(os.path.basename(p))[0] for p in sh]
check("every stem is lowercase with single separators",
      all(STEM.match(s) for s in stems), str(stems))
check("hyphenated stems are exactly the flatten pair and installer",
      {s for s in stems if "-" in s} == HYPHEN,
      str(sorted(s for s in stems if "-" in s)))

bodies = {rel: read(rel) for rel in sh}
for rel in STRICT:
    check("%s carries set -euo pipefail exactly once" % rel,
          bodies[rel].count("set -euo pipefail") == 1)
for rel in RUNNERS:
    check("%s carries set -uo pipefail and no set -e" % rel,
          bodies[rel].count("set -uo pipefail") == 1
          and not re.search(r"^\s*set\s+-e", bodies[rel], re.M))

plus = [rel for rel in sh if "set +e" in bodies[rel]]
check("set +e appears only in compile.sh, exactly once",
      plus == ["compile.sh"]
      and bodies["compile.sh"].count("set +e") == 1, str(plus))
body = bodies["compile.sh"]
check("compile.sh restores set -e after its set +e",
      0 <= body.index("set +e") < body.rindex("\n    set -e\n"))

bad = [rel for rel in sh
       if re.search(r"\b(eval|curl|wget)\b", bodies[rel])]
check("no eval/curl/wget in any shell script", not bad, str(bad))

rm_lines = [(rel, line.strip()) for rel in sh
            for line in bodies[rel].splitlines() if "rm -rf" in line]
check("rm -rf occurs exactly nine times",
      len(rm_lines) == 9, str(rm_lines))
check("every rm -rf target is quoted",
      all(RM_RF.search(line) for _, line in rm_lines),
      str([line for _, line in rm_lines if not RM_RF.search(line)]))

sudo = [rel for rel in sh if re.search(r"\bsudo\b", bodies[rel])]
check("sudo appears only in the toolchain installer",
      sudo == ["scripts/setup-toolchain.sh"], str(sudo))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/shell_source_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/shell_source_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
