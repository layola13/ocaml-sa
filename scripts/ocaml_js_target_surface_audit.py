#!/usr/bin/env python3
"""Audit: the OCaml-to-JS toolchain absence surface.

The editor/test/coverage audits pin those tooling
surfaces, but nothing pinned the established
OCaml-to-JavaScript toolchains (found 2026-12-29),
even though the four-backend line is aligning a JS
target contract.  Census: no tracked .ml names
js_of_ocaml, Js_of_ocaml, jsoo, melange, Melange,
bucklescript, BuckleScript, rescript or ReScript --
all zero, quoted or bare; no tracked .js/.mjs/.ts
file exists; the word JavaScript appears only twice,
both in vendored stdlib/random.ml comments about
random-bit widths, and lowercase javascript and
browser appear nowhere.  This frontend compiles OCaml
source to SA itself; any JS output comes from the SA
JS backend, not from js_of_ocaml/Melange-style
tooling, and no JS interop surface from those
toolchains is carried.  That absence should change
only deliberately, with an interop story, not drift
in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- JS-toolchain names appear nowhere in any tracked
  .ml, quoted names included;
- tracked .js/.mjs/.ts files exactly the known
  WASM host files under scripts/wasm-browser and
  scripts/wasm-ci;
- JavaScript/javascript/browser word counts exactly
  as censused;
- no tracked JS-toolchain-token path besides this
  audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_js_target_surface_audit.py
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
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]

ZERO_PATTERNS = [r"js_of_ocaml", r"Js_of_ocaml", r"\bjsoo\b",
                 r"melange", r"\bMelange\b",
                 r"bucklescript", r"BuckleScript",
                 r"rescript", r"ReScript"]
QUOTED_ZERO = ['"js_of_ocaml"', '"jsoo"', '"melange"',
               '"bucklescript"', '"rescript"']
WORD_COUNTS = {
    r"\bJavaScript\b": {"stdlib/random.ml": 2},
    r"\bjavascript\b": {},
    r"\bbrowser\b": {},
}
SELF = "scripts/ocaml_js_target_surface_audit.py"


JS_FILES = [
    "scripts/wasm-browser/contract.mjs",
    "scripts/wasm-browser/contract.test.mjs",
    "scripts/wasm-browser/entry.test.mjs",
    "scripts/wasm-browser/fetch.mjs",
    "scripts/wasm-browser/fetch.test.mjs",
    "scripts/wasm-browser/gate.mjs",
    "scripts/wasm-browser/gate.test.mjs",
    "scripts/wasm-browser/host-glue.mjs",
    "scripts/wasm-browser/host-glue.test.mjs",
    "scripts/wasm-browser/main.mjs",
    "scripts/wasm-browser/main.test.mjs",
    "scripts/wasm-browser/opfs-fs.mjs",
    "scripts/wasm-browser/opfs-fs.test.mjs",
    "scripts/wasm-browser/opfs-probe.mjs",
    "scripts/wasm-browser/opfs-probe.test.mjs",
    "scripts/wasm-browser/protocol.mjs",
    "scripts/wasm-browser/protocol.test.mjs",
    "scripts/wasm-browser/query.mjs",
    "scripts/wasm-browser/query.test.mjs",
    "scripts/wasm-browser/sleep.mjs",
    "scripts/wasm-browser/sleep.test.mjs",
    "scripts/wasm-browser/worker-run.mjs",
    "scripts/wasm-browser/worker-run.test.mjs",
    "scripts/wasm-browser/worker.mjs",
    "scripts/wasm-ci/entry.test.mjs",
    "scripts/wasm-ci/host.mjs",
    "scripts/wasm-ci/host.test.mjs",
    "scripts/wasm-ci/run-mem-lib.mjs",
    "scripts/wasm-ci/run-mem-lib.test.mjs",
    "scripts/wasm-ci/run-mem.mjs",
    "scripts/wasm-ci/stream-probe.mjs",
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
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for pattern in ZERO_PATTERNS:
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("JS-toolchain names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted JS-toolchain names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
js_files = sorted(p for p in tracked
                  if p.endswith((".js", ".mjs", ".ts")))
check("tracked .js/.mjs/.ts files exactly the known %d "
      "WASM host files" % len(JS_FILES),
      js_files == JS_FILES, str(js_files))
for pattern, expected in sorted(WORD_COUNTS.items()):
    counts = {}
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            counts[p] = n
    check("word count %s exactly as censused" % pattern,
          counts == expected, str(counts))
paths = sorted(
    p for p in tracked
    if re.search(r"js_of_ocaml|jsoo|melange|bucklescript|rescript",
                 p.lower())
    and p != SELF)
check("no tracked JS-toolchain-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
