#!/usr/bin/env python3
"""Audit: the frontend's own Notty/Uutf library surface stays known.

vendored_deps pins the dependency table and closure for
the libraries/ units, and the notty claim audits pin
terminal behaviour claims, but the frontend's own
naming surface for the six library units was unpinned
(found 2026-12-29, after the stdlib body surfaces
closed).  Census, all in main (dce/spawn_plan zero):
bare Notty 8 is quoted unit 4 plus dotted 1 plus
comment residual 3; Notty_unix 7 is quoted 3 plus
dotted 1 plus comment 3; Notty_uucp 4 all quoted;
Notty_uucp_data 3 all quoted; Notty_grapheme_cluster
4 is quoted 3 plus comment 1; Uutf 5 is quoted 4 plus
dotted 1, no comment residual.  The dotted spellings
are exactly the quoted cmi preload probes
"Notty.I.empty" and "Uutf.decoder" plus one
Notty_unix.Term mention inside a comment: the
frontend never calls the vendored libraries directly,
it only names the units, their dependency rows and
their preload probes.  open, the mangled prefixes and
Stdlib.Notty are zero.  The lowercase seam is notty
19 (quoted 6, the library directory rows and path
probes) and uutf 5 (quoted 2), all in main.  The six
vendored library .ml units are present under
libraries/notty and libraries/uutf.  Tracked paths
carrying notty as a whole token are exactly the 21
censused (docs, library sources, claim audits and
the printexc_notty tests; this audit aside), uutf
exactly its 3 library files.  Non-bin tracked .ml
files naming Notty are exactly 4 files, 9 mentions;
Uutf exactly libraries/notty/notty.ml, 2 mentions.
Drift -- a direct Notty.I call, a new library unit
named in bin, a preload probe change -- would
quietly change library surfacing only at review,
later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted/dotted census for the six library
  units exactly as censused, per file, comment
  residuals exact;
- open/mangled/Stdlib.Notty appear nowhere in bin;
- lowercase notty/uutf seam exactly as censused;
- the six vendored library units present;
- tracked notty/uutf-token paths exactly as
  censused (this audit aside);
- non-bin tracked .ml Notty/Uutf mentions exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_notty_uutf_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
# unit -> (bare, quoted, dotted entries, comment residual) in main
UNITS = {
    "Notty": (8, 4, {"I": 1}, 3),
    "Notty_unix": (7, 3, {"Term": 1}, 3),
    "Notty_uucp": (4, 4, {}, 0),
    "Notty_uucp_data": (3, 3, {}, 0),
    "Notty_grapheme_cluster": (4, 3, {}, 1),
    "Uutf": (5, 4, {"decoder": 1}, 0),
}
LIBRARY_ML = [
    "libraries/notty/notty.ml",
    "libraries/notty/notty_grapheme_cluster.ml",
    "libraries/notty/notty_unix.ml",
    "libraries/notty/notty_uucp.ml",
    "libraries/notty/notty_uucp_data.ml",
    "libraries/uutf/uutf.ml",
]
NOTTY_PATHS = [
    "docs/NOTTY-BEAR.md", "docs/NOTTY-PRINTEXC-RESULT.md",
    "libraries/notty/LICENSE.md", "libraries/notty/notty.ml",
    "libraries/notty/notty.mli",
    "libraries/notty/notty_grapheme_cluster.ml",
    "libraries/notty/notty_grapheme_cluster.mli",
    "libraries/notty/notty_unix.ml",
    "libraries/notty/notty_unix.mli",
    "libraries/notty/notty_uucp.ml",
    "libraries/notty/notty_uucp.mli",
    "libraries/notty/notty_uucp_data.ml",
    "libraries/notty/notty_uucp_data.mli",
    "libraries/notty/winsize.c",
    "scripts/compile_perf_notty_ledger_claim_audit.py",
    "scripts/notty_term_claim_audit.py",
    "test/printexc_notty/core.ml",
    "test/printexc_notty/deviations.ml",
    "test/printexc_notty/run.py",
    "test/printexc_notty/tcattr.ml",
    "test/printexc_notty/unix_io.ml",
]
UUTF_PATHS = ["libraries/uutf/LICENSE.md",
              "libraries/uutf/uutf.ml",
              "libraries/uutf/uutf.mli"]
NON_BIN_NOTTY = {"libraries/notty/notty.ml": 6,
                 "libraries/notty/notty_unix.ml": 1,
                 "test/printexc_notty/core.ml": 1,
                 "test/printexc_notty/unix_io.ml": 1}
NON_BIN_UUTF = {"libraries/notty/notty.ml": 2}
ZERO = [r"\bopen Notty\b", r"\bopen Uutf\b",
        r"\bNotty__", r"\bUutf__", r"\bStdlib\.Notty\b"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
for unit, (bare_n, quoted_n, dotted, residual_n) in UNITS.items():
    bare = {p: len(re.findall(r"\b" + unit + r"\b", texts[p]))
            for p in bin_ml}
    check("bare %s exactly main %d" % (unit, bare_n),
          bare == {"bin/dce.ml": 0, "bin/main.ml": bare_n,
                   "bin/spawn_plan.ml": 0}, str(bare))
    quoted = {p: texts[p].count('"' + unit + '"') for p in bin_ml}
    check("quoted %s exactly main %d" % (unit, quoted_n),
          quoted == {"bin/dce.ml": 0, "bin/main.ml": quoted_n,
                     "bin/spawn_plan.ml": 0}, str(quoted))
    entries = {p: dict(collections.Counter(
        re.findall(r"\b" + unit + r"\.(\w+)", texts[p])))
        for p in bin_ml}
    check("dotted %s entries exactly as censused" % unit,
          entries == {"bin/dce.ml": {}, "bin/main.ml": dotted,
                      "bin/spawn_plan.ml": {}}, str(entries))
    residual = bare["bin/main.ml"] - quoted["bin/main.ml"] \
        - sum(dotted.values())
    check("%s comment residual exactly %d" % (unit, residual_n),
          residual == residual_n, str(residual))
probes = {p: (texts[p].count('"Notty.I.empty"'),
              texts[p].count('"Uutf.decoder"')) for p in bin_ml}
check("quoted preload probes exactly main 1 each",
      probes == {"bin/dce.ml": (0, 0), "bin/main.ml": (1, 1),
                 "bin/spawn_plan.ml": (0, 0)}, str(probes))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Notty in bin",
      not zero_hits, str(dict(zero_hits)))
for word, bare_n, quoted_n in (("notty", 19, 6), ("uutf", 5, 2)):
    lower = {p: len(re.findall(r"\b" + word + r"\b", texts[p]))
             for p in bin_ml}
    check("lowercase %s exactly main %d" % (word, bare_n),
          lower == {"bin/dce.ml": 0, "bin/main.ml": bare_n,
                    "bin/spawn_plan.ml": 0}, str(lower))
    quoted = {p: texts[p].count('"' + word + '"') for p in bin_ml}
    check("quoted %s exactly main %d" % (word, quoted_n),
          quoted == {"bin/dce.ml": 0, "bin/main.ml": quoted_n,
                     "bin/spawn_plan.ml": 0}, str(quoted))
check("six vendored library units present",
      all(p in tracked for p in LIBRARY_ML),
      str([p for p in LIBRARY_ML if p not in tracked]))
self_path = "scripts/ocaml_notty_uutf_surface_audit.py"
for tok, expected in (("notty", NOTTY_PATHS), ("uutf", UUTF_PATHS)):
    paths = sorted(
        p for p in tracked
        if re.search(r"(?<![a-z])" + tok + r"(?![a-z0-9])",
                     p.lower()) and p != self_path)
    check("tracked %s-token paths exactly as censused" % tok,
          paths == sorted(expected), str(paths))
for name, expected in (("Notty", NON_BIN_NOTTY),
                       ("Uutf", NON_BIN_UUTF)):
    non_bin = {}
    for p in tracked:
        if p.endswith(".ml") and not p.startswith("bin/"):
            n = len(re.findall(r"\b" + name + r"\b", read_text(p)))
            if n:
                non_bin[p] = n
    check("non-bin .ml %s mentions exactly as censused" % name,
          non_bin == expected, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_notty_uutf_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_notty_uutf_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
