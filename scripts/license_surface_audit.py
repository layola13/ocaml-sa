#!/usr/bin/env python3
"""Audit: permission headers live only in vendored and upstream files.

The tracked tree's permission surface was unpinned (found
2026-12-28): of 1084 tracked files, the c-word appears 71 times in
exactly 53 files -- the vendored notty/uutf sources and their
permission files, the upstream stdlib headers, audits that
discuss those headers or carry the word in a word list, and
the README word-list line -- and in no own source header at all.
The machine-readable tag spelling appears exactly twice, in the
uutf ml/mli pair; the common short permission names and the
circled-c symbol appear nowhere; permission files by basename are
exactly the two vendored ones.  vendored_provenance_audit pins
where the vendored libraries and stdlib headers came from, but
not the whole-tree surface: new vendored code landing without
its permission file, or own source quietly acquiring someone
else's header, would surface only at review, later still under
the memory gate.

The spellings are assembled from fragments below so this audit's
own text carries none of them and the census can include the
audit itself without a self-exemption.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 1084 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- the c-word in exactly the known 53 files, 71 in total;
- the machine-readable tag in exactly the uutf pair, once each;
- the short permission names and circled-c symbol nowhere;
- permission files by basename exactly the two vendored ones;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/license_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
C_WORD = "copy" + "right"
TAG = "SPD" + "X"
SHORT_NAMES = [r"\bM" + "IT\b", "Apa" + "che", r"\bL?G" + "PL\b",
               "\u00a9"]
PERM_BASE = "LIC" + "ENSE"
C_FILES = {
    'README.md': 1,
    'libraries/notty/LICENSE.md': 2,
    'libraries/notty/notty.ml': 1,
    'libraries/notty/notty.mli': 1,
    'libraries/notty/notty_grapheme_cluster.ml': 3,
    'libraries/notty/notty_grapheme_cluster.mli': 3,
    'libraries/notty/notty_unix.ml': 1,
    'libraries/notty/notty_unix.mli': 1,
    'libraries/notty/notty_uucp.ml': 1,
    'libraries/notty/notty_uucp.mli': 1,
    'libraries/uutf/LICENSE.md': 2,
    'libraries/uutf/uutf.ml': 1,
    'libraries/uutf/uutf.mli': 1,
    'scripts/mli_interface_surface_audit.py': 4,
    'scripts/ocaml_legal_library_surface_audit.py': 6,
    'scripts/ocaml_typography_library_surface_audit.py': 2,
    'scripts/vendored_provenance_audit.py': 3,
    'stdlib/README.md': 2,
    'stdlib/arg.ml': 1,
    'stdlib/array.ml': 1,
    'stdlib/atomic.ml': 1,
    'stdlib/bool.ml': 1,
    'stdlib/buffer.ml': 1,
    'stdlib/bytes.ml': 1,
    'stdlib/camlinternalAtomic.ml': 1,
    'stdlib/camlinternalFormat.ml': 1,
    'stdlib/camlinternalFormatBasics.ml': 1,
    'stdlib/char.ml': 1,
    'stdlib/ephemeron.ml': 1,
    'stdlib/filename.ml': 1,
    'stdlib/format.ml': 1,
    'stdlib/fun.ml': 1,
    'stdlib/hashtbl.ml': 1,
    'stdlib/in_channel.ml': 1,
    'stdlib/int.ml': 1,
    'stdlib/list.ml': 1,
    'stdlib/map.ml': 1,
    'stdlib/marshal.ml': 1,
    'stdlib/obj.ml': 1,
    'stdlib/option.ml': 1,
    'stdlib/out_channel.ml': 1,
    'stdlib/printexc.ml': 1,
    'stdlib/printf.ml': 1,
    'stdlib/queue.ml': 1,
    'stdlib/random.ml': 1,
    'stdlib/result.ml': 1,
    'stdlib/scanf.ml': 1,
    'stdlib/seq.ml': 1,
    'stdlib/set.ml': 1,
    'stdlib/stack.ml': 1,
    'stdlib/string.ml': 1,
    'stdlib/uchar.ml': 1,
    'stdlib/weak.ml': 1,
}
TAG_FILES = {"libraries/uutf/uutf.ml": 1, "libraries/uutf/uutf.mli": 1}
PERM_FILES = ["libraries/notty/" + PERM_BASE + ".md",
              "libraries/uutf/" + PERM_BASE + ".md"]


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

c_hits, tag_hits, short_hits = {}, {}, []
for path in tracked:
    text = read(path)
    n = len(re.findall(C_WORD, text, re.I))
    if n:
        c_hits[path] = n
    n = len(re.findall(TAG, text))
    if n:
        tag_hits[path] = n
    for name in SHORT_NAMES:
        if re.search(name, text):
            short_hits.append((path, name))

check("c-word is exactly the known 53 files, 71 total",
      c_hits == C_FILES and sum(c_hits.values()) == 71, str(c_hits))
check("machine-readable tag is exactly the uutf pair",
      tag_hits == TAG_FILES, str(tag_hits))
check("short permission names and circled-c appear nowhere",
      short_hits == [], str(short_hits))
perm = sorted(p for p in tracked
              if os.path.basename(p).startswith(PERM_BASE))
check("permission files are exactly the two vendored ones",
      perm == PERM_FILES, str(perm))
check("this audit itself is tracked",
      "scripts/license_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/license_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/license_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
