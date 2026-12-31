#!/usr/bin/env python3
"""Audit: the OCaml-to-WASM toolchain absence surface.

The js-target audit pins the established
OCaml-to-JavaScript toolchains, but nothing pinned
the established OCaml-to-WebAssembly toolchains
(found 2026-12-29), even though the current line is
cooperating on a first usable WASM version.
Census: no tracked .ml names wasm_of_ocaml,
Wasm_of_ocaml, wasi, WASI, emscripten, Emscripten,
WebAssembly or webassembly -- all zero, quoted or
bare; no tracked .wasm/.wat file exists; the word
wasm appears only 15 times, all in bin/main.ml for
this frontend's own WASM profile, and Wasm/WASM
appear nowhere.  This frontend compiles OCaml
source to SA itself; any WASM output comes from
the SA WASM backend, not from wasm_of_ocaml-style
tooling, and no WASI/Emscripten host surface from
those toolchains is carried -- the host contract is
the SA extern set.  That absence should change
only deliberately, with a host-contract story, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- WASM-toolchain names appear nowhere in any
  tracked .ml, quoted names included;
- no tracked .wasm/.wat file;
- wasm/Wasm/WASM word counts exactly as censused;
- no tracked WASM-toolchain-token path besides
  this audit and the wasm_mem_v2 audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_wasm_target_surface_audit.py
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

ZERO_PATTERNS = [r"wasm_of_ocaml", r"Wasm_of_ocaml",
                 r"\bwasi\b", r"\bWASI\b",
                 r"emscripten", r"Emscripten",
                 r"\bWebAssembly\b", r"webassembly"]
QUOTED_ZERO = ['"wasm_of_ocaml"', '"wasi"', '"WASI"',
               '"emscripten"', '"WebAssembly"']
WORD_COUNTS = {
    r"\bwasm\b": {"bin/main.ml": 15},
    r"\bWasm\b": {},
    r"\bWASM\b": {},
}
SELF = "scripts/ocaml_wasm_target_surface_audit.py"
ALLOWED_PATHS = {SELF, "scripts/wasm_mem_v2_audit.py",
    ".github/workflows/ococ-wasm-v2-probe.yml",
    "scripts/wasm-browser/README.md",
    "scripts/wasm-browser/contract.mjs",
    "scripts/wasm-browser/contract.test.mjs",
    "scripts/wasm-browser/entry.test.mjs",
    "scripts/wasm-browser/fetch.mjs",
    "scripts/wasm-browser/fetch.test.mjs",
    "scripts/wasm-browser/gate.mjs",
    "scripts/wasm-browser/gate.test.mjs",
    "scripts/wasm-browser/host-glue.mjs",
    "scripts/wasm-browser/host-glue.test.mjs",
    "scripts/wasm-browser/index.html",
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
    "scripts/wasm-ci/readings-account.py",
    "scripts/wasm-ci/run-mem-lib.mjs",
    "scripts/wasm-ci/run-mem-lib.test.mjs",
    "scripts/wasm-ci/run-mem.mjs",
    "scripts/wasm-ci/stream-probe.mjs",
    "scripts/wasm_browser_node_tests_audit.py",
    "scripts/wasm_ci_node_tests_audit.py"}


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
check("WASM-toolchain names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted WASM-toolchain names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
wasm_files = sorted(p for p in tracked
                    if p.endswith((".wasm", ".wat")))
check("no tracked .wasm/.wat file", not wasm_files,
      str(wasm_files))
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
    if re.search(r"wasm|wasi|emscripten", p.lower())
    and p not in ALLOWED_PATHS)
check("no tracked WASM-toolchain-token path besides audits "
      "and the known WASM host files",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
