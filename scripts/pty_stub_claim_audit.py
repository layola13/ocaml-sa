#!/usr/bin/env python3
"""Audit: the current surfaces agree that the pty path is real.

The pty master landed behind the pty_fd backend exit, which is in
bin/main.ml's default exit capability list alongside signals,
sigmask, ioctl and term_restore; stdlib/unix.ml implements
ocaml_pty_spawn/ocaml_pty_resize over ocaml_sa_pty_spawn and
friends, and test/signals/run.py exercises the master against the
real pinned backend in the gate. README's feature section says so
(pty among the surfaces differential-tested against stock). But
the quick-start section kept the older sentence listing the pty
path with decode_dl and backtrace recording as still stubs
(found 2026-12-28): the same file told a quick-start reader the
terminal path does not work and a feature reader it does. The
gate script's printexc_notty comment carried the same era's
wording for Term.create, which the notty audit had fixed in the
test files but not there. decode_dl and backtrace recording are
still stubs and stay claimed as such, so fixing the pty claim
cannot quietly claim those too.

Pinned, 2026-12-28:
- bin/main.ml's default exit capabilities include pty_fd;
- stdlib/unix.ml declares the ocaml_sa_pty_* externals and
  implements the ocaml_pty_spawn face;
- test/run_tests.sh runs test/signals/run.py (the pty master
  gate) and carries no stale Term.create-refusal comment;
- README claims pty as differential-tested, never as a stub,
  and still claims decode_dl and backtrace recording as stubs.

Run: python3 scripts/pty_stub_claim_audit.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


main_ml = read("bin/main.ml")
m = re.search(r'\[\s*("signals"(?:\s*;\s*"[a-z_]+")*)\s*\]', main_ml)
check("bin/main.ml has a default exit capability list", m is not None)
if m:
    check("pty_fd is default-on", '"pty_fd"' in m.group(1), m.group(1))

unix_ml = read("stdlib/unix.ml")
for ext in ("ocaml_sa_pty_spawn", "ocaml_sa_pty_op",
            "ocaml_sa_pty_master_fd"):
    check("stdlib/unix.ml declares %s" % ext, ext in unix_ml)

gate = read("test/run_tests.sh")
check("gate runs the signals/pty harness",
      'test/signals/run.py' in gate)
check("gate comment does not claim Term.create refuses",
      "Term.create refusing" not in gate)

readme = read("README.md")
check("README does not list the pty path as a stub",
      "pty 路径" not in readme or "仍是桩" not in
      readme.split("pty 路径")[1][:40])
check("README claims pty differential-tested",
      "pty、信号 handler" in readme)
check("README still claims decode_dl as a stub",
      "decode_dl 仍是桩" in readme)
check("README still claims backtrace recording unconnected",
      "回溯记录没接" in readme)

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
