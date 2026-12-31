#!/usr/bin/env python3
"""Audit: the frontend's own Digest surface stays known.

The hash audit pins the dotted Digest. totals
(dce 35, main 19) and the to_hex/string/substring/
bytes/file/from_hex entries, with channel/output/
input/compare/equal zero.  The rest of the Digest
module surface was unpinned (found 2026-12-29).
Census: dce's bare 36 is 35 dotted spellings (32
code, 3 comment mentions) plus one non-dotted
comment; main's bare 38 is exactly 16 quoted unit
names, 19 dotted spellings and 3 non-dotted
comments, spawn_plan zero throughout.  The quoted
16 is 4 arity-table rows plus the 12 primitive
rows (string/bytes/substring/subbytes/to_hex/
from_hex/compare/equal/output/channel/file/input)
-- the frontend implements the Digest face itself,
because the official digest.ml is not vendored
(file and channel need real file IO).  Main's
dotted 19 includes 5 quoted dotted spellings
("Digest.substring" 2 and "Digest.to_hex"/
"Digest.from_hex" 1 each, the bad-argument raise
names, plus "Digest.string" 1 in a name list), so
main never calls Digest.substring or
Digest.from_hex in plain code.  open Digest, the
mangled prefix, Stdlib.Digest, the Digest.t type
spelling and dotted Digest.subbytes are zero in
bin.  The lowercase digest seam is dce 101, main
49, spawn_plan 0.  Tracked digest-bearing paths
are exactly two corpus/io probes with their
expected-output json and the content-digest test
helper, and exactly 13 tracked non-bin .ml files
name Digest, 126 mentions in all (the digest io
probe heaviest at 51, the random/digest corpus
probe 41).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Digest exactly as censused, per file;
- the quoted dotted spellings and quoted pair rows
  exactly as censused;
- open/mangled/Stdlib.Digest/Digest.t/subbytes
  appear nowhere in bin;
- vendored stdlib/digest.ml absent;
- lowercase digest seam exactly as censused;
- tracked digest-bearing paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Digest exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_digest_surface_audit.py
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
DIGEST_PATHS = ['scripts/content_digest_surface_audit.py',
 'test/content_digest.py',
 'test/corpus/77_random_digest.ml',
 'test/io/35_digest_io.json',
 'test/io/35_digest_io.ml']
NON_BIN_DIGEST = {'examples/file_io.ml': 3,
 'stdlib/random.ml': 1,
 'test/corpus/77_random_digest.ml': 41,
 'test/gc_pressure/runtime_helpers.ml': 4,
 'test/io/04_stdin_large_file.ml': 2,
 'test/io/05_stdin_large_pipe.ml': 2,
 'test/io/10_input_buffering.ml': 4,
 'test/io/35_digest_io.ml': 51,
 'test/io/41_nul_paths.ml': 2,
 'test/io/44_in_out_channel.ml': 4,
 'test/io/45_many_channels.ml': 4,
 'test/io/47_copy_transform.ml': 4,
 'test/io/50_buffer_channel.ml': 4}
QUOTED_DOTTED = {
    '"Digest.substring"': {"bin/main.ml": 2},
    '"Digest.to_hex"': {"bin/main.ml": 1},
    '"Digest.from_hex"': {"bin/main.ml": 1},
    '"Digest.string"': {"bin/main.ml": 1},
}
QUOTED_PAIRS = collections.Counter({
    'string': 1, 'bytes': 1, 'substring': 1,
    'subbytes': 1, 'to_hex': 1, 'from_hex': 1,
    'compare': 1, 'equal': 1, 'output': 2,
    'channel': 2, 'file': 1, 'input': 1,
})
ZERO = [
    r"\bopen Digest\b", r"\bDigest__",
    r"\bStdlib\.Digest\b", r"\bDigest\.t\b",
    r"\bDigest\.subbytes\b",
]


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
bare = {p: len(re.findall(r"\bDigest\b", texts[p]))
        for p in bin_ml}
check("bare Digest exactly dce 36, main 38, spawn_plan 0",
      bare == {"bin/dce.ml": 36, "bin/main.ml": 38,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Digest"') for p in bin_ml}
check("quoted Digest exactly main 16",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 16,
                 "bin/spawn_plan.ml": 0}, str(quoted))
quoted_dotted = {}
for spelling in QUOTED_DOTTED:
    hits = {p: texts[p].count(spelling) for p in bin_ml}
    quoted_dotted[spelling] = {p: n for p, n in hits.items() if n}
check("quoted dotted spellings exactly as censused",
      quoted_dotted == QUOTED_DOTTED, str(quoted_dotted))
pairs = collections.Counter()
for p in bin_ml:
    pairs.update(re.findall(r'\("Digest", "(\w+)"\)', texts[p]))
check("quoted Digest pair rows exactly as censused",
      pairs == QUOTED_PAIRS, str(dict(pairs)))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open/mangled/Stdlib.Digest/Digest.t/subbytes",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/digest.ml absent",
      "stdlib/digest.ml" not in tracked
      and not os.path.exists(os.path.join(ROOT,
                                         "stdlib/digest.ml")))
lower = {p: len(re.findall(r"\bdigest\b", texts[p]))
         for p in bin_ml}
check("lowercase digest exactly dce 101, main 49, spawn_plan 0",
      lower == {"bin/dce.ml": 101, "bin/main.ml": 49,
                "bin/spawn_plan.ml": 0}, str(lower))
digest_paths = sorted(
    p for p in tracked if "digest" in p.lower()
    and p != "scripts/ocaml_digest_surface_audit.py")
check("tracked digest-bearing paths exactly as censused",
      digest_paths == sorted(DIGEST_PATHS), str(digest_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bDigest\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Digest mentions exactly as censused",
      non_bin == NON_BIN_DIGEST, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_digest_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_digest_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
