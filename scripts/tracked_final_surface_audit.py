#!/usr/bin/env python3
"""Audit: tracked stems end only in the known final characters.

The tracked tree's stem-final surface was unpinned (found
2026-12-28): 1084 tracked files end their stem (basename minus
the last extension) in t 474, s 136 and e 89 at the head, exactly
19 end in a digit -- five patches/ version pins, utf8.txt, four
threads_smoke probes, one unix case and eight unix_probes
fixtures -- exactly 30 end in an uppercase letter, all of them
.md plus VERSION, and none ends in an underscore or hyphen.
tracked_initial pins the first character and tracked_extension
the extension, but neither pins the tail: a new digit-final file
is usually a version pin or numbered probe landing outside its
known home, an uppercase-final source breaks the lowercase
module-name convention, and a trailing underscore or hyphen is
a half-finished name -- each surfaces only at review, or at a
real build behind the memory gate, later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 1084 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- the stem-final charset is exactly the current set (no u or z
  lowercase final, no punctuation final ever appears);
- digit-final stems are exactly the known nineteen;
- uppercase-final stems are exactly the known thirty,
  every one a .md or VERSION;
- no stem ends in an underscore or hyphen;
- the three head finals keep their floors (s, t, e);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_final_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
CHARSET = set("123458EFGKLMNORSTYabcdefghijklmnopqrstvwxy")
DIGIT_FINAL = [
    "patches/catalog-raw-194.py",
    "patches/flatten-ococ192.sh",
    "patches/flatten-ococ194.sh",
    "patches/komodo192-v74.patch",
    "patches/komodo194-v75.patch",
    "test/io/inputs/utf8.txt",
    "test/threads_smoke/exit1.ml",
    "test/threads_smoke/smoke1.ml",
    "test/threads_smoke/smoke2.ml",
    "test/threads_smoke/smoke3.ml",
    "test/unix/04_pipe_dup2.ml",
    "test/unix_probes/exec1.out",
    "test/unix_probes/exec1.sa",
    "test/unix_probes/exec2.out",
    "test/unix_probes/exec2.sa",
    "test/unix_probes/exec3.out",
    "test/unix_probes/exec3.sa",
    "test/unix_probes/spawn2.out",
    "test/unix_probes/spawn2.sa",
]
UPPER_FINAL = [
    "CHANGELOG.md",
    "README.md",
    "VERSION",
    "docs/CMI-REPRO.md",
    "docs/COMPILE-PERF.md",
    "docs/DCE-INCREMENTAL.md",
    "docs/DESIGN.md",
    "docs/NOTTY-BEAR.md",
    "docs/NOTTY-PRINTEXC-RESULT.md",
    "docs/RESULT.md",
    "docs/SA-NOTES.md",
    "docs/SEPARATE-SUPPLY.md",
    "docs/SEPLINK.md",
    "docs/SIGNALS-BEAR.md",
    "docs/SIGNALS-RESULT.md",
    "docs/SINGLE-TYPING.md",
    "docs/SPAWN-TRANSFORM.md",
    "docs/THREADS-RESULT.md",
    "docs/UNIT-CACHE.md",
    "docs/UNIX-BEAR.md",
    "docs/UNIX-GAPS.md",
    "docs/UNIX-RESULT.md",
    "docs/WORKER-POOL.md",
    "libraries/README.md",
    "libraries/notty/LICENSE.md",
    "libraries/uutf/LICENSE.md",
    "scripts/wasm-browser/README.md",
    "stdlib/README.md",
    "test/cyclic_probes/README.md",
    "test/io/README.md",
]
FLOORS = {"t": 474, "s": 136, "e": 89}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


def stem(path):
    base = os.path.basename(path)
    return base.rsplit(".", 1)[0] if "." in base[1:] else base


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))

finals = collections.Counter(stem(p)[-1] for p in tracked)
check("stem-final charset is exactly the current set",
      set(finals) == CHARSET,
      "extra %s missing %s" % (sorted(set(finals) - CHARSET),
                                sorted(CHARSET - set(finals))))

digit = sorted(p for p in tracked if stem(p)[-1].isdigit())
check("digit-final stems are exactly the known nineteen",
      digit == sorted(DIGIT_FINAL), str(digit))

upper = sorted(p for p in tracked if stem(p)[-1].isupper())
check("uppercase-final stems are exactly the known thirty",
      upper == sorted(UPPER_FINAL), str(upper))
check("uppercase-final stems are all .md or VERSION",
      all(p.endswith(".md") or p == "VERSION" for p in upper),
      str(upper))

punct = [p for p in tracked if stem(p)[-1] in "_-"]
check("no stem ends in an underscore or hyphen",
      punct == [], str(punct[:5]))

for char, floor in sorted(FLOORS.items()):
    check("stem-final %r keeps its floor %d" % (char, floor),
          finals[char] >= floor, "%d" % finals[char])

check("this audit itself is tracked",
      "scripts/tracked_final_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_final_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_final_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
