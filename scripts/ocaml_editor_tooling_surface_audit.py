#!/usr/bin/env python3
"""Audit: the OCaml editor-tooling absence surface.

The toolchain audit pins only that bin never names the
stock compiler tools, but nothing pinned the editor
tooling surface itself (found 2026-12-29).  Census: no
tracked .ocamlformat or .merlin config file exists; no
tracked .ml names ocamlformat, merlin/Merlin,
ocp-indent, ocaml-lsp, LSP or language server -- all
zero, quoted or bare.  This frontend compiles OCaml
source to SA itself and ships no formatter, no merlin
server and no language server, so editor integration
for user projects has no step here today.  That
absence should change only deliberately, with an
editor-tooling story, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- no tracked .ocamlformat/.merlin config file;
- editor-tooling names appear nowhere in any tracked
  .ml, quoted names included;
- tracked editor-token paths exactly none (this
  audit aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_editor_tooling_surface_audit.py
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

ZERO_PATTERNS = [r"\bocamlformat\b", r"\bmerlin\b",
                 r"\bMerlin\b", r"ocp-indent",
                 r"ocaml-lsp", r"\bLSP\b",
                 r"language server"]
QUOTED_ZERO = ['"ocamlformat"', '"merlin"', '"ocaml-lsp"']
SELF = "scripts/ocaml_editor_tooling_surface_audit.py"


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
config = sorted(p for p in tracked
                if os.path.basename(p) in
                (".ocamlformat", ".merlin", ".ocp-indent"))
check("no tracked editor-tooling config file",
      config == [], str(config))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for pattern in ZERO_PATTERNS:
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("editor-tooling names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted editor-tooling names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
paths = sorted(
    p for p in tracked
    if re.search(r"(^|[/_.-])(ocamlformat|merlin|editor)([/_.-]|$)",
                 p.lower())
    and p != SELF)
check("tracked editor-token paths exactly none",
      paths == [], str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
