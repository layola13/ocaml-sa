#!/usr/bin/env python3
"""Audit: the OCaml platform-target surface.

The js-target and wasm-target audits pin the
established OCaml-to-JS/WASM toolchains, but
nothing pinned the operating-system / platform
target surface (found 2026-12-29), even though
the four backends are aligning on a target-neutral
SA contract.  Census: no tracked .ml names
android/Android, iOS, iphone/iPhone, macos/macOS,
darwin/Darwin, mingw/MinGW, msvc/MSVC,
freebsd/FreeBSD, openbsd, netbsd, solaris/Solaris,
aix/AIX or hpux -- all zero, quoted or bare; the
only platform words are windows/Windows in
vendored stdlib/filename.ml (2/1), Linux in
bin/main.ml (5) and vendored stdlib/unix.ml (6),
cygwin in bin/main.ml (1, quoted) and
test/io/39_sys_constants.ml (2), Cygwin in
stdlib/filename.ml (3), win32 in bin/main.ml (1,
quoted) and the same test (2), Win32 in
stdlib/filename.ml (8), posix/POSIX in
stdlib/unix.ml (1/4) plus POSIX in bin/main.ml
(1), and x86_64 once in bin/main.ml, with
aarch64/arm64/riscv nowhere.  This frontend
compiles OCaml source to SA itself and emits
target-neutral SA; platform selection lives in
the SA backends and the SA extern host contract,
not in per-OS frontend branches.  That shape
should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent platform names appear nowhere in any
  tracked .ml, quoted names included;
- platform word counts exactly as censused;
- no tracked platform-token path besides this
  audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_platform_target_surface_audit.py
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

ZERO_WORDS = ["android", "Android", "iOS", "iphone", "iPhone",
              "macos", "macOS", "darwin", "Darwin",
              "mingw", "MinGW", "msvc", "MSVC",
              "freebsd", "FreeBSD", "openbsd", "netbsd",
              "solaris", "Solaris", "aix", "AIX", "hpux",
              "linux", "aarch64", "arm64", "riscv"]
QUOTED_ZERO = ['"android"', '"ios"', '"windows"', '"linux"',
               '"darwin"', '"macos"', '"mingw"']
WORD_COUNTS = {
    "windows": {"stdlib/filename.ml": 2},
    "Windows": {"stdlib/filename.ml": 1},
    "Linux": {"bin/main.ml": 5, "stdlib/unix.ml": 6},
    "cygwin": {"bin/main.ml": 1,
               "test/io/39_sys_constants.ml": 2},
    "Cygwin": {"stdlib/filename.ml": 3},
    "win32": {"bin/main.ml": 1,
              "test/io/39_sys_constants.ml": 2},
    "Win32": {"stdlib/filename.ml": 8},
    "posix": {"stdlib/unix.ml": 1},
    "POSIX": {"bin/main.ml": 1, "stdlib/unix.ml": 4},
    "x86_64": {"bin/main.ml": 1},
}
SELF = "scripts/ocaml_platform_target_surface_audit.py"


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
for word in ZERO_WORDS:
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + word] += n
check("absent platform names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent platform names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_COUNTS.items()):
    counts = {}
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            counts[p] = n
    check("word count %s exactly as censused" % word,
          counts == expected, str(counts))
paths = sorted(
    p for p in tracked
    if re.search(r"android|iphone|macos|darwin|mingw|"
                 r"cygwin|windows|linux|freebsd|platform",
                 p.lower())
    and p != SELF)
check("no tracked platform-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
