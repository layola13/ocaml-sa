#!/usr/bin/env python3
"""Audit: the _audit.py suffix lives only in scripts, as known.

The tracked tree's audit-suffix surface was unpinned (found
2026-12-28): 712 tracked files hold 84 scripts/*_audit.py, the
static gate's whole body, while scripts holds exactly nine
non-audit .py tools, and the word audit appears in no other
tracked path.  ci_audit_wiring only globs scripts/*_audit.py
when requiring ci.yml coverage, and scripts_catalog only pins
the README index, so an _audit.py landing outside scripts would
escape the wiring requirement entirely, and a tenth non-audit
tool in scripts (or an audit-named file not in suffix form)
would blur which scripts the gate must run -- surfacing only
at review, behind the memory gate later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 713, _audit.py files at least 85
  (index paths, so an untracked scratch file cannot pad or
  trip the counts);
- every _audit.py lives directly in scripts/, and the word
  audit appears in tracked paths only in that suffix form;
- audit families keep their floors: _claim_audit 30,
  _surface_audit 33, tracked_ audits 15;
- scripts non-audit .py tools are exactly the known nine
  (readings-account.py under wasm-ci joined 2026-12-31);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/audit_suffix_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
TOOLS = ["scripts/frontend_cache.py", "scripts/github_release.py",
         "scripts/project_cmi.py", "scripts/push_inc.py",
         "scripts/spawn_census.py", "scripts/spawn_census_typed.py",
         "scripts/split_units.py", "scripts/version_stamp.py",
         "scripts/wasm-ci/readings-account.py"]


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
audits = [p for p in tracked if p.endswith("_audit.py")]
tools = [p for p in tracked
         if p.startswith("scripts/") and p.endswith(".py")
         and not p.endswith("_audit.py")]

check("tracked census at least 713", len(tracked) >= 713,
      "%d tracked" % len(tracked))
check("_audit.py files at least 85", len(audits) >= 85,
      "%d audits" % len(audits))
check("every _audit.py lives directly in scripts/",
      all(os.path.dirname(p) == "scripts" for p in audits),
      str([p for p in audits if os.path.dirname(p) != "scripts"]))
check("audit appears only in _audit.py suffix form",
      all(p.endswith("_audit.py") for p in tracked if "audit" in p),
      str([p for p in tracked
           if "audit" in p and not p.endswith("_audit.py")]))
check("_claim_audit family at least 30",
      sum(p.endswith("_claim_audit.py") for p in audits) >= 30,
      "%d" % sum(p.endswith("_claim_audit.py") for p in audits))
check("_surface_audit family at least 33",
      sum(p.endswith("_surface_audit.py") for p in audits) >= 33,
      "%d" % sum(p.endswith("_surface_audit.py") for p in audits))
check("tracked_ audits at least 15",
      sum(p.startswith("scripts/tracked_") for p in audits) >= 15,
      "%d" % sum(p.startswith("scripts/tracked_") for p in audits))
check("scripts non-audit .py tools are exactly the known nine",
      sorted(tools) == TOOLS, str(sorted(tools)))
check("this audit itself is tracked",
      "scripts/audit_suffix_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/audit_suffix_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/audit_suffix_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
