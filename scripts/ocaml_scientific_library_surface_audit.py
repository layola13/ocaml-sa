#!/usr/bin/env python3
"""Audit: the OCaml scientific-library surface.

The machine-learning audit pins the Owl/Torch
absence and the gui/image/audio/video/game audits
pin the media and game library absence, but nothing
pinned the established OCaml scientific-computing
library surface (found 2026-12-29): GSL, Lacaml
(BLAS/LAPACK) and FFTW bindings are how OCaml
programs do numerical linear algebra and transforms,
and a user project written against one of them has
no step here.
Census: no tracked .ml names gsl, Gsl, GSL, lacaml,
Lacaml, eigen, Eigen, blas, Blas, BLAS, lapack,
Lapack, LAPACK, fftw, Fftw, FFTW, fft, FFT,
probability, Probability, tensor, Tensor, matrices,
Vector, algebra's capital forms, physics, Physics,
chemistry, Chemistry, biology, Biology, genome,
Genome, dna, DNA, rna, RNA, protein or Protein --
all zero, quoted or bare; the words Numerical,
numeric, Numeric, matrix, vector, vectors, algebra,
statistics, regression, Regression, simulation,
scientific and Scientific appear only exactly as
censused below -- vendored Unix/Seq/ephemeron and
frontend senses, not a scientific library -- and no
tracked path carries a scientific-library token
besides this audit.
The surface here is the vendored stdlib numeric
core (Float/Int32/Int64) plus arrays over the SA
extern host contract; BLAS/LAPACK/FFTW-class native
kernels are the host side of the contract,
deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent scientific-library names appear nowhere in
  any tracked .ml, quoted names included;
- the words Numerical/numeric/Numeric/matrix/vector/
  vectors/algebra/statistics/regression/Regression/
  simulation/scientific/Scientific count exactly as
  censused;
- no tracked scientific-library-token path besides
  this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_scientific_library_surface_audit.py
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

ZERO_WORDS = ['gsl', 'Gsl', 'GSL', 'lacaml', 'Lacaml', 'eigen', 'Eigen', 'blas', 'Blas', 'BLAS', 'lapack', 'Lapack', 'LAPACK', 'fftw', 'Fftw', 'FFTW', 'fft', 'FFT', 'probability', 'Probability', 'tensor', 'Tensor', 'matrices', 'Vector', 'Algebra', 'physics', 'Physics', 'chemistry', 'Chemistry', 'biology', 'Biology', 'genome', 'Genome', 'dna', 'DNA', 'rna', 'RNA', 'protein', 'Protein']
QUOTED_ZERO = ['"gsl"', '"lacaml"', '"blas"', '"lapack"', '"fftw"', '"eigen"']
WORD_COUNTS = {'Numerical': {'stdlib/unix.ml': 2}, 'numeric': {'test/corpus/47_float_math.ml': 1, 'test/threads/09_trampoline_threads.ml': 1}, 'Numeric': {'stdlib/unix.ml': 1}, 'matrix': {'bin/dce.ml': 1, 'bin/main.ml': 3, 'stdlib/seq.ml': 7, 'test/corpus/38_array_ops.ml': 1, 'test/corpus/41_array_algos.ml': 1, 'test/corpus/80_printf.ml': 1, 'test/gc/tables.ml': 1}, 'vector': {'bin/main.ml': 2, 'stdlib/unix.ml': 4}, 'vectors': {'bin/main.ml': 4, 'stdlib/unix.ml': 1}, 'algebra': {'bin/main.ml': 1}, 'statistics': {'stdlib/ephemeron.ml': 4, 'stdlib/hashtbl.ml': 3}, 'regression': {'test/printexc_notty/deviations.ml': 1}, 'Regression': {'test/unix/34_select_many_waiters.ml': 1}, 'simulation': {'bin/main.ml': 2}, 'scientific': {'bin/main.ml': 1}, 'Scientific': {'bin/main.ml': 1}}
SELF = "scripts/ocaml_scientific_library_surface_audit.py"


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
check("absent scientific-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent scientific-library names nowhere in tracked .ml",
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
    if re.search(r"gsl|lacaml|blas|lapack|fftw|scientific_library", p.lower())
    and p != SELF)
check("no tracked scientific-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
