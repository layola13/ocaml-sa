#!/usr/bin/env python3
"""Audit: tracked files are clean text except the pinned fixtures.

683 tracked files are almost all UTF-8 text with LF endings and a
final newline, but the exception set was unpinned (found
2026-12-28): one pty-output fixture carries CRLF, fourteen
.cmi/.cmo fixtures are binary, and three text files have no final
newline on purpose.  An editor saving a source file as CRLF or
with a BOM, or a fifteenth binary slipping into the tracked set,
would otherwise surface only as diff noise or a build oddity.

Pinned, 2026-12-28:
- the tracked census is at least 600 files (git ls-files, so an
  untracked scratch file cannot pad it, and this audit counts
  itself once tracked);
- no tracked file is empty and none starts with a UTF-8 BOM;
- CRLF appears in exactly test/unix_probes/pty.out, the recorded
  pty output, and a lone CR appears only inside the binary
  fixtures;
- NUL bytes and non-UTF-8 content appear in exactly the fourteen
  .cmi/.cmo fixtures (six test/cli tools plus 26_lockf), the same
  set gitignore_audit pins against the ignore patterns;
- no final newline in exactly those fourteen plus three text
  files: vendored libraries/notty/notty_uucp_data.ml,
  test/io/inputs/utf8.txt (its last line says it has no newline),
  and test/unix/07_process_env.json;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_text_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
CLI = ["csv_sum", "log_filter", "replace", "top_words", "tree", "wc"]
BINARIES = {"test/cli/%s.%s" % (name, ext)
            for name in CLI for ext in ("cmi", "cmo")}
BINARIES |= {"test/unix/26_lockf.cmi", "test/unix/26_lockf.cmo"}
CRLF = {"test/unix_probes/pty.out"}
NO_NEWLINE_TEXT = {
    "libraries/notty/notty_uucp_data.ml",
    "test/io/inputs/utf8.txt",
    "test/unix/07_process_env.json",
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


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
check("tracked census at least 600 files", len(tracked) >= 600,
      str(len(tracked)))

empty, bom, crlf, lone_cr, nul, non_utf8, no_newline = (
    set(), set(), set(), set(), set(), set(), set())
for rel in tracked:
    with open(os.path.join(ROOT, rel), "rb") as f:
        data = f.read()
    if not data:
        empty.add(rel)
        continue
    if data.startswith(b"\xef\xbb\xbf"):
        bom.add(rel)
    if b"\r\n" in data:
        crlf.add(rel)
    if re.search(rb"\r(?!\n)", data):
        lone_cr.add(rel)
    if b"\x00" in data:
        nul.add(rel)
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        non_utf8.add(rel)
    if not data.endswith(b"\n"):
        no_newline.add(rel)

check("no empty tracked file", empty == set(), str(sorted(empty)))
check("no UTF-8 BOM in any tracked file", bom == set(),
      str(sorted(bom)))
check("CRLF only in the pty output fixture", crlf == CRLF,
      str(sorted(crlf)))
check("lone CR only inside binary fixtures",
      lone_cr <= BINARIES, str(sorted(lone_cr - BINARIES)))
check("NUL bytes exactly in the fourteen binary fixtures",
      nul == BINARIES, str(sorted(nul ^ BINARIES)))
check("non-UTF-8 exactly in the fourteen binary fixtures",
      non_utf8 == BINARIES, str(sorted(non_utf8 ^ BINARIES)))
check("no final newline exactly in binaries plus three text files",
      no_newline == BINARIES | NO_NEWLINE_TEXT,
      str(sorted(no_newline ^ (BINARIES | NO_NEWLINE_TEXT))))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_text_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_text_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
