#!/usr/bin/env python3
"""Audit: every static audit in scripts/ is wired into CI.

Six audits landed on 2026-12-28 (env knobs, extern declarations,
wasm memory profile, CLI flags, frontend cache key, separate
supply) and every one of them only ran when someone remembered to
run it by hand on the development machine -- the exact machine
whose replacements made "it passed locally" a non-durable claim.
ci.yml ran the differential gate and nothing else, so a drift
these audits exist to catch could land green.

All of them are static: they read sources, and the two that spawn
processes (cli_flag_audit, separate_supply_audit) only run
validation shapes and synthetic inputs, never a build.  So CI
runs them right after checkout, before the toolchain and backend
builds, and a wiring drift fails in seconds instead of after the
gate.

Pinned, 2026-12-28:
- every scripts/*_audit.py is named in .github/workflows/ci.yml;
- every audit ci.yml names exists on disk;
- the audit step runs before the backend build step.

Run: python3 scripts/ci_audit_wiring_audit.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def check(name, ok, detail=""):
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def main():
    ci_path = os.path.join(ROOT, ".github", "workflows", "ci.yml")
    with open(ci_path) as f:
        ci = f.read()
    on_disk = sorted(os.path.basename(p) for p in
                     glob.glob(os.path.join(ROOT, "scripts", "*_audit.py")))
    named = sorted(set(re.findall(r"scripts/([A-Za-z0-9_]+_audit\.py)", ci)))
    check("audits exist on disk", bool(on_disk), "none found")
    for name in on_disk:
        check("%s wired into ci.yml" % name, name in named)
    for name in named:
        check("%s named in ci.yml exists" % name, name in on_disk)
    audit_at = ci.find("scripts/ci_audit_wiring_audit.py")
    backend_at = ci.find("Build the pinned bear backend")
    check("audit step before backend build",
          0 <= audit_at < backend_at,
          "audit at %d, backend at %d" % (audit_at, backend_at))
    print("ci_audit_wiring_audit: %s" %
          ("all PASS" if not FAILS else "%d FAIL" % len(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
