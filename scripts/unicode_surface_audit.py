#!/usr/bin/env python3
"""Audit: invisible characters and control bytes stay out of text.

The tracked tree's invisible surface was unpinned (found
2026-12-28): all 725 tracked paths are pure ASCII with no spaces;
nine invisible code points (zero-width space/joiner/non-joiner,
word joiner, soft hyphen, no-break space, narrow no-break space,
ideographic space, and a stray byte-order mark) appear nowhere;
control bytes other than tab/LF/CR live only in the fourteen
.cmi/.cmo binary fixtures plus two tag bytes in
test/reload_pass.golden.txt, ESC never enters a text file, and
DEL appears in exactly six of the binaries.  Non-ASCII content
(108 files, about 95k characters) sits in the documentation,
examples, audits and patches, while bin/ and stdlib/ are pure
ASCII.  tracked_text_surface_audit pins encodings and line
endings and tracked_line_surface_audit pins tabs and trailing
space, but neither pins invisibles: a zero-width character or an
ESC pasted into source or docs is invisible diff noise, or a
terminal escape in a recorded output, and would surface only at
review, later still under the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 726 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- every tracked path is pure ASCII and carries no space;
- the nine invisible code points appear in no tracked file;
- control bytes other than tab/LF/CR appear only in the
  fourteen binary fixtures and the reload golden (bytes 1 and
  2, once each), ESC in no text file, DEL in exactly the six
  known binaries;
- bin/ and stdlib/ carry no non-ASCII content at all;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/unicode_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
INVISIBLE = [0x200B, 0x200C, 0x200D, 0x2060, 0x00AD,
             0x00A0, 0x202F, 0x3000, 0xFEFF]
CLI = ["csv_sum", "log_filter", "replace", "top_words", "tree", "wc"]
BINARIES = {"test/cli/%s.%s" % (name, ext)
            for name in CLI for ext in ("cmi", "cmo")}
BINARIES |= {"test/unix/26_lockf.cmi", "test/unix/26_lockf.cmo"}
GOLDEN = "test/reload_pass.golden.txt"
DEL_FILES = {"test/cli/log_filter.cmo", "test/cli/replace.cmo",
             "test/cli/top_words.cmi", "test/cli/top_words.cmo",
             "test/cli/wc.cmo", "test/unix/26_lockf.cmo"}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_bytes(rel):
    with open(os.path.join(ROOT, rel), "rb") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()

check("tracked census at least 726", len(tracked) >= 726,
      "%d tracked" % len(tracked))
check("every tracked path is pure ASCII with no space",
      all(p.isascii() and " " not in p for p in tracked),
      str([p for p in tracked if not p.isascii() or " " in p]))

invisible_hits, control_files, esc_text, del_files = [], {}, [], set()
golden_ctrl = {}
pure_ascii_trees = []
for path in tracked:
    data = read_bytes(path)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None:
        for cp in INVISIBLE:
            if chr(cp) in text:
                invisible_hits.append((path, hex(cp)))
        if path.startswith(("bin/", "stdlib/")) and not text.isascii():
            pure_ascii_trees.append(path)
    ctrl = {b: data.count(bytes([b])) for b in range(32)
            if b not in (9, 10, 13) and bytes([b]) in data}
    if ctrl:
        control_files[path] = ctrl
        if path == GOLDEN:
            golden_ctrl = ctrl
    if b"\x1b" in data and path not in BINARIES:
        esc_text.append(path)
    if b"\x7f" in data:
        del_files.add(path)

check("invisible code points appear nowhere",
      invisible_hits == [], str(invisible_hits))
check("control bytes only in the fourteen binaries plus the golden",
      set(control_files) == BINARIES | {GOLDEN},
      str(sorted(set(control_files) ^ (BINARIES | {GOLDEN}))))
check("golden control bytes are exactly 1 and 2, once each",
      golden_ctrl == {1: 1, 2: 1}, str(golden_ctrl))
check("ESC appears in no text file", esc_text == [], str(esc_text))
check("DEL appears in exactly the six known binaries",
      del_files == DEL_FILES, str(sorted(del_files)))
check("bin/ and stdlib/ are pure ASCII",
      pure_ascii_trees == [], str(pure_ascii_trees))
check("this audit itself is tracked",
      "scripts/unicode_surface_audit.py" in tracked)

readme = read_bytes("README.md").decode("utf-8", "ignore")
ci = read_bytes(".github/workflows/ci.yml").decode("utf-8", "ignore")
check("README scripts index lists this audit",
      "scripts/unicode_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/unicode_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
