#!/usr/bin/env python3
"""Audit: the tracked C surface is exactly the two known files.

The C surface itself was unpinned (found 2026-12-28): exactly two
tracked .c files and no headers at all. libraries/notty/winsize.c
is the vendored stub (three includes, two CAMLprim exports,
caml_notty_winsize and caml_notty_winch_number) that
test/printexc_notty/run.py copies and really compiles.
test/signals/exits_shim.c is the freestanding syscall shim (zero
includes, exports exactly sa_setitimer and sa_getitimer) that
test/signals/build.py really compiles into a shim object.
vendored_provenance_audit only pins winsize.c being inside the
notty package; nothing pins the C shape: a third .c file, an
extra CAMLprim, a dropped include, the shim quietly growing a
libc include or renaming an export would all surface only when
the matching harness next runs, which needs a build.

Pinned, 2026-12-28:
- tracked .c census is exactly the two known files, and no
  .h/.hpp/.cc/.cpp is tracked at all;
- winsize.c includes exactly sys/ioctl.h, signal.h and
  caml/mlvalues.h, exports exactly its two CAMLprim names;
- exits_shim.c includes nothing and exports exactly
  sa_setitimer and sa_getitimer at top level;
- neither file defines main; braces balance in both;
- the two harnesses still name their C file;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/c_source_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
C_FILES = {
    "libraries/notty/winsize.c",
    "test/signals/exits_shim.c",
}
WINSIZE_INCLUDES = ["sys/ioctl.h", "signal.h", "caml/mlvalues.h"]
WINSIZE_EXPORTS = ["caml_notty_winsize", "caml_notty_winch_number"]
SHIM_EXPORTS = ["sa_setitimer", "sa_getitimer"]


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
c_files = {rel for rel in tracked if rel.endswith(".c")}
check("tracked .c census is exactly the two known files",
      c_files == C_FILES, "found %s" % sorted(c_files))
headers = [rel for rel in tracked
           if rel.endswith((".h", ".hpp", ".cc", ".cpp"))]
check("no tracked headers or C++ sources", not headers,
      "found %s" % headers)

winsize = read("libraries/notty/winsize.c")
shim = read("test/signals/exits_shim.c")

check("winsize.c includes exactly its three headers",
      re.findall(r'#include\s*[<"]([^>"]+)', winsize)
      == WINSIZE_INCLUDES,
      "found %s" % re.findall(r'#include\s*[<"]([^>"]+)', winsize))
check("winsize.c exports exactly its two CAMLprim names",
      re.findall(r"CAMLprim value (\w+)", winsize) == WINSIZE_EXPORTS,
      "found %s" % re.findall(r"CAMLprim value (\w+)", winsize))
check("exits_shim.c includes nothing (freestanding)",
      "#include" not in shim)
check("exits_shim.c exports exactly the two itimer exits",
      re.findall(r"^i64 (sa_\w+)", shim, re.M) == SHIM_EXPORTS,
      "found %s" % re.findall(r"^i64 (sa_\w+)", shim, re.M))
check("neither C file defines main",
      not re.search(r"\bmain\s*\(", winsize)
      and not re.search(r"\bmain\s*\(", shim))
check("braces balance in both C files",
      winsize.count("{") == winsize.count("}")
      and shim.count("{") == shim.count("}"))
check("printexc_notty harness still compiles winsize.c",
      "winsize.c" in read("test/printexc_notty/run.py"))
check("signals harness still compiles exits_shim.c",
      "exits_shim.c" in read("test/signals/build.py"))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/c_source_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/c_source_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
